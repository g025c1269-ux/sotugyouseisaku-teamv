"""観察モードの詳細設定モーダル・カスタム地形生成(陸地100%・山/砂漠100%・山の数/川本数/川幅)・設定反映・セーブ互換性の単体テスト。"""
import copy
import os
import pickle
import random
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import numpy as np
import pygame

import advanced_settings
import config
import pixel_art
import save_load
import settings_screen
import stage_setup
import theme
import world as world_module


class CustomTerrainGenerationTests(unittest.TestCase):
    def test_default_none_terrain_cfg_is_100pct_identical_to_legacy_signature(self):
        np.random.seed(2026)
        z1, info1 = world_module.generate_zone_map(64)
        st1 = np.random.get_state()

        np.random.seed(2026)
        z2, info2 = world_module.generate_zone_map(64, terrain_cfg=None)
        st2 = np.random.get_state()

        self.assertEqual(z1, z2)
        self.assertEqual(info1, info2)
        np.testing.assert_array_equal(st1[1], st2[1])
        self.assertEqual(st1[2:], st2[2:])

    def test_mountain_and_river_count_cap_tables(self):
        self.assertEqual(world_module.mountain_count_max(0), 0)
        for m in (5, 15, 45):
            self.assertEqual(world_module.mountain_count_max(m), 5)
        for m in (50, 55, 60):
            self.assertEqual(world_module.mountain_count_max(m), 3)
        for m in (65, 70, 75):
            self.assertEqual(world_module.mountain_count_max(m), 2)
        for m in (80, 90, 100):
            self.assertEqual(world_module.mountain_count_max(m), 1)

        self.assertEqual(world_module.river_count_max(0, 2), 0)
        self.assertEqual(world_module.river_count_max(20, 4), 12)
        self.assertEqual(world_module.river_count_max(55, 5), 9)   # mountain_count clamped to 3 -> 9
        self.assertEqual(world_module.river_count_max(70, 5), 6)   # mountain_count clamped to 2 -> 6
        self.assertEqual(world_module.river_count_max(80, 1), 3)
        self.assertEqual(world_module.river_count_max(100, 1), 3)

    def test_all_land_canyon_rivers_full_desert_and_river_widths(self):
        # 陸地100%・山100%・川3本(渓谷の川)
        np.random.seed(10)
        _, info_canyon = world_module.generate_zone_map(
            64,
            terrain_cfg={
                "land_pct": 100, "mountain_pct": 100, "mountain_count": 1,
                "river_count": 3, "river_width": "normal", "desert_pct": 0,
            },
        )
        self.assertEqual(info_canyon["counts"]["sea"], 0)
        self.assertEqual(info_canyon["counts"]["grassland"], 0)
        self.assertEqual(info_canyon["counts"]["desert"], 0)
        self.assertGreater(info_canyon["counts"]["river"], 0)
        self.assertGreater(info_canyon["counts"]["mountain"], 0)
        self.assertEqual(info_canyon["counts"]["mountain"] + info_canyon["counts"]["river"], 64 * 64)

        # 陸地100%・砂漠100%
        np.random.seed(11)
        _, info_des = world_module.generate_zone_map(
            64,
            terrain_cfg={
                "land_pct": 100, "mountain_pct": 0, "mountain_count": 0,
                "river_count": 0, "river_width": "normal", "desert_pct": 100,
            },
        )
        self.assertEqual(info_des["counts"]["sea"], 0)
        self.assertEqual(info_des["counts"]["desert"], 64 * 64)
        self.assertEqual(info_des["counts"]["mountain"], 0)
        self.assertEqual(info_des["counts"]["river"], 0)
        self.assertEqual(info_des["counts"]["grassland"], 0)

        # 山50% + 砂漠50% (草原0%)
        np.random.seed(12)
        _, info_split = world_module.generate_zone_map(
            64,
            terrain_cfg={
                "land_pct": 100, "mountain_pct": 50, "mountain_count": 2,
                "river_count": 0, "river_width": "thin", "desert_pct": 50,
            },
        )
        self.assertEqual(info_split["counts"]["grassland"], 0)
        self.assertAlmostEqual(info_split["mountain_pct_of_land"], 50.0, delta=4.0)
        self.assertAlmostEqual(info_split["desert_pct_of_land"], 50.0, delta=4.0)

        # 川の太さ: thin < normal < wide (同一シードで川マス数が増える)
        counts = {}
        for rw in ("thin", "normal", "wide"):
            np.random.seed(55)
            _, info_w = world_module.generate_zone_map(
                64,
                terrain_cfg={
                    "land_pct": 100, "mountain_pct": 25, "mountain_count": 3,
                    "river_count": 6, "river_width": rw, "desert_pct": 10,
                },
            )
            counts[rw] = info_w["counts"]["river"]
        self.assertGreater(counts["thin"], 0)
        self.assertGreater(counts["normal"], counts["thin"])
        self.assertGreater(counts["wide"], counts["normal"])

    def test_multiple_mountains_stay_separated_by_valleys(self):
        cases = (
            (64, {"land_pct": 60, "mountain_pct": 55, "mountain_count": 3, "river_count": 2, "river_width": "normal", "desert_pct": 10}, 3),
            (64, {"land_pct": 60, "mountain_pct": 40, "mountain_count": 4, "river_count": 6, "river_width": "normal", "desert_pct": 10}, 4),
            (64, {"land_pct": 100, "mountain_pct": 65, "mountain_count": 2, "river_count": 4, "river_width": "normal", "desert_pct": 10}, 2),
            (160, {"land_pct": 60, "mountain_pct": 55, "mountain_count": 3, "river_count": 2, "river_width": "normal", "desert_pct": 10}, 3),
        )
        for grid_n, cfg, expected_blobs in cases:
            np.random.seed(101)
            zm, info = world_module.generate_zone_map(grid_n, terrain_cfg=cfg)
            mnt_mask = (np.array(zm, dtype=object) == "mountain")
            sizes, _ = world_module._components(mnt_mask)
            self.assertEqual(len(sizes), expected_blobs, f"grid={grid_n}, cfg={cfg}, sizes={sizes}")
            self.assertAlmostEqual(info["mountain_pct_of_land"], float(cfg["mountain_pct"]), delta=4.0)

    def test_legacy_river_pct_fallback_is_safe(self):
        # 旧設定キー river_pct のみが渡された場合もエラーなく生成・変換できる
        np.random.seed(44)
        _, info_zero = world_module.generate_zone_map(
            64,
            terrain_cfg={"land_pct": 60, "mountain_pct": 15, "desert_pct": 10, "river_pct": 0},
        )
        self.assertEqual(info_zero["counts"]["river"], 0)

        np.random.seed(45)
        _, info_some = world_module.generate_zone_map(
            64,
            terrain_cfg={"land_pct": 60, "mountain_pct": 15, "desert_pct": 10, "river_pct": 15},
        )
        self.assertGreater(info_some["counts"]["river"], 0)

        legacy_s = {
            "terrain_land_pct": 70,
            "terrain_mountain_pct": 15,
            "terrain_desert_pct": 10,
            "terrain_river_pct": 15,
        }
        cfg = advanced_settings.terrain_config_from_settings(legacy_s)
        self.assertIsNotNone(cfg)
        self.assertIn("river_count", cfg)
        self.assertGreater(cfg["river_count"], 0)

    def test_terrain_preview_does_not_mutate_global_numpy_rng(self):
        np.random.seed(777)
        before_state = np.random.get_state()
        before_sample = np.random.random(5)

        np.random.set_state(before_state)
        cfg = {
            "land_pct": 70, "mountain_pct": 25, "mountain_count": 3,
            "river_count": 6, "river_width": "wide", "desert_pct": 15,
        }
        zm, info = advanced_settings.generate_terrain_preview(cfg, seed=105, size=64)
        after_sample = np.random.random(5)

        self.assertEqual(len(zm), 64)
        self.assertIn("river_width", info)
        np.testing.assert_array_equal(before_sample, after_sample)


