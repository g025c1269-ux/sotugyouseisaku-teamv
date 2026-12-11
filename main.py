# =============================================
# main.py — 可視化・メイン実行ファイル
# python main.py で実行する
#
# リアルタイム可視化はpygameで描画する (headlessモードはmatplotlibのまま)
# =============================================

import copy
import os
import random

import app_paths
import display_manager
display_manager.enable_dpi_awareness()  # GUI / pygame 初期化より前に Windows の高DPI対応を有効化

import numpy as np
import matplotlib
matplotlib.use("Agg")  # グラフは画像保存のみで画面表示しないため、frozen 環境でも GUI バックエンド不要にする
import matplotlib.pyplot as plt
import japanize_matplotlib
import config
from world import World
from pixel_art import PixelRenderer, CELL, ZOOM_LEVELS
from season_effects import season_label


# =============================================
# pygame表示まわりの定数
# =============================================
GRID_PANEL_SIZE  = config.GRID_SIZE * CELL   # 左側 グリッド描画パネルの一辺(px) 8px x 80マス = 640
INFO_PANEL_WIDTH = 400   # 右側 情報パネルの幅(px)
WINDOW_HEIGHT    = GRID_PANEL_SIZE
WINDOW_WIDTH     = GRID_PANEL_SIZE + INFO_PANEL_WIDTH

BG_COLOR   = (13, 17, 23)
PANEL_BG   = (22, 27, 34)
TEXT_COLOR = (224, 224, 224)

TERRAIN_COLORS = {
    "grassland": (0x7e, 0xc8, 0x50),
    "desert":    (0xe8, 0xc9, 0x7a),
    "mountain":  (0x8b, 0x5e, 0x3c),
    "river":     (0x4a, 0x9e, 0xff),
    "sea":       (0x14, 0x3c, 0x8c),
}

# 地形のノイズ・波紋テクスチャに使う色
NOISE_COLORS = {
    "grassland": (0x5a, 0xa8, 0x38),
    "desert":    (0xf5, 0xe0, 0xa8),
    "mountain":  (0x5c, 0x3c, 0x24),
    "river":     (0x8c, 0xc8, 0xff),
}

HERB_LIGHT, HERB_DARK = (144, 202, 249), (13, 71, 161)
CARN_LIGHT, CARN_DARK = (239, 154, 154), (183, 28, 28)

TRAIT_FIELDS = [
    ("温度適性", "cold_resistance"),
    ("速度",   "speed"),
    ("代謝",   "metabolism"),
    ("山耐性", "mountain_tolerance"),
    ("川耐性", "river_tolerance"),
    ("免疫",   "immunity"),
]

ZONE_NAMES_JA = {"grassland": "草原", "desert": "砂漠", "mountain": "山", "river": "川", "sea": "海"}

# 速度ボタン (低速/中速/高速): (内部名, 表示名, 1秒あたりのステップ数)
SPEED_LEVELS = [("low", "低速", 5.0), ("medium", "中速", 10.0), ("high", "高速", 15.0)]
SPEED_SPS = {key: sps for key, _, sps in SPEED_LEVELS}
DEFAULT_SPEED_LEVEL = "medium"
MAX_STEPS_PER_FRAME = 25   # 1フレームで進めるステップ数の上限 (処理落ち後にまとめて進みすぎないため)


def _lerp_color(c1, c2, t):
    t = max(0.0, min(1.0, t))
    return tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3))


# --------------------------------------------------
# ゾーン境界を数マス分グラデーションでなじませた色を求める
# --------------------------------------------------
def _blended_zone_color(world, x, y, blend_radius=3):
    zone_here = world.get_zone(x, y)
    result = list(TERRAIN_COLORS[zone_here])
    grid = config.GRID_SIZE
    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        for d in range(1, blend_radius + 1):
            nx, ny = x + dx * d, y + dy * d
            if not (0 <= nx < grid and 0 <= ny < grid):
                break
            nz = world.get_zone(nx, ny)
            if nz != zone_here:
                weight = (blend_radius - d + 1) / (blend_radius + 1) * 0.5
                ncolor = TERRAIN_COLORS[nz]
                result = [result[i] + (ncolor[i] - result[i]) * weight for i in range(3)]
                break
    return tuple(int(round(c)) for c in result)


