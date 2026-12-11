"""起動時に表示する「使いかたガイド」モーダルと表示設定の永続化モジュール。

テキスト・画像・図解の定義は data/startup_guide.json から読み込み、
表示設定 ("show_startup_guide") は saves/ui_settings.json (theme.SETTINGS_PATH) へ
既存キーを保持したままマージ保存する。
"""
import json
import os
from pathlib import Path

import pygame

import app_paths
import theme
from pixel_art import SPRITE, compose_pixels
from skill_art import draw_skill_art
from theme import color as C

SIZE = (1000, 600)
SETTINGS_KEY = "show_startup_guide"
DEFAULT_SHOW_STARTUP_GUIDE = True
DATA_PATH = app_paths.resource_path("data", "startup_guide.json")
NO_LINE_START = "。、，．）」』！？!?)"


def wrap_text(text, font, width):
    """日本語の行頭禁則つき折り返し (help_screen.wrap_text と同等)。"""
    lines = []
    for paragraph in text.split("\n"):
        line = ""
        for ch in paragraph:
            if line and font.size(line + ch)[0] > width:
                if ch in NO_LINE_START and len(line) > 1:
                    lines.append(line[:-1])
                    line = line[-1] + ch
                else:
                    lines.append(line)
                    line = ch
            else:
                line += ch
        lines.append(line)
    return lines


_FALLBACK_GUIDE = {
    "title": "ECOSYSTEM の使いかた",
    "pages": [
        {
            "id": "fallback",
            "title": "はじめに",
            "subtitle": "生態系シミュレーションゲーム",
            "body": "草食動物と肉食動物が生存と進化をくり返す生態系シミュレーションです。ゲームモードで2年間（24世代）の共存を目指すか、観察モードで自由に条件を設定して観察できます。",
            "sections": [
                {
                    "heading": "基本操作",
                    "points": [
                        "ドラッグ / WASD でマップ移動、ホイール / 1・2・3 でズーム、Space で一時停止できます。",
                        "F11 キーでいつでもフルスクリーンを切り替えられます。",
                    ],
                }
            ],
        }
    ],
}


def load_show_startup_guide(path=None):
    """saves/ui_settings.json から show_startup_guide (bool) を読み込む。未設定・破損時は True。"""
    target = Path(path) if path is not None else theme.SETTINGS_PATH
    try:
        with open(target, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get(SETTINGS_KEY), bool):
            return data[SETTINGS_KEY]
    except Exception:
        pass
    return DEFAULT_SHOW_STARTUP_GUIDE


