"""Unit and offscreen rendering tests for startup_guide and TitleScreen/main integration."""
import json
import os
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.setdefault("MPLBACKEND", "Agg")

import pygame

import display_manager
import settings_screen
import startup_guide
import theme
import title_screen
from title_screen import TitleScreen

ROOT = Path(__file__).resolve().parents[1]


class _GuideTestCase(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.settings_file = Path(self.tmpdir.name) / "ui_settings.json"
        self._orig_theme_path = theme.SETTINGS_PATH
        self._orig_dm_path = display_manager.SETTINGS_PATH
        self._orig_theme = theme.current_theme()
        self._orig_res = display_manager._resolution
        self._orig_fs = display_manager._fullscreen
        self._orig_desktop = display_manager._desktop_size
        theme.SETTINGS_PATH = self.settings_file
        display_manager.SETTINGS_PATH = self.settings_file
        display_manager._resolution = display_manager.DEFAULT_RESOLUTION
        display_manager._fullscreen = False
        display_manager._desktop_size = (1920, 1200)
        display_manager.reset_window_state()

    def tearDown(self):
        display_manager.reset_window_state()
        if pygame.get_init():
            pygame.quit()
        theme.SETTINGS_PATH = self._orig_theme_path
        display_manager.SETTINGS_PATH = self._orig_dm_path
        theme.set_theme(self._orig_theme)
        display_manager._resolution = self._orig_res
        display_manager._fullscreen = self._orig_fs
        display_manager._desktop_size = self._orig_desktop
        self.tmpdir.cleanup()


class GuideDataAndSettingsTests(_GuideTestCase):
    def test_load_guide_data_reads_four_pages(self):
        data = startup_guide.load_guide_data()
        self.assertEqual(data["title"], "ECOSYSTEM の使いかた")
        self.assertEqual(len(data["pages"]), 4)
        self.assertEqual(
            [p["title"] for p in data["pages"]],
            ["はじめに", "ゲームモード", "観察モード", "基本操作"],
        )
        self.assertEqual(
            [p["visual"] for p in data["pages"]],
            ["mode_compare", "skill_cards", "gene_sprites", "keycap_grid"],
        )
        for page in data["pages"]:
            self.assertTrue(page["body"])
        for rel in ("assets/guide/intro.png", "assets/guide/game_mode.png", "assets/guide/observe_mode.png"):
            self.assertTrue((ROOT / rel).is_file(), f"Missing generated guide image: {rel}")

    def test_missing_or_corrupt_guide_image_falls_back_safely(self):
        pygame.init()
        bad_img = Path(self.tmpdir.name) / "broken.png"
        bad_img.write_bytes(b"not a valid png")
        custom_json = Path(self.tmpdir.name) / "guide.json"
        custom_json.write_text(
            json.dumps({
                "title": "テストガイド",
                "pages": [
                    {
                        "id": "p1",
                        "title": "欠損画像ページ",
                        "image": "assets/guide/does_not_exist.png",
                        "body": "画像がなくても安全に描画されます。",
                        "visual": "mode_compare",
                        "modes": [
                            {"kind": "game", "title": "ゲーム", "points": ["A"]},
                            {"kind": "observe", "title": "観察", "points": ["B"]},
                        ],
                    },
                    {
                        "id": "p2",
                        "title": "破損画像ページ",
                        "image": str(bad_img),
                        "body": "壊れた画像でもクラッシュしません。",
                    },
                ],
            }),
            encoding="utf-8",
        )
        menu = TitleScreen()
        modal = startup_guide.StartupGuideModal(lambda sz: menu.fonts[14], data_path=custom_json)
        modal.open_guide(0)
        for idx in (0, 1):
            modal.select_page(idx)
            self.assertFalse(any(b[0] == "image" for b in modal._blocks))
            modal.draw(menu.screen)

    def test_load_guide_data_missing_or_corrupt_falls_back(self):
        missing = Path(self.tmpdir.name) / "no_such_guide.json"
        data = startup_guide.load_guide_data(missing)
        self.assertGreaterEqual(len(data["pages"]), 1)

        corrupt = Path(self.tmpdir.name) / "corrupt.json"
        corrupt.write_text("{not valid json", encoding="utf-8")
        data2 = startup_guide.load_guide_data(corrupt)
        self.assertGreaterEqual(len(data2["pages"]), 1)

        empty_pages = Path(self.tmpdir.name) / "empty.json"
        empty_pages.write_text(json.dumps({"pages": []}), encoding="utf-8")
        data3 = startup_guide.load_guide_data(empty_pages)
        self.assertGreaterEqual(len(data3["pages"]), 1)

    def test_show_startup_guide_defaults_and_merges_preserving_other_keys(self):
        # Missing file -> True
        self.assertTrue(startup_guide.load_show_startup_guide())

        # Corrupt JSON -> True
        self.settings_file.write_text("{broken", encoding="utf-8")
        self.assertTrue(startup_guide.load_show_startup_guide())

        # Invalid value type -> True
        self.settings_file.write_text(json.dumps({"show_startup_guide": "no"}), encoding="utf-8")
        self.assertTrue(startup_guide.load_show_startup_guide())

        # Existing keys preserved on save
        self.settings_file.write_text(
            json.dumps({
                "theme": "sky",
                "resolution": [1600, 900],
                "fullscreen": True,
                "season_fx": True,
            }),
            encoding="utf-8",
        )
        self.assertTrue(startup_guide.save_show_startup_guide(False))
        self.assertFalse(startup_guide.load_show_startup_guide())

        saved = json.loads(self.settings_file.read_text(encoding="utf-8"))
        self.assertEqual(saved["theme"], "sky")
        self.assertEqual(saved["resolution"], [1600, 900])
        self.assertIs(saved["fullscreen"], True)
        self.assertIs(saved["season_fx"], True)
        self.assertIs(saved["show_startup_guide"], False)

        # Toggle back to True
        self.assertTrue(startup_guide.save_show_startup_guide(True))
        self.assertTrue(startup_guide.load_show_startup_guide())


class GuideModalAndSettingsUiTests(_GuideTestCase):
    def test_title_screen_defaults_guide_closed_and_opt_in_opens(self):
        pygame.init()
        default_menu = TitleScreen()
        self.assertFalse(default_menu.guide.open)

        guided_menu = TitleScreen(show_guide=True)
        self.assertTrue(guided_menu.guide.open)
        self.assertEqual(guided_menu.guide.index, 0)

    def test_sidebar_prev_next_keys_checkbox_and_blocking(self):
        pygame.init()
        menu = TitleScreen(show_guide=True)
        g = menu.guide

        # Clicks on title screen buttons behind modal must NOT activate them
        quit_btn_rect = next(r for k, _, r in menu.buttons if k == "quit")
        self.assertIsNone(menu.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=quit_btn_rect.center)))
        self.assertTrue(g.open)

        # Direct sidebar click switches page
        menu.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=g.item_rects[2].center))
        self.assertEqual(g.index, 2)

        # Prev / Next buttons
        menu.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=g.prev_rect.center))
        self.assertEqual(g.index, 1)
        menu.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=g.next_rect.center))
        self.assertEqual(g.index, 2)

        # Keyboard navigation
        menu.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_UP))
        self.assertEqual(g.index, 1)
        menu.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_LEFT))
        self.assertEqual(g.index, 0)
        menu.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_DOWN))
        self.assertEqual(g.index, 1)
        menu.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RIGHT))
        self.assertEqual(g.index, 2)

        # Checkbox toggles dont_show_again and persists immediately
        self.assertFalse(g.dont_show_again)
        menu.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=g.checkbox_hit.center))
        self.assertTrue(g.dont_show_again)
        self.assertFalse(startup_guide.load_show_startup_guide())

        # Enter advances to last page, then closes on last page
        menu.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
        self.assertEqual(g.index, 3)
        self.assertTrue(g.open)
        menu.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
        self.assertFalse(g.open)

        # Re-open and test Esc, X button, and outside click
        g.open_guide(0)
        menu.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
        self.assertFalse(g.open)

        g.open_guide(0)
        menu.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=g.close_rect.center))
        self.assertFalse(g.open)

        g.open_guide(0)
        menu.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(5, 5)))
        self.assertFalse(g.open)

    def test_settings_popup_guide_toggle_and_open_now(self):
        pygame.init()
        menu = TitleScreen()
        menu.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=menu.settings_rect.center))
        self.assertTrue(menu.settings_open)

        # Toggle to 非表示
        menu.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=menu.guide_hide_rect.center))
        self.assertFalse(menu.guide.show_on_startup)
        self.assertFalse(startup_guide.load_show_startup_guide())

        # Toggle back to 表示
        menu.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=menu.guide_show_rect.center))
        self.assertTrue(menu.guide.show_on_startup)
        self.assertTrue(startup_guide.load_show_startup_guide())

        # Clicking "今すぐ見る" closes settings popup and opens guide at page 0
        menu.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=menu.guide_open_rect.center))
        self.assertFalse(menu.settings_open)
        self.assertTrue(menu.guide.open)
        self.assertEqual(menu.guide.index, 0)

    def test_offscreen_rendering_all_pages_and_themes_without_overflow(self):
        pygame.init()
        menu = TitleScreen(show_guide=True)
        for page_idx in range(len(menu.guide.pages)):
            menu.guide.select_page(page_idx)
            # Default 4 pages should fit cleanly without needing scrolling
            self.assertEqual(menu.guide.max_scroll, 0, f"Page {page_idx} overflowed content_rect")
            for name in theme.THEME_ORDER:
                theme.set_theme(name)
                menu.draw()
                display_manager.present()

        # Updated settings popup with 4 rows + 6-item dropdown
        menu.guide.close_guide()
        menu.settings_open = True
        for dropdown in (False, True):
            menu.res_dropdown_open = dropdown
            for name in theme.THEME_ORDER:
                theme.set_theme(name)
                menu.draw()
                display_manager.present()


class MainFirstLaunchLogicTests(_GuideTestCase):
    def test_main_shows_guide_only_on_first_title_display(self):
        calls = []

        def fake_title(show_guide=False):
            calls.append(show_guide)
            # 1st display: go to observation settings; 2nd display: quit
            return "god" if len(calls) == 1 else "quit"

        with patch.dict(os.environ, {"SDL_VIDEODRIVER": ""}), \
             patch.object(title_screen, "show_title_screen", side_effect=fake_title), \
             patch.object(settings_screen, "show_settings_screen", return_value=("back", None)):
            runpy.run_path(str(ROOT / "main.py"), run_name="__main__")

        self.assertEqual(calls, [True, False])

    def test_main_respects_disabled_startup_guide_setting(self):
        startup_guide.save_show_startup_guide(False)
        calls = []

        def fake_title(show_guide=False):
            calls.append(show_guide)
            return "quit"

        with patch.dict(os.environ, {"SDL_VIDEODRIVER": ""}), \
             patch.object(title_screen, "show_title_screen", side_effect=fake_title):
            runpy.run_path(str(ROOT / "main.py"), run_name="__main__")

        self.assertEqual(calls, [False])


if __name__ == "__main__":
    unittest.main()
