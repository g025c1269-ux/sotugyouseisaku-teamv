import types
import unittest
from unittest.mock import patch

import numpy as np

import config
from organism import NeuralNetwork, Organism
from world import World, migrate_world

HERD_KEYS = (
    "HERD_ENABLED", "HERDING_RATE", "HERD_RADIUS", "HERD_SEPARATION_RADIUS",
    "HERD_COHESION_CHANCE_SCALE", "HERD_DENSITY_SCALE", "HERD_DILUTION_COEF",
    "HERD_DILUTION_MAX", "HERD_PREDATOR_COMPETITION_COEF", "HERD_PREDATOR_COMPETITION_MAX",
    "HERD_COMPETITION_COEF", "HERD_COMPETITION_MAX",
    "CARNIVORE_CAPTURE_BASE_SUCCESS", "CARNIVORE_CAPTURE_SPEED_COEF",
    "CARNIVORE_CAPTURE_MIN_SUCCESS", "CARNIVORE_CAPTURE_MAX_SUCCESS",
    "HUNT_COOLDOWN_STEPS", "HUNT_ESCAPE_DISTANCE", "HERBIVORE_ENERGY_FROM_FOOD",
)


class CaptureWorld:
    def __init__(self, counts=None):
        self.counts = counts or {}
        self.hunt_attempts = 0
        self.hunt_successes = 0
        self.other = []

    def count_nearby_same_species(self, org, radius=5):
        return self.counts.get(id(org), 0)

    def get_zone(self, x, y):
        return "grassland"


