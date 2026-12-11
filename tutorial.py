"""チュートリアルの入口画面（3章ハブ）。

現時点では枠組みのみ。各章の詳しいステップや解説本文は
data/tutorial.json に今後追加する。
"""
import json

import pygame

import app_paths
import display_manager
from help_screen import wrap_text
from title_screen import SIZE, _font
from theme import color as C

DATA_PATH = app_paths.resource_path("data", "tutorial.json")
NOTICE_MS = 1600

_FALLBACK = {
    "title": "チュートリアル",
    "intro": "ゲームの基本操作を、実際の画面を見ながら学べます。",
    "note": "各章の内容はこれから追加します。",
    "chapters": [
        {"id": "basic", "title": "基本操作", "description": "カメラ移動・ズーム・一時停止・個体選択", "status": "coming_soon"},
        {"id": "observe", "title": "観察モード編", "description": "条件設定から観察・死因・AI解説まで", "status": "coming_soon"},
        {"id": "game", "title": "ゲームモード編", "description": "24世代クリアと3つのスキル", "status": "coming_soon"},
    ],
}


def load_data(path=DATA_PATH):
    """data/tutorial.json を読む。読めない・形式不正なら既定の章立てを返す。"""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        raw_chapters = data.get("chapters")
        if not isinstance(raw_chapters, list) or not raw_chapters:
            raise ValueError("chapters missing or empty")
        chapters = []
        for i, ch in enumerate(raw_chapters):
            if not isinstance(ch, dict):
                continue
            chapters.append({
                "id": str(ch.get("id") or f"chapter_{i + 1}"),
                "title": str(ch.get("title") or f"章 {i + 1}"),
                "description": str(ch.get("description") or ""),
                "status": str(ch.get("status") or "coming_soon"),
            })
        if not chapters:
            raise ValueError("no valid chapters")
        return {
            "title": str(data.get("title") or _FALLBACK["title"]),
            "intro": str(data.get("intro") or ""),
            "note": str(data.get("note") or ""),
            "chapters": chapters,
        }
    except Exception:
        return {**_FALLBACK, "chapters": [dict(c) for c in _FALLBACK["chapters"]]}


class TutorialScreen:
    """3章ハブの入口画面。章カードは今は「準備中」を出すだけ。"""

    def __init__(self, path=DATA_PATH):
        self.screen = display_manager.get_surface(SIZE)
        self.fonts = {size: _font(size) for size in (13, 14, 16, 18, 22, 28)}
        self.data = load_data(path)
        self.mouse = display_manager.get_mouse_pos()
        self.keyboard = False
        self.notice = None

        self.back_rect = pygame.Rect(40, 520, 180, 48)
        card_w, card_h, gap = 270, 236, 22
        total = card_w * len(self.data["chapters"]) + gap * (len(self.data["chapters"]) - 1)
        left = (SIZE[0] - total) // 2
        self.card_rects = [
            pygame.Rect(left + i * (card_w + gap), 190, card_w, card_h)
            for i in range(len(self.data["chapters"]))
        ]

    def handle_event(self, event):
        """"back" / "quit" / None を返す。"""
        if event.type == pygame.QUIT:
            return "quit"
        if event.type == pygame.MOUSEMOTION:
            self.mouse = event.pos
            self.keyboard = False
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self.keyboard = False
            self.notice = None
            if self.back_rect.collidepoint(event.pos):
                return "back"
            for rect in self.card_rects:
                if rect.collidepoint(event.pos):
                    self.notice = ("この章は準備中です", pygame.time.get_ticks() + NOTICE_MS)
                    return None
        elif event.type == pygame.KEYDOWN:
            self.keyboard = True
            if event.key == pygame.K_ESCAPE:
                return "back"
        return None

    def _text(self, text, size, center=None, topleft=None, color=None):
        surf = self.fonts[size].render(text, True, C("text") if color is None else color)
        rect = surf.get_rect(center=center) if center is not None else surf.get_rect(topleft=topleft)
        self.screen.blit(surf, rect)
        return rect

    def _background(self):
        self.screen.fill(C("bg"))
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

    def _draw_chapter(self, chapter, rect, index):
        hover = (not self.keyboard) and rect.collidepoint(self.mouse)
        pygame.draw.rect(self.screen, C("card_hover") if hover else C("card"), rect, border_radius=16)
        pygame.draw.rect(self.screen, C("accent") if hover else C("surface_edge"), rect,
                         2 if hover else 1, border_radius=16)

        badge_center = (rect.x + 30, rect.y + 30)
        pygame.draw.circle(self.screen, C("accent"), badge_center, 14)
        self._text(str(index + 1), 16, center=badge_center, color=C("popup"))

        self._text(chapter["title"], 22, center=(rect.centerx, rect.y + 64))
        desc_font = self.fonts[14]
        lines = wrap_text(chapter["description"], desc_font, rect.width - 40)
        y = rect.y + 104
        for line in lines[:4]:
            surf = desc_font.render(line, True, C("muted"))
            self.screen.blit(surf, surf.get_rect(center=(rect.centerx, y)))
            y += desc_font.get_linesize() + 2

        status = pygame.Rect(0, 0, rect.width - 48, 30)
        status.midbottom = (rect.centerx, rect.bottom - 22)
        pygame.draw.rect(self.screen, C("disabled_fill"), status, border_radius=8)
        self._text("準備中" if chapter["status"] == "coming_soon" else chapter["status"],
                   14, center=status.center, color=C("disabled_text"))

    def draw(self):
        self._background()
        self._text(self.data["title"], 28, center=(SIZE[0] // 2, 64))
        if self.data["intro"]:
            self._text(self.data["intro"], 14, center=(SIZE[0] // 2, 102), color=C("muted"))

        for i, (chapter, rect) in enumerate(zip(self.data["chapters"], self.card_rects)):
            self._draw_chapter(chapter, rect, i)

        hover = (not self.keyboard) and self.back_rect.collidepoint(self.mouse)
        pygame.draw.rect(self.screen, C("button_hover") if hover else C("button"), self.back_rect, border_radius=9)
        pygame.draw.rect(self.screen, C("accent") if hover else C("button_edge"), self.back_rect,
                         2 if hover else 1, border_radius=9)
        self._text("戻る", 22, center=self.back_rect.center)

        if self.data["note"]:
            self._text(self.data["note"], 13, center=(SIZE[0] // 2, 586), color=C("muted"))

        if self.notice is not None:
            if pygame.time.get_ticks() < self.notice[1]:
                box = pygame.Rect(0, 0, 420, 90)
                box.center = (SIZE[0] // 2, 300)
                pygame.draw.rect(self.screen, C("popup"), box, border_radius=12)
                pygame.draw.rect(self.screen, C("accent_bright"), box, 2, border_radius=12)
                self._text(self.notice[0], 22, center=box.center, color=C("accent_bright"))
            else:
                self.notice = None


def show_tutorial_screen(path=DATA_PATH):
    """チュートリアル入口画面を開く。"back" または "quit" を返す。
    pygame の初期化と画面は、呼び出し元（ステージ選択）のものをそのまま使う。"""
    screen = TutorialScreen(path)
    clock = pygame.time.Clock()
    while True:
        for event in display_manager.poll_events():
            result = screen.handle_event(event)
            if result:
                return result
        screen.draw()
        display_manager.present(flip=False)
        pygame.display.flip()
        clock.tick(60)
