import types
import unittest

import numpy as np

import config
from organism import Organism
from world import migrate_world

CAPTURE_KEYS = (
    "CARNIVORE_CAPTURE_BASE_SUCCESS",
    "CARNIVORE_CAPTURE_SPEED_COEF",
    "CARNIVORE_CAPTURE_MIN_SUCCESS",
    "CARNIVORE_CAPTURE_MAX_SUCCESS",
    "HUNT_COOLDOWN_STEPS",
    "HUNT_ESCAPE_DISTANCE",
)


class FakeWorld:
    def get_zone(self, x, y):
        return "grassland"


class CaptureSuccessTest(unittest.TestCase):
    def setUp(self):
        self._saved = {k: getattr(config, k) for k in CAPTURE_KEYS}
        self.world = FakeWorld()
        self.world.hunt_attempts = 0
        self.world.hunt_successes = 0

    def tearDown(self):
        for k, v in self._saved.items():
            setattr(config, k, v)

    def _pair(self, carn_speed=0.5, herb_speed=0.5):
        carn = Organism(10, 10, "carnivore")
        herb = Organism(10, 11, "herbivore")
        carn.genes["speed"] = carn_speed
        herb.genes["speed"] = herb_speed
        return carn, herb

    def test_always_success_kills_prey(self):
        config.CARNIVORE_CAPTURE_BASE_SUCCESS = 1.0
        config.CARNIVORE_CAPTURE_SPEED_COEF = 0.0
        config.CARNIVORE_CAPTURE_MIN_SUCCESS = 1.0
        config.CARNIVORE_CAPTURE_MAX_SUCCESS = 1.0
        carn, herb = self._pair()
        self.assertTrue(carn._try_capture(herb, self.world))
        self.assertFalse(herb.alive)
        self.assertEqual(self.world.hunt_attempts, 1)
        self.assertEqual(self.world.hunt_successes, 1)

    def test_failure_lets_prey_escape_and_starts_cooldown(self):
        config.CARNIVORE_CAPTURE_BASE_SUCCESS = 0.0
        config.CARNIVORE_CAPTURE_SPEED_COEF = 0.0
        config.CARNIVORE_CAPTURE_MIN_SUCCESS = 0.0
        config.CARNIVORE_CAPTURE_MAX_SUCCESS = 0.0
        config.HUNT_COOLDOWN_STEPS = 3
        config.HUNT_ESCAPE_DISTANCE = 2
        carn, herb = self._pair()
        start = (herb.x, herb.y)
        self.assertFalse(carn._try_capture(herb, self.world))
        self.assertTrue(herb.alive)
        self.assertNotEqual((herb.x, herb.y), start)
        self.assertEqual(carn._hunt_cooldown, 3)
        self.assertEqual(self.world.hunt_attempts, 1)
        self.assertEqual(self.world.hunt_successes, 0)

    def test_cooldown_blocks_attempt(self):
        carn, herb = self._pair()
        carn._hunt_cooldown = 3
        self.assertFalse(carn._try_capture(herb, self.world))
        self.assertEqual(self.world.hunt_attempts, 0)

    def test_speed_difference_changes_rate(self):
        config.CARNIVORE_CAPTURE_BASE_SUCCESS = 0.5
        config.CARNIVORE_CAPTURE_SPEED_COEF = 0.5
        config.CARNIVORE_CAPTURE_MIN_SUCCESS = 0.05
        config.CARNIVORE_CAPTURE_MAX_SUCCESS = 0.95
        np.random.seed(123)

        def observed(carn_speed, herb_speed, n=4000):
            hits = 0
            for _ in range(n):
                carn, herb = self._pair(carn_speed, herb_speed)
                if carn._try_capture(herb, self.world):
                    hits += 1
            return hits / n

        fast = observed(0.8, 0.2)   # 0.5 + 0.5*0.6 = 0.80
        slow = observed(0.2, 0.8)   # 0.5 - 0.5*0.6 = 0.20
        self.assertAlmostEqual(fast, 0.80, delta=0.04)
        self.assertAlmostEqual(slow, 0.20, delta=0.04)

    def test_migrate_world_adds_capture_fields(self):
        org = Organism(1, 1, "carnivore")
        del org._hunt_cooldown
        world = types.SimpleNamespace()
        world.organisms = [org]
        world.history = {"generation": [1], "herbivore_count": [1], "carnivore_count": [1]}
        migrate_world(world)
        self.assertEqual(org._hunt_cooldown, 0)
        self.assertEqual(world.hunt_attempts, 0)
        self.assertEqual(world.hunt_successes, 0)
        for key in ("carn_hunt_attempts", "carn_hunt_successes", "carn_hunt_success_rate"):
            self.assertIn(key, world.history)
            self.assertEqual(len(world.history[key]), 1)


if __name__ == "__main__":
    unittest.main()
