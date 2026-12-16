"""Pygame title/mission menus, independent of the ecosystem simulation."""
import math
from pathlib import Path

import pygame

import display_manager
import startup_guide
import theme
from theme import color as C

SIZE = (1000, 600)


def _font(size):
    # Match Japanese fonts first. The existing japanize_matplotlib dependency
    # provides a portable Japanese font when no suitable system font exists.
    path = pygame.font.match_font(
        "meiryo,msgothic,yugothic,notosanscjkjp,notosanscjk,ipagothic,takaogothic"
    )
    if path is None:
        import japanize_matplotlib
        path = str(Path(japanize_matplotlib.__file__).parent / "fonts" / "ipaexg.ttf")
    return pygame.font.Font(path, size)


def _draw_gear(surface, center, color, hole_color, radius=7):
    """フォント依存のない歯車アイコンをベクター図形で描く。"""
    cx, cy = center
    outer = radius + 2.5
    for i in range(8):
        angle = i * (math.pi / 4.0)
        x1 = cx + math.cos(angle) * (radius - 1)
        y1 = cy + math.sin(angle) * (radius - 1)
        x2 = cx + math.cos(angle) * outer
        y2 = cy + math.sin(angle) * outer
        pygame.draw.line(surface, color, (int(round(x1)), int(round(y1))), (int(round(x2)), int(round(y2))), 3)
    pygame.draw.circle(surface, color, (int(cx), int(cy)), radius)
    pygame.draw.circle(surface, hole_color, (int(cx), int(cy)), max(2, radius // 2 - 1))


class TitleScreen:
    """Owns only menu UI state; never reads or changes simulation parameters."""

    def __init__(self, show_guide=False):
        self.screen = display_manager.get_surface(SIZE)
        pygame.display.set_caption("ECOSYSTEM — 生態系シミュレーションゲーム")
        self.fonts = {size: _font(size) for size in (12, 14, 16, 18, 22, 24, 28, 64)}
        self.page = "title"
        self.focus = 0
        self.mouse = display_manager.get_mouse_pos()
        self.keyboard = False
        self.buttons = []
        self.help_center, self.help_radius = (948, 52), 22      # 右上の丸い「？」ボタン (解説画面を開く)
        self.settings_rect = pygame.Rect(814, 34, 96, 36)       # 「？」の左の歯車付き「設定」ボタン
        self.tutorial_rect = pygame.Rect(40, 40, 120, 120)      # 左上のチュートリアル入口
        self.settings_open = False
        self.res_dropdown_open = False
        # 起動時「使いかたガイド」モーダル
        self.guide = startup_guide.StartupGuideModal(_font)
        self.guide.mouse = self.mouse
        if show_guide:
            self.guide.open_guide(0)
        # 設定ポップアップのレイアウト (論理サイズ 1000x600 の中央)
        self.modal_rect = pygame.Rect(220, 68, 560, 464)
        self.modal_close_rect = pygame.Rect(self.modal_rect.right - 46, self.modal_rect.y + 14, 32, 32)
        self.res_dropdown_rect = pygame.Rect(432, 148, 316, 38)
        self.fs_off_rect = pygame.Rect(432, 216, 152, 38)
        self.fs_on_rect = pygame.Rect(596, 216, 152, 38)
        self.theme_option_rects = {
            key: pygame.Rect(432 + i * 81, 284, 73, 38)
            for i, key in enumerate(theme.THEME_ORDER)
        }
        self.guide_show_rect = pygame.Rect(432, 352, 92, 38)
        self.guide_hide_rect = pygame.Rect(532, 352, 92, 38)
        self.guide_open_rect = pygame.Rect(638, 352, 110, 38)
        self._set_buttons()

    def _set_buttons(self):
        if self.page == "title":
            labels = [("mission", "ゲームモード"),
                      ("god", "観察モード"), ("quit", "ゲーム終了")]
            self.buttons = [(key, label, pygame.Rect(320, 290 + i * 76, 360, 58))
                            for i, (key, label) in enumerate(labels)]
        else:
            self.buttons = [("back", "タイトル画面に戻る", pygame.Rect(320, 426, 360, 58))]
        self.focus = 0

    def _activate(self, key):
        if key == "back":
            self.page = "title"
            self._set_buttons()
        else:
            return key
        return None

    def _res_option_rects(self):
        options = display_manager.available_resolutions()
        item_h = 34
        top = self.res_dropdown_rect.bottom + 2
        return [
            (res, pygame.Rect(self.res_dropdown_rect.x, top + i * item_h, self.res_dropdown_rect.width, item_h))
            for i, res in enumerate(options)
        ]

    def _close_settings(self):
        self.settings_open = False
        self.res_dropdown_open = False

    def _handle_settings_event(self, event):
        if event.type == pygame.QUIT:
            return "quit"
        if event.type == pygame.MOUSEMOTION:
            self.mouse = event.pos
            self.keyboard = False
            return None
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                if self.res_dropdown_open:
                    self.res_dropdown_open = False
                else:
                    self._close_settings()
            return None
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            pos = event.pos
            if self.res_dropdown_open:
                for res, rect in self._res_option_rects():
                    if rect.collidepoint(pos):
                        display_manager.set_resolution(res, save=True)
                        self.res_dropdown_open = False
                        return None
                if self.res_dropdown_rect.collidepoint(pos):
                    self.res_dropdown_open = False
                    return None
                if self.modal_close_rect.collidepoint(pos) or not self.modal_rect.collidepoint(pos):
                    self._close_settings()
                    return None
                self.res_dropdown_open = False
                return None
            if self.modal_close_rect.collidepoint(pos) or not self.modal_rect.collidepoint(pos):
                self._close_settings()
                return None
            if self.res_dropdown_rect.collidepoint(pos):
                self.res_dropdown_open = True
                return None
            if self.fs_off_rect.collidepoint(pos):
                display_manager.set_fullscreen(False, save=True)
                return None
            if self.fs_on_rect.collidepoint(pos):
                display_manager.set_fullscreen(True, save=True)
                return None
            for key, rect in self.theme_option_rects.items():
                if rect.collidepoint(pos):
                    theme.set_theme(key)
                    theme.save_settings()
                    return None
            if self.guide_show_rect.collidepoint(pos):
                self.guide.show_on_startup = True
                startup_guide.save_show_startup_guide(True)
                return None
            if self.guide_hide_rect.collidepoint(pos):
                self.guide.show_on_startup = False
                startup_guide.save_show_startup_guide(False)
                return None
            if self.guide_open_rect.collidepoint(pos):
                self._close_settings()
                self.guide.open_guide(0)
                self.guide.mouse = self.mouse
                return None
        return None

    def handle_event(self, event):
        if self.guide.open:
            if event.type == pygame.MOUSEMOTION:
                self.mouse = event.pos
                self.keyboard = False
            result = self.guide.handle_event(event)
            if result == "quit":
                return "quit"
            return None
        if self.settings_open:
            return self._handle_settings_event(event)
        if event.type == pygame.QUIT:
            return "quit"
        if event.type == pygame.MOUSEMOTION:
            self.mouse = event.pos
            self.keyboard = False
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.page == "title" and self.tutorial_rect.collidepoint(event.pos):
                return "tutorial"
            if self._help_hit(event.pos):
                return "help"
            if self.page == "title" and self.settings_rect.collidepoint(event.pos):
                self.guide.show_on_startup = startup_guide.load_show_startup_guide()
                self.settings_open = True
                self.res_dropdown_open = False
                return None
            for key, _, rect in self.buttons:
                if rect.collidepoint(event.pos):
                    return self._activate(key)
        elif event.type == pygame.KEYDOWN:
            if self.page == "title" and (event.key == pygame.K_F1 or getattr(event, "unicode", "") in ("?", "？")):
                return "help"
            if self.page == "title" and event.key == pygame.K_t:
                return "tutorial"
            if self.page == "title" and event.key == pygame.K_c:
                theme.next_theme()
                return None
            if event.key == pygame.K_ESCAPE:
                return self._activate("back" if self.page == "mission" else "quit")
            if event.key in (pygame.K_UP, pygame.K_DOWN):
                self.keyboard = True
                self.focus = (self.focus + (1 if event.key == pygame.K_DOWN else -1)) % len(self.buttons)
            elif event.key in (pygame.K_RETURN, pygame.K_SPACE):
                return self._activate(self.buttons[self.focus][0])
        return None

    def _help_hit(self, pos):
        if self.page != "title":
            return False
        dx, dy = pos[0] - self.help_center[0], pos[1] - self.help_center[1]
        return dx * dx + dy * dy <= self.help_radius ** 2

    def _text(self, text, size, center=None, topleft=None, midleft=None, color=None):
        surface = self.fonts[size].render(text, True, C("text") if color is None else color)
        if center is not None:
            rect = surface.get_rect(center=center)
        elif midleft is not None:
            rect = surface.get_rect(midleft=midleft)
        else:
            rect = surface.get_rect(topleft=topleft)
        self.screen.blit(surface, rect)

    def _draw_settings_popup(self):
        overlay = pygame.Surface(SIZE, pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 145))
        self.screen.blit(overlay, (0, 0))

        # モーダル本体
        pygame.draw.rect(self.screen, C("popup"), self.modal_rect, border_radius=14)
        pygame.draw.rect(self.screen, C("accent"), self.modal_rect, 2, border_radius=14)

        # ヘッダー (歯車 + 「設定」 + 右上「×」)
        _draw_gear(self.screen, (self.modal_rect.x + 34, self.modal_rect.y + 32), C("accent_bright"), C("popup"), radius=8)
        self._text("設定", 24, midleft=(self.modal_rect.x + 52, self.modal_rect.y + 32))

        close_hover = (not self.res_dropdown_open) and self.modal_close_rect.collidepoint(self.mouse)
        pygame.draw.rect(self.screen, C("button_hover") if close_hover else C("button"), self.modal_close_rect, border_radius=8)
        pygame.draw.rect(self.screen, C("accent") if close_hover else C("button_edge"), self.modal_close_rect, 1, border_radius=8)
        cx, cy = self.modal_close_rect.center
        pygame.draw.line(self.screen, C("text"), (cx - 6, cy - 6), (cx + 6, cy + 6), 2)
        pygame.draw.line(self.screen, C("text"), (cx + 6, cy - 6), (cx - 6, cy + 6), 2)

        sep_y = self.modal_rect.y + 62
        pygame.draw.line(self.screen, C("surface_edge"), (self.modal_rect.x + 24, sep_y), (self.modal_rect.right - 24, sep_y), 1)

        # 項目1: 画面解像度 (ドロップダウン)
        self._text("画面解像度", 18, midleft=(self.modal_rect.x + 32, self.res_dropdown_rect.centery))
        cur_w, cur_h = display_manager.get_resolution()
        dd_hover = self.res_dropdown_rect.collidepoint(self.mouse)
        pygame.draw.rect(self.screen, C("input"), self.res_dropdown_rect, border_radius=8)
        pygame.draw.rect(
            self.screen,
            C("accent") if (self.res_dropdown_open or dd_hover) else C("button_edge"),
            self.res_dropdown_rect,
            2 if self.res_dropdown_open else 1,
            border_radius=8,
        )
        self._text(f"{cur_w} × {cur_h}", 16, midleft=(self.res_dropdown_rect.x + 14, self.res_dropdown_rect.centery))
        ax = self.res_dropdown_rect.right - 20
        ay = self.res_dropdown_rect.centery
        if self.res_dropdown_open:
            pygame.draw.polygon(self.screen, C("text"), [(ax - 5, ay + 3), (ax + 5, ay + 3), (ax, ay - 3)])
        else:
            pygame.draw.polygon(self.screen, C("text"), [(ax - 5, ay - 3), (ax + 5, ay - 3), (ax, ay + 3)])
        if display_manager.is_fullscreen() and not self.res_dropdown_open:
            self._text("※ウィンドウモードに戻したときに反映されます", 12,
                       midleft=(self.res_dropdown_rect.x + 2, self.res_dropdown_rect.bottom + 12), color=C("muted"))

        # 項目2: フルスクリーン ([ 無効 ] [ 有効 ])
        self._text("フルスクリーン", 18, midleft=(self.modal_rect.x + 32, self.fs_off_rect.centery))
        fs_on = display_manager.is_fullscreen()
        for is_on, label, rect in ((False, "無効", self.fs_off_rect), (True, "有効", self.fs_on_rect)):
            selected = (fs_on == is_on)
            hovered = (not self.res_dropdown_open) and rect.collidepoint(self.mouse)
            fill = C("button_hover") if selected else (C("card_hover") if hovered else C("button"))
            edge = C("accent") if (selected or hovered) else C("button_edge")
            pygame.draw.rect(self.screen, fill, rect, border_radius=8)
            pygame.draw.rect(self.screen, edge, rect, 2 if selected else 1, border_radius=8)
            self._text(label, 16, center=rect.center)

        # 項目3: 配色 (草原 / 青空 / 夕方 / 夜)
        self._text("配色", 18, midleft=(self.modal_rect.x + 32, 303))
        cur_theme = theme.current_theme()
        for key, rect in self.theme_option_rects.items():
            selected = (cur_theme == key)
            hovered = (not self.res_dropdown_open) and rect.collidepoint(self.mouse)
            fill = C("button_hover") if selected else (C("card_hover") if hovered else C("button"))
            edge = C("accent") if (selected or hovered) else C("button_edge")
            pygame.draw.rect(self.screen, fill, rect, border_radius=8)
            pygame.draw.rect(self.screen, edge, rect, 2 if selected else 1, border_radius=8)
            # テーマの雰囲気を示す小さなカラードット + 名前
            swatch_bg = theme.THEMES[key]["bg"]
            swatch_edge = theme.THEMES[key]["accent"]
            pygame.draw.circle(self.screen, swatch_bg, (rect.x + 14, rect.centery), 5)
            pygame.draw.circle(self.screen, swatch_edge, (rect.x + 14, rect.centery), 5, 1)
            self._text(theme.display_name(key), 14, center=(rect.x + 44, rect.centery))

        # 項目4: 使いかたガイド (起動時 [ 表示 ] [ 非表示 ] + [ 今すぐ見る ])
        self._text("使いかたガイド", 18, midleft=(self.modal_rect.x + 32, self.guide_show_rect.centery))
        guide_on = self.guide.show_on_startup
        for is_on, label, rect in ((True, "表示", self.guide_show_rect), (False, "非表示", self.guide_hide_rect)):
            selected = (guide_on == is_on)
            hovered = (not self.res_dropdown_open) and rect.collidepoint(self.mouse)
            fill = C("button_hover") if selected else (C("card_hover") if hovered else C("button"))
            edge = C("accent") if (selected or hovered) else C("button_edge")
            pygame.draw.rect(self.screen, fill, rect, border_radius=8)
            pygame.draw.rect(self.screen, edge, rect, 2 if selected else 1, border_radius=8)
            self._text(label, 14, center=rect.center)
        open_hover = (not self.res_dropdown_open) and self.guide_open_rect.collidepoint(self.mouse)
        pygame.draw.rect(self.screen, C("button_hover") if open_hover else C("button"), self.guide_open_rect, border_radius=8)
        pygame.draw.rect(self.screen, C("accent") if open_hover else C("button_edge"), self.guide_open_rect, 1, border_radius=8)
        self._text("今すぐ見る", 14, center=self.guide_open_rect.center)
        self._text("※起動時の自動表示を切り替えられます", 12,
                   midleft=(self.guide_show_rect.x + 2, self.guide_show_rect.bottom + 14), color=C("muted"))

        # 下部案内テキスト
        self._text("F11キーでいつでもフルスクリーンを切り替えられます", 14,
                   center=(self.modal_rect.centerx, self.modal_rect.bottom - 34), color=C("muted"))

        # 画面解像度ドロップダウン展開リスト (最前面に描画)
        if self.res_dropdown_open:
            opt_rects = self._res_option_rects()
            if opt_rects:
                list_rect = pygame.Rect(
                    self.res_dropdown_rect.x,
                    opt_rects[0][1].y,
                    self.res_dropdown_rect.width,
                    sum(r.height for _, r in opt_rects),
                )
                shadow = list_rect.move(3, 4)
                shadow_surf = pygame.Surface(shadow.size, pygame.SRCALPHA)
                shadow_surf.fill((0, 0, 0, 75))
                self.screen.blit(shadow_surf, shadow.topleft)
                pygame.draw.rect(self.screen, C("popup"), list_rect, border_radius=8)
                cur_res = display_manager.get_resolution()
                for res, rect in opt_rects:
                    selected = (res == cur_res)
                    hovered = rect.collidepoint(self.mouse)
                    if selected or hovered:
                        inner = rect.inflate(-4, -2)
                        pygame.draw.rect(
                            self.screen,
                            C("button_hover") if hovered else C("card_hover"),
                            inner,
                            border_radius=6,
                        )
                    if selected:
                        pygame.draw.circle(self.screen, C("accent_bright"), (rect.x + 14, rect.centery), 4)
                    self._text(f"{res[0]} × {res[1]}", 16, midleft=(rect.x + 28, rect.centery))
                pygame.draw.rect(self.screen, C("accent"), list_rect, 2, border_radius=8)

    def _draw_tutorial_icon(self):
        """左上のチュートリアル入口。開いた本とリーフのアイコン + ラベル。"""
        rect = self.tutorial_rect
        modal_open = self.settings_open or self.guide.open
        hover = (not self.keyboard) and (not modal_open) and rect.collidepoint(self.mouse)
        pygame.draw.rect(self.screen, C("button_hover") if hover else C("button"), rect, border_radius=16)
        pygame.draw.rect(self.screen, C("accent") if hover else C("button_edge"), rect,
                         2 if hover else 1, border_radius=16)

        book = pygame.Rect(rect.x + 22, rect.y + 16, 76, 50)
        pygame.draw.rect(self.screen, C("surface"), book, border_radius=7)
        pygame.draw.rect(self.screen, C("accent_bright"), book, 1, border_radius=7)
        pygame.draw.line(self.screen, C("surface_edge"),
                         (book.centerx, book.y + 5), (book.centerx, book.bottom - 5), 1)
        for i in range(3):
            y = book.y + 11 + i * 11
            pygame.draw.line(self.screen, C("muted"), (book.x + 8, y), (book.centerx - 6, y), 1)
            pygame.draw.line(self.screen, C("muted"), (book.centerx + 6, y), (book.right - 8, y), 1)

        leaf = pygame.Rect(rect.x + 46, rect.y + 64, 28, 16)
        pygame.draw.ellipse(self.screen, C("logo_leaf"), leaf)
        pygame.draw.line(self.screen, C("accent_bright"),
                         (leaf.x + 4, leaf.centery), (leaf.right - 4, leaf.centery), 2)

        label = self.fonts[14].render("チュートリアル", True, C("text"))
        self.screen.blit(label, label.get_rect(center=(rect.centerx, rect.bottom - 15)))

    def draw(self):
        self.screen.fill(C("bg"))
        # Fixed decorative shapes avoid consuming the simulation's random state.
        for x in range(25, 1000, 55):
            for y in range(25, 600, 55):
                pygame.draw.circle(self.screen, C("dot"), (x, y), 1)
        for side in (0, 1):
            for i in range(7):
                x = 50 + i * 24 if side == 0 else 950 - i * 24
                y = 595 - i * 33
                pygame.draw.line(self.screen, C("deco_stem"), (x, 600), (x, y - 32), 2)
                pygame.draw.ellipse(self.screen, C("deco_a"), (x - 24, y - 30, 24, 12))
                pygame.draw.ellipse(self.screen, C("deco_b"), (x, y - 48, 27, 13))
        pygame.draw.circle(self.screen, C("logo_ring"), (500, 72), 24, 1)
        pygame.draw.ellipse(self.screen, C("logo_leaf"), (493, 55, 13, 24))
        pygame.draw.line(self.screen, C("text"), (500, 66), (500, 88), 1)
        if self.page == "title":
            self._draw_tutorial_icon()
            self._text("ECOSYSTEM", 64, (500, 154))
            self._text("生態系シミュレーションゲーム", 22, (500, 216), color=C("muted"))
            self._text("命がつながり、世界が変わる。", 14, (500, 250), color=C("muted"))
        else:
            self._text("ECOSYSTEM", 18, (500, 132), color=C("muted"))
            self._text("ミッションモード", 28, (500, 213))
            pygame.draw.rect(self.screen, C("surface"), (280, 266, 440, 116), border_radius=14)
            self._text("準備中", 28, (500, 304), color=C("accent_bright"))
            self._text("新しいミッションを準備しています。", 18, (500, 348), color=C("muted"))
        modal_open = self.settings_open or self.guide.open
        for i, (_, label, rect) in enumerate(self.buttons):
            active = (not modal_open) and (self.focus == i if self.keyboard else rect.collidepoint(self.mouse))
            pygame.draw.rect(self.screen, C("button_hover") if active else C("button"), rect, border_radius=9)
            pygame.draw.rect(self.screen, C("accent") if active else C("button_edge"), rect, 1, border_radius=9)
            self._text(label, 22, rect.center)
        self._text("マウスで選択  /  ↑↓・Enterでも操作できます" + ("  /  C:配色" if self.page == "title" else ""), 14, (500, 557), color=C("muted"))
        if self.page == "title":
            hover = (not modal_open) and (not self.keyboard) and self.settings_rect.collidepoint(self.mouse)
            btn_fill = C("button_hover") if hover else C("button")
            pygame.draw.rect(self.screen, btn_fill, self.settings_rect, border_radius=8)
            pygame.draw.rect(self.screen, C("accent") if hover else C("button_edge"), self.settings_rect, 1, border_radius=8)
            _draw_gear(self.screen, (self.settings_rect.x + 22, self.settings_rect.centery), C("text"), btn_fill, radius=6)
            self._text("設定", 16, center=(self.settings_rect.x + 60, self.settings_rect.centery))
            hover = (not modal_open) and self._help_hit(self.mouse)
            pygame.draw.circle(self.screen, C("button_hover") if hover else C("button"), self.help_center, self.help_radius)
            pygame.draw.circle(self.screen, C("accent") if hover else C("button_edge"), self.help_center, self.help_radius, 2)
            self._text("？", 28, self.help_center)
            self._text("解説", 14, (self.help_center[0], self.help_center[1] + 36), color=C("muted"))
        if self.settings_open:
            self._draw_settings_popup()
        elif self.guide.open:
            self.guide.draw(self.screen)


def show_title_screen(show_guide=False):
    """Return 'god' or 'quit'; caller owns launching the unchanged simulation."""
    if not pygame.get_init():
        pygame.init()
    try:
        menu = TitleScreen(show_guide=show_guide)
        clock = pygame.time.Clock()
        while True:
            for event in display_manager.poll_events():
                action = menu.handle_event(event)
                if action == "mission":                   # ゲームモード → ステージ選択画面 → 戻ったらタイトル画面のまま
                    from stage_select import show_stage_select
                    if show_stage_select() == "quit":
                        return "quit"
                    menu.screen = display_manager.get_surface(SIZE)
                    menu.mouse = display_manager.get_mouse_pos()
                    break
                if action == "tutorial":                  # 左上のアイコン → チュートリアル入口
                    from tutorial import show_tutorial_screen
                    if show_tutorial_screen() == "quit":
                        return "quit"
                    menu.screen = display_manager.get_surface(SIZE)
                    menu.mouse = display_manager.get_mouse_pos()
                    break
                if action == "help":                      # 「？」→ 解説画面 → 戻ったらタイトル画面のまま
                    from help_screen import show_help_screen
                    if show_help_screen() == "quit":
                        return "quit"
                    menu.screen = display_manager.get_surface(SIZE)
                    menu.mouse = display_manager.get_mouse_pos()
                    break
                if action:
                    return action
            menu.draw()
            display_manager.present(flip=False)
            pygame.display.flip()
            clock.tick(60)
    finally:
        if not display_manager.is_shared_session():
            display_manager.reset_window_state()
            pygame.quit()
