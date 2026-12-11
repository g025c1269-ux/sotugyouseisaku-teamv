"""Unit and offscreen rendering tests for display_manager and the title settings popup."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.setdefault("MPLBACKEND", "Agg")

import numpy as np
import pygame

import display_manager
import main
import theme
from title_screen import TitleScreen
from world import World


class _DisplayStateTestCase(unittest.TestCase):
    """Isolates display_manager & theme settings/state across tests."""

    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.settings_file = Path(self.tmpdir.name) / "ui_settings.json"
        self._orig_dm_path = display_manager.SETTINGS_PATH
        self._orig_theme_path = theme.SETTINGS_PATH
        self._orig_theme = theme.current_theme()
        self._orig_res = display_manager._resolution
        self._orig_fs = display_manager._fullscreen
        self._orig_desktop = display_manager._desktop_size
        self._orig_logical = display_manager._logical_size
        self._orig_viewport = display_manager._viewport
        self._orig_dpi = display_manager._dpi_awareness_attempted
        display_manager.SETTINGS_PATH = self.settings_file
        theme.SETTINGS_PATH = self.settings_file
        display_manager._resolution = display_manager.DEFAULT_RESOLUTION
        display_manager._fullscreen = display_manager.DEFAULT_FULLSCREEN
        display_manager._desktop_size = None
        display_manager.reset_window_state()

    def tearDown(self):
        display_manager.reset_window_state()
        if pygame.get_init():
            pygame.quit()
        display_manager.SETTINGS_PATH = self._orig_dm_path
        theme.SETTINGS_PATH = self._orig_theme_path
        theme.set_theme(self._orig_theme)
        display_manager._resolution = self._orig_res
        display_manager._fullscreen = self._orig_fs
        display_manager._desktop_size = self._orig_desktop
        display_manager._logical_size = self._orig_logical
        display_manager._viewport = self._orig_viewport
        display_manager._dpi_awareness_attempted = self._orig_dpi
        self.tmpdir.cleanup()


class ViewportAndCoordinateTests(_DisplayStateTestCase):
    def test_exact_one_to_one_viewport(self):
        vp = display_manager.compute_viewport((1040, 640), (1040, 640))
        self.assertEqual(vp[:4], (0, 0, 1040, 640))
        self.assertAlmostEqual(vp[4], 1.0)
        self.assertEqual(display_manager.window_to_logical((520, 320), vp, (1040, 640)), (520, 320))
        self.assertEqual(display_manager.logical_to_window((520, 320), vp, (1040, 640)), (520, 320))

    def test_pillarbox_coordinate_conversion(self):
        # 1280x720 window with 1000x600 logical -> scale 1.2, 1200x720 centered (ox=40, oy=0)
        vp = display_manager.compute_viewport((1280, 720), (1000, 600))
        self.assertEqual(vp[:4], (40, 0, 1200, 720))
        self.assertAlmostEqual(vp[4], 1.2)
        # Logical origin & center & bottom-right
        self.assertEqual(display_manager.window_to_logical((40, 0), vp, (1000, 600)), (0, 0))
        self.assertEqual(display_manager.window_to_logical((640, 360), vp, (1000, 600)), (500, 300))
        self.assertEqual(display_manager.window_to_logical((1239, 719), vp, (1000, 600)), (999, 599))
        # Black pillarbox bars map outside [0, 1000)
        self.assertEqual(display_manager.window_to_logical((39, 360), vp, (1000, 600))[0], -1)
        self.assertEqual(display_manager.window_to_logical((1240, 360), vp, (1000, 600))[0], 1000)
        # Inverse mapping
        self.assertEqual(display_manager.logical_to_window((0, 0), vp, (1000, 600)), (40, 0))
        self.assertEqual(display_manager.logical_to_window((500, 300), vp, (1000, 600)), (640, 360))

    def test_letterbox_coordinate_conversion(self):
        # 1920x1200 window with 1040x640 logical -> scale 1920/1040, 1920x1182 centered (ox=0, oy=9)
        vp = display_manager.compute_viewport((1920, 1200), (1040, 640))
        ox, oy, sw, sh, scale = vp
        self.assertEqual(ox, 0)
        self.assertGreater(oy, 0)
        self.assertEqual(sw, 1920)
        self.assertLess(sh, 1200)
        self.assertAlmostEqual(scale, 1920 / 1040)
        # Center round-trip
        win_center = display_manager.logical_to_window((520, 320), vp, (1040, 640))
        self.assertEqual(win_center, (960, 600))
        self.assertEqual(display_manager.window_to_logical(win_center, vp, (1040, 640)), (520, 320))
        # Top and bottom letterbox bars map outside [0, 640)
        self.assertLess(display_manager.window_to_logical((960, oy - 1), vp, (1040, 640))[1], 0)
        self.assertGreaterEqual(display_manager.window_to_logical((960, oy + sh), vp, (1040, 640))[1], 640)


class ResolutionFilterTests(_DisplayStateTestCase):
    def test_filters_by_monitor_size(self):
        self.assertEqual(
            display_manager.available_resolutions((1920, 1080)),
            [(1040, 640), (1280, 720), (1366, 768), (1600, 900), (1920, 1080)],
        )
        self.assertEqual(
            display_manager.available_resolutions((1366, 768)),
            [(1040, 640), (1280, 720), (1366, 768)],
        )
        self.assertEqual(
            display_manager.available_resolutions((1920, 1200)),
            list(display_manager.CANDIDATE_RESOLUTIONS),
        )

    def test_fallback_when_no_candidate_fits(self):
        self.assertEqual(display_manager.available_resolutions((800, 600)), [display_manager.DEFAULT_RESOLUTION])
        self.assertEqual(display_manager.available_resolutions((1024, 768)), [display_manager.DEFAULT_RESOLUTION])


class SettingsPersistenceTests(_DisplayStateTestCase):
    def test_save_and_load_preserves_existing_keys(self):
        self.settings_file.write_text(
            json.dumps({"theme": "sky", "season_fx": True, "extra": 42}),
            encoding="utf-8",
        )
        display_manager._desktop_size = (1920, 1080)
        display_manager.set_resolution((1600, 900), save=True)
        display_manager.set_fullscreen(True, save=True)

        saved = json.loads(self.settings_file.read_text(encoding="utf-8"))
        self.assertEqual(saved["theme"], "sky")
        self.assertIs(saved["season_fx"], True)
        self.assertEqual(saved["extra"], 42)
        self.assertEqual(saved["resolution"], [1600, 900])
        self.assertIs(saved["fullscreen"], True)

        # Reload into fresh state
        display_manager._resolution = display_manager.DEFAULT_RESOLUTION
        display_manager._fullscreen = False
        display_manager.load_settings(desktop_size=(1920, 1080))
        self.assertEqual(display_manager.get_resolution(), (1600, 900))
        self.assertTrue(display_manager.is_fullscreen())

    def test_missing_or_corrupt_settings_fallback(self):
        # Missing file
        display_manager.load_settings(desktop_size=(1920, 1080))
        self.assertEqual(display_manager.get_resolution(), display_manager.DEFAULT_RESOLUTION)
        self.assertFalse(display_manager.is_fullscreen())

        # Corrupt JSON
        self.settings_file.write_text("{broken json", encoding="utf-8")
        display_manager.load_settings(desktop_size=(1920, 1080))
        self.assertEqual(display_manager.get_resolution(), display_manager.DEFAULT_RESOLUTION)
        self.assertFalse(display_manager.is_fullscreen())

        # Invalid value types
        self.settings_file.write_text(
            json.dumps({"resolution": "1920x1080", "fullscreen": "yes"}),
            encoding="utf-8",
        )
        display_manager.load_settings(desktop_size=(1920, 1080))
        self.assertEqual(display_manager.get_resolution(), display_manager.DEFAULT_RESOLUTION)
        self.assertFalse(display_manager.is_fullscreen())

    def test_oversized_resolution_in_file_falls_back(self):
        self.settings_file.write_text(
            json.dumps({"resolution": [1920, 1200], "fullscreen": False}),
            encoding="utf-8",
        )
        display_manager.load_settings(desktop_size=(1366, 768))
        self.assertEqual(display_manager.get_resolution(), display_manager.DEFAULT_RESOLUTION)
        self.assertFalse(display_manager.is_fullscreen())

    def test_changing_resolution_while_fullscreen_saves_for_windowed_return(self):
        display_manager._desktop_size = (1920, 1080)
        display_manager.set_fullscreen(True, save=True)
        display_manager.set_resolution((1280, 720), save=True)
        self.assertTrue(display_manager.is_fullscreen())
        self.assertEqual(display_manager.get_resolution(), (1280, 720))
        saved = json.loads(self.settings_file.read_text(encoding="utf-8"))
        self.assertEqual(saved["resolution"], [1280, 720])
        self.assertIs(saved["fullscreen"], True)


class F11AndEventsTests(_DisplayStateTestCase):
    def test_f11_toggles_fullscreen_consumes_event_and_saves(self):
        self.settings_file.write_text(json.dumps({"theme": "dusk", "season_fx": True}), encoding="utf-8")
        pygame.init()
        display_manager.get_surface((1000, 600))
        self.assertFalse(display_manager.is_fullscreen())

        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F11))
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_SPACE))
        events = display_manager.poll_events()

        self.assertTrue(display_manager.is_fullscreen())
        self.assertEqual([e.key for e in events if e.type == pygame.KEYDOWN], [pygame.K_SPACE])
        saved = json.loads(self.settings_file.read_text(encoding="utf-8"))
        self.assertIs(saved["fullscreen"], True)
        self.assertEqual(saved["theme"], "dusk")
        self.assertIs(saved["season_fx"], True)

        # Second F11 toggles back OFF
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F11))
        events = display_manager.poll_events()
        self.assertFalse(display_manager.is_fullscreen())
        self.assertEqual([e for e in events if e.type == pygame.KEYDOWN and e.key == pygame.K_F11], [])
        saved = json.loads(self.settings_file.read_text(encoding="utf-8"))
        self.assertIs(saved["fullscreen"], False)

    def test_poll_events_transforms_mouse_pos_and_rel(self):
        pygame.init()
        display_manager._desktop_size = (1920, 1080)
        display_manager._resolution = (1280, 720)
        display_manager.get_surface((1000, 600))
        # Ensure known pillarbox viewport (ox=40, oy=0, sw=1200, sh=720)
        self.assertEqual(display_manager.get_viewport()[:4], (40, 0, 1200, 720))

        pygame.event.post(pygame.event.Event(pygame.MOUSEMOTION, pos=(640, 360), rel=(12, 24), buttons=(0, 0, 0)))
        pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=(40, 0), button=1))
        events = display_manager.poll_events()

        motion = next(e for e in events if e.type == pygame.MOUSEMOTION)
        down = next(e for e in events if e.type == pygame.MOUSEBUTTONDOWN)
        self.assertEqual(motion.pos, (500, 300))
        self.assertEqual(motion.rel, (10, 20))
        self.assertEqual(down.pos, (0, 0))

        with patch.object(pygame.mouse, "get_pos", return_value=(640, 360)):
            self.assertEqual(display_manager.get_mouse_pos(), (500, 300))


class DpiAndBorderlessFullscreenTests(_DisplayStateTestCase):
    def test_dpi_awareness_skipped_in_dummy_driver(self):
        display_manager._dpi_awareness_attempted = False
        with patch.dict(os.environ, {"SDL_VIDEODRIVER": "dummy"}), \
             patch.object(display_manager.sys, "platform", "win32"):
            self.assertFalse(display_manager.enable_dpi_awareness())

    def test_dpi_awareness_calls_shcore_once_and_falls_back_to_user32(self):
        calls = []

        class FakeShcore:
            def SetProcessDpiAwareness(self, val):
                calls.append(("shcore", val))

        class FakeUser32:
            def SetProcessDPIAware(self):
                calls.append(("user32",))

        class FakeWindll:
            shcore = FakeShcore()
            user32 = FakeUser32()

        display_manager._dpi_awareness_attempted = False
        with patch.dict(os.environ, {"SDL_VIDEODRIVER": ""}), \
             patch.object(display_manager.sys, "platform", "win32"), \
             patch.object(display_manager.ctypes, "windll", FakeWindll, create=True):
            self.assertTrue(display_manager.enable_dpi_awareness())
            # Second call is a no-op
            self.assertFalse(display_manager.enable_dpi_awareness())
        self.assertEqual(calls, [("shcore", 2)])

        # Fallback to user32 when shcore fails
        calls.clear()

        class FailingShcore:
            def SetProcessDpiAwareness(self, val):
                raise OSError("not supported")

        class FallbackWindll:
            shcore = FailingShcore()
            user32 = FakeUser32()

        display_manager._dpi_awareness_attempted = False
        with patch.dict(os.environ, {"SDL_VIDEODRIVER": ""}), \
             patch.object(display_manager.sys, "platform", "win32"), \
             patch.object(display_manager.ctypes, "windll", FallbackWindll, create=True):
            self.assertTrue(display_manager.enable_dpi_awareness())
        self.assertEqual(calls, [("user32",)])

    def test_borderless_fullscreen_uses_noframe_at_origin_and_centers_on_windowed_return(self):
        pygame.init()
        display_manager._desktop_size = (1920, 1200)
        display_manager._resolution = (1280, 720)
        mode_calls = []
        pos_calls = []
        real_set_mode = pygame.display.set_mode

        def fake_set_mode(size, flags=0):
            mode_calls.append((size, flags))
            # Dummy driver caps surfaces at 1024x768; keep real surface creation safe
            return real_set_mode((min(size[0], 1024) or 1024, min(size[1], 768) or 768), flags)

        with patch.object(pygame.display, "set_mode", side_effect=fake_set_mode), \
             patch.object(display_manager, "_set_window_position", side_effect=lambda x, y: pos_calls.append((x, y)) or True):
            display_manager.get_surface((1000, 600))
            self.assertEqual(mode_calls[-1], ((1280, 720), 0))
            self.assertEqual(len(pos_calls), 1)

            display_manager.set_fullscreen(True, save=False)
            self.assertEqual(mode_calls[-1], ((1920, 1200), pygame.NOFRAME))
            self.assertEqual(pos_calls[-1], (0, 0))

            display_manager.set_fullscreen(False, save=False)
            self.assertEqual(mode_calls[-1], ((1280, 720), 0))
            # Centered inside 1920x1200 (not stuck at 0,0)
            self.assertGreater(pos_calls[-1][0], 0)
            self.assertGreater(pos_calls[-1][1], 0)

    def test_fullscreen_falls_back_to_pygame_fullscreen_when_desktop_unknown(self):
        pygame.init()
        display_manager._desktop_size = None
        mode_calls = []
        real_set_mode = pygame.display.set_mode

        def fake_set_mode(size, flags=0):
            mode_calls.append((size, flags))
            return real_set_mode((1040, 640), 0)

        with patch.object(display_manager, "get_desktop_size", return_value=None), \
             patch.object(pygame.display, "set_mode", side_effect=fake_set_mode):
            display_manager.get_surface((1000, 600))
            display_manager.set_fullscreen(True, save=False)
            self.assertEqual(mode_calls[-1], ((0, 0), pygame.FULLSCREEN))

    def test_centered_window_pos_calculation(self):
        self.assertEqual(display_manager._centered_window_pos((1280, 720), (1920, 1200)), (320, 240))
        self.assertEqual(display_manager._centered_window_pos((1920, 1200), (1920, 1200)), (0, 0))
        self.assertIsNone(display_manager._centered_window_pos((1280, 720), None))


class OffscreenRenderingTests(_DisplayStateTestCase):
    def test_six_resolution_dropdown_fits_in_modal_and_blocks_click_through(self):
        pygame.init()
        display_manager._desktop_size = (1920, 1200)
        theme.set_theme("meadow")
        menu = TitleScreen()
        menu.settings_open = True
        menu.res_dropdown_open = True

        opt_rects = menu._res_option_rects()
        self.assertEqual(len(opt_rects), 6)
        self.assertEqual([res for res, _ in opt_rects], list(display_manager.CANDIDATE_RESOLUTIONS))
        footer_y = menu.modal_rect.bottom - 34
        for _, rect in opt_rects:
            self.assertTrue(menu.modal_rect.contains(rect))
            self.assertLess(rect.bottom, footer_y - 10)

        # Clicking the dropdown option that overlaps fs_on_rect must select the resolution, NOT toggle fullscreen
        fs_overlap_pos = menu.fs_on_rect.center
        matching = [(res, r) for res, r in opt_rects if r.collidepoint(fs_overlap_pos)]
        self.assertEqual(len(matching), 1)
        expected_res = matching[0][0]
        menu.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=fs_overlap_pos))
        self.assertFalse(menu.res_dropdown_open)
        self.assertEqual(display_manager.get_resolution(), expected_res)
        self.assertFalse(display_manager.is_fullscreen())

        # Clicking the dropdown option that overlaps theme buttons must select resolution, NOT change theme
        menu.res_dropdown_open = True
        theme_overlap_pos = menu.theme_option_rects["dark"].center
        matching_theme = [(res, r) for res, r in opt_rects if r.collidepoint(theme_overlap_pos)]
        self.assertEqual(len(matching_theme), 1)
        menu.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=theme_overlap_pos))
        self.assertFalse(menu.res_dropdown_open)
        self.assertEqual(display_manager.get_resolution(), matching_theme[0][0])
        self.assertEqual(theme.current_theme(), "meadow")

        # Select 6th option (1920x1200) cleanly
        menu.res_dropdown_open = True
        menu.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=opt_rects[-1][1].center))
        self.assertEqual(display_manager.get_resolution(), (1920, 1200))
        menu.draw()
        display_manager.present()
    def test_title_screen_and_settings_popup_offscreen(self):
        pygame.init()
        display_manager._desktop_size = (1920, 1080)
        menu = TitleScreen()

        # Render title screen across all 4 themes
        for name in theme.THEME_ORDER:
            theme.set_theme(name)
            menu.draw()
            display_manager.present()

        # Open settings popup by clicking the gear button
        menu.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=menu.settings_rect.center))
        self.assertTrue(menu.settings_open)
        self.assertFalse(menu.res_dropdown_open)
        for name in theme.THEME_ORDER:
            theme.set_theme(name)
            menu.draw()
            display_manager.present()

        # Open resolution dropdown and draw expanded list
        menu.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=menu.res_dropdown_rect.center))
        self.assertTrue(menu.res_dropdown_open)
        menu.draw()
        display_manager.present()

        # Select 1280x720 from dropdown
        opt_rects = dict(menu._res_option_rects())
        self.assertIn((1280, 720), opt_rects)
        menu.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=opt_rects[(1280, 720)].center))
        self.assertFalse(menu.res_dropdown_open)
        self.assertEqual(display_manager.get_resolution(), (1280, 720))

        # Toggle fullscreen ON then OFF
        menu.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=menu.fs_on_rect.center))
        self.assertTrue(display_manager.is_fullscreen())
        menu.draw()
        display_manager.present()

        menu.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=menu.fs_off_rect.center))
        self.assertFalse(display_manager.is_fullscreen())

        # Switch theme inside popup
        menu.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=menu.theme_option_rects["dark"].center))
        self.assertEqual(theme.current_theme(), "dark")
        menu.draw()
        display_manager.present()

        # Esc closes dropdown first, then closes popup
        menu.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=menu.res_dropdown_rect.center))
        self.assertTrue(menu.res_dropdown_open)
        menu.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
        self.assertFalse(menu.res_dropdown_open)
        self.assertTrue(menu.settings_open)
        menu.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
        self.assertFalse(menu.settings_open)

        # Outside click closes popup
        menu.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=menu.settings_rect.center))
        self.assertTrue(menu.settings_open)
        menu.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(10, 10)))
        self.assertFalse(menu.settings_open)

        # C key shortcut still cycles theme when popup is closed
        before = theme.current_theme()
        menu.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_c))
        self.assertNotEqual(theme.current_theme(), before)

    def test_simulation_screen_offscreen_render_via_display_manager(self):
        pygame.init()
        display_manager._desktop_size = (1920, 1080)
        display_manager.set_resolution((1280, 720), save=False)
        screen = display_manager.get_surface((main.WINDOW_WIDTH, main.WINDOW_HEIGHT))
        self.assertEqual(screen.get_size(), (main.WINDOW_WIDTH, main.WINDOW_HEIGHT))

        np.random.seed(42)
        world = World()
        font, big_font, small_font = main._load_fonts(pygame)
        renderer = main.PixelRenderer(pygame, world, small_font)
        screen.fill(main.BG_COLOR)
        renderer.draw(screen, world, None)
        display_manager.present()


if __name__ == "__main__":
    unittest.main()