class HerdingTest(unittest.TestCase):
    def setUp(self):
        self._saved = {k: getattr(config, k) for k in HERD_KEYS}
        config.HERD_ENABLED = True
        config.HERDING_RATE = 0.5
        config.HERD_RADIUS = 5
        config.HERD_SEPARATION_RADIUS = 1
        config.HERD_COHESION_CHANCE_SCALE = 0.25
        config.HERD_DENSITY_SCALE = 8.0
        config.HERD_DILUTION_COEF = 0.05
        config.HERD_DILUTION_MAX = 0.45
        config.HERD_PREDATOR_COMPETITION_COEF = 0.01
        config.HERD_PREDATOR_COMPETITION_MAX = 0.15
        config.HERD_COMPETITION_COEF = 0.03
        config.HERD_COMPETITION_MAX = 0.30
        config.CARNIVORE_CAPTURE_BASE_SUCCESS = 0.70
        config.CARNIVORE_CAPTURE_SPEED_COEF = 0.50
        config.CARNIVORE_CAPTURE_MIN_SUCCESS = 0.05
        config.CARNIVORE_CAPTURE_MAX_SUCCESS = 0.95

    def tearDown(self):
        for k, v in self._saved.items():
            setattr(config, k, v)

    def test_herding_is_global_parameter_and_nn_size(self):
        org = Organism(0, 0, "herbivore")
        self.assertNotIn("herding", org.genes)
        self.assertTrue(hasattr(config, "HERDING_RATE"))
        self.assertEqual(org.brain.w1.shape, (NeuralNetwork.N_IN, NeuralNetwork.N_HIDDEN))
        self.assertEqual(NeuralNetwork.N_IN, 11)

    def test_build_nn_inputs_adds_scaled_herding_inputs(self):
        org = Organism(10, 10, "herbivore")
        config.HERDING_RATE = 0.5
        same = Organism(14, 10, "herbivore")

        class W:
            def get_nearest_food(self, x, y, radius=4):
                return None

            def get_nearest_carnivore(self, x, y, radius=5):
                return None

            def get_zone(self, x, y):
                return "grassland"

            def same_species_stats(self, o, radius=5):
                return same, 4

        inputs = org.build_nn_inputs(W())
        self.assertEqual(len(inputs), 11)
        self.assertAlmostEqual(inputs[8], (4 / 5.0) * 0.5)
        self.assertAlmostEqual(inputs[9], 0.0)
        self.assertAlmostEqual(inputs[10], (4 / 8.0) * 0.5)

    def test_zero_herding_rate_zeros_inputs_and_override(self):
        org = Organism(10, 10, "herbivore")
        config.HERDING_RATE = 0.0

        class W:
            def get_nearest_food(self, x, y, radius=4):
                return None

            def get_nearest_carnivore(self, x, y, radius=5):
                return None

            def get_zone(self, x, y):
                return "grassland"

            def same_species_stats(self, o, radius=5):
                raise AssertionError("should not be called when rate is zero")

        inputs = org.build_nn_inputs(W())
        self.assertTrue(np.all(inputs[8:11] == 0.0))
        self.assertIsNone(org._maybe_herding_direction(W()))

    def test_disabled_feature_zeros_herding_inputs_and_override(self):
        org = Organism(10, 10, "herbivore")
        config.HERDING_RATE = 1.0
        config.HERD_ENABLED = False

        class W:
            def get_nearest_food(self, x, y, radius=4):
                return None

            def get_nearest_carnivore(self, x, y, radius=5):
                return None

            def get_zone(self, x, y):
                return "grassland"

            def same_species_stats(self, o, radius=5):
                raise AssertionError("should not be called when disabled")

        inputs = org.build_nn_inputs(W())
        self.assertTrue(np.all(inputs[8:11] == 0.0))
        self.assertIsNone(org._maybe_herding_direction(W()))

    def test_herding_direction_moves_toward_group_and_away_when_too_close(self):
        org = Organism(10, 10, "herbivore")
        config.HERDING_RATE = 1.0
        far = Organism(15, 10, "herbivore")
        close = Organism(11, 10, "herbivore")

        class W:
            def __init__(self, nearest):
                self.nearest = nearest

            def same_species_stats(self, o, radius=5):
                return self.nearest, 1

        with patch.object(np.random, "random", return_value=0.0):
            self.assertEqual(org._maybe_herding_direction(W(far)), (1, 0))
            self.assertEqual(org._maybe_herding_direction(W(close)), (-1, 0))

    def test_herding_does_not_trigger_when_roll_fails(self):
        org = Organism(10, 10, "herbivore")
        config.HERDING_RATE = 0.3
        far = Organism(15, 10, "herbivore")

        class W:
            def same_species_stats(self, o, radius=5):
                return far, 1

        with patch.object(np.random, "random", return_value=0.9):
            self.assertIsNone(org._maybe_herding_direction(W()))

    def test_food_gain_drops_with_same_species_density(self):
        org = Organism(0, 0, "herbivore")
        world = CaptureWorld()
        self.assertAlmostEqual(org._food_gain(world), config.HERBIVORE_ENERGY_FROM_FOOD)
        world.counts[id(org)] = 5
        # 0.03 * 5 = 0.15 減
        self.assertAlmostEqual(org._food_gain(world), config.HERBIVORE_ENERGY_FROM_FOOD * 0.85)

    def test_capture_success_is_reduced_by_prey_dilution_and_predator_competition(self):
        carn = Organism(10, 10, "carnivore")
        prey = Organism(10, 11, "herbivore")
        carn.genes["speed"] = prey.genes["speed"] = 0.5

        # 近傍0: 成功率0.70なので random=0.2 で成功
        world0 = CaptureWorld()
        with patch.object(np.random, "random", return_value=0.2):
            self.assertTrue(carn._try_capture(prey, world0))
            prey.alive = True

        # 獲物10匹で -0.45 (上限)、捕食者10匹で -0.10 → 0.70-0.55=0.15。random=0.2 で失敗
        prey2 = Organism(10, 11, "herbivore")
        prey2.genes["speed"] = 0.5
        carn2 = Organism(10, 10, "carnivore")
        carn2.genes["speed"] = 0.5
        world1 = CaptureWorld({id(prey2): 10, id(carn2): 10})
        with patch.object(np.random, "random", return_value=0.2):
            self.assertFalse(carn2._try_capture(prey2, world1))
        self.assertEqual(world1.hunt_attempts, 1)
        self.assertEqual(world1.hunt_successes, 0)

    def test_same_species_stats_nearest_and_count(self):
        world = World.__new__(World)
        world.step_count = 0
        world._same_stats_cache = {}
        world._same_stats_step = None
        orgs = [Organism(0, 0, "herbivore"), Organism(2, 0, "herbivore"),
                Organism(5, 0, "herbivore"), Organism(0, 0, "carnivore")]
        world.organisms = orgs
        world._herb_grid = {}
        world._carn_grid = {}
        world._build_spatial_index()
        nearest, count = world.same_species_stats(orgs[0], 5)
        self.assertIs(nearest, orgs[1])
        self.assertEqual(count, 2)

    def test_migrate_world_removes_old_herding_gene_and_pads_old_brain(self):
        org = Organism(1, 1, "carnivore")
        org.genes["herding"] = 0.5   # 旧・遺伝子版のデータ
        org.brain.w1 = np.zeros((8, NeuralNetwork.N_HIDDEN))
        world = types.SimpleNamespace(
            organisms=[org],
            history={"generation": [1], "herb_herding": [0.5], "carn_herding": [0.5]},
        )
        migrate_world(world)
        self.assertNotIn("herding", org.genes)
        self.assertEqual(org.brain.w1.shape, (NeuralNetwork.N_IN, NeuralNetwork.N_HIDDEN))
        self.assertTrue(np.all(org.brain.w1[8:] == 0.0))
        for key in ("herb_same_neighbors", "carn_same_neighbors"):
            self.assertIn(key, world.history)
            self.assertEqual(len(world.history[key]), 1)
        self.assertNotIn("herb_herding", world.history)
        self.assertNotIn("carn_herding", world.history)

    def test_world_history_has_neighbor_keys(self):
        w = World()
        for key in ("herb_same_neighbors", "carn_same_neighbors"):
            self.assertIn(key, w.history)
        self.assertNotIn("herb_herding", w.history)


if __name__ == "__main__":
    unittest.main()
