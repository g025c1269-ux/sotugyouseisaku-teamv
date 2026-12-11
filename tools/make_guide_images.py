"""実ゲームの描画 (PixelRenderer / StageEvents / GamePanel / NavigatorPanel) を使って
起動時「使いかたガイド」用のスクリーンショット PNG (assets/guide/*.png) をオフスクリーン生成する。

使い方:
    python tools/make_guide_images.py
"""
import os
from pathlib import Path
import sys

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.setdefault("MPLBACKEND", "Agg")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np
import pygame

import config
import main
import stage_select
import stage_setup
import theme
from game_panel import GamePanel, load_hints
from meteor import StageEvents
from navigator_panel import NavigatorPanel
from pixel_art import PixelRenderer
from skills import GameState
from title_screen import _font
from world import World

OUT_DIR = ROOT / "assets" / "guide"
BANNER_SIZE = (600, 185)


def _draw_badge(surface, font, text, pos):
    surf = font.render(text, True, (248, 252, 244))
    pad_x, pad_y = 9, 4
    rect = pygame.Rect(pos[0], pos[1], surf.get_width() + pad_x * 2, surf.get_height() + pad_y * 2)
    pill = pygame.Surface(rect.size, pygame.SRCALPHA)
    pygame.draw.rect(pill, (12, 24, 18, 200), pill.get_rect(), border_radius=6)
    pygame.draw.rect(pill, (152, 197, 123, 210), pill.get_rect(), 1, border_radius=6)
    surface.blit(pill, rect.topleft)
    surface.blit(surf, (rect.x + pad_x, rect.y + pad_y))


def _find_dense_org(world, prefer_species=None, prefer_zone=None):
    """周囲に仲間や他種が多く見栄えのする個体を探す。"""
    best, best_score = None, -1
    margin = 16
    for org in world.organisms:
        if not org.alive:
            continue
        if prefer_species and org.org_type != prefer_species:
            continue
        if not (margin < org.x < config.GRID_SIZE - margin and margin < org.y < config.GRID_SIZE - margin):
            continue
        zone = world.get_zone(org.x, org.y)
        if zone == "sea":
            continue
        if prefer_zone and zone != prefer_zone:
            continue
        nearby_h = 0
        nearby_c = 0
        for other in world.organisms:
            if not other.alive:
                continue
            if abs(other.x - org.x) <= 7 and abs(other.y - org.y) <= 7:
                if other.org_type == "herbivore":
                    nearby_h += 1
                else:
                    nearby_c += 1
        score = nearby_h + nearby_c * 3 + (10 if (nearby_h >= 2 and nearby_c >= 1) else 0)
        if score > best_score:
            best, best_score = org, score
    return best or (world.organisms[0] if world.organisms else None)