class ExtremeWorldSimulationAndRenderTests(unittest.TestCase):
    """160x160 本番サイズで極端地形 (全面山岳+渓谷の川 / 全面砂漠) の World 生成・描画・ステップ進行を検証。"""

    def setUp(self):
        self._snapshot = {k: copy.deepcopy(getattr(config, k)) for k in stage_setup.MANAGED_KEYS}
        pygame.init()
        self.screen = pygame.display.set_mode((1040, 640))

    def tearDown(self):
        pygame.quit()
        for k, v in self._snapshot.items():
            setattr(config, k, copy.deepcopy(v))

    def _run_extreme_case(self, terrain_cfg):
        config.TERRAIN_CUSTOM = dict(terrain_cfg)
        config.INITIAL_HERBIVORES = 30
        config.INITIAL_CARNIVORES = 6
        config.INITIAL_FOOD = 80
        np.random.seed(303)
        w = world_module.World()
        self.assertEqual(len(w.zone_map), config.GRID_SIZE)
        self.assertEqual(w.map_info["counts"]["sea"], 0)
        renderer = pixel_art.PixelRenderer(pygame, w, pygame.font.SysFont(None, 16))
        for _ in range(3):
            w.step()
            renderer.draw(self.screen, w, None)
        return w

    def test_160_all_land_mountain100_canyon_rivers_world_and_render(self):
        w = self._run_extreme_case({
            "land_pct": 100, "mountain_pct": 100, "mountain_count": 1,
            "river_count": 3, "river_width": "normal", "desert_pct": 0,
        })
        self.assertGreater(w.map_info["counts"]["mountain"], 0)
        self.assertGreater(w.map_info["counts"]["river"], 0)
        self.assertEqual(w.map_info["counts"]["grassland"], 0)

    def test_160_all_land_desert100_world_and_render(self):
        w = self._run_extreme_case({
            "land_pct": 100, "mountain_pct": 0, "mountain_count": 0,
            "river_count": 0, "river_width": "normal", "desert_pct": 100,
        })
        self.assertEqual(w.map_info["counts"]["desert"], config.GRID_SIZE * config.GRID_SIZE)
        self.assertEqual(w.map_info["counts"]["mountain"], 0)
        self.assertEqual(w.map_info["counts"]["river"], 0)