# --------------------------------------------------
# 地形の背景サーフェスを作る (毎フレーム作り直さず1回だけ生成する)
# ゾーンの色分け+境界のグラデーション+ノイズ/波紋テクスチャに加えて、
# ゾーン境界の薄い線と地形名ラベルも焼き込む
# --------------------------------------------------
def _build_terrain_surface(pygame, world, label_font):
    surface = pygame.Surface((GRID_PANEL_SIZE, GRID_PANEL_SIZE))
    cell = GRID_PANEL_SIZE / config.GRID_SIZE
    rng = random.Random(20240607)  # シミュレーション本体のnp.randomとは独立させる

    for x in range(config.GRID_SIZE):
        for y in range(config.GRID_SIZE):
            zone = world.get_zone(x, y)
            color = _blended_zone_color(world, x, y)
            rect = (int(y * cell), int(x * cell), int(cell) + 1, int(cell) + 1)
            surface.fill(color, rect)

            noise_color = NOISE_COLORS[zone]
            if zone == "river":
                wave_y = int(x * cell + cell * rng.uniform(0.3, 0.7))
                wave_x0 = int(y * cell + cell * 0.15)
                wave_x1 = int(y * cell + cell * 0.85)
                pygame.draw.line(surface, noise_color, (wave_x0, wave_y), (wave_x1, wave_y), 1)
            else:
                margin = 1 if cell > 2 else cell / 2
                for _ in range(rng.randint(1, 2)):
                    px = int(y * cell + rng.uniform(margin, cell - margin))
                    py = int(x * cell + rng.uniform(margin, cell - margin))
                    surface.set_at((px, py), noise_color)

    overlay = pygame.Surface((GRID_PANEL_SIZE, GRID_PANEL_SIZE), pygame.SRCALPHA)
    band = GRID_PANEL_SIZE / 5
    band_cells = config.GRID_SIZE // 5
    line_color = (255, 255, 255, 60)
    for i in range(1, 5):
        pos = int(i * band)
        pygame.draw.line(overlay, line_color, (pos, 0), (pos, GRID_PANEL_SIZE), 1)
        pygame.draw.line(overlay, line_color, (0, pos), (GRID_PANEL_SIZE, pos), 1)

    for rb in range(5):
        for cb in range(5):
            sample_x = min(rb * band_cells + band_cells // 2, config.GRID_SIZE - 1)
            sample_y = min(cb * band_cells + band_cells // 2, config.GRID_SIZE - 1)
            zone = world.get_zone(sample_x, sample_y)
            label = label_font.render(ZONE_NAMES_JA[zone], True, (255, 255, 255))
            label.set_alpha(110)
            cx = int((cb + 0.5) * band - label.get_width() / 2)
            cy = int((rb + 0.5) * band - label.get_height() / 2)
            overlay.blit(label, (cx, cy))

    surface.blit(overlay, (0, 0))
    return surface


# --------------------------------------------------
# クリック座標(px)に一番近い個体を探す (一定距離より遠ければNone)
# --------------------------------------------------
def _find_nearest_organism(world, mx, my, max_dist_px=16):
    cell = GRID_PANEL_SIZE / config.GRID_SIZE
    best = None
    best_d2 = max_dist_px * max_dist_px
    for o in world.organisms:
        px = o.y * cell + cell / 2
        py = o.x * cell + cell / 2
        d2 = (px - mx) ** 2 + (py - my) ** 2
        if d2 < best_d2:
            best_d2 = d2
            best = o
    return best


# --------------------------------------------------
# 左側: グリッド描画 (地形 + 食物 + 個体)
# --------------------------------------------------
def _draw_grid(screen, pygame, world, terrain_surface, selected_org=None):
    screen.blit(terrain_surface, (0, 0))
    cell = GRID_PANEL_SIZE / config.GRID_SIZE

    # 食物: 小さな緑の点
    for (fx, fy) in np.argwhere(world.food_grid):
        px = int(fy * cell + cell / 2)
        py = int(fx * cell + cell / 2)
        pygame.draw.circle(screen, (46, 204, 64), (px, py), 1)

    for o in world.organisms:
        px = int(o.y * cell + cell / 2)
        py = int(o.x * cell + cell / 2)
        if o.org_type == "herbivore":
            color = _lerp_color(HERB_LIGHT, HERB_DARK, o.genes["cold_resistance"])
            pygame.draw.circle(screen, color, (px, py), 3)
        else:
            color = _lerp_color(CARN_LIGHT, CARN_DARK, o.genes["cold_resistance"])
            s = 4
            points = [(px, py - s), (px - s, py + s), (px + s, py + s)]
            pygame.draw.polygon(screen, color, points)

    if selected_org is not None and selected_org.alive and selected_org in world.organisms:
        px = int(selected_org.y * cell + cell / 2)
        py = int(selected_org.x * cell + cell / 2)
        pygame.draw.circle(screen, (255, 255, 0), (px, py), 8, 2)

    pygame.draw.rect(screen, (60, 60, 60), (0, 0, GRID_PANEL_SIZE, GRID_PANEL_SIZE), 1)


# --------------------------------------------------
# 値0〜1のバーを1本描画する
# --------------------------------------------------
def _draw_bar(screen, pygame, font, x, y, width, height, value, label, color):
    label_surf = font.render(f"{label}: {value:.3f}", True, TEXT_COLOR)
    screen.blit(label_surf, (x, y))
    bar_y = y + label_surf.get_height() + 1
    pygame.draw.rect(screen, (50, 55, 62), (x, bar_y, width, height))
    fill_w = int(width * max(0.0, min(1.0, value)))
    if fill_w > 0:
        pygame.draw.rect(screen, color, (x, bar_y, fill_w, height))
    pygame.draw.rect(screen, (90, 95, 100), (x, bar_y, width, height), 1)
    return bar_y + height


# --------------------------------------------------
# 右側: 個体アイコンの凡例 (種類の色分けと食物の説明)
# --------------------------------------------------
def _draw_legend(screen, pygame, small_font, x, y, renderer):
    rows = [
        ("herbivore", "草食動物 (俯瞰では白い点)"),
        ("carnivore", "肉食動物 (俯瞰では赤い点)"),
        ("food",      "木の実 = 食物"),
    ]
    row_h = 18
    for kind, text in rows:
        screen.blit(renderer.icon(kind, 16), (x, y))
        label = small_font.render(text, True, TEXT_COLOR)
        screen.blit(label, (x + 22, y + (16 - label.get_height()) // 2))
        y += row_h
    y += 2
    for text in ("見た目 → 遺伝子 (ズームすると見える)",
                 "角・太い足=山耐性   水色の足・ひれ=川耐性",
                 "足の長さ=速度   体の大きさ=代謝",
                 "白くてもこもこ=寒い気候向き"):
        label = small_font.render(text, True, (150, 155, 160))
        screen.blit(label, (x, y))
        y += label.get_height()
    return y + 2


# --------------------------------------------------
# 左上: FPS・ズーム倍率・操作ヒント (重くなったときの切り分け用にFPSを常時表示)
# --------------------------------------------------
def _draw_view_hud(screen, pygame, small_font, renderer, clock, follow, explain_open=False, game_mode=False):
    parts = [f"FPS {clock.get_fps():.0f}", f"x{renderer.zoom // CELL}",
             f"ホイール:ズーム ドラッグ:移動 F:追跡{'中' if follow else ''}",
             f"V:食料{'表示' if renderer.show_food else '非表示'}"]
    if config.SEASONS_ENABLED:
        parts.append(f"E:エフェクト{'ON' if renderer.show_season_fx else 'OFF'}")
    if not game_mode:
        parts += [f"N:解説{'ON' if explain_open else 'OFF'}", "F5:セーブ"]
    text = " | ".join(parts)         # 区切りの「|」は、項目の間だけ (ゲームモードで末尾に余らない)
    surf = small_font.render(text, True, (255, 255, 255))
    shade = pygame.Surface((surf.get_width() + 8, surf.get_height() + 4), pygame.SRCALPHA)
    shade.fill((0, 0, 0, 150))
    screen.blit(shade, (6, 6))
    screen.blit(surf, (10, 8))


# --------------------------------------------------
# 右側: 速度ボタン (低速/中速/高速の3つを横並び。選択中は青く強調)
# 戻り値: (次の描画y座標, {速度名: クリック判定用Rect})
# --------------------------------------------------
def _draw_speed_buttons(screen, pygame, small_font, x, y, width, speed_level, themed=False):
    if themed:        # ゲームモード: 色は theme から読む (観察モードは今までの色)
        from theme import color as C
        on_fill, on_edge, on_text = C("gp_speed_on"), C("gp_speed_on_edge"), C("gp_speed_on_text")
        off_fill, off_edge, off_text, info_color = C("gp_button"), C("gp_button_edge"), C("gp_dim"), C("gp_info")
    else:
        on_fill, on_edge, on_text = (33, 150, 243), (100, 181, 246), (255, 255, 255)
        off_fill, off_edge, off_text, info_color = (50, 55, 62), (90, 95, 100), (170, 170, 170), (140, 140, 140)
    gap = 8
    btn_w = (width - gap * (len(SPEED_LEVELS) - 1)) // len(SPEED_LEVELS)
    btn_h = small_font.get_height() + 6
    rects = {}
    for i, (key, label, _) in enumerate(SPEED_LEVELS):
        rect = pygame.Rect(x + i * (btn_w + gap), y, btn_w, btn_h)
        rects[key] = rect
        selected = key == speed_level
        pygame.draw.rect(screen, on_fill if selected else off_fill, rect, border_radius=4)
        pygame.draw.rect(screen, on_edge if selected else off_edge, rect, 1, border_radius=4)
        text = small_font.render(label, True, on_text if selected else off_text)
        screen.blit(text, text.get_rect(center=rect.center))

    y += btn_h + 3
    speed_info = small_font.render(f"({SPEED_SPS[speed_level]:.1f} ステップ/秒)", True, info_color)
    screen.blit(speed_info, (x, y))
    y += speed_info.get_height() + 4
    return y, rects


# --------------------------------------------------
# 右側: 平均形質パネル (通常表示)
# --------------------------------------------------
def _draw_average_panel(screen, pygame, font, big_font, small_font, herbs, carns, x, y, bar_w):
    def avg(orgs, key):
        return float(np.mean([o.genes[key] for o in orgs])) if orgs else 0.0

    bar_h = 5

    section = font.render("草食動物の平均形質", True, (100, 181, 246))
    screen.blit(section, (x, y))
    y += section.get_height() + 2
    for label, key in TRAIT_FIELDS:
        y = _draw_bar(screen, pygame, small_font, x, y, bar_w, bar_h, avg(herbs, key), label, (66, 165, 245))

    y += 1
    section = font.render("肉食動物の平均形質", True, (239, 83, 80))
    screen.blit(section, (x, y))
    y += section.get_height() + 2
    for label, key in TRAIT_FIELDS:
        y = _draw_bar(screen, pygame, small_font, x, y, bar_w, bar_h, avg(carns, key), label, (239, 83, 80))


# --------------------------------------------------
# 右側: 選択した個体の詳細パネル
# --------------------------------------------------
def _draw_selected_panel(screen, pygame, font, big_font, small_font, world, x, y, bar_w, org, renderer):
    type_label = "草食動物" if org.org_type == "herbivore" else "肉食動物"
    color = (100, 181, 246) if org.org_type == "herbivore" else (239, 83, 80)

    title = big_font.render(f"個体の詳細: {type_label}", True, color)
    screen.blit(title, (x, y))
    y += title.get_height() + 6
    screen.blit(renderer.portrait(org, 64), (x + bar_w - 64, y))   # 実際の見た目の肖像

    zone = world.get_zone(org.x, org.y)
    is_infected = config.DISEASE_ENABLED and getattr(org, "infected", False)
    info_lines = [
        (f"エネルギー: {org.energy:.1f} / {org.max_energy:.1f}", TEXT_COLOR),
        (f"行動数: {org.age} / {config.MAX_AGE}", TEXT_COLOR),
        (f"現在のゾーン: {ZONE_NAMES_JA[zone]}", TEXT_COLOR),
        (f"座標: ({org.x}, {org.y})", TEXT_COLOR),
    ]
    if is_infected:
        ill_steps = getattr(org, "illness_steps", 0)
        stage = "発症" if ill_steps >= config.DISEASE_INCUBATION_STEPS else "潜伏"
        info_lines.append((f"状態: 感染中（{stage}）", (228, 130, 255)))
    line_gap = 1 if is_infected else 3
    for text, line_color in info_lines:
        surf = font.render(text, True, line_color)
        screen.blit(surf, (x, y))
        y += surf.get_height() + line_gap

    y += 3 if is_infected else 4
    bar_h = 6 if is_infected else 7
    for label, key in TRAIT_FIELDS:
        y = _draw_bar(screen, pygame, small_font, x, y, bar_w, bar_h, org.genes[key], label, color) + (0 if is_infected else 1)

    y += 3 if is_infected else 4
    hint = small_font.render("N:観察ナビ / Tab:個体詳細 / 空白クリック:平均表示", True, (140, 140, 140))
    screen.blit(hint, (x, y))


# --------------------------------------------------
# 右側: 世代・個体数・気温・モード・速度スライダー・凡例・形質パネル全体
# 戻り値: 速度ボタンのクリック判定用Rectの辞書 (画面座標)
# --------------------------------------------------
def _draw_info_panel(screen, pygame, font, big_font, small_font, world, paused, mode, speed_level, selected_org, renderer,
                     explain_rect=None, menu_rect=None):
    x0 = GRID_PANEL_SIZE
    pygame.draw.rect(screen, PANEL_BG, (x0, 0, INFO_PANEL_WIDTH, WINDOW_HEIGHT))

    herbs = [o for o in world.organisms if o.org_type == "herbivore"]
    carns = [o for o in world.organisms if o.org_type == "carnivore"]

    margin = 14
    x = x0 + margin
    y = 6
    bar_w = INFO_PANEL_WIDTH - margin * 2

    mode_text = f"モード: {'1世代ごと' if mode == 'per_gen' else '通常'} (Mで切替)"
    if paused:
        mode_text = "[一時停止中] " + mode_text

    if mode == "per_gen":
        controls_text = "→:次の世代   ←:前の世代   Space:一時停止   M:モード切替   Esc:終了"
    else:
        controls_text = "Space:一時停止   M:モード切替   Esc:終了"

    herb_infected = sum(1 for o in herbs if o.alive and getattr(o, "infected", False)) if config.DISEASE_ENABLED else None
    carn_infected = sum(1 for o in carns if o.alive and getattr(o, "infected", False)) if config.DISEASE_ENABLED else None

    header_lines = [
        (season_label(world.generation) if config.SEASONS_ENABLED else f"{world.generation}ヶ月目",
         big_font, (255, 255, 255), None),
        (f"草食動物: {len(herbs)} 匹", font, (100, 181, 246), herb_infected),
        (f"肉食動物: {len(carns)} 匹", font, (239, 83, 80), carn_infected),
        (f"気温: {config.TEMPERATURE:.1f}°C", font, (255, 213, 79), None),
        (mode_text, small_font, (255, 235, 59) if paused else (180, 180, 180), None),
        (controls_text, small_font, (140, 140, 140), None),
    ]

    for rect_, text_ in ((explain_rect, "解説"), (menu_rect, "メニュー")):
        if rect_ is None:      # 解説パネルを開くボタン(解説パネルの「閉じる」と同じ位置・大きさ) / タイトルへ戻るメニューボタン
            continue
        pygame.draw.rect(screen, (50, 55, 62), rect_, border_radius=4)
        pygame.draw.rect(screen, (90, 95, 100), rect_, 1, border_radius=4)
        label = small_font.render(text_, True, (225, 225, 225))
        screen.blit(label, label.get_rect(center=rect_.center))

    for text, f, color, inf_count in header_lines:
        surf = f.render(text, True, color)
        screen.blit(surf, (x, y))
        if inf_count is not None:
            badge_color = (228, 130, 255) if inf_count > 0 else (130, 145, 155)
            badge = small_font.render(f"(感染 {inf_count})", True, badge_color)
            screen.blit(badge, (x + surf.get_width() + 8, y + max(0, (surf.get_height() - badge.get_height()) // 2)))
        y += surf.get_height() + 2
    y += 3

    y, speed_button_rects = _draw_speed_buttons(screen, pygame, small_font, x, y, bar_w, speed_level)

    y = _draw_legend(screen, pygame, small_font, x, y, renderer)

    if selected_org is not None and selected_org.alive and selected_org in world.organisms:
        _draw_selected_panel(screen, pygame, font, big_font, small_font, world, x, y, bar_w, selected_org, renderer)
    else:
        _draw_average_panel(screen, pygame, font, big_font, small_font, herbs, carns, x, y, bar_w)

    return speed_button_rects


# --------------------------------------------------
# 日本語対応フォントを探す
# --------------------------------------------------
def _load_fonts(pygame):
    # fonts/DotGothic16-Regular.ttf を置くとドット絵フォントになる (無ければ従来のフォント)
    dot = str(app_paths.resource_path("fonts", "DotGothic16-Regular.ttf"))
    if os.path.exists(dot):
        return pygame.font.Font(dot, 14), pygame.font.Font(dot, 20), pygame.font.Font(dot, 12)
    path = pygame.font.match_font("meiryo,msgothic,yugothic,notosanscjkjp,arial")
    if path is None:
        path = pygame.font.get_default_font()
    return pygame.font.Font(path, 13), pygame.font.Font(path, 18), pygame.font.Font(path, 11)


# --------------------------------------------------
# 「メニューに戻りますか？」の確認ダイアログ (位置は画面中央固定)
# --------------------------------------------------
def _confirm_rects():
    import pygame
    dlg = pygame.Rect(0, 0, 480, 150)
    dlg.center = (WINDOW_WIDTH // 2, WINDOW_HEIGHT // 2)
    yes = pygame.Rect(dlg.centerx - 130, dlg.bottom - 54, 120, 36)
    no = pygame.Rect(dlg.centerx + 10, dlg.bottom - 54, 120, 36)
    return dlg, yes, no


def _draw_confirm_dialog(screen, pygame, font, big_font, stage_mode=False):
    shade = pygame.Surface((WINDOW_WIDTH, WINDOW_HEIGHT), pygame.SRCALPHA)
    shade.fill((0, 0, 0, 150))
    screen.blit(shade, (0, 0))
    dlg, yes, no = _confirm_rects()
    pygame.draw.rect(screen, (22, 27, 34), dlg, border_radius=10)
    pygame.draw.rect(screen, (100, 181, 246), dlg, 2, border_radius=10)
    title, note = ("ステージ選択に戻りますか？", "今の進行は失われます") if stage_mode else                   ("メニューに戻りますか？", "セーブしていない進行は失われます")
    for text, f, color, y in ((title, big_font, (255, 255, 255), dlg.y + 24),
                              (note, font, (255, 213, 79), dlg.y + 62)):
        surf = f.render(text, True, color)
        screen.blit(surf, surf.get_rect(midtop=(dlg.centerx, y)))
    for rect, label, fill in ((yes, "はい", (183, 28, 28)), (no, "いいえ", (33, 150, 243))):
        pygame.draw.rect(screen, fill, rect, border_radius=6)
        surf = font.render(label, True, (255, 255, 255))
        screen.blit(surf, surf.get_rect(center=rect.center))


# --------------------------------------------------
# 1ステップ進め、世代境界なら記録して世代を進める
# 戻り値: (step_in_gen, extinct, done)
# --------------------------------------------------
def _step_simulation(world, step_in_gen, extinct, done, last_generation=None):
    world.step()
    step_in_gen += 1
    if len(world.organisms) == 0:
        extinct = True

    if step_in_gen >= config.MAX_STEPS_PER_GEN or extinct:
        world._record_data()
        step_in_gen = 0
        if extinct or world.generation >= (last_generation or config.MAX_GENERATIONS):
            done = True
        else:
            world.generation += 1

    return step_in_gen, extinct, done


# --------------------------------------------------
# ゲームモードの判定: 草食か肉食のどちらかが絶滅したら失敗 / clear_generations 世代を両方生き残って終えたらクリア
# 戻り値: 決着がついたら結果の辞書、まだなら None。gen は判定する世代 (失敗は、絶滅した世代)
# --------------------------------------------------
def _stage_outcome(world, done, gen):
    herbs = sum(1 for o in world.organisms if o.org_type == "herbivore")
    carns = sum(1 for o in world.organisms if o.org_type == "carnivore")
    extinct = [name for name, n in (("herbivore", herbs), ("carnivore", carns)) if n == 0]
    if extinct:
        outcome = "fail"
    elif done:
        outcome = "clear"
    else:
        return None
    return {"outcome": outcome, "extinct": extinct, "generation": gen, "herbivores": herbs, "carnivores": carns}


# --------------------------------------------------
# 季節の演出 (桜・雪など。Eキーで切り替え) の、起動直後の表示。気温や食料の季節変化 (設定画面の「季節」) とは別のもの。
# saves/ui_settings.json に "season_fx" (true/false) があればその値、なければ (読めない・形が違うときも) OFF。
# --------------------------------------------------
def _initial_season_fx():
    try:
        import json
        import theme
        with open(theme.SETTINGS_PATH, encoding="utf-8") as f:
            value = json.load(f).get("season_fx")
        return value if isinstance(value, bool) else False
    except Exception:
        return False


# =============================================
# リアルタイム可視化モード (pygame)
# =============================================
def run_with_visualization(world, resume=None, stage=None, explanation_mode="rule", ai_model=None, ai_provider=None):
    """resume: セーブからの再開用の辞書 (step_in_gen / extinct / done)。Noneなら新規に1世代目から始める。
    stage: ゲームモードのステージ (data/stages.json の1件)。Noneなら観察モード。
    explanation_mode: "rule"(通常) または "ai"。観察モードの解説だけに使う (ゲームモードでは使わない)。生態系の設定には影響しない。
    戻り値: 観察モードは、メニューボタンで戻ったとき "menu"、それ以外はNone。
    ゲームモードは、決着がついたとき結果の辞書 (_stage_outcome)、メニューボタンで戻ったとき "menu"、閉じたとき "quit"。
    ゲームモードでは pygame を終了しない (呼び出し元が続けて画面を出す)。"""
    import pygame
    import display_manager
    import save_load
    from navigator_panel import NavigatorPanel

    pygame.init()
    pygame.display.set_caption("生態系進化シミュレーション")
    screen = display_manager.get_surface((WINDOW_WIDTH, WINDOW_HEIGHT))
    clock = pygame.time.Clock()
    font, big_font, small_font = _load_fonts(pygame)
    renderer = PixelRenderer(pygame, world, small_font)
    renderer.show_season_fx = _initial_season_fx()      # 季節の演出 (桜・雪など) は、起動直後はOFF (Eキーで切り替え)
    status_panel = NavigatorPanel((GRID_PANEL_SIZE, 0, INFO_PANEL_WIDTH, WINDOW_HEIGHT),
                                  ai_enabled=stage is None and explanation_mode == "ai",
                                  ai_model=ai_model, ai_provider=ai_provider)

    if resume is None:
        world.generation += 1  # 1世代目を開始
        step_in_gen, extinct, done = 0, False, False
    else:                      # セーブした時点(世代・世代内ステップ)からそのまま再開する
        step_in_gen, extinct, done = resume["step_in_gen"], resume["extinct"], resume["done"]
    paused = False
    running = True
    toast = None            # (メッセージ, 表示を終える時刻ms) セーブ結果などの短い表示
    confirm_menu = False    # 「メニューに戻りますか？」の確認ダイアログを出しているか
    back_to_menu = False
    menu_rect = pygame.Rect(status_panel.close_rect.x - 72, status_panel.close_rect.y, 64, status_panel.close_rect.height)
    mode = "normal"         # "normal" または "per_gen" (1世代ごとモード)
    speed_level = DEFAULT_SPEED_LEVEL   # "low" / "medium" / "high"
    drag_start = None       # 盤面ドラッグ(移動)の開始位置
    drag_last = None
    drag_moved = False
    follow = False          # 選択中の個体を追跡するか
    accumulator = 0.0
    selected_org = None
    speed_button_rects = {}
    game = game_panel = None
    skill_sel = None        # ゲームモード: 場所(や種)を選んでいるスキル {"id", "species"}
    paused_before = False   # スキルを選ぶ前の一時停止の状態 (取り消し・発動のあとに戻す)
    clear_generations = int(stage["clear_generations"]) if stage and stage.get("clear_generations") else None
    stage_result = None     # ゲームモード: 決着がついたときの結果
    stage_events = None     # ゲームモード: ステージのイベント (隕石など。events のないステージでは何も起きない)
    if stage is not None:   # ゲームモード専用の右パネル (観察モードの右パネルは使わない)
        from skills import GameState, apply_skill
        from game_panel import GamePanel, load_hints
        game = GameState(mp_start=stage.get("mp_start"))      # ステージに mp_start があればそれ、なければ game_rules.json の値
        game_panel = GamePanel(
            pygame.Rect(GRID_PANEL_SIZE, 0, INFO_PANEL_WIDTH, WINDOW_HEIGHT), game.skills, game.rules, load_hints(),
            (font, big_font, small_font), status_panel,
            lambda x, y, w: _draw_speed_buttons(screen, pygame, small_font, x, y, w, speed_level, themed=True))
        menu_rect = game_panel.menu_rect
        from meteor import StageEvents
        stage_events = StageEvents(stage)
        if stage_events and resume is None:       # 1世代目の始まり (2世代目にイベントがあれば、ここで予告する)
            stage_events.on_generation_start(world, world.generation)

    def finish_skill():
        nonlocal skill_sel, paused
        skill_sel, paused = None, paused_before

    def pick_skill(skill):
        """スキルのカード/キーを選んだとき。場所を選ぶスキルは一時停止して待つ。場所の要らないスキルはすぐ使う。"""
        nonlocal skill_sel, paused, paused_before, toast
        if skill_sel is not None and skill_sel["id"] == skill["id"]:
            finish_skill()                                   # 同じカードをもう一度 → 取り消し
        elif not game.can_use(skill):
            toast = (f"MPが足りません (必要 {skill['cost']})", pygame.time.get_ticks() + 1500)
        elif skill["needs_target"]:
            if skill_sel is None:
                paused_before = paused
            skill_sel = {"id": skill["id"], "species": skill_sel["species"] if skill_sel else "herbivore"}
            paused = True
        else:
            use_skill(skill, None)

    def use_skill(skill, cell):
        nonlocal toast
        effect = apply_skill(world, skill, cell, skill_sel["species"] if skill_sel else None)
        if effect is None:
            toast = ("そこには使えません", pygame.time.get_ticks() + 1500)     # MPは減らさない (選んだままにする)
            return
        game.spend(skill)
        if skill_sel is not None:
            finish_skill()
        msg = {"food": f"食料を {effect.get('count')} 個出しました", "spawn": f"{effect.get('count')} 匹を補充しました",
               "adapt": f"順応: 平均の適正気温 {effect.get('before', 0) * 40:.1f} → {effect.get('after', 0) * 40:.1f}°C"}[skill["id"]]
        toast = (msg, pygame.time.get_ticks() + 2000)

    # 世代の境界(その世代が始まる直前)の状態を世代番号ごとに保存しておく
    # (1世代ごとモードの←→で、同じ世代には常に同じ状態で戻れるようにするため)
    gen_snapshots = {world.generation: (copy.deepcopy(world), extinct, done)}

    while running:
        gen_before = world.generation    # ゲームモードの失敗の判定で、絶滅した世代として使う
        for event in display_manager.poll_events():
            if confirm_menu:                         # 確認ダイアログ中は、はい/いいえ/Esc/閉じるだけ受け付ける
                _, yes_rect, no_rect = _confirm_rects()
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                    confirm_menu = False
                elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    if yes_rect.collidepoint(event.pos):
                        back_to_menu, running = True, False
                    elif no_rect.collidepoint(event.pos):
                        confirm_menu = False
                continue
            if stage is None and status_panel.handle_event(event, selected_org, world):
                continue
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_SPACE:
                    if skill_sel is None:
                        paused = not paused
                elif event.key == pygame.K_ESCAPE:
                    if stage is None:
                        running = False
                    elif skill_sel is not None:              # スキルの選択を取り消す (MPは減らない)
                        finish_skill()
                    else:                                    # ゲームモード: 「ステージ選択に戻りますか？」の確認を出す
                        confirm_menu = True
                elif stage is not None and event.key == pygame.K_TAB:
                    if skill_sel is not None and skill_sel["id"] == "spawn":      # 補充する種を切り替える
                        skill_sel["species"] = "carnivore" if skill_sel["species"] == "herbivore" else "herbivore"
                elif stage is not None and event.key in [pygame.key.key_code(sk["key"].lower()) for sk in game.skills]:
                    pick_skill(next(sk for sk in game.skills if pygame.key.key_code(sk["key"].lower()) == event.key))
                elif event.key == pygame.K_F5 and stage is None:
                    try:
                        save_load.save_game(world, step_in_gen, extinct, done)
                        toast = (f"セーブしました ({world.generation}世代目)", pygame.time.get_ticks() + 2000)
                    except Exception as e:
                        toast = (f"セーブに失敗しました: {e}", pygame.time.get_ticks() + 3500)
                elif event.key in (pygame.K_1, pygame.K_2, pygame.K_3):
                    renderer.set_zoom(ZOOM_LEVELS[event.key - pygame.K_1])
                elif event.key == pygame.K_v:
                    renderer.show_food = not renderer.show_food
                elif event.key == pygame.K_e:
                    renderer.show_season_fx = not renderer.show_season_fx
                elif event.key == pygame.K_f:
                    follow = not follow and selected_org is not None
                elif event.key == pygame.K_m and stage is None:      # 1世代ごとモードは観察モードだけ (ゲームモードは通常のまま)
                    mode = "per_gen" if mode == "normal" else "normal"
                    if mode == "per_gen":
                        paused = True
                elif event.key == pygame.K_RIGHT and mode == "per_gen":
                    if not done:
                        target = world.generation + 1
                        if target in gen_snapshots:
                            w2, ex2, dn2 = gen_snapshots[target]
                            world = copy.deepcopy(w2)
                            extinct, done = ex2, dn2
                        else:
                            while True:
                                if game is not None:
                                    game.tick()
                                if stage is None:
                                    step_in_gen, extinct, done = status_panel.advance(world, _step_simulation, step_in_gen, extinct, done)
                                else:
                                    step_in_gen, extinct, done = _step_simulation(world, step_in_gen, extinct, done, clear_generations)
                                if step_in_gen == 0:
                                    break
                            if world.generation not in gen_snapshots:
                                gen_snapshots[world.generation] = (copy.deepcopy(world), extinct, done)
                        step_in_gen = 0
                        paused = True
                elif event.key == pygame.K_LEFT and mode == "per_gen":
                    target = world.generation - 1
                    if target >= 1 and target in gen_snapshots:
                        w2, ex2, dn2 = gen_snapshots[target]
                        world = copy.deepcopy(w2)
                        extinct, done = ex2, dn2
                        step_in_gen = 0
                        paused = True
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                mx, my = event.pos
                if mx < GRID_PANEL_SIZE:
                    hit = renderer.minimap_hit(mx, my)
                    if hit is not None:                      # ミニマップをクリック → その場所へ移動
                        renderer.center_on_cell(hit[0], hit[1])
                        follow = False
                    else:                                    # 盤面: クリックなら選択 / 動かしたら移動
                        drag_start, drag_last, drag_moved = (mx, my), (mx, my), False
                elif stage is None and not status_panel.open and status_panel.close_rect.collidepoint(mx, my):
                    status_panel.open = True                 # 右パネル右上の「解説」ボタン → 解説パネルを開く
                elif stage is not None and any(r.collidepoint(mx, my) for r in game_panel.card_rects.values()):
                    pick_skill(next(sk for sk in game.skills if game_panel.card_rects[sk["id"]].collidepoint(mx, my)))
                elif stage is not None and skill_sel is not None and skill_sel["id"] == "spawn" and                         any(r.collidepoint(mx, my) for r in game_panel.species_rects.values()):
                    skill_sel["species"] = next(k for k, r in game_panel.species_rects.items() if r.collidepoint(mx, my))
                elif (stage is not None or not status_panel.open) and menu_rect.collidepoint(mx, my):
                    confirm_menu = True                      # 「メニュー」ボタン → 確認ダイアログ
                else:                                        # 右パネル: 速度ボタン
                    for key, rect in speed_button_rects.items():
                        if rect.collidepoint(mx, my):
                            speed_level = key
            elif event.type == pygame.MOUSEMOTION:
                if drag_start is not None:
                    mx, my = event.pos
                    if abs(mx - drag_start[0]) + abs(my - drag_start[1]) >= 5:
                        drag_moved = True
                    if drag_moved:
                        renderer.pan(drag_last[0] - mx, drag_last[1] - my)
                        follow = False
                    drag_last = (mx, my)
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                if drag_start is not None and not drag_moved and skill_sel is not None:
                    # スキルの場所を決める (盤面の座標 → マス。画面の横が列(y)、縦が行(x))
                    cell = ((event.pos[1] + renderer.off_y) // renderer.zoom, (event.pos[0] + renderer.off_x) // renderer.zoom)
                    if 0 <= cell[0] < config.GRID_SIZE and 0 <= cell[1] < config.GRID_SIZE:
                        use_skill(next(sk for sk in game.skills if sk["id"] == skill_sel["id"]), cell)
                elif drag_start is not None and not drag_moved:
                    selected_org = renderer.find_org(world, drag_start[0], drag_start[1])
                    if selected_org is None:
                        follow = False
                drag_start = None
            elif event.type == pygame.MOUSEWHEEL:
                mx, my = display_manager.get_mouse_pos()
                if mx < GRID_PANEL_SIZE and event.y != 0:
                    renderer.zoom_step(1 if event.y > 0 else -1, (mx, my))

        if stage is not None and stage_result is None:      # ←→(1世代ごとモード)で進めた分の判定
            stage_result = _stage_outcome(world, done, gen_before)
        world.update_temperature()  # 世代に応じた季節の気温に更新 (←→で世代を戻した場合も追従)

        # WASDでカメラ移動 / 追跡モード中は選択個体を画面中央に保つ
        keys = pygame.key.get_pressed()
        pdx = (int(keys[pygame.K_d]) - int(keys[pygame.K_a])) * 10
        pdy = (int(keys[pygame.K_s]) - int(keys[pygame.K_w])) * 10
        if pdx or pdy:
            renderer.pan(pdx, pdy)
            follow = False
        if follow and selected_org is not None and selected_org.alive and selected_org in world.organisms:
            renderer.center_on_org(selected_org)

        if running and not paused and not done and not confirm_menu and stage_result is None:
            accumulator += clock.get_time() / 1000.0
            sps = SPEED_SPS[speed_level]
            steps_to_run = min(int(accumulator * sps), MAX_STEPS_PER_FRAME)
            if steps_to_run > 0:
                accumulator -= steps_to_run / sps
                for _ in range(steps_to_run):
                    gen_before = world.generation
                    food_before = stage_events.before_step(world) if stage_events else None    # 隕石: 衝突の冬の倍率を入れ、穴のために食料を控える
                    if stage is None:
                        step_in_gen, extinct, done = status_panel.advance(world, _step_simulation, step_in_gen, extinct, done)
                    else:
                        step_in_gen, extinct, done = _step_simulation(world, step_in_gen, extinct, done, clear_generations)
                    if stage_events:
                        stage_events.after_step(world, food_before)     # 穴の中で新しく湧いた食料を確率で消し、衝突の冬を進める
                    if stage is not None:
                        game.tick()               # 進んだステップ分だけMPが回復する (一時停止中はここに来ない)
                        if stage_events and step_in_gen == 0 and world.generation != gen_before:     # 世代の始まり
                            for message in stage_events.on_generation_start(world, world.generation):
                                toast = (message, pygame.time.get_ticks() + 4000)
                        stage_result = _stage_outcome(world, done, gen_before)
                        if stage_result:
                            break
                    if step_in_gen == 0:
                        if world.generation not in gen_snapshots:
                            gen_snapshots[world.generation] = (copy.deepcopy(world), extinct, done)
                        if mode == "per_gen":
                            paused = True
                    if done or paused:
                        break

        screen.fill(BG_COLOR)
        renderer.draw(screen, world, selected_org)
        if stage_events:
            stage_events.draw(screen, renderer, big_font, GRID_PANEL_SIZE, small_font)      # 隕石の予告・穴・食料の倍率
        _draw_view_hud(screen, pygame, small_font, renderer, clock, follow, status_panel.open, game_mode=stage is not None)
        if stage is None:
            speed_button_rects = _draw_info_panel(
                screen, pygame, font, big_font, small_font, world, paused, mode, speed_level, selected_org, renderer,
                explain_rect=status_panel.close_rect, menu_rect=menu_rect
            )
        else:
            game_panel.draw(screen, world, stage, game, clear_generations, paused, speed_level,
                            skill_sel, skill_sel["species"] if skill_sel else None,
                            event_state=stage_events.hint_state() if stage_events else None)      # 隕石の状態 (リーフのヒント用)
            speed_button_rects = game_panel.speed_rects
            if skill_sel is not None:                        # 盤面に、スキルが届く範囲を円で出す
                mx, my = display_manager.get_mouse_pos()
                if mx < GRID_PANEL_SIZE:
                    radius = next(sk for sk in game.skills if sk["id"] == skill_sel["id"])["params"].get("radius")
                    if radius:
                        pygame.draw.circle(screen, (255, 235, 130), (mx, my), int(radius * renderer.zoom), 2)

        if extinct:
            msg = big_font.render(">>> 全種絶滅 <<<", True, (255, 102, 102))
            rect = msg.get_rect(center=(GRID_PANEL_SIZE // 2, GRID_PANEL_SIZE // 2))
            pygame.draw.rect(screen, (0, 0, 0), rect.inflate(20, 16))
            screen.blit(msg, rect)
        elif done:
            msg = big_font.render(">>> シミュレーション完了 <<<", True, (102, 255, 153))
            rect = msg.get_rect(center=(GRID_PANEL_SIZE // 2, GRID_PANEL_SIZE // 2))
            pygame.draw.rect(screen, (0, 0, 0), rect.inflate(20, 16))
            screen.blit(msg, rect)

        if stage is None:
            status_panel.draw(screen, selected_org, world)
        if confirm_menu:
            _draw_confirm_dialog(screen, pygame, font, big_font, stage_mode=stage is not None)
        if toast is not None:
            if pygame.time.get_ticks() < toast[1]:
                msg = font.render(toast[0], True, (255, 255, 255))
                rect = msg.get_rect(midtop=(GRID_PANEL_SIZE // 2, 40))
                pygame.draw.rect(screen, (0, 0, 0), rect.inflate(24, 12), border_radius=6)
                screen.blit(msg, rect)
            else:
                toast = None
        display_manager.present(flip=False)
        pygame.display.flip()
        clock.tick(60)

        if stage_result is not None and running:     # ゲームモード: 最後の画面を少し見せてから結果画面へ
            pygame.time.delay(1000)
            running = False
        elif stage is None and done and running and mode == "normal":
            pygame.time.delay(1500)
            running = False

    status_panel.close()
    if stage is not None:      # ゲームモードは pygame を終了しない (結果画面・ステージ選択画面が続けて使う)
        return stage_result or ("menu" if back_to_menu else "quit")
    if not display_manager.is_shared_session():
        display_manager.reset_window_state()
        pygame.quit()
    if back_to_menu:
        return "menu"      # 進行は破棄してタイトル画面へ (結果グラフも保存しない)
    save_result_graph(world)
    return None


# =============================================
# ヘッドレスモード (高速実行)
# =============================================
def run_headless(world):
    print(f"開始: 気温={config.TEMPERATURE}°C  突然変異率={config.MUTATION_RATE*100:.0f}%")
    print(f"{'世代':>5} | {'草食':>5} | {'肉食':>5} | {'草耐寒':>7} | {'肉耐寒':>7}")
    print("-" * 42)
    for _ in range(config.MAX_GENERATIONS):
        alive = world.run_generation()
        h = world.history
        print(
            f"{h['generation'][-1]:>5} | "
            f"{h['herbivore_count'][-1]:>5} | "
            f"{h['carnivore_count'][-1]:>5} | "
            f"{h['herb_cold_resistance'][-1]:>7.3f} | "
            f"{h['carn_cold_resistance'][-1]:>7.3f}"
        )
        if not alive:
            print(">>> 絶滅")
            break
    save_result_graph(world)


# =============================================
# 結果グラフの保存 (ポスター用)
# =============================================
def save_result_graph(world):
    h = world.history
    fig, axes = plt.subplots(1, 3, figsize=(15, 4))
    fig.suptitle(
        f"実験結果  |  気温: {config.TEMPERATURE}°C  "
        f"突然変異率: {config.MUTATION_RATE*100:.0f}%",
        fontsize=13
    )

    # 個体数推移
    axes[0].plot(h["generation"], h["herbivore_count"],
                 color="#1976d2", linewidth=2, label="草食動物")
    axes[0].plot(h["generation"], h["carnivore_count"],
                 color="#d32f2f", linewidth=2, label="肉食動物")
    axes[0].set_title("個体数の推移")
    axes[0].set_xlabel("世代")
    axes[0].set_ylabel("個体数")
    axes[0].legend()
    axes[0].grid(alpha=0.3)

    # 草食動物の形質変化
    axes[1].plot(h["generation"], h["herb_cold_resistance"],
                 color="#0288d1", linewidth=2, label="温度適性")
    axes[1].plot(h["generation"], h["herb_speed"],
                 color="#388e3c", linewidth=2, label="速度")
    axes[1].plot(h["generation"], h["herb_metabolism"],
                 color="#8e24aa", linewidth=2, label="代謝")
    axes[1].plot(h["generation"], h["herb_river_tolerance"],
                 color="#0097a7", linewidth=2, label="川耐性")
    axes[1].plot(h["generation"], h["herb_mountain_tolerance"],
                 color="#6d4c41", linewidth=2, label="山耐性")
    axes[1].set_ylim(0, 1)
    axes[1].set_title("草食動物の形質変化")
    axes[1].set_xlabel("世代")
    axes[1].set_ylabel("遺伝子の値 (0〜1)")
    axes[1].legend()
    axes[1].grid(alpha=0.3)

    # 肉食動物の形質変化
    axes[2].plot(h["generation"], h["carn_cold_resistance"],
                 color="#e53935", linewidth=2, label="温度適性")
    axes[2].plot(h["generation"], h["carn_speed"],
                 color="#f57c00", linewidth=2, label="速度")
    axes[2].plot(h["generation"], h["carn_metabolism"],
                 color="#8e24aa", linewidth=2, label="代謝")
    axes[2].plot(h["generation"], h["carn_river_tolerance"],
                 color="#0097a7", linewidth=2, label="川耐性")
    axes[2].plot(h["generation"], h["carn_mountain_tolerance"],
                 color="#6d4c41", linewidth=2, label="山耐性")
    axes[2].set_ylim(0, 1)
    axes[2].set_title("肉食動物の形質変化")
    axes[2].set_xlabel("世代")
    axes[2].set_ylabel("遺伝子の値 (0〜1)")
    axes[2].legend()
    axes[2].grid(alpha=0.3)

    plt.tight_layout()
    out_dir = app_paths.results_dir()
    if app_paths.is_frozen():
        out_dir.mkdir(parents=True, exist_ok=True)
    filename = out_dir / f"result_temp{int(config.TEMPERATURE)}.png"
    plt.savefig(filename, dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"結果グラフを保存しました: {filename}")


# =============================================
# エントリーポイント
# =============================================
def _should_auto_show_startup_guide(first_title, allow_headless=False):
    """起動初回のタイトル画面表示時だけ、設定に応じて使いかたガイドを自動表示するかを返す。"""
    if not first_title:
        return False
    if not allow_headless and os.environ.get("SDL_VIDEODRIVER", "").lower() in ("dummy", "offscreen"):
        return False
    import startup_guide
    return startup_guide.load_show_startup_guide()


if __name__ == "__main__":
    if config.VISUALIZE:
        import display_manager
        import theme
        display_manager.enable_dpi_awareness()
        theme.load_settings()                         # 保存してある配色を読む (なければ既定の草原)
        display_manager.load_settings()               # 保存してある解像度・フルスクリーン設定を読む
        from title_screen import show_title_screen
        from settings_screen import show_settings_screen, apply_settings
        import save_load
        first_title = True
        with display_manager.shared_session():
            while True:
                show_guide_now = _should_auto_show_startup_guide(first_title)
                first_title = False
                if show_title_screen(show_guide=show_guide_now) != "god":
                    break
                message = None
                launched = False
                while True:                                   # 設定画面 (戻る → タイトル画面へ)
                    action, payload = show_settings_screen(message)
                    message = None
                    if action == "start":
                        apply_settings(payload)               # World() を作る前にconfigへ反映する
                        launched = run_with_visualization(
                            World(),
                            explanation_mode=payload.get("explanation_mode", "rule"),
                            ai_model=payload.get("ai_model"),
                            ai_provider=payload.get("ai_provider"),
                        ) != "menu"   # "menu"ならタイトル画面からやり直す
                    elif action == "load":
                        try:
                            state = save_load.load_game()
                        except save_load.LoadError as e:
                            message = str(e)                  # 落とさず、設定画面にメッセージを出して戻る
                            continue
                        launched = run_with_visualization(
                            state["world"], resume=state,
                            explanation_mode=payload.get("explanation_mode", "rule"),
                            ai_model=payload.get("ai_model"),
                            ai_provider=payload.get("ai_provider"),
                        ) != "menu"
                    elif action == "quit":
                        launched = True
                    break
                if launched:
                    break
    else:
        run_headless(World())