def _crop_center(src, center, size):
    w, h = size
    sw, sh = src.get_size()
    x = max(0, min(sw - w, int(center[0] - w // 2)))
    y = max(0, min(sh - h, int(center[1] - h // 2)))
    return src.subsurface(pygame.Rect(x, y, w, h)).copy()


def make_intro_banner(small_font, badge_font):
    """ページ1: 桜舞う春の島全体(左) ＋ ズームしたドット絵風景(右)。"""
    np.random.seed(2025)
    world = World()
    world.generation = 2  # 春 (桜の季節)
    world.update_temperature()
    for _ in range(12):
        world.step()

    # 左: 俯瞰 (桜エフェクト ON)
    renderer = PixelRenderer(pygame, world, small_font)
    renderer.show_season_fx = True
    full = pygame.Surface((main.GRID_PANEL_SIZE, main.GRID_PANEL_SIZE))
    for _ in range(25):  # 桜の花びらを画面全体に散らす
        full.fill((13, 17, 23))
        renderer.draw(full, world, None)
    # 島マップ全体 (640x640) を横長に綺麗にトリミング・縮小
    overview_crop = full.subsurface(pygame.Rect(16, 108, 608, 378))
    left = pygame.transform.smoothscale(overview_crop, (298, BANNER_SIZE[1]))

    # 右: ズーム 32 で草原の生き物と木の実がはっきり見える風景
    focus = _find_dense_org(world, prefer_zone="grassland")
    renderer.set_zoom(32)
    if focus is not None:
        renderer.center_on_org(focus)
    zoom_surf = pygame.Surface((main.GRID_PANEL_SIZE, main.GRID_PANEL_SIZE))
    for _ in range(8):
        zoom_surf.fill((13, 17, 23))
        renderer.draw(zoom_surf, world, None)
    right = _crop_center(zoom_surf, (320, 320), (298, BANNER_SIZE[1]))

    banner = pygame.Surface(BANNER_SIZE)
    banner.fill((28, 42, 32))
    banner.blit(left, (0, 0))
    banner.blit(right, (302, 0))
    pygame.draw.rect(banner, (235, 245, 226), pygame.Rect(298, 0, 4, BANNER_SIZE[1]))
    _draw_badge(banner, badge_font, "島全体（春の俯瞰）", (10, BANNER_SIZE[1] - 32))
    _draw_badge(banner, badge_font, "ズーム観察（ドット絵）", (312, BANNER_SIZE[1] - 32))
    return banner


def make_game_mode_banner(font, big_font, small_font, badge_font):
    """ページ2: 隕石ステージの赤い予告円が出た盤面(左) ＋ MP・スキルカード右パネル(右)。"""
    theme.set_theme("meadow")
    stages = stage_select.load_stages()
    meteor_stage = next((s for s in stages if s["id"] == "meteor"), stages[0])
    try:
        world = stage_setup.build_world(meteor_stage)
        world.generation = 2  # generation 3 の隕石を予告表示するタイミング
        world.update_temperature()
        stage_events = StageEvents(meteor_stage)
        stage_events.on_generation_start(world, world.generation)

        renderer = PixelRenderer(pygame, world, small_font)
        renderer.show_season_fx = False

        # フルゲーム画面 (1040x640) を描画
        full = pygame.Surface((main.WINDOW_WIDTH, main.WINDOW_HEIGHT))
        full.fill(main.BG_COLOR)
        renderer.draw(full, world, None)
        stage_events.draw(full, renderer, big_font, main.GRID_PANEL_SIZE, small_font)

        game = GameState(mp_start=meteor_stage.get("mp_start"))
        game.mp = 45.0  # 食料・補充・順応すべて使える見栄え
        nav_leaf = NavigatorPanel((main.GRID_PANEL_SIZE, 0, main.INFO_PANEL_WIDTH, main.WINDOW_HEIGHT))
        panel = GamePanel(
            pygame.Rect(main.GRID_PANEL_SIZE, 0, main.INFO_PANEL_WIDTH, main.WINDOW_HEIGHT),
            game.skills,
            game.rules,
            load_hints(),
            (font, big_font, small_font),
            nav_leaf,
            lambda x, y, w: main._draw_speed_buttons(full, pygame, small_font, x, y, w, "medium", themed=True),
        )
        panel.draw(
            full,
            world,
            meteor_stage,
            game,
            int(meteor_stage.get("clear_generations", 24)),
            False,
            "medium",
            None,
            None,
            event_state=stage_events.hint_state(),
        )

        # 左: 隕石予告円の中心付近をトリミング (300x185)
        warn_center = (320, 320)
        if getattr(stage_events, "pending", None):
            px, py = next(iter(stage_events.pending.values()))
            warn_center = (int(py * renderer.zoom - renderer.off_x), int(px * renderer.zoom - renderer.off_y))
        map_area = full.subsurface(pygame.Rect(0, 0, main.GRID_PANEL_SIZE, main.GRID_PANEL_SIZE))
        # 予告円全体と周囲の地形が見えるサイズで切り出して縮小
        crop_w, crop_h = 400, 246
        cx = max(crop_w // 2, min(main.GRID_PANEL_SIZE - crop_w // 2, warn_center[0]))
        cy = max(crop_h // 2, min(main.GRID_PANEL_SIZE - crop_h // 2, warn_center[1]))
        left_raw = map_area.subsurface(pygame.Rect(cx - crop_w // 2, cy - crop_h // 2, crop_w, crop_h))
        left = pygame.transform.smoothscale(left_raw, (300, BANNER_SIZE[1]))

        # 右: GamePanel の上部 (ステージ名・MPゲージ・スキルカード3枚) を綺麗に収める
        panel_top = full.subsurface(pygame.Rect(main.GRID_PANEL_SIZE, 0, main.INFO_PANEL_WIDTH, 250))
        right = pygame.transform.smoothscale(panel_top, (296, BANNER_SIZE[1]))

        banner = pygame.Surface(BANNER_SIZE)
        banner.fill((28, 42, 32))
        banner.blit(left, (0, 0))
        banner.blit(right, (304, 0))
        pygame.draw.rect(banner, (150, 188, 110), pygame.Rect(300, 0, 4, BANNER_SIZE[1]))
        _draw_badge(banner, badge_font, "イベント予告（隕石）", (10, BANNER_SIZE[1] - 32))
        return banner
    finally:
        stage_setup.restore()


def make_observe_mode_banner(small_font, badge_font):
    """ページ3: 個体選択ズーム盤面(左) ＋ リーフの観察メモ(右)。"""
    np.random.seed(777)
    world = World()
    world.generation = 1
    world.update_temperature()
    for _ in range(18):
        world.step()

    selected = _find_dense_org(world, prefer_species="herbivore")
    renderer = PixelRenderer(pygame, world, small_font)
    renderer.show_season_fx = False
    renderer.set_zoom(32)
    if selected is not None:
        renderer.center_on_org(selected)

    map_surf = pygame.Surface((main.GRID_PANEL_SIZE, main.GRID_PANEL_SIZE))
    map_surf.fill(main.BG_COLOR)
    renderer.draw(map_surf, world, selected)
    left = _crop_center(map_surf, (320, 320), (300, BANNER_SIZE[1]))

    # 右: NavigatorPanel の「リーフの観察メモ」カード表示 (1年目の総括データを入れてリアルに描画)
    nav_surface = pygame.Surface((main.WINDOW_WIDTH, main.WINDOW_HEIGHT))
    nav = NavigatorPanel((main.GRID_PANEL_SIZE, 0, main.INFO_PANEL_WIDTH, main.WINDOW_HEIGHT), ai_enabled=False)
    nav.open = True
    herb_cnt = sum(1 for o in world.organisms if o.alive and o.org_type == "herbivore")
    carn_cnt = sum(1 for o in world.organisms if o.alive and o.org_type == "carnivore")
    nav.annual.entries[1] = {
        "status": "fallback",
        "context": {"year": 1, "partial": False},
        "population_reports": {
            "herbivore": {
                "count": herb_cnt,
                "annual_caption": f"960→{herb_cnt}匹 ({herb_cnt - 960:+d})",
                "text": "草食たちは季節を越えて生き残り、山適応が高めの仲間が増えてきたよ！次の1年も群れの変化を見守ろう。",
            },
            "carnivore": {
                "count": carn_cnt,
                "annual_caption": f"150→{carn_cnt}匹 ({carn_cnt - 150:+d})",
                "text": "肉食組は数を保っているね。平均の速度が少し上がってきたよ！",
            },
        },
    }
    nav.draw(nav_surface, selected, world)
    nav_crop = nav_surface.subsurface(pygame.Rect(main.GRID_PANEL_SIZE, 0, main.INFO_PANEL_WIDTH, 250))
    right = pygame.transform.smoothscale(nav_crop, (296, BANNER_SIZE[1]))

    banner = pygame.Surface(BANNER_SIZE)
    banner.fill((12, 29, 23))
    banner.blit(left, (0, 0))
    banner.blit(right, (304, 0))
    pygame.draw.rect(banner, (53, 87, 66), pygame.Rect(300, 0, 4, BANNER_SIZE[1]))
    _draw_badge(banner, badge_font, "クリックで個体を観察", (10, BANNER_SIZE[1] - 32))
    return banner


def generate_all(out_dir=OUT_DIR):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    pygame.init()
    try:
        pygame.display.set_mode((main.WINDOW_WIDTH, main.WINDOW_HEIGHT))
        font, big_font, small_font = main._load_fonts(pygame)
        badge_font = _font(13)

        outputs = {
            "intro.png": make_intro_banner(small_font, badge_font),
            "game_mode.png": make_game_mode_banner(font, big_font, small_font, badge_font),
            "observe_mode.png": make_observe_mode_banner(small_font, badge_font),
        }
        paths = []
        for name, surf in outputs.items():
            path = out_dir / name
            pygame.image.save(surf, str(path))
            paths.append(path)
            print(f"生成しました: {path} ({surf.get_width()}x{surf.get_height()})")
        return paths
    finally:
        pygame.quit()


if __name__ == "__main__":
    generate_all()