class AdvancedSettingsPersistenceAndResetTests(unittest.TestCase):
    def setUp(self):
        self._snapshot = {k: copy.deepcopy(getattr(config, k)) for k in stage_setup.MANAGED_KEYS}
        self._orig_pristine = stage_setup._pristine
        self._orig_saved = stage_setup._saved

    def tearDown(self):
        stage_setup.restore()
        for k, v in self._snapshot.items():
            setattr(config, k, copy.deepcopy(v))
        stage_setup._pristine = self._orig_pristine
        stage_setup._saved = self._orig_saved

    def test_apply_settings_and_stage_setup_reset(self):
        s = settings_screen.default_settings()
        # 既定値(陸地60/山15/山2個/川2本/標準/砂漠10)なら TERRAIN_CUSTOM は None
        settings_screen.apply_settings(s)
        self.assertIsNone(config.TERRAIN_CUSTOM)

        s.update({
            "seasons": True,
            "neuro": True,
            "rl": True,
            "initial_food": 1250,
            "food_spawn_count": 96,
            "temp_summer": 42,
            "temp_winter": -4,
            "mutation_rate": 0.25,
            "mutation_strength": 0.30,
            "rl_learning_rate": 0.020,
            "max_age": 550,
            "herb_food_energy": 34,
            "herb_repro_energy": 110,
            "herb_temp_penalty": 1.1,
            "carn_prey_energy": 44,
            "carn_repro_energy": 130,
            "carn_temp_penalty": 2.0,
            "disease": False,
            "disease_infection_chance": 0.036,
            "disease_death_chance": 0.018,
            "terrain_land_pct": 100,
            "terrain_mountain_pct": 30,
            "terrain_mountain_count": 3,
            "terrain_river_count": 6,
            "terrain_river_width": "wide",
            "terrain_desert_pct": 20,
        })
        settings_screen.apply_settings(s)

        self.assertEqual(config.INITIAL_FOOD, 1250)
        self.assertEqual(config.FOOD_SPAWN_COUNT, 96)
        self.assertEqual(config.TEMP_SUMMER, 42.0)
        self.assertEqual(config.TEMP_WINTER, -4.0)
        self.assertAlmostEqual(config.MUTATION_RATE, 0.25)
        self.assertAlmostEqual(config.MUTATION_STRENGTH, 0.30)
        self.assertAlmostEqual(config.RL_LEARNING_RATE, 0.020)
        self.assertEqual(config.MAX_AGE, 550)
        self.assertEqual(config.HERBIVORE_ENERGY_FROM_FOOD, 34.0)
        self.assertEqual(config.HERBIVORE_REPRODUCTION_ENERGY, 110.0)
        self.assertAlmostEqual(config.HERBIVORE_TEMP_PENALTY_COEF, 1.1)
        self.assertEqual(config.CARNIVORE_ENERGY_FROM_PREY, 44.0)
        self.assertEqual(config.CARNIVORE_REPRODUCTION_ENERGY, 130.0)
        self.assertAlmostEqual(config.CARNIVORE_TEMP_PENALTY_COEF, 2.0)
        self.assertFalse(config.DISEASE_ENABLED)
        self.assertAlmostEqual(config.DISEASE_INFECTION_CHANCE, 0.036)
        self.assertAlmostEqual(config.DISEASE_DEATH_CHANCE, 0.018)
        self.assertEqual(
            config.TERRAIN_CUSTOM,
            {
                "land_pct": 100, "mountain_pct": 30, "mountain_count": 3,
                "river_count": 6, "river_width": "wide", "desert_pct": 20,
            },
        )

        # ゲームモードの stage_setup.apply_stage_config で全項目が既定値に復元されること
        stage_setup._pristine = None
        stage_setup.apply_stage_config({"id": "reset_check"})
        for key in stage_setup.MANAGED_KEYS:
            self.assertEqual(getattr(config, key), config.DEFAULT_VALUES[key], f"{key} was not reset")

    def test_disease_disabled_world_has_zero_infections_and_deaths(self):
        s = settings_screen.default_settings()
        s.update({
            "disease": False,
            "herb": 40,
            "carn": 8,
            "initial_food": 100,
            "disease_infection_chance": 0.10,
            "disease_death_chance": 0.05,
        })
        settings_screen.apply_settings(s)
        self.assertFalse(config.DISEASE_ENABLED)
        np.random.seed(99)
        w = world_module.World()
        for _ in range(10):
            w.step()
        self.assertEqual(sum(1 for o in w.organisms if o.alive and getattr(o, "infected", False)), 0)
        self.assertEqual(w.disease_deaths, {"herbivore": 0, "carnivore": 0})

    def test_apply_settings_rl_disabled_sets_lr_zero_and_legacy_dict_safe(self):
        legacy = {
            "neuro": True,
            "rl": False,
            "seasons": False,
            "fixed_temp": 18,
            "herb": 100,
            "carn": 20,
        }
        settings_screen.apply_settings(legacy)
        self.assertEqual(config.RL_LEARNING_RATE, 0.0)
        self.assertEqual(config.TEMPERATURE, 18.0)
        self.assertEqual(config.INITIAL_FOOD, config.DEFAULT_VALUES["INITIAL_FOOD"])
        self.assertIsNone(config.TERRAIN_CUSTOM)

    def test_save_load_roundtrip_and_legacy_save_backward_compatibility(self):
        with tempfile.TemporaryDirectory() as tmp:
            save_dir = Path(tmp)
            save_path = save_dir / "savegame.pkl"
            with patch.object(save_load, "SAVE_DIR", save_dir), \
                 patch.object(save_load, "SAVE_PATH", save_path):
                s = settings_screen.default_settings()
                s.update({
                    "initial_food": 1400,
                    "mutation_rate": 0.18,
                    "max_age": 425,
                    "herb_food_energy": 28,
                    "carn_temp_penalty": 2.1,
                    "disease": False,
                    "disease_infection_chance": 0.024,
                    "disease_death_chance": 0.012,
                    "terrain_land_pct": 100,
                    "terrain_mountain_pct": 25,
                    "terrain_mountain_count": 4,
                    "terrain_river_count": 8,
                    "terrain_river_width": "thin",
                    "terrain_desert_pct": 15,
                })
                settings_screen.apply_settings(s)
                dummy_world = SimpleNamespace(organisms=[], generation=5, history={"generation": []})
                save_load.save_game(dummy_world, 12, False, False)

                settings_screen.apply_settings(settings_screen.default_settings())
                self.assertEqual(config.INITIAL_FOOD, config.DEFAULT_VALUES["INITIAL_FOOD"])
                self.assertEqual(config.DISEASE_ENABLED, config.DEFAULT_VALUES["DISEASE_ENABLED"])
                self.assertAlmostEqual(config.DISEASE_INFECTION_CHANCE, config.DEFAULT_VALUES["DISEASE_INFECTION_CHANCE"])
                self.assertAlmostEqual(config.DISEASE_DEATH_CHANCE, config.DEFAULT_VALUES["DISEASE_DEATH_CHANCE"])
                self.assertIsNone(config.TERRAIN_CUSTOM)

                resume = save_load.load_game()
                self.assertEqual(resume["step_in_gen"], 12)
                self.assertEqual(config.INITIAL_FOOD, 1400)
                self.assertAlmostEqual(config.MUTATION_RATE, 0.18)
                self.assertEqual(config.MAX_AGE, 425)
                self.assertEqual(config.HERBIVORE_ENERGY_FROM_FOOD, 28.0)
                self.assertAlmostEqual(config.CARNIVORE_TEMP_PENALTY_COEF, 2.1)
                self.assertFalse(config.DISEASE_ENABLED)
                self.assertAlmostEqual(config.DISEASE_INFECTION_CHANCE, 0.024)
                self.assertAlmostEqual(config.DISEASE_DEATH_CHANCE, 0.012)
                self.assertEqual(
                    config.TERRAIN_CUSTOM,
                    {
                        "land_pct": 100, "mountain_pct": 25, "mountain_count": 4,
                        "river_count": 8, "river_width": "thin", "desert_pct": 15,
                    },
                )

                # 旧セーブ形式 (REQUIRED_CONFIG_KEYS のみ) でも壊れずロードでき、未保存キーは既定値へ戻る
                legacy_cfg = {k: copy.deepcopy(config.DEFAULT_VALUES[k]) for k in save_load.REQUIRED_CONFIG_KEYS}
                legacy_cfg["INITIAL_HERBIVORES"] = 321
                legacy_state = {
                    "version": save_load.SAVE_VERSION,
                    "config": legacy_cfg,
                    "world": dummy_world,
                    "np_random_state": np.random.get_state(),
                    "py_random_state": random.getstate(),
                    "generation": 5,
                    "step_in_gen": 7,
                    "extinct": False,
                    "done": False,
                }
                with open(save_path, "wb") as f:
                    pickle.dump(legacy_state, f)

                res_legacy = save_load.load_game()
                self.assertEqual(res_legacy["step_in_gen"], 7)
                self.assertEqual(config.INITIAL_HERBIVORES, 321)
                self.assertEqual(config.INITIAL_FOOD, config.DEFAULT_VALUES["INITIAL_FOOD"])
                self.assertEqual(config.DISEASE_ENABLED, config.DEFAULT_VALUES["DISEASE_ENABLED"])
                self.assertAlmostEqual(config.DISEASE_INFECTION_CHANCE, config.DEFAULT_VALUES["DISEASE_INFECTION_CHANCE"])
                self.assertAlmostEqual(config.DISEASE_DEATH_CHANCE, config.DEFAULT_VALUES["DISEASE_DEATH_CHANCE"])
                self.assertIsNone(config.TERRAIN_CUSTOM)


