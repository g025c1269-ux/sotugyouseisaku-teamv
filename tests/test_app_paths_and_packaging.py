"""Unit tests for app_paths, PyInstaller-safe stage_setup config restoration, and packaging assets."""
import copy
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.setdefault("MPLBACKEND", "Agg")

import matplotlib
import pygame

import app_paths
import config
import display_manager
import main
import stage_setup


class AppPathsTests(unittest.TestCase):
    def test_normal_mode_paths(self):
        with patch.object(sys, "frozen", False, create=True):
            self.assertFalse(app_paths.is_frozen())
            self.assertEqual(app_paths.resource_path(), app_paths.PROJECT_ROOT)
            self.assertEqual(
                app_paths.resource_path("data", "stages.json"),
                app_paths.PROJECT_ROOT / "data" / "stages.json",
            )
            self.assertEqual(app_paths.user_data_dir(), app_paths.PROJECT_ROOT)
            self.assertEqual(app_paths.saves_dir(), app_paths.PROJECT_ROOT / "saves")
            self.assertEqual(app_paths.reports_dir(), Path.cwd() / "reports")
            self.assertEqual(app_paths.results_dir(), Path.cwd())

    def test_frozen_mode_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            meipass = tmp_path / "_internal"
            local_app_data = tmp_path / "LocalAppData"
            fake_home = tmp_path / "Home"
            fake_home.mkdir()

            with patch.object(sys, "frozen", True, create=True), \
                 patch.object(sys, "_MEIPASS", str(meipass), create=True), \
                 patch.dict(os.environ, {"LOCALAPPDATA": str(local_app_data)}), \
                 patch.object(Path, "home", return_value=fake_home):
                self.assertTrue(app_paths.is_frozen())
                self.assertEqual(app_paths.resource_path("data", "stages.json"), meipass / "data" / "stages.json")
                self.assertEqual(app_paths.user_data_dir(), local_app_data / "ECOSYSTEM")
                self.assertEqual(app_paths.saves_dir(), local_app_data / "ECOSYSTEM" / "saves")
                self.assertEqual(app_paths.reports_dir(), local_app_data / "ECOSYSTEM" / "reports")
                res_dir = app_paths.results_dir()
                self.assertEqual(res_dir, fake_home / "Documents" / "ECOSYSTEM")
                self.assertTrue(res_dir.is_dir())

    def test_frozen_results_dir_falls_back_when_documents_unwritable(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            local_app_data = tmp_path / "LocalAppData"
            fake_home = tmp_path / "Home"
            fake_home.mkdir()

            with patch.object(sys, "frozen", True, create=True), \
                 patch.dict(os.environ, {"LOCALAPPDATA": str(local_app_data)}), \
                 patch.object(Path, "home", return_value=fake_home), \
                 patch.object(app_paths, "_is_writable_dir", return_value=False):
                res_dir = app_paths.results_dir()
                self.assertEqual(res_dir, local_app_data / "ECOSYSTEM" / "results")
                self.assertTrue(res_dir.is_dir())

    def test_frozen_user_data_dir_without_localappdata_env(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp) / "Home"
            fake_home.mkdir()
            env = {k: v for k, v in os.environ.items() if k != "LOCALAPPDATA"}
            with patch.object(sys, "frozen", True, create=True), \
                 patch.dict(os.environ, env, clear=True), \
                 patch.object(Path, "home", return_value=fake_home):
                self.assertEqual(app_paths.user_data_dir(), fake_home / "AppData" / "Local" / "ECOSYSTEM")


class StageSetupPristineConfigTests(unittest.TestCase):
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

    def test_config_default_values_contains_all_managed_keys(self):
        for key in stage_setup.MANAGED_KEYS:
            self.assertIn(key, config.DEFAULT_VALUES)

    def test_apply_stage_config_restores_defaults_even_after_mutation_and_without_config_file(self):
        # 観察モード等で config が書き換わった状態を再現
        config.INITIAL_HERBIVORES = 12
        config.INITIAL_CARNIVORES = 3
        config.SEASONS_ENABLED = False
        config.TEMPERATURE = 39.0
        config.TEMP_SUMMER = 39.0
        config.TEMP_WINTER = 39.0
        config.SEASON_FOOD_MULT = {"spring": 0.1, "summer": 0.1, "autumn": 0.1, "winter": 0.1}
        config.GENE_COLD_RESISTANCE_RANGE = [0.8, 0.9]
        config.USE_NEUROEVOLUTION = False
        config.RL_LEARNING_RATE = 0.0

        # PyInstaller 環境で config.__file__ が存在しない・再読込できない状況でも動作することを確認
        stage_setup._pristine = None
        with patch.object(config, "__file__", "/nonexistent/frozen/config.py"):
            stage_setup.apply_stage_config({"id": "test_stage", "initial_herbivores": 250})

        self.assertEqual(config.INITIAL_HERBIVORES, 250)
        self.assertEqual(config.INITIAL_CARNIVORES, config.DEFAULT_VALUES["INITIAL_CARNIVORES"])
        self.assertEqual(config.SEASONS_ENABLED, config.DEFAULT_VALUES["SEASONS_ENABLED"])
        self.assertEqual(config.TEMPERATURE, config.DEFAULT_VALUES["TEMPERATURE"])
        self.assertEqual(config.SEASON_FOOD_MULT, config.DEFAULT_VALUES["SEASON_FOOD_MULT"])
        self.assertEqual(config.GENE_COLD_RESISTANCE_RANGE, config.DEFAULT_VALUES["GENE_COLD_RESISTANCE_RANGE"])
        self.assertEqual(config.USE_NEUROEVOLUTION, config.DEFAULT_VALUES["USE_NEUROEVOLUTION"])
        self.assertEqual(config.RL_LEARNING_RATE, config.DEFAULT_VALUES["RL_LEARNING_RATE"])

        # DEFAULT_VALUES 自体が書き換わっていないこと (deep copy 保護)
        config.SEASON_FOOD_MULT["spring"] = 9.9
        self.assertNotEqual(config.DEFAULT_VALUES["SEASON_FOOD_MULT"]["spring"], 9.9)

    def test_build_world_and_restore_preserves_pre_stage_config(self):
        config.INITIAL_HERBIVORES = 77
        config.INITIAL_CARNIVORES = 5
        config.TEMPERATURE = 28.0
        stage_setup._saved = None

        world = stage_setup.build_world({
            "id": "mini",
            "initial_herbivores": 10,
            "initial_carnivores": 2,
            "initial_food": 20,
            "fixed_temperature": 12.0,
        })
        self.assertIsNotNone(world)
        self.assertEqual(config.INITIAL_HERBIVORES, 10)
        self.assertEqual(config.TEMPERATURE, 12.0)

        stage_setup.restore()
        self.assertEqual(config.INITIAL_HERBIVORES, 77)
        self.assertEqual(config.INITIAL_CARNIVORES, 5)
        self.assertEqual(config.TEMPERATURE, 28.0)


class PackagingAssetAndIconTests(unittest.TestCase):
    def test_leaf_window_icon_surface_renders(self):
        pygame.init()
        try:
            surf = display_manager._create_leaf_icon_surface(64)
            self.assertEqual(surf.get_size(), (64, 64))
        finally:
            pygame.quit()

    def test_packaging_files_and_ico_exist(self):
        root = app_paths.PROJECT_ROOT
        for rel in (
            "packaging/make_icon.py",
            "packaging/ecosystem.ico",
            "packaging/ECOSYSTEM.spec",
            "packaging/build_exe.ps1",
            "packaging/ECOSYSTEM.iss",
            "docs/build_windows.md",
        ):
            self.assertTrue((root / rel).is_file(), f"Missing {rel}")

        from PIL import Image
        with Image.open(root / "packaging" / "ecosystem.ico") as im:
            self.assertEqual(im.format, "ICO")
            sizes = im.info.get("sizes", set())
            for expected in ((16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)):
                self.assertIn(expected, sizes)

    def test_main_uses_non_gui_agg_backend(self):
        self.assertIsNotNone(main)
        self.assertEqual(matplotlib.get_backend().lower(), "agg")


if __name__ == "__main__":
    unittest.main()
