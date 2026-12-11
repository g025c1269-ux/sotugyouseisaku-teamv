"""死因4種・感染者数・migrate_world・年間AIコンテキスト連携の単体テスト。"""
import copy
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import numpy as np

import config
import world as world_module
from annual_ai_context import build_annual_ai_context
from annual_report import AnnualRecorder
from organism import Organism


class DeathTrackingTests(unittest.TestCase):
    def setUp(self):
        self._snapshot = copy.deepcopy(config.DEFAULT_VALUES)

    def tearDown(self):
        for k, v in self._snapshot.items():
            setattr(config, k, copy.deepcopy(v))

    def _small_world(self):
        config.INITIAL_HERBIVORES = 12
        config.INITIAL_CARNIVORES = 4
        config.INITIAL_FOOD = 20
        np.random.seed(1234)
        return world_module.World()

    def test_record_death_all_causes_and_disease_deaths_sync(self):
        w = self._small_world()
        w.record_death("herbivore", "starvation")
        w.record_death("herbivore", "predation")
        w.record_death("herbivore", "disease")
        w.record_death("herbivore", "age")
        w.record_death("carnivore", "disease")

        self.assertEqual(w.deaths["herbivore"], {"starvation": 1, "predation": 1, "disease": 1, "age": 1})
        self.assertEqual(w.deaths["carnivore"], {"starvation": 0, "predation": 0, "disease": 1, "age": 0})
        self.assertEqual(w.disease_deaths, {"herbivore": 1, "carnivore": 1})

    def test_organism_death_paths_record_exact_cause_without_double_count(self):
        w = self._small_world()
        genes = {k: 0.5 for k in ("cold_resistance", "speed", "metabolism", "hunger_threshold",
                                  "river_tolerance", "mountain_tolerance", "immunity")}
        # 1. Age death
        o_age = Organism(10, 10, "herbivore", genes)
        o_age.age = config.MAX_AGE
        self.assertFalse(o_age._pre_decision(w))
        self.assertEqual(w.deaths["herbivore"]["age"], 1)

        # 2. Starvation death
        o_starve = Organism(10, 10, "carnivore", genes)
        o_starve.energy = 0.01
        self.assertFalse(o_starve._pre_decision(w))
        self.assertEqual(w.deaths["carnivore"]["starvation"], 1)

        # 3. Disease death (no double-counting in disease_deaths!)
        config.DISEASE_ENABLED = True
        o_dis = Organism(10, 10, "herbivore", genes)
        o_dis.infected = True
        o_dis.illness_steps = config.DISEASE_INCUBATION_STEPS
        with patch.object(np.random, "random", return_value=0.0):
            self.assertFalse(o_dis._pre_decision(w))
        self.assertEqual(w.deaths["herbivore"]["disease"], 1)
        self.assertEqual(w.disease_deaths["herbivore"], 1)

        # 4. Predation death (rule-based hunt — deterministic capture success)
        prey = Organism(10, 10, "herbivore", genes)
        pred = Organism(10, 10, "carnivore", genes)
        with patch.object(np.random, "random", return_value=0.0):
            pred._execute_action("hunt", prey, w)
        self.assertFalse(prey.alive)
        self.assertEqual(w.deaths["herbivore"]["predation"], 1)
        self.assertEqual(w.hunt_successes, 1)

    def test_count_infected_and_migrate_world_legacy_support(self):
        w = self._small_world()
        herbs = [o for o in w.organisms if o.org_type == "herbivore"]
        carns = [o for o in w.organisms if o.org_type == "carnivore"]
        herbs[0].infected = True
        herbs[1].infected = True
        herbs[2].infected = True
        herbs[2].alive = False  # dead organism must not be counted
        carns[0].infected = True
        self.assertEqual(w.count_infected(), {"herbivore": 2, "carnivore": 1})

        # Legacy world without deaths / _deaths_prev / new history keys
        legacy = SimpleNamespace(
            organisms=[SimpleNamespace(genes={"speed": 0.5})],
            disease_deaths={"herbivore": 7, "carnivore": 2},
            history={"generation": [1, 2]},
        )
        world_module.migrate_world(legacy)
        self.assertEqual(legacy.deaths["herbivore"]["disease"], 7)
        self.assertEqual(legacy.deaths["carnivore"]["disease"], 2)
        self.assertEqual(legacy.deaths["herbivore"]["starvation"], 0)
        for key in ("herb_deaths_starvation", "herb_deaths_predation", "herb_deaths_disease",
                    "herb_deaths_age", "carn_deaths_starvation", "carn_deaths_disease",
                    "carn_deaths_age", "herb_infected", "carn_infected"):
            self.assertIn(key, legacy.history)
            self.assertEqual(len(legacy.history[key]), 2)

    def test_annual_recorder_and_ai_context_include_deaths_infections_and_immunity_rule(self):
        genes = {k: 0.5 for k in ("cold_resistance", "speed", "metabolism", "hunger_threshold",
                                  "river_tolerance", "mountain_tolerance", "immunity")}
        orgs = [Organism(0, 0, "herbivore", genes) for _ in range(10)] + [Organism(0, 0, "carnivore", genes) for _ in range(3)]
        w = SimpleNamespace(
            generation=1, step_count=0, land_ratio=0.7, food_grid=np.ones((4, 4), dtype=bool),
            organisms=orgs,
            deaths={"herbivore": {c: 0 for c in world_module.DEATH_CAUSES},
                    "carnivore": {c: 0 for c in world_module.DEATH_CAUSES}},
        )
        recorder = AnnualRecorder()
        ctx = None
        for g in range(1, recorder.cycle + 1):
            w.generation = g
            # Simulate mid-year outbreak peak in gen 6
            if g == 6:
                for o in orgs[:4]:
                    o.infected = True
                w.deaths["herbivore"]["disease"] += 5
                w.deaths["herbivore"]["predation"] += 3
                w.deaths["carnivore"]["starvation"] += 2
            elif g == 8:
                for o in orgs[:3]:
                    o.infected = False
            recorder.before_step(w)
            w.step_count += config.MAX_STEPS_PER_GEN
            ctx = recorder.after_step(w, True, False, False)

        self.assertIsNotNone(ctx)
        h_ch = ctx["changes"]["herbivore"]
        self.assertEqual(h_ch["deaths"], {"starvation": 0, "predation": 3, "disease": 5, "age": 0, "total": 8})
        self.assertEqual(h_ch["peak_infected"], 4)
        self.assertEqual(h_ch["end_infected"], 1)

        ai_ctx = build_annual_ai_context(ctx)
        obs = ai_ctx["observations"]
        self.assertEqual(obs["deaths"]["herbivore"]["disease"], 5)
        self.assertEqual(obs["deaths"]["herbivore"]["predation"], 3)
        self.assertEqual(obs["deaths"]["carnivore"]["starvation"], 2)
        self.assertEqual(obs["infections"]["herbivore"], {"peak": 4, "end": 1})
        self.assertIn("immunity", ai_ctx["reference_for_observed_changes"])
        self.assertIn("disease", ai_ctx["reference_for_observed_changes"])

        # Missing context must not invent fake numbers
        empty_obs = build_annual_ai_context({"target": "annual", "year": 1})["observations"]
        self.assertEqual(empty_obs["deaths"], {"herbivore": None, "carnivore": None})
        self.assertEqual(empty_obs["infections"], {"herbivore": None, "carnivore": None})


if __name__ == "__main__":
    unittest.main()