def save_show_startup_guide(show, path=None):
    """show_startup_guide を saves/ui_settings.json にマージ保存する (他キーは保持)。"""
    target = Path(path) if path is not None else theme.SETTINGS_PATH
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        saved = {}
        try:
            with open(target, encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                saved = loaded
        except Exception:
            pass
        saved[SETTINGS_KEY] = bool(show)
        tmp = target.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(saved, f, ensure_ascii=False)
        os.replace(tmp, target)
        return True
    except Exception:
        return False


def _normalize_page(raw, idx):
    title = str(raw.get("title") or f"ページ {idx + 1}")
    subtitle = str(raw.get("subtitle") or "")
    body = str(raw.get("body") or "")
    image = raw.get("image")
    image = str(image) if isinstance(image, str) and image.strip() else None
    image_height = raw.get("image_height")
    image_height = int(image_height) if isinstance(image_height, (int, float)) and image_height > 0 else 174
    visual = raw.get("visual")
    visual = str(visual) if isinstance(visual, str) and visual.strip() else None
    tip = str(raw.get("tip") or "")

    sections = []
    raw_sections = raw.get("sections")
    if isinstance(raw_sections, list):
        for sec in raw_sections:
            if not isinstance(sec, dict):
                continue
            heading = str(sec.get("heading") or "")
            raw_points = sec.get("points")
            points = [str(p) for p in raw_points if p] if isinstance(raw_points, list) else []
            if heading or points:
                sections.append({"heading": heading, "points": points})

    return {
        "id": str(raw.get("id") or f"page_{idx + 1}"),
        "title": title,
        "subtitle": subtitle,
        "body": body,
        "image": image,
        "image_height": image_height,
        "visual": visual,
        "modes": raw.get("modes") if isinstance(raw.get("modes"), list) else [],
        "skills": raw.get("skills") if isinstance(raw.get("skills"), list) else [],
        "sprites": raw.get("sprites") if isinstance(raw.get("sprites"), list) else [],
        "controls": raw.get("controls") if isinstance(raw.get("controls"), list) else [],
        "tip": tip,
        "sections": sections,
    }


def load_guide_data(path=None):
    """data/startup_guide.json を読み込む。読めない・形式不正時はフォールバックを返す。"""
    target = Path(path) if path is not None else app_paths.resource_path("data", "startup_guide.json")
    try:
        with open(target, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("guide root is not a dict")
        raw_pages = data.get("pages")
        if not isinstance(raw_pages, list) or not raw_pages:
            raise ValueError("guide pages missing or empty")
        pages = [_normalize_page(p, i) for i, p in enumerate(raw_pages) if isinstance(p, dict)]
        if not pages:
            raise ValueError("no valid pages")
        title = str(data.get("title") or _FALLBACK_GUIDE["title"])
        return {"title": title, "pages": pages}
    except Exception:
        return {
            "title": _FALLBACK_GUIDE["title"],
            "pages": [_normalize_page(p, i) for i, p in enumerate(_FALLBACK_GUIDE["pages"])],
        }


def _rounded_image_surface(image, box_size, radius=10):
    """画像を縦横比維持 (smoothscale) で box_size に収め、角丸クリップした Surface を返す。"""
    bw, bh = box_size
    iw, ih = image.get_size()
    if iw <= 0 or ih <= 0 or bw <= 0 or bh <= 0:
        return None
    scale = min(bw / iw, bh / ih)
    sw = max(1, int(round(iw * scale)))
    sh = max(1, int(round(ih * scale)))
    scaled = pygame.transform.smoothscale(image, (sw, sh))
    # アルファ付き角丸サーフェスを作成
    out = pygame.Surface((sw, sh), pygame.SRCALPHA)
    mask = pygame.Surface((sw, sh), pygame.SRCALPHA)
    pygame.draw.rect(mask, (255, 255, 255, 255), mask.get_rect(), border_radius=radius)
    out.blit(scaled.convert_alpha(), (0, 0))
    out.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
    return out


def _sprite_surface(org_type, genes, scale=3):
    """pixel_art.compose_pixels から整数倍に拡大したくっきりドット絵 Surface を作る。"""
    pixels = compose_pixels(org_type, 0, genes)
    base = pygame.Surface((SPRITE, SPRITE), pygame.SRCALPHA)
    for y, row in enumerate(pixels):
        for x, col in enumerate(row):
            if col is not None:
                base.set_at((x, y), col + (255,))
    return pygame.transform.scale(base, (SPRITE * scale, SPRITE * scale))


class StartupGuideModal:
    """タイトル画面上に大きく表示するビジュアル「使いかたガイド」モーダル。"""

    def __init__(self, font_factory, data_path=None, settings_path=None):
        self._settings_path = settings_path
        self.fonts = {size: font_factory(size) for size in (11, 12, 13, 14, 15, 16, 18, 22)}
        data = load_guide_data(data_path)
        self.guide_title = data["title"]
        self.pages = data["pages"]
        self.index = 0
        self.scroll = 0
        self.max_scroll = 0
        self.open = False
        self.show_on_startup = load_show_startup_guide(self._settings_path)
        self.mouse = (0, 0)
        self._image_cache = {}
        self._sprite_cache = {}

        # レイアウト (論理 1000x600 の中央に 880x532)
        self.modal_rect = pygame.Rect(60, 34, 880, 532)
        self.header_bottom = self.modal_rect.y + 54
        self.footer_top = self.modal_rect.bottom - 58
        self.close_rect = pygame.Rect(self.modal_rect.right - 46, self.modal_rect.y + 11, 32, 32)
        self.sidebar_x = self.modal_rect.x + 18
        self.sidebar_w = 190
        self.divider_x = self.sidebar_x + self.sidebar_w + 14
        self.main_x = self.divider_x + 16
        self.main_w = self.modal_rect.right - 18 - self.main_x
        self.content_rect = pygame.Rect(
            self.main_x,
            self.header_bottom + 58,
            self.main_w,
            self.footer_top - (self.header_bottom + 58) - 8,
        )

        self.item_rects = [
            pygame.Rect(self.sidebar_x, self.header_bottom + 18 + i * 58, self.sidebar_w, 48)
            for i in range(len(self.pages))
        ]
        # フッター左側: 「次回から起動時に表示しない」チェックボックス
        self.checkbox_box = pygame.Rect(self.modal_rect.x + 24, self.footer_top + 19, 20, 20)
        self.checkbox_hit = pygame.Rect(self.modal_rect.x + 18, self.footer_top + 11, 290, 36)
        # フッター右側: 前へ / ページ番号 / 次へ(または はじめる)
        self.prev_rect = pygame.Rect(self.modal_rect.right - 314, self.footer_top + 11, 96, 36)
        self.page_num_center = (self.modal_rect.right - 178, self.footer_top + 29)
        self.next_rect = pygame.Rect(self.modal_rect.right - 140, self.footer_top + 11, 118, 36)

        self._blocks = []
        self._rebuild_content_layout()

    def _load_page_image(self, rel_path, target_size):
        """assets/guide/<id>.png 等を app_paths.resource_path 経由で読み込む (欠損時は None)。"""
        if not rel_path:
            return None
        cache_key = (rel_path, target_size)
        if cache_key in self._image_cache:
            return self._image_cache[cache_key]
        src_path = Path(rel_path)
        full_path = src_path if src_path.is_absolute() else app_paths.resource_path(src_path)
        surf = None
        try:
            if full_path.is_file():
                raw = pygame.image.load(str(full_path))
                surf = _rounded_image_surface(raw, target_size, radius=10)
        except Exception:
            surf = None
        self._image_cache[cache_key] = surf
        return surf

    def _get_gene_sprite(self, spec, scale=3):
        org_type = str(spec.get("org_type") or "herbivore")
        genes = spec.get("genes") or {}
        full_genes = {
            "cold_resistance": float(genes.get("cold_resistance", 0.5)),
            "speed": float(genes.get("speed", 0.5)),
            "metabolism": float(genes.get("metabolism", 0.5)),
            "mountain_tolerance": float(genes.get("mountain_tolerance", 0.2)),
            "river_tolerance": float(genes.get("river_tolerance", 0.2)),
        }
        key = (org_type, scale, tuple(sorted(full_genes.items())))
        if key not in self._sprite_cache:
            self._sprite_cache[key] = _sprite_surface(org_type, full_genes, scale=scale)
        return self._sprite_cache[key]

    def open_guide(self, page_index=0):
        self.show_on_startup = load_show_startup_guide(self._settings_path)
        self.index = max(0, min(len(self.pages) - 1, int(page_index)))
        self.scroll = 0
        self.open = True
        self._rebuild_content_layout()

    def close_guide(self):
        self.open = False

    def select_page(self, index):
        clamped = max(0, min(len(self.pages) - 1, int(index)))
        if clamped != self.index:
            self.index = clamped
            self.scroll = 0
            self._rebuild_content_layout()

    def prev_page(self):
        if self.index > 0:
            self.select_page(self.index - 1)

    def next_page(self):
        if self.index < len(self.pages) - 1:
            self.select_page(self.index + 1)
            return False
        self.close_guide()
        return True

    def toggle_dont_show_again(self):
        self.show_on_startup = not self.show_on_startup
        save_show_startup_guide(self.show_on_startup, self._settings_path)
        return not self.show_on_startup

    @property
    def dont_show_again(self):
        return not self.show_on_startup

    def _rebuild_content_layout(self):
        """現在ページのバナー画像・本文・図解ブロックを計測し、必要ならスクロール量を算出する。"""
        page = self.pages[self.index]
        usable_w = self.content_rect.width - 10
        body_font = self.fonts[13]
        head_font = self.fonts[14]
        point_font = self.fonts[13]

        blocks = []
        y = 0

        # 1. 上部バナー画像 (任意・ファイルが無ければ安全にスキップ)
        if page["image"]:
            img_surf = self._load_page_image(page["image"], (usable_w, page["image_height"]))
            if img_surf is not None:
                blocks.append(("image", y, img_surf))
                y += img_surf.get_height() + 8

        # 2. 短い紹介文
        if page["body"]:
            lines = wrap_text(page["body"], body_font, usable_w)
            lh = body_font.get_linesize() + 2
            blocks.append(("body", y, lines, lh))
            y += len(lines) * lh + 8

        # 3. ページ固有ビジュアル図解
        visual = page["visual"]
        if visual == "mode_compare" and page["modes"]:
            card_h = 112
            blocks.append(("mode_compare", y, card_h, page["modes"][:2]))
            y += card_h + 6
        elif visual == "skill_cards" and page["skills"]:
            card_h = 104
            blocks.append(("skill_cards", y, card_h, page["skills"][:3]))
            y += card_h + 6
        elif visual == "gene_sprites" and page["sprites"]:
            card_h = 102
            blocks.append(("gene_sprites", y, card_h, page["sprites"][:3]))
            y += card_h + 6
        elif visual == "keycap_grid" and page["controls"]:
            rows = (len(page["controls"]) + 1) // 2
            row_h, gap = 68, 9
            grid_h = rows * row_h + max(0, rows - 1) * gap
            blocks.append(("keycap_grid", y, grid_h, page["controls"], row_h, gap))
            y += grid_h + 6

        # 4. 補足ティップバー (任意)
        if page["tip"]:
            tip_font = self.fonts[12]
            tip_lines = wrap_text(page["tip"], tip_font, usable_w - 24)
            tip_lh = tip_font.get_linesize() + 2
            tip_h = len(tip_lines) * tip_lh + 12
            blocks.append(("tip", y, tip_h, tip_lines, tip_lh))
            y += tip_h + 6

        # 5. 汎用テキストセクション (フォールバック・カスタムJSON向け)
        for sec in page["sections"]:
            pad_x, pad_y = 12, 8
            card_inner_w = usable_w - pad_x * 2
            cy = pad_y
            if sec["heading"]:
                cy += head_font.get_linesize() + 3
            point_rows = []
            pt_lh = point_font.get_linesize() + 2
            for pt in sec["points"]:
                wrapped = wrap_text(pt, point_font, card_inner_w - 18)
                point_rows.append((cy, wrapped, pt_lh))
                cy += len(wrapped) * pt_lh + 3
            card_h = cy + pad_y - 3
            blocks.append(("section", y, card_h, sec["heading"], point_rows))
            y += card_h + 8

        self._blocks = blocks
        total_h = max(0, y - 4)
        self.max_scroll = max(0, total_h - self.content_rect.height)
        self.scroll = min(self.scroll, self.max_scroll)

    def handle_event(self, event):
        """モーダル表示中のイベントを処理する。'quit' / 'closed' / None を返す。"""
        if event.type == pygame.QUIT:
            return "quit"
        if event.type == pygame.MOUSEMOTION:
            self.mouse = event.pos
            return None
        if event.type == pygame.MOUSEWHEEL:
            if self.max_scroll > 0 and self.content_rect.collidepoint(self.mouse):
                self.scroll = max(0, min(self.max_scroll, self.scroll - event.y * 36))
            return None
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self.close_guide()
                return "closed"
            if event.key in (pygame.K_UP, pygame.K_LEFT):
                self.prev_page()
            elif event.key in (pygame.K_DOWN, pygame.K_RIGHT):
                self.next_page()
            elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                if self.next_page():
                    return "closed"
            elif event.key == pygame.K_PAGEUP and self.max_scroll > 0:
                self.scroll = max(0, self.scroll - self.content_rect.height // 2)
            elif event.key == pygame.K_PAGEDOWN and self.max_scroll > 0:
                self.scroll = min(self.max_scroll, self.scroll + self.content_rect.height // 2)
            return None
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            pos = event.pos
            if self.close_rect.collidepoint(pos) or not self.modal_rect.collidepoint(pos):
                self.close_guide()
                return "closed"
            for i, rect in enumerate(self.item_rects):
                if rect.collidepoint(pos):
                    self.select_page(i)
                    return None
            if self.checkbox_hit.collidepoint(pos):
                self.toggle_dont_show_again()
                return None
            if self.prev_rect.collidepoint(pos):
                self.prev_page()
                return None
            if self.next_rect.collidepoint(pos):
                if self.next_page():
                    return "closed"
                return None
        return None

    def _text(self, surface, text, size, center=None, topleft=None, midleft=None, topright=None, color=None):
        surf = self.fonts[size].render(text, True, C("text") if color is None else color)
        if center is not None:
            rect = surf.get_rect(center=center)
        elif midleft is not None:
            rect = surf.get_rect(midleft=midleft)
        elif topright is not None:
            rect = surf.get_rect(topright=topright)
        else:
            rect = surf.get_rect(topleft=topleft)
        surface.blit(surf, rect)
        return rect

    def _draw_leaf_badge(self, surface, center):
        cx, cy = center
        pygame.draw.circle(surface, C("surface"), (cx, cy), 15)
        pygame.draw.circle(surface, C("logo_ring"), (cx, cy), 15, 2)
        pygame.draw.ellipse(surface, C("logo_leaf"), (cx - 5, cy - 10, 10, 17))
        pygame.draw.line(surface, C("text"), (cx, cy - 3), (cx, cy + 10), 1)

    def _draw_mode_icon(self, surface, kind, center):
        cx, cy = center
        if kind == "game":
            # 盾/旗モチーフ
            pygame.draw.circle(surface, C("button_hover"), (cx, cy), 12)
            pygame.draw.circle(surface, C("accent"), (cx, cy), 12, 1)
            pts = [(cx, cy - 7), (cx + 6, cy - 4), (cx + 5, cy + 2), (cx, cy + 7), (cx - 5, cy + 2), (cx - 6, cy - 4)]
            pygame.draw.polygon(surface, C("accent_bright"), pts)
        else:
            # 虫眼鏡モチーフ
            pygame.draw.circle(surface, C("button_hover"), (cx, cy), 12)
            pygame.draw.circle(surface, C("herb"), (cx, cy), 12, 1)
            pygame.draw.circle(surface, C("herb"), (cx - 2, cy - 2), 5, 2)
            pygame.draw.line(surface, C("herb"), (cx + 2, cy + 2), (cx + 6, cy + 6), 2)

    def _draw_keycap(self, surface, label, x, y, height=24):
        font = self.fonts[12]
        tw = font.size(label)[0]
        w = max(24, tw + 14)
        shadow = pygame.Rect(x, y + 2, w, height)
        cap = pygame.Rect(x, y, w, height)
        pygame.draw.rect(surface, C("surface_edge"), shadow, border_radius=5)
        pygame.draw.rect(surface, C("button"), cap, border_radius=5)
        pygame.draw.rect(surface, C("accent"), cap, 1, border_radius=5)
        self._text(surface, label, 12, center=cap.center, color=C("text"))
        return w

    def _draw_mode_compare(self, surface, x, y, usable_w, card_h, modes):
        gap = 12
        card_w = (usable_w - gap) // 2
        pt_font = self.fonts[12]
        for i, mode in enumerate(modes):
            rect = pygame.Rect(x + i * (card_w + gap), y, card_w, card_h)
            kind = mode.get("kind", "game")
            accent_col = C("accent_bright") if kind == "game" else C("herb")
            pygame.draw.rect(surface, C("surface"), rect, border_radius=10)
            pygame.draw.rect(surface, accent_col, rect, 2, border_radius=10)
            # 上部見出し行
            self._draw_mode_icon(surface, kind, (rect.x + 22, rect.y + 22))
            self._text(surface, str(mode.get("title", "")), 15, midleft=(rect.x + 40, rect.y + 18), color=accent_col)
            tag = str(mode.get("tag", ""))
            if tag:
                self._text(surface, tag, 11, midleft=(rect.x + 40, rect.y + 36), color=C("muted"))
            pygame.draw.line(surface, C("surface_edge"), (rect.x + 12, rect.y + 49), (rect.right - 12, rect.y + 49), 1)
            py = rect.y + 56
            for pt in mode.get("points", [])[:2]:
                wrapped = wrap_text(str(pt), pt_font, card_w - 30)
                pygame.draw.circle(surface, accent_col, (rect.x + 16, py + pt_font.get_linesize() // 2), 3)
                for line in wrapped[:2]:
                    surface.blit(pt_font.render(line, True, C("text")), (rect.x + 24, py))
                    py += pt_font.get_linesize() + 1
                py += 3

    def _draw_skill_cards(self, surface, x, y, usable_w, card_h, skills):
        n = len(skills)
        gap = 10
        card_w = (usable_w - gap * (n - 1)) // n
        desc_font = self.fonts[11]
        for i, sk in enumerate(skills):
            rect = pygame.Rect(x + i * (card_w + gap), y, card_w, card_h)
            pygame.draw.rect(surface, C("surface"), rect, border_radius=10)
            pygame.draw.rect(surface, C("surface_edge"), rect, 1, border_radius=10)
            # 左上: 4:3 スキルアート (skill_art.draw_skill_art)
            art_box = pygame.Rect(rect.x + 8, rect.y + 8, 68, 51)
            draw_skill_art(surface, art_box, str(sk.get("id", "food")))
            # 右上: スキル名 + キー + MPコスト
            tx = art_box.right + 8
            self._text(surface, str(sk.get("name", "")), 13, topleft=(tx, rect.y + 9), color=C("text"))
            level = max(1, min(3, int(sk.get("cost_level", 2))))
            self._text(surface, f"MP {sk.get('cost', 0)}", 12, topleft=(tx, rect.y + 29), color=C(f"cost_{level}"))
            key_str = str(sk.get("key", ""))
            if key_str:
                self._draw_keycap(surface, key_str, tx + 52, rect.y + 26, height=20)
            # 下部: 短い説明
            pygame.draw.line(surface, C("surface_edge"), (rect.x + 8, art_box.bottom + 7), (rect.right - 8, art_box.bottom + 7), 1)
            sy = art_box.bottom + 13
            for line in wrap_text(str(sk.get("summary", "")), desc_font, card_w - 16)[:3]:
                surface.blit(desc_font.render(line, True, C("card_text")), (rect.x + 8, sy))
                sy += desc_font.get_linesize() + 1

    def _draw_gene_sprites(self, surface, x, y, usable_w, card_h, sprites):
        n = len(sprites)
        gap = 10
        card_w = (usable_w - gap * (n - 1)) // n
        for i, sp in enumerate(sprites):
            rect = pygame.Rect(x + i * (card_w + gap), y, card_w, card_h)
            pygame.draw.rect(surface, C("surface"), rect, border_radius=10)
            pygame.draw.rect(surface, C("surface_edge"), rect, 1, border_radius=10)
            # ドット絵プレビュー枠
            box = pygame.Rect(rect.x + 10, rect.y + 8, 52, 52)
            pygame.draw.rect(surface, C("image_bg"), box, border_radius=8)
            pygame.draw.rect(surface, C("image_edge"), box, 1, border_radius=8)
            spr = self._get_gene_sprite(sp, scale=3)
            surface.blit(spr, spr.get_rect(center=box.center))
            # 右側: 見出し + 効果
            tx = box.right + 10
            self._text(surface, str(sp.get("title", "")), 13, topleft=(tx, rect.y + 13), color=C("accent_bright"))
            effect = str(sp.get("effect") or "")
            if effect:
                self._text(surface, effect, 11, topleft=(tx, rect.y + 36), color=C("muted"))
            # 下部: 見た目の特徴ラベルバー
            bar = pygame.Rect(rect.x + 10, box.bottom + 8, rect.width - 20, 24)
            pygame.draw.rect(surface, C("card_idle"), bar, border_radius=6)
            self._text(surface, str(sp.get("desc", "")), 11, center=bar.center, color=C("card_text"))

    def _draw_keycap_grid(self, surface, x, y, usable_w, controls, row_h, gap):
        col_gap = 12
        card_w = (usable_w - col_gap) // 2
        for idx, item in enumerate(controls):
            col = idx % 2
            row = idx // 2
            rect = pygame.Rect(x + col * (card_w + col_gap), y + row * (row_h + gap), card_w, row_h)
            pygame.draw.rect(surface, C("surface"), rect, border_radius=10)
            pygame.draw.rect(surface, C("surface_edge"), rect, 1, border_radius=10)
            # 上段: キーキャップ群
            kx = rect.x + 10
            ky = rect.y + 9
            for k in item.get("keys", []):
                kx += self._draw_keycap(surface, str(k), kx, ky, height=22) + 4
            alt = item.get("alt")
            if alt:
                self._text(surface, "/", 12, midleft=(kx + 1, ky + 11), color=C("muted"))
                kx += 11
                self._draw_keycap(surface, str(alt), kx, ky, height=22)
            # 下段: 操作名 + 補足説明
            title_rect = self._text(surface, str(item.get("title", "")), 13, topleft=(rect.x + 12, rect.y + 39), color=C("accent_bright"))
            desc = str(item.get("desc", ""))
            if desc:
                self._text(surface, desc, 11, midleft=(title_rect.right + 8, title_rect.centery), color=C("muted"))

    def draw(self, surface):
        # 半透明の暗幕
        overlay = pygame.Surface(SIZE, pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 155))
        surface.blit(overlay, (0, 0))

        # モーダル本体
        pygame.draw.rect(surface, C("popup"), self.modal_rect, border_radius=16)
        pygame.draw.rect(surface, C("accent"), self.modal_rect, 2, border_radius=16)

        # ヘッダー
        self._draw_leaf_badge(surface, (self.modal_rect.x + 34, self.modal_rect.y + 27))
        self._text(surface, self.guide_title, 22, midleft=(self.modal_rect.x + 58, self.modal_rect.y + 27))
        close_hover = self.close_rect.collidepoint(self.mouse)
        pygame.draw.rect(surface, C("button_hover") if close_hover else C("button"), self.close_rect, border_radius=8)
        pygame.draw.rect(surface, C("accent") if close_hover else C("button_edge"), self.close_rect, 1, border_radius=8)
        cx, cy = self.close_rect.center
        pygame.draw.line(surface, C("text"), (cx - 6, cy - 6), (cx + 6, cy + 6), 2)
        pygame.draw.line(surface, C("text"), (cx + 6, cy - 6), (cx - 6, cy + 6), 2)

        pygame.draw.line(
            surface,
            C("surface_edge"),
            (self.modal_rect.x + 18, self.header_bottom),
            (self.modal_rect.right - 18, self.header_bottom),
            1,
        )

        # 左サイドバー (項目一覧)
        for i, (page, rect) in enumerate(zip(self.pages, self.item_rects)):
            selected = i == self.index
            hovered = rect.collidepoint(self.mouse)
            fill = C("button_hover") if selected else (C("card_hover") if hovered else C("button"))
            edge = C("accent") if (selected or hovered) else C("button_edge")
            pygame.draw.rect(surface, fill, rect, border_radius=10)
            pygame.draw.rect(surface, edge, rect, 2 if selected else 1, border_radius=10)
            badge_center = (rect.x + 22, rect.centery)
            pygame.draw.circle(surface, C("accent") if selected else C("surface"), badge_center, 11)
            pygame.draw.circle(surface, C("accent") if selected else C("button_edge"), badge_center, 11, 1)
            self._text(
                surface,
                str(i + 1),
                13,
                center=badge_center,
                color=C("popup") if selected else C("muted"),
            )
            self._text(surface, page["title"], 16, midleft=(rect.x + 42, rect.centery))

        # 縦の区切り線
        pygame.draw.line(
            surface,
            C("surface_edge"),
            (self.divider_x, self.header_bottom + 14),
            (self.divider_x, self.footer_top - 14),
            1,
        )

        # 右メインエリア (見出し + サブタイトル)
        page = self.pages[self.index]
        self._text(surface, page["title"], 22, topleft=(self.main_x, self.header_bottom + 8), color=C("accent_bright"))
        if page["subtitle"]:
            self._text(surface, page["subtitle"], 13, topleft=(self.main_x, self.header_bottom + 35), color=C("muted"))

        # 右メインエリアのコンテンツ (クリッピング＋必要時スクロール)
        old_clip = surface.get_clip()
        surface.set_clip(self.content_rect)
        base_x = self.content_rect.x
        base_y = self.content_rect.y - self.scroll
        usable_w = self.content_rect.width - 10
        body_font = self.fonts[13]
        head_font = self.fonts[14]
        point_font = self.fonts[13]
        tip_font = self.fonts[12]

        for block in self._blocks:
            kind = block[0]
            if kind == "image":
                _, iy, img_surf = block
                ir = img_surf.get_rect(midtop=(base_x + usable_w // 2, base_y + iy))
                surface.blit(img_surf, ir)
                pygame.draw.rect(surface, C("image_edge"), ir, 2, border_radius=10)
            elif kind == "body":
                _, by, lines, lh = block
                for idx, line in enumerate(lines):
                    ly = base_y + by + idx * lh
                    if ly + lh >= self.content_rect.top and ly <= self.content_rect.bottom:
                        surface.blit(body_font.render(line, True, C("text")), (base_x, ly))
            elif kind == "mode_compare":
                _, my, card_h, modes = block
                self._draw_mode_compare(surface, base_x, base_y + my, usable_w, card_h, modes)
            elif kind == "skill_cards":
                _, sy, card_h, skills = block
                self._draw_skill_cards(surface, base_x, base_y + sy, usable_w, card_h, skills)
            elif kind == "gene_sprites":
                _, gy, card_h, sprites = block
                self._draw_gene_sprites(surface, base_x, base_y + gy, usable_w, card_h, sprites)
            elif kind == "keycap_grid":
                _, ky, _, controls, row_h, gap = block
                self._draw_keycap_grid(surface, base_x, base_y + ky, usable_w, controls, row_h, gap)
            elif kind == "tip":
                _, ty, tip_h, tip_lines, tip_lh = block
                tr = pygame.Rect(base_x, base_y + ty, usable_w, tip_h)
                pygame.draw.rect(surface, C("surface"), tr, border_radius=8)
                pygame.draw.rect(surface, C("surface_edge"), tr, 1, border_radius=8)
                for idx, line in enumerate(tip_lines):
                    surface.blit(tip_font.render(line, True, C("muted")), (tr.x + 12, tr.y + 6 + idx * tip_lh))
            elif kind == "section":
                _, sy, card_h, heading, point_rows = block
                card_rect = pygame.Rect(base_x, base_y + sy, usable_w, card_h)
                if card_rect.bottom < self.content_rect.top or card_rect.top > self.content_rect.bottom:
                    continue
                pygame.draw.rect(surface, C("surface"), card_rect, border_radius=10)
                pygame.draw.rect(surface, C("surface_edge"), card_rect, 1, border_radius=10)
                if heading:
                    surface.blit(head_font.render(heading, True, C("accent_bright")), (card_rect.x + 12, card_rect.y + 8))
                for py, wrapped, pt_lh in point_rows:
                    dot_y = card_rect.y + py + point_font.get_linesize() // 2
                    pygame.draw.circle(surface, C("accent"), (card_rect.x + 18, dot_y), 3)
                    for idx, line in enumerate(wrapped):
                        surface.blit(point_font.render(line, True, C("text")), (card_rect.x + 28, card_rect.y + py + idx * pt_lh))
        surface.set_clip(old_clip)

        # スクロールが必要な場合のみスクロールバー表示
        if self.max_scroll > 0:
            rail = pygame.Rect(self.content_rect.right - 6, self.content_rect.top, 4, self.content_rect.height)
            pygame.draw.rect(surface, C("surface_edge"), rail, border_radius=2)
            total_h = self.content_rect.height + self.max_scroll
            thumb_h = max(24, int(rail.height * self.content_rect.height / total_h))
            thumb_y = rail.y + int((rail.height - thumb_h) * self.scroll / self.max_scroll)
            pygame.draw.rect(surface, C("accent"), (rail.x, thumb_y, 4, thumb_h), border_radius=2)

        # フッター区切り線
        pygame.draw.line(
            surface,
            C("surface_edge"),
            (self.modal_rect.x + 18, self.footer_top),
            (self.modal_rect.right - 18, self.footer_top),
            1,
        )

        # フッター左側: チェックボックス「次回から起動時に表示しない」
        cb_hover = self.checkbox_hit.collidepoint(self.mouse)
        checked = self.dont_show_again
        pygame.draw.rect(surface, C("button_hover") if checked else C("input"), self.checkbox_box, border_radius=4)
        pygame.draw.rect(
            surface,
            C("accent") if (checked or cb_hover) else C("button_edge"),
            self.checkbox_box,
            2 if (checked or cb_hover) else 1,
            border_radius=4,
        )
        if checked:
            bx, by = self.checkbox_box.topleft
            pygame.draw.lines(
                surface,
                C("accent_bright"),
                False,
                [(bx + 4, by + 10), (bx + 8, by + 15), (bx + 16, by + 5)],
                2,
            )
        self._text(
            surface,
            "次回から起動時に表示しない",
            14,
            midleft=(self.checkbox_box.right + 10, self.checkbox_box.centery),
            color=C("text") if cb_hover else C("muted"),
        )

        # フッター右側: 前へ / ページ番号 / 次へ(最終ページは「はじめる」)
        can_prev = self.index > 0
        prev_hover = can_prev and self.prev_rect.collidepoint(self.mouse)
        if not can_prev:
            p_fill, p_edge, p_ink = C("disabled_fill"), C("disabled_edge"), C("disabled_text")
        else:
            p_fill = C("button_hover") if prev_hover else C("button")
            p_edge = C("accent") if prev_hover else C("button_edge")
            p_ink = C("text")
        pygame.draw.rect(surface, p_fill, self.prev_rect, border_radius=8)
        pygame.draw.rect(surface, p_edge, self.prev_rect, 1, border_radius=8)
        self._text(surface, "◀ 前へ", 15, center=self.prev_rect.center, color=p_ink)

        self._text(surface, f"{self.index + 1} / {len(self.pages)}", 15, center=self.page_num_center, color=C("muted"))

        is_last = self.index == len(self.pages) - 1
        next_hover = self.next_rect.collidepoint(self.mouse)
        n_fill = C("button_hover") if (next_hover or is_last) else C("button")
        n_edge = C("accent") if (next_hover or is_last) else C("button_edge")
        pygame.draw.rect(surface, n_fill, self.next_rect, border_radius=8)
        pygame.draw.rect(surface, n_edge, self.next_rect, 2 if is_last else 1, border_radius=8)
        self._text(surface, "はじめる" if is_last else "次へ ▶", 15, center=self.next_rect.center)