class AdvancedSettingsModalUITests(unittest.TestCase):
    def setUp(self):
        pygame.init()
        theme.set_theme("meadow")
        self.screen = settings_screen.SettingsScreen()

    def tearDown(self):
        pygame.quit()

    def _click(self, pos):
        return self.screen.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos))

    def test_dynamic_mountain_count_river_count_river_width_and_100pct_cap(self):
        scr = self.screen
        adv = scr.advanced
        self._click(scr.advanced_button_rect.center)
        self._click(adv.tab_rects["terrain"].center)

        # 山45% -> 山の数上限5、川本数上限15
        scr.s["terrain_mountain_pct"] = 45
        scr.s["terrain_mountain_count"] = 5
        scr.s["terrain_river_count"] = 14
        advanced_settings.enforce_constraints(scr.s)
        self.assertTrue(adv.is_enabled("terrain_mountain_count"))
        self.assertEqual(scr.s["terrain_mountain_count"], 5)
        self.assertEqual(scr.s["terrain_river_count"], 14)

        # 山50%へ増やす -> 山の数3・川9に自動クランプ
        self._click(adv.plus_rects["terrain_mountain_pct"].center)
        self.assertEqual(scr.s["terrain_mountain_pct"], 50)
        self.assertEqual(scr.s["terrain_mountain_count"], 3)
        self.assertEqual(scr.s["terrain_river_count"], 9)

        # 山65% -> 山の数2・川6に自動クランプ
        scr.s["terrain_mountain_pct"] = 60
        self._click(adv.plus_rects["terrain_mountain_pct"].center)
        self.assertEqual(scr.s["terrain_mountain_pct"], 65)
        self.assertEqual(scr.s["terrain_mountain_count"], 2)
        self.assertEqual(scr.s["terrain_river_count"], 6)

        # 山80% -> 山の数1固定(グレーアウト)・川3に自動クランプ
        scr.s["terrain_mountain_pct"] = 75
        self._click(adv.plus_rects["terrain_mountain_pct"].center)
        self.assertEqual(scr.s["terrain_mountain_pct"], 80)
        self.assertEqual(scr.s["terrain_mountain_count"], 1)
        self.assertFalse(adv.is_enabled("terrain_mountain_count"))
        self.assertEqual(scr.s["terrain_river_count"], 3)
        self.assertTrue(adv.is_enabled("terrain_river_count"))
        self.assertTrue(adv.is_enabled("terrain_river_width"))

        # 川の太さ3択ボタン切替
        self._click(adv.river_width_rects["wide"].center)
        self.assertEqual(scr.s["terrain_river_width"], "wide")
        self._click(adv.river_width_rects["thin"].center)
        self.assertEqual(scr.s["terrain_river_width"], "thin")

        # 山80% + 砂漠20% = 100% -> 砂漠を増やすと山が自動で押し下げられる
        scr.s["terrain_desert_pct"] = 20
        self._click(adv.plus_rects["terrain_desert_pct"].center)
        self.assertEqual(scr.s["terrain_desert_pct"], 25)
        self.assertEqual(scr.s["terrain_mountain_pct"], 75)
        self.assertEqual(scr.s["terrain_mountain_pct"] + scr.s["terrain_desert_pct"], 100)

        # 逆に山を増やすと砂漠が自動で押し下げられる
        self._click(adv.plus_rects["terrain_mountain_pct"].center)
        self.assertEqual(scr.s["terrain_mountain_pct"], 80)
        self.assertEqual(scr.s["terrain_desert_pct"], 20)

        # 山5%・砂漠95%から砂漠を100%へ上げると山が0%へ押し下げられ、山数・川本数・川幅が自動無効化される
        scr.s["terrain_mountain_pct"] = 5
        scr.s["terrain_desert_pct"] = 95
        scr.s["terrain_river_count"] = 2
        self._click(adv.plus_rects["terrain_desert_pct"].center)
        self.assertEqual(scr.s["terrain_desert_pct"], 100)
        self.assertEqual(scr.s["terrain_mountain_pct"], 0)
        self.assertFalse(adv.is_enabled("terrain_mountain_count"))
        self.assertFalse(adv.is_enabled("terrain_river_count"))
        self.assertEqual(scr.s["terrain_river_count"], 0)
        self.assertFalse(adv.is_enabled("terrain_river_width"))

    def test_open_block_background_tab_switch_edit_constraints_and_reset(self):
        scr = self.screen
        adv = scr.advanced
        self.assertFalse(adv.open)
        self.assertFalse(adv.has_changes())

        for r in list(scr.row_rects.values()) + list(scr.button_rects.values()):
            self.assertFalse(scr.advanced_button_rect.colliderect(r))

        self.assertIsNone(self._click(scr.advanced_button_rect.center))
        self.assertTrue(adv.open)

        self.assertIsNone(self._click(scr.button_rects["start"].center))
        self.assertTrue(adv.open)
        outside_radio_pos = (scr.explanation.radios["ai"].x + 6, scr.explanation.radios["ai"].centery)
        self.assertFalse(adv.MODAL_RECT.collidepoint(outside_radio_pos))
        self.assertTrue(scr.explanation.radios["ai"].collidepoint(outside_radio_pos))
        self.assertIsNone(self._click(outside_radio_pos))
        self.assertEqual(scr.explanation.mode, "rule")
        self.assertFalse(adv.open)

        self._click(scr.advanced_button_rect.center)
        self.assertTrue(adv.open)
        self.assertEqual(adv.active_tab, "env")

        self._click(adv.plus_rects["initial_food"].center)
        self.assertEqual(scr.s["initial_food"], 650)
        self.assertTrue(adv.has_changes())

        scr.s["temp_summer"] = 10
        scr.s["temp_winter"] = 10
        self._click(adv.plus_rects["temp_winter"].center)
        self.assertGreaterEqual(scr.s["temp_summer"], scr.s["temp_winter"])

        self._click(adv.value_rects["initial_food"].center)
        self.assertEqual(adv.editing_key, "initial_food")
        adv.editing_text = "900"
        scr.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
        self.assertIsNone(adv.editing_key)
        self.assertEqual(scr.s["initial_food"], 900)

        self._click(adv.tab_rects["terrain"].center)
        self.assertEqual(adv.active_tab, "terrain")
        self._click(adv.plus_rects["terrain_river_count"].center)
        self.assertEqual(scr.s["terrain_river_count"], 3)
        old_seed = adv._preview_seed
        self._click(adv.reroll_rect.center)
        self.assertEqual(adv._preview_seed, old_seed + 1)

        self._click(adv.reset_tab_rect.center)
        self.assertEqual(scr.s["terrain_river_count"], 2)
        self.assertIsNone(advanced_settings.terrain_config_from_settings(scr.s))
        self.assertEqual(scr.s["initial_food"], 900)

        self._click(adv.reset_all_rect.center)
        self.assertFalse(adv.has_changes())

        res = scr.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
        self.assertIsNone(res)
        self.assertFalse(adv.open)

    def test_draw_all_tabs_and_all_themes_without_error(self):
        scr = self.screen
        scr.advanced.open_modal()
        for theme_name in theme.THEMES:
            theme.set_theme(theme_name)
            for tab_id, _ in advanced_settings.TABS:
                scr.advanced.active_tab = tab_id
                scr.draw()

    def test_ice_age_preset_applies_three_values_and_undoes(self):
        scr = self.screen
        adv = scr.advanced
        scr.s["seasons"] = False
        self._click(scr.advanced_button_rect.center)
        self._click(adv.tab_rects["preset"].center)
        self.assertEqual(adv.active_tab, "preset")
        before = dict(scr.s)

        self._click(adv.preset_apply_rect.center)
        self.assertEqual(scr.s["temp_summer"], 10)
        self.assertEqual(scr.s["temp_winter"], -2)
        self.assertAlmostEqual(scr.s["mutation_rate"], 0.08)
        self.assertTrue(scr.s["seasons"])
        self.assertEqual(adv._preset_changed_keys, {"temp_summer", "temp_winter", "mutation_rate"})
        self.assertTrue(adv.has_changes())

        defaults = advanced_settings.default_advanced_settings()
        for key, value in defaults.items():
            if key not in adv._preset_changed_keys:
                self.assertEqual(scr.s[key], value)

        self._click(adv.preset_undo_rect.center)
        self.assertEqual(scr.s, before)
        self.assertFalse(adv._preset_changed_keys)
        self.assertIsNone(adv._before_preset)

    def test_ice_age_preset_values_are_within_specs_and_constraints(self):
        settings = advanced_settings.preset_settings(advanced_settings.ICE_AGE_PRESET)
        self.assertEqual(settings["temp_summer"], 10)
        self.assertEqual(settings["temp_winter"], -2)
        self.assertAlmostEqual(settings["mutation_rate"], 0.08)
        for key, value in settings.items():
            spec = advanced_settings.SPEC_BY_KEY[key]
            if spec["kind"] == "choice":
                self.assertIn(value, spec["choices"])
            else:
                self.assertGreaterEqual(value, spec["lo"], key)
                self.assertLessEqual(value, spec["hi"], key)
        self.assertGreaterEqual(settings["temp_summer"], settings["temp_winter"])
        self.assertLessEqual(settings["terrain_mountain_pct"] + settings["terrain_desert_pct"], 100)
        self.assertIsNone(advanced_settings.terrain_config_from_settings(settings))

    def test_preset_tab_layout_and_reset_tab_is_disabled(self):
        scr = self.screen
        adv = scr.advanced
        self.assertEqual(advanced_settings.TABS[-1][0], "preset")
        self._click(scr.advanced_button_rect.center)
        self._click(adv.tab_rects["preset"].center)
        self.assertTrue(adv.MODAL_RECT.contains(adv.preset_card_rect))
        self.assertTrue(adv.preset_card_rect.contains(adv.preset_apply_rect))
        self.assertTrue(adv.preset_card_rect.contains(adv.preset_undo_rect))
        self.assertLess(adv.preset_card_rect.bottom, adv.MODAL_RECT.bottom - 20)

        before = dict(scr.s)
        self._click(adv.reset_tab_rect.center)
        self.assertEqual(scr.s, before)

        self._click(adv.preset_apply_rect.center)
        self.assertIn("適用しました", adv._preset_status)
        self._click(adv.preset_undo_rect.center)
        self.assertEqual(adv._preset_status, "適用前に戻しました。")

    def test_preset_help_mark_opens_and_closes(self):
        scr = self.screen
        adv = scr.advanced
        self.assertEqual(len(advanced_settings.PRESETS), 2)
        self.assertEqual(len(advanced_settings.ICE_AGE_PRESET["watch"]), 3)
        self.assertEqual(len(advanced_settings.PANDEMIC_PRESET["watch"]), 3)
        self.assertNotIn("next_steps", advanced_settings.ICE_AGE_PRESET)
        self.assertGreaterEqual(len(advanced_settings.ICE_AGE_HELP), 5)
        self.assertGreaterEqual(len(advanced_settings.PANDEMIC_HELP), 5)

        self._click(scr.advanced_button_rect.center)
        self._click(adv.tab_rects["preset"].center)
        self._click(adv.preset_help_rect.center)
        self.assertTrue(adv.preset_help_open)
        for theme_name in theme.THEMES:
            theme.set_theme(theme_name)
            scr.draw()

        self._click(adv.preset_help_close_rect.center)
        self.assertFalse(adv.preset_help_open)
        self._click(adv.preset_help_rect.center)
        self.assertTrue(adv.preset_help_open)
        self._click((adv.preset_help_panel_rect.left - 10, adv.preset_help_panel_rect.centery))
        self.assertFalse(adv.preset_help_open)

        self._click(adv.preset_help_rect.center)
        self.assertTrue(adv.preset_help_open)
        scr.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
        self.assertFalse(adv.preset_help_open)
        self.assertTrue(adv.open)

    def test_pandemic_preset_values_are_within_specs_and_constraints(self):
        preset = advanced_settings.PANDEMIC_PRESET
        settings = advanced_settings.preset_settings(preset)
        self.assertAlmostEqual(settings["disease_infection_chance"], 0.03)
        self.assertAlmostEqual(settings["disease_death_chance"], 0.01)
        self.assertAlmostEqual(settings["mutation_rate"], 0.08)
        self.assertEqual(preset["base"], {"disease": True})
        self.assertEqual({k for k, _ in preset["changes"]}, set(preset["overrides"]))
        for key, value in settings.items():
            spec = advanced_settings.SPEC_BY_KEY[key]
            if spec["kind"] == "choice":
                self.assertIn(value, spec["choices"])
            else:
                self.assertGreaterEqual(value, spec["lo"], key)
                self.assertLessEqual(value, spec["hi"], key)
        self.assertIsNone(advanced_settings.terrain_config_from_settings(settings))

    def test_pandemic_preset_applies_switches_and_undoes(self):
        scr = self.screen
        adv = scr.advanced
        scr.s["disease"] = False
        self._click(scr.advanced_button_rect.center)
        self._click(adv.tab_rects["preset"].center)
        self.assertEqual(adv.active_preset_id, "ice_age")
        self._click(adv.preset_select_rects["pandemic"].center)
        self.assertEqual(adv.active_preset_id, "pandemic")
        before = dict(scr.s)
        self.assertEqual(scr.s, before)

        self._click(adv.preset_apply_rect.center)
        self.assertTrue(scr.s["disease"])
        self.assertAlmostEqual(scr.s["disease_infection_chance"], 0.03)
        self.assertAlmostEqual(scr.s["disease_death_chance"], 0.01)
        self.assertAlmostEqual(scr.s["mutation_rate"], 0.08)
        self.assertEqual(adv._applied_preset_id, "pandemic")
        self.assertEqual(
            adv._preset_changed_keys,
            {"disease_infection_chance", "disease_death_chance", "mutation_rate"},
        )
        self.assertIn("パンデミック", adv._preset_status)

        self._click(adv.preset_select_rects["ice_age"].center)
        self.assertEqual(adv.active_preset_id, "ice_age")
        self.assertTrue(scr.s["disease"])
        self.assertAlmostEqual(scr.s["disease_infection_chance"], 0.03)
        self.assertEqual(adv._applied_preset_id, "pandemic")

        self._click(adv.preset_select_rects["pandemic"].center)
        self._click(adv.preset_undo_rect.center)
        self.assertEqual(scr.s, before)
        self.assertIsNone(adv._applied_preset_id)

    def test_preset_help_switches_for_pandemic_card(self):
        scr = self.screen
        adv = scr.advanced
        self._click(scr.advanced_button_rect.center)
        self._click(adv.tab_rects["preset"].center)
        self._click(adv.preset_select_rects["pandemic"].center)
        self._click(adv.preset_help_rect.center)
        self.assertTrue(adv.preset_help_open)
        self.assertIs(adv._current_preset()["help"], advanced_settings.PANDEMIC_HELP)
        for theme_name in theme.THEMES:
            theme.set_theme(theme_name)
            scr.draw()
        self._click(adv.preset_help_close_rect.center)
        self.assertFalse(adv.preset_help_open)

    def test_disease_toggle_tab_disable_and_decimal_percent_input(self):
        scr = self.screen
        adv = scr.advanced
        self.assertTrue(scr.s["disease"])
        self.assertEqual(advanced_settings.format_value("disease_infection_chance", 0.010), "1.0%")
        self.assertEqual(advanced_settings.format_value("disease_death_chance", 0.005), "0.5%")

        # 小数%直接入力とクランプ
        self.assertAlmostEqual(advanced_settings._parse_edit_text("disease_infection_chance", "1.5"), 0.015)
        self.assertAlmostEqual(advanced_settings._parse_edit_text("disease_infection_chance", "25"), 0.100)
        self.assertAlmostEqual(advanced_settings._parse_edit_text("disease_death_chance", "0.8"), 0.008)
        self.assertAlmostEqual(advanced_settings._parse_edit_text("disease_death_chance", "12"), 0.050)

        # モーダルで病気タブを開き、キー入力 "1.5" + Enter で 0.015 に反映
        self._click(scr.advanced_button_rect.center)
        scr.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_4))
        self.assertEqual(adv.active_tab, "disease")
        self._click(adv.value_rects["disease_infection_chance"].center)
        adv.editing_text = ""
        for k in (pygame.K_1, pygame.K_PERIOD, pygame.K_5, pygame.K_RETURN):
            scr.handle_event(pygame.event.Event(pygame.KEYDOWN, key=k))
        self.assertAlmostEqual(scr.s["disease_infection_chance"], 0.015)

        # 致死率を ＋ ボタンで増やす (0.005 -> 0.006)
        self._click(adv.plus_rects["disease_death_chance"].center)
        self.assertAlmostEqual(scr.s["disease_death_chance"], 0.006)
        adv.close_modal()

        # 通常設定の「病気」トグルをOFFにすると病気タブ項目がグレーアウト・変更不可になる
        self._click(scr.toggle_rects["disease"].center)
        self.assertFalse(scr.s["disease"])
        self._click(scr.advanced_button_rect.center)
        adv.active_tab = "disease"
        self.assertFalse(adv.is_enabled("disease_infection_chance"))
        self.assertFalse(adv.is_enabled("disease_death_chance"))
        before_inf = scr.s["disease_infection_chance"]
        self._click(adv.plus_rects["disease_infection_chance"].center)
        self.assertAlmostEqual(scr.s["disease_infection_chance"], before_inf)


if __name__ == "__main__":
    unittest.main()
