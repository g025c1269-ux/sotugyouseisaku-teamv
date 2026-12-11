"""観察モードの「詳細設定」ポップアップ（4タブ構成＋リアルタイム地形予想図）。

settings_screen.py から呼び出され、self.s（設定dict）を直接更新する。
配色はすべて theme.color(...) を使用し、草原・青空・夕方・夜の全4テーマに対応する。
"""
import numpy as np
import pygame

import config
import display_manager
import pixel_art
import world as world_module
from theme import color as C

TABS = (
    ("env", "環境・食料"),
    ("evo", "進化・学習"),
    ("balance", "バランス"),
    ("disease", "病気"),
    ("terrain", "地形"),
)

TERRAIN_DEFAULTS = {
    "terrain_land_pct": 60,
    "terrain_mountain_pct": 15,
    "terrain_mountain_count": 2,
    "terrain_river_count": 2,
    "terrain_river_width": "normal",
    "terrain_desert_pct": 10,
}

RIVER_WIDTH_OPTIONS = (
    ("thin", "細い"),
    ("normal", "標準"),
    ("wide", "太い"),
)
RIVER_WIDTH_LABELS = dict(RIVER_WIDTH_OPTIONS)

# 項目定義:
#   key, tab, label, desc, lo, hi, step, kind ("int" | "float" | "pct"), unit, decimals, config_key
FIELD_SPECS = (
    # --- 環境・食料 ---
    {
        "key": "initial_food", "tab": "env", "label": "初期の食料数",
        "desc": "開始時に島へ配置される食料の基準数 (0〜3000)",
        "lo": 0, "hi": 3000, "step": 50, "kind": "int", "unit": "個", "decimals": 0,
        "config_key": "INITIAL_FOOD",
    },
    {
        "key": "food_spawn_count", "tab": "env", "label": "1ターンの食料発生数",
        "desc": "毎ターン新たに生える食料の基準数 (0〜200)",
        "lo": 0, "hi": 200, "step": 4, "kind": "int", "unit": "個", "decimals": 0,
        "config_key": "FOOD_SPAWN_COUNT",
    },
    {
        "key": "temp_summer", "tab": "env", "label": "夏の最高気温",
        "desc": "季節がONのときの夏のピーク気温 (0〜45 ℃)",
        "lo": 0, "hi": 45, "step": 1, "kind": "int", "unit": "℃", "decimals": 0,
        "config_key": "TEMP_SUMMER",
    },
    {
        "key": "temp_winter", "tab": "env", "label": "冬の最低気温",
        "desc": "季節がONのときの冬のボトム気温 (-10〜40 ℃)",
        "lo": -10, "hi": 40, "step": 1, "kind": "int", "unit": "℃", "decimals": 0,
        "config_key": "TEMP_WINTER",
    },
    # --- 進化・学習 ---
    {
        "key": "mutation_rate", "tab": "evo", "label": "突然変異率",
        "desc": "子が生まれるときに遺伝子・脳が変異する確率 (0%〜50%)",
        "lo": 0.0, "hi": 0.50, "step": 0.01, "kind": "pct", "unit": "%", "decimals": 2,
        "config_key": "MUTATION_RATE",
    },
    {
        "key": "mutation_strength", "tab": "evo", "label": "突然変異の強さ",
        "desc": "1回の突然変異で遺伝子・重みが動く幅 (0.00〜0.50)",
        "lo": 0.0, "hi": 0.50, "step": 0.02, "kind": "float", "unit": "", "decimals": 2,
        "config_key": "MUTATION_STRENGTH",
    },
    {
        "key": "rl_learning_rate", "tab": "evo", "label": "強化学習の学習率",
        "desc": "個体が一生の経験から学習する速さ (0.000〜0.050)",
        "lo": 0.0, "hi": 0.050, "step": 0.001, "kind": "float", "unit": "", "decimals": 3,
        "config_key": "RL_LEARNING_RATE",
    },
    {
        "key": "max_age", "tab": "evo", "label": "寿命（最大ステップ数）",
        "desc": "このステップ数を超えると寿命で死亡 (50〜1000)",
        "lo": 50, "hi": 1000, "step": 25, "kind": "int", "unit": "歩", "decimals": 0,
        "config_key": "MAX_AGE",
    },
    # --- バランス (左: 草食 / 右: 肉食) ---
    {
        "key": "herb_food_energy", "tab": "balance", "group": "herb", "label": "食料回復量",
        "desc": "食料を1つ食べたときの回復量",
        "lo": 5, "hi": 60, "step": 2, "kind": "int", "unit": "", "decimals": 0,
        "config_key": "HERBIVORE_ENERGY_FROM_FOOD",
    },
    {
        "key": "herb_repro_energy", "tab": "balance", "group": "herb", "label": "繁殖必要エネルギー",
        "desc": "子を生むのに必要な最低エネルギー",
        "lo": 30, "hi": 150, "step": 5, "kind": "int", "unit": "", "decimals": 0,
        "config_key": "HERBIVORE_REPRODUCTION_ENERGY",
    },
    {
        "key": "herb_temp_penalty", "tab": "balance", "group": "herb", "label": "気温ペナルティ係数",
        "desc": "適温から外れたときの消耗倍率",
        "lo": 0.0, "hi": 3.0, "step": 0.1, "kind": "float", "unit": "", "decimals": 1,
        "config_key": "HERBIVORE_TEMP_PENALTY_COEF",
    },
    {
        "key": "carn_prey_energy", "tab": "balance", "group": "carn", "label": "捕食回復量",
        "desc": "草食を1匹捕食したときの回復量",
        "lo": 5, "hi": 80, "step": 2, "kind": "int", "unit": "", "decimals": 0,
        "config_key": "CARNIVORE_ENERGY_FROM_PREY",
    },
    {
        "key": "carn_repro_energy", "tab": "balance", "group": "carn", "label": "繁殖必要エネルギー",
        "desc": "子を生むのに必要な最低エネルギー",
        "lo": 40, "hi": 180, "step": 5, "kind": "int", "unit": "", "decimals": 0,
        "config_key": "CARNIVORE_REPRODUCTION_ENERGY",
    },
    {
        "key": "carn_temp_penalty", "tab": "balance", "group": "carn", "label": "気温ペナルティ係数",
        "desc": "適温から外れたときの消耗倍率",
        "lo": 0.0, "hi": 3.0, "step": 0.1, "kind": "float", "unit": "", "decimals": 1,
        "config_key": "CARNIVORE_TEMP_PENALTY_COEF",
    },
    # --- 病気 ---
    {
        "key": "disease_infection_chance", "tab": "disease", "label": "感染率",
        "desc": "感染者と近づいたときの1ステップあたりの感染確率 (0.0%〜10.0%)",
        "lo": 0.0, "hi": 0.100, "step": 0.002, "kind": "pct1", "unit": "%", "decimals": 4,
        "config_key": "DISEASE_INFECTION_CHANCE",
    },
    {
        "key": "disease_death_chance", "tab": "disease", "label": "致死率",
        "desc": "発症中の1ステップあたりの死亡確率 (0.0%〜5.0%)",
        "lo": 0.0, "hi": 0.050, "step": 0.001, "kind": "pct1", "unit": "%", "decimals": 4,
        "config_key": "DISEASE_DEATH_CHANCE",
    },
    # --- 地形 (左6項目) ---
    {
        "key": "terrain_land_pct", "tab": "terrain", "label": "陸地の広さ",
        "desc": "島全体の広さ (30%〜100%、100%で海なし)",
        "lo": 30, "hi": 100, "step": 5, "kind": "int", "unit": "%", "decimals": 0,
        "config_key": None,
    },
    {
        "key": "terrain_mountain_pct", "tab": "terrain", "label": "山の割合（陸地比）",
        "desc": "陸地に占める山の割合 (0%〜100%)",
        "lo": 0, "hi": 100, "step": 5, "kind": "int", "unit": "%", "decimals": 0,
        "config_key": None,
    },
    {
        "key": "terrain_mountain_count", "tab": "terrain", "label": "山の数",
        "desc": "山の割合に応じて上限が自動調整されます",
        "lo": 1, "hi": 5, "step": 1, "kind": "int", "unit": "個", "decimals": 0,
        "config_key": None,
    },
    {
        "key": "terrain_river_count", "tab": "terrain", "label": "川の本数",
        "desc": "山1つにつき最大3本まで引けます",
        "lo": 0, "hi": 15, "step": 1, "kind": "int", "unit": "本", "decimals": 0,
        "config_key": None,
    },
    {
        "key": "terrain_river_width", "tab": "terrain", "label": "川の太さ",
        "desc": "川の幅 (細い / 標準 / 太い)",
        "lo": 0, "hi": 2, "step": 1, "kind": "choice", "unit": "", "decimals": 0,
        "choices": ("thin", "normal", "wide"),
        "config_key": None,
    },
    {
        "key": "terrain_desert_pct", "tab": "terrain", "label": "砂漠の割合（陸地比）",
        "desc": "山＋砂漠は100%まで (0%〜100%)",
        "lo": 0, "hi": 100, "step": 5, "kind": "int", "unit": "%", "decimals": 0,
        "config_key": None,
    },
)

SPEC_BY_KEY = {spec["key"]: spec for spec in FIELD_SPECS}
TAB_KEYS = {tab_id: tuple(s["key"] for s in FIELD_SPECS if s["tab"] == tab_id) for tab_id, _ in TABS}


def default_advanced_settings():
    """config.DEFAULT_VALUES を基準とした詳細設定の既定値辞書を返す。"""
    dv = config.DEFAULT_VALUES
    out = {}
    for spec in FIELD_SPECS:
        k = spec["key"]
        ck = spec["config_key"]
        if ck is not None:
            raw = dv[ck]
            out[k] = int(round(raw)) if spec["kind"] == "int" else round(float(raw), spec["decimals"])
        else:
            out[k] = TERRAIN_DEFAULTS[k]
    return out


def clamp_advanced_value(key, value):
    """詳細設定1項目の値を許容範囲と型へ丸める。"""
    spec = SPEC_BY_KEY[key]
    if spec["kind"] == "choice":
        v = str(value)
        return v if v in spec["choices"] else TERRAIN_DEFAULTS.get(key, spec["choices"][0])
    lo, hi = spec["lo"], spec["hi"]
    v = max(lo, min(hi, float(value)))
    if spec["kind"] == "int":
        return int(round(v))
    return round(v, spec["decimals"])


def enforce_constraints(settings, changed_key=None):
    """項目間の整合制約（夏>=冬、山+砂漠<=100%、山の数上限、川の本数上限）を適用する。"""
    if "temp_summer" in settings and "temp_winter" in settings:
        ts = clamp_advanced_value("temp_summer", settings["temp_summer"])
        tw = clamp_advanced_value("temp_winter", settings["temp_winter"])
        if ts < tw:
            if changed_key == "temp_summer":
                tw = clamp_advanced_value("temp_winter", ts)
                if ts < tw:
                    ts = tw
            else:
                ts = clamp_advanced_value("temp_summer", tw)
                if ts < tw:
                    tw = ts
        settings["temp_summer"] = ts
        settings["temp_winter"] = tw

    if "terrain_mountain_pct" in settings and "terrain_desert_pct" in settings:
        m = clamp_advanced_value("terrain_mountain_pct", settings["terrain_mountain_pct"])
        d = clamp_advanced_value("terrain_desert_pct", settings["terrain_desert_pct"])
        if m + d > 100:
            if changed_key == "terrain_mountain_pct":
                d = max(0, 100 - m)
            elif changed_key == "terrain_desert_pct":
                m = max(0, 100 - d)
            else:
                d = max(0, 100 - m)
        settings["terrain_mountain_pct"] = m
        settings["terrain_desert_pct"] = d

        m_max = world_module.mountain_count_max(m)
        if "terrain_mountain_count" in settings:
            mc = clamp_advanced_value("terrain_mountain_count", settings["terrain_mountain_count"])
            if m_max >= 1:
                mc = max(1, min(m_max, mc))
            settings["terrain_mountain_count"] = mc
        mc_eff = settings.get("terrain_mountain_count", TERRAIN_DEFAULTS["terrain_mountain_count"])

        if "terrain_river_count" in settings:
            r_max = world_module.river_count_max(m, mc_eff)
            rc = clamp_advanced_value("terrain_river_count", settings["terrain_river_count"])
            settings["terrain_river_count"] = max(0, min(r_max, rc))

        if "terrain_river_width" in settings:
            settings["terrain_river_width"] = clamp_advanced_value(
                "terrain_river_width", settings["terrain_river_width"]
            )


def terrain_config_from_settings(s):
    """地形設定が既定値から変更されていれば terrain_cfg 辞書を、すべて既定値なら None を返す。"""
    land_pct = clamp_advanced_value("terrain_land_pct", s.get("terrain_land_pct", TERRAIN_DEFAULTS["terrain_land_pct"]))
    m_pct = clamp_advanced_value("terrain_mountain_pct", s.get("terrain_mountain_pct", TERRAIN_DEFAULTS["terrain_mountain_pct"]))
    d_pct = clamp_advanced_value("terrain_desert_pct", s.get("terrain_desert_pct", TERRAIN_DEFAULTS["terrain_desert_pct"]))
    if m_pct + d_pct > 100:
        d_pct = max(0, 100 - m_pct)

    m_max = world_module.mountain_count_max(m_pct)
    raw_mc = s.get("terrain_mountain_count", TERRAIN_DEFAULTS["terrain_mountain_count"])
    mc = clamp_advanced_value("terrain_mountain_count", raw_mc)
    if m_max >= 1:
        mc = max(1, min(m_max, mc))

    # 旧設定(terrain_river_pct)からのフォールバック互換
    if "terrain_river_count" in s:
        raw_rc = s["terrain_river_count"]
    elif "terrain_river_pct" in s:
        rp = float(s["terrain_river_pct"])
        raw_rc = 0 if rp <= 0.0 else max(1, int(round(rp / 3.0)))
    else:
        raw_rc = TERRAIN_DEFAULTS["terrain_river_count"]
    r_max = world_module.river_count_max(m_pct, mc)
    rc = max(0, min(r_max, clamp_advanced_value("terrain_river_count", raw_rc)))

    rw = clamp_advanced_value("terrain_river_width", s.get("terrain_river_width", TERRAIN_DEFAULTS["terrain_river_width"]))

    is_default = (
        land_pct == TERRAIN_DEFAULTS["terrain_land_pct"]
        and m_pct == TERRAIN_DEFAULTS["terrain_mountain_pct"]
        and mc == TERRAIN_DEFAULTS["terrain_mountain_count"]
        and rc == TERRAIN_DEFAULTS["terrain_river_count"]
        and rw == TERRAIN_DEFAULTS["terrain_river_width"]
        and d_pct == TERRAIN_DEFAULTS["terrain_desert_pct"]
    )
    if is_default:
        return None
    return {
        "land_pct": land_pct,
        "mountain_pct": m_pct,
        "mountain_count": 0 if m_max == 0 else mc,
        "river_count": rc,
        "river_width": rw,
        "desert_pct": d_pct,
    }


def _values_equal(key, a, b):
    spec = SPEC_BY_KEY[key]
    if spec["kind"] == "choice":
        return str(a) == str(b)
    if spec["kind"] == "int":
        return int(round(a)) == int(round(b))
    return abs(float(a) - float(b)) < 1e-9


def has_tab_changes(s, tab_id):
    defaults = default_advanced_settings()
    for key in TAB_KEYS[tab_id]:
        if key in s and not _values_equal(key, s[key], defaults[key]):
            return True
    return False


def has_advanced_changes(s):
    return any(has_tab_changes(s, tab_id) for tab_id, _ in TABS)


def format_value(key, value):
    spec = SPEC_BY_KEY[key]
    if spec["kind"] == "choice":
        return RIVER_WIDTH_LABELS.get(str(value), str(value))
    if spec["kind"] == "pct":
        return f"{int(round(float(value) * 100))}%"
    if spec["kind"] == "pct1":
        return f"{float(value) * 100:.1f}%"
    if spec["kind"] == "float":
        s = f"{float(value):.{spec['decimals']}f}"
        return f"{s} {spec['unit']}".strip() if spec["unit"] else s
    unit = spec["unit"]
    if unit in ("%",):
        return f"{int(round(value))}%"
    return f"{int(round(value))} {unit}".strip() if unit else str(int(round(value)))


def _format_edit_initial(key, value):
    spec = SPEC_BY_KEY[key]
    if spec["kind"] == "pct":
        return str(int(round(float(value) * 100)))
    if spec["kind"] == "pct1":
        return f"{float(value) * 100:.1f}"
    if spec["kind"] == "float":
        return f"{float(value):.{spec['decimals']}f}"
    return str(int(round(value)))


def _parse_edit_text(key, text):
    spec = SPEC_BY_KEY[key]
    cleaned = text.strip()
    if not cleaned or cleaned in ("-", ".", "-."):
        return None
    try:
        num = float(cleaned)
    except ValueError:
        return None
    if spec["kind"] in ("pct", "pct1"):
        num = num / 100.0
    return clamp_advanced_value(key, num)


def generate_terrain_preview(terrain_cfg, seed=101, size=64):
    """プレビュー専用の乱数状態で地形マップを生成し、グローバル np.random 状態は一切汚さない。"""
    saved_state = np.random.get_state()
    try:
        np.random.seed(int(seed) & 0x7FFFFFFF)
        zone_map, info = world_module.generate_zone_map(size, terrain_cfg=terrain_cfg)
    finally:
        np.random.set_state(saved_state)
    return zone_map, info


def render_terrain_preview_surface(zone_map, target_size=198):
    """zone_map を pixel_art.TERRAIN_PALETTE の色でミニマップ Surface に変換する。"""
    n = len(zone_map)
    arr = np.zeros((n, n, 3), dtype=np.uint8)
    palette = pixel_art.TERRAIN_PALETTE
    # 軽微なドット陰影で地形の立体感を出す
    for x in range(n):
        row = zone_map[x]
        for y in range(n):
            z = row[y]
            p = palette.get(z, palette["grassland"])
            if (x + y) % 5 == 0:
                arr[x, y] = p["dark"]
            elif (x * 3 + y * 5) % 11 == 0:
                arr[x, y] = p["light"]
            else:
                arr[x, y] = p["base"]
    raw = pygame.surfarray.make_surface(arr)
    return pygame.transform.scale(raw, (target_size, target_size))


class AdvancedSettingsModal:
    """観察モード設定画面の上に重ねる詳細設定モーダル。"""

    MODAL_RECT = pygame.Rect(70, 45, 860, 510)
    PREVIEW_GRID = 64
    PREVIEW_PX = 198

    def __init__(self, settings, font_factory):
        self.s = settings
        self.fonts = {sz: font_factory(sz) for sz in (11, 12, 13, 14, 15, 17, 18, 22, 24)}
        self.open = False
        self.active_tab = "env"
        self.editing_key = None
        self.editing_text = ""
        self.mouse = display_manager.get_mouse_pos()
        self._preview_seed = 101
        self._preview_cache_key = None
        self._preview_surface = None
        self._preview_info = None
        self._build_layout()

    def _build_layout(self):
        m = self.MODAL_RECT
        self.close_rect = pygame.Rect(m.right - 46, m.y + 11, 30, 30)

        # 4タブ均等配置
        bar_x, bar_y, bar_w, bar_h, gap = m.x + 24, m.y + 49, m.width - 48, 36, 8
        n = len(TABS)
        base_w, rem = divmod(bar_w - gap * (n - 1), n)
        self.tab_rects = {}
        cx = bar_x
        for i, (tab_id, _) in enumerate(TABS):
            w = base_w + (1 if i >= n - rem else 0)
            self.tab_rects[tab_id] = pygame.Rect(cx, bar_y, w, bar_h)
            cx += w + gap

        # フッターボタン
        self.reset_tab_rect = pygame.Rect(m.x + 24, m.bottom - 53, 198, 36)
        self.reset_all_rect = pygame.Rect(m.x + 234, m.bottom - 53, 174, 36)
        self.done_rect = pygame.Rect(m.right - 154, m.bottom - 55, 130, 38)

        # タブごとの項目矩形
        self.row_rects = {}
        self.minus_rects = {}
        self.value_rects = {}
        self.plus_rects = {}

        # env / evo / disease タブ: 縦並び行
        for tab_id in ("env", "evo", "disease"):
            y = m.y + 107
            for key in TAB_KEYS[tab_id]:
                row = pygame.Rect(m.x + 24, y, m.width - 48, 70)
                self.row_rects[key] = row
                self.minus_rects[key] = pygame.Rect(row.right - 216, row.y + 17, 36, 36)
                self.value_rects[key] = pygame.Rect(row.right - 174, row.y + 17, 124, 36)
                self.plus_rects[key] = pygame.Rect(row.right - 44, row.y + 17, 36, 36)
                y += 82

        # balance タブ: 左(草食) / 右(肉食) の2列×3行
        col_w = 398
        for group, col_x in (("herb", m.x + 24), ("carn", m.x + 24 + col_w + 16)):
            y = m.y + 147
            keys = [s["key"] for s in FIELD_SPECS if s["tab"] == "balance" and s.get("group") == group]
            for key in keys:
                card = pygame.Rect(col_x, y, col_w, 86)
                self.row_rects[key] = card
                self.minus_rects[key] = pygame.Rect(card.x + 14, card.y + 48, 34, 30)
                self.value_rects[key] = pygame.Rect(card.x + 54, card.y + 48, 114, 30)
                self.plus_rects[key] = pygame.Rect(card.x + 174, card.y + 48, 34, 30)
                y += 96

        # terrain タブ: 左6項目(コンパクト51px×6) + 右予想図
        self.river_width_rects = {}
        ty = m.y + 104
        for key in TAB_KEYS["terrain"]:
            card = pygame.Rect(m.x + 24, ty, 430, 51)
            self.row_rects[key] = card
            if key == "terrain_river_width":
                rx = card.right - 158
                for opt_val, _ in RIVER_WIDTH_OPTIONS:
                    self.river_width_rects[opt_val] = pygame.Rect(rx, card.y + 10, 48, 30)
                    rx += 51
            else:
                self.minus_rects[key] = pygame.Rect(card.right - 158, card.y + 10, 30, 30)
                self.value_rects[key] = pygame.Rect(card.right - 124, card.y + 10, 82, 30)
                self.plus_rects[key] = pygame.Rect(card.right - 38, card.y + 10, 30, 30)
            ty += 57

        self.preview_panel_rect = pygame.Rect(m.x + 470, m.y + 104, 366, 336)
        self.preview_frame_rect = pygame.Rect(
            self.preview_panel_rect.centerx - (self.PREVIEW_PX + 6) // 2,
            self.preview_panel_rect.y + 30,
            self.PREVIEW_PX + 6,
            self.PREVIEW_PX + 6,
        )
        self.reroll_rect = pygame.Rect(
            self.preview_panel_rect.centerx - 110,
            self.preview_panel_rect.bottom - 40,
            220,
            32,
        )

    def open_modal(self):
        self.open = True
        self.editing_key = None
        self.editing_text = ""
        self.mouse = display_manager.get_mouse_pos()

    def close_modal(self):
        self._commit_edit()
        self.open = False

    def has_changes(self):
        return has_advanced_changes(self.s)

    def is_enabled(self, key):
        if key in ("temp_summer", "temp_winter"):
            return bool(self.s.get("seasons", True))
        if key == "rl_learning_rate":
            return bool(self.s.get("neuro", True)) and bool(self.s.get("rl", True))
        if key in ("disease_infection_chance", "disease_death_chance"):
            return bool(self.s.get("disease", True))
        if key == "terrain_mountain_count":
            m = int(round(self.s.get("terrain_mountain_pct", 15)))
            return 0 < m < 80
        if key == "terrain_river_count":
            m = int(round(self.s.get("terrain_mountain_pct", 15)))
            return m > 0
        if key == "terrain_river_width":
            m = int(round(self.s.get("terrain_mountain_pct", 15)))
            rc = int(round(self.s.get("terrain_river_count", 2)))
            return m > 0 and rc > 0
        return True

    def _disabled_reason(self, key):
        if key in ("temp_summer", "temp_winter"):
            return "季節ONのとき有効（現在は固定気温モード）"
        if key == "rl_learning_rate":
            return "ニューロエボリューション・強化学習がONのとき有効"
        if key in ("disease_infection_chance", "disease_death_chance"):
            return "病気がONのとき有効（観察モード設定で切り替えられます）"
        if key == "terrain_mountain_count":
            m = int(round(self.s.get("terrain_mountain_pct", 15)))
            if m <= 0:
                return "山が0%のため無効"
            return "山80%以上は1つの山岳地帯になります"
        if key == "terrain_river_count":
            return "山を5%以上にすると川を引けます"
        if key == "terrain_river_width":
            m = int(round(self.s.get("terrain_mountain_pct", 15)))
            return "山が0%のため無効" if m <= 0 else "川が0本のため無効"
        return ""

    def _step_value(self, key, direction):
        if not self.is_enabled(key):
            return
        self._commit_edit()
        spec = SPEC_BY_KEY[key]
        cur = float(self.s[key])
        nxt = clamp_advanced_value(key, cur + direction * spec["step"])
        self.s[key] = nxt
        enforce_constraints(self.s, changed_key=key)

    def _start_edit(self, key):
        if not self.is_enabled(key):
            return
        self._commit_edit()
        self.editing_key = key
        self.editing_text = _format_edit_initial(key, self.s[key])

    def _commit_edit(self):
        if self.editing_key is None:
            return
        key = self.editing_key
        parsed = _parse_edit_text(key, self.editing_text)
        if parsed is not None:
            self.s[key] = parsed
            enforce_constraints(self.s, changed_key=key)
        self.editing_key = None
        self.editing_text = ""

    def reset_tab(self, tab_id=None):
        self._commit_edit()
        tab_id = tab_id or self.active_tab
        defaults = default_advanced_settings()
        for key in TAB_KEYS[tab_id]:
            self.s[key] = defaults[key]
        enforce_constraints(self.s)

    def reset_all(self):
        self._commit_edit()
        defaults = default_advanced_settings()
        for key, val in defaults.items():
            self.s[key] = val
        enforce_constraints(self.s)

    def reroll_terrain_preview(self):
        self._preview_seed += 1
        self._preview_cache_key = None

    def _ensure_terrain_preview(self):
        m_pct = int(round(self.s["terrain_mountain_pct"]))
        m_max = world_module.mountain_count_max(m_pct)
        mc = 0 if m_max == 0 else max(1, min(m_max, int(round(self.s["terrain_mountain_count"]))))
        r_max = world_module.river_count_max(m_pct, mc)
        rc = max(0, min(r_max, int(round(self.s["terrain_river_count"]))))
        rw = self.s["terrain_river_width"]
        cfg = {
            "land_pct": int(round(self.s["terrain_land_pct"])),
            "mountain_pct": m_pct,
            "mountain_count": mc,
            "river_count": rc,
            "river_width": rw,
            "desert_pct": int(round(self.s["terrain_desert_pct"])),
        }
        cache_key = (
            cfg["land_pct"], cfg["mountain_pct"], cfg["mountain_count"],
            cfg["river_count"], cfg["river_width"], cfg["desert_pct"],
            self._preview_seed,
        )
        if cache_key == self._preview_cache_key and self._preview_surface is not None:
            return
        zone_map, info = generate_terrain_preview(cfg, seed=self._preview_seed, size=self.PREVIEW_GRID)
        self._preview_surface = render_terrain_preview_surface(zone_map, target_size=self.PREVIEW_PX)
        self._preview_info = info
        self._preview_cache_key = cache_key

    # ---------- 入力処理 ----------
    def handle_event(self, event):
        if not self.open:
            return False
        if event.type == pygame.MOUSEMOTION:
            self.mouse = event.pos
            return True
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self.mouse = event.pos
            self._handle_click(event.pos)
            return True
        if event.type == pygame.KEYDOWN:
            self._handle_key(event)
            return True
        return True

    def _handle_click(self, pos):
        if not self.MODAL_RECT.collidepoint(pos):
            self.close_modal()
            return
        if self.close_rect.collidepoint(pos) or self.done_rect.collidepoint(pos):
            self.close_modal()
            return
        for tab_id, rect in self.tab_rects.items():
            if rect.collidepoint(pos):
                self._commit_edit()
                self.active_tab = tab_id
                return
        if self.reset_tab_rect.collidepoint(pos):
            self.reset_tab(self.active_tab)
            return
        if self.reset_all_rect.collidepoint(pos):
            self.reset_all()
            return
        if self.active_tab == "terrain" and self.reroll_rect.collidepoint(pos):
            self._commit_edit()
            self.reroll_terrain_preview()
            return
        for key in TAB_KEYS[self.active_tab]:
            if not self.is_enabled(key):
                continue
            if key == "terrain_river_width":
                for opt_val, rect in self.river_width_rects.items():
                    if rect.collidepoint(pos):
                        self._commit_edit()
                        self.s[key] = opt_val
                        return
                continue
            if self.minus_rects[key].collidepoint(pos):
                self._step_value(key, -1)
                return
            if self.plus_rects[key].collidepoint(pos):
                self._step_value(key, +1)
                return
            if self.value_rects[key].collidepoint(pos):
                self._start_edit(key)
                return
        self._commit_edit()

    def _handle_key(self, event):
        if event.key == pygame.K_ESCAPE:
            if self.editing_key is not None:
                self.editing_key = None
                self.editing_text = ""
            else:
                self.close_modal()
            return

        if self.editing_key is not None:
            spec = SPEC_BY_KEY[self.editing_key]
            if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self._commit_edit()
                return
            if event.key == pygame.K_BACKSPACE:
                self.editing_text = self.editing_text[:-1]
                return
            ch = None
            if pygame.K_0 <= event.key <= pygame.K_9:
                ch = str(event.key - pygame.K_0)
            elif pygame.K_KP0 <= event.key <= pygame.K_KP9:
                ch = str(event.key - pygame.K_KP0)
            elif event.key in (pygame.K_PERIOD, pygame.K_KP_PERIOD) and spec["kind"] in ("float", "pct1"):
                if "." not in self.editing_text:
                    ch = "."
            elif event.key in (pygame.K_MINUS, pygame.K_KP_MINUS) and spec["lo"] < 0:
                if not self.editing_text:
                    ch = "-"
            if ch is not None and len(self.editing_text) < 7:
                self.editing_text += ch
            return

        # タブ切替 (Tab / Shift+Tab / ←→ / 1〜4)
        tab_ids = [t[0] for t in TABS]
        if event.key == pygame.K_TAB:
            delta = -1 if (event.mod & pygame.KMOD_SHIFT) else 1
            idx = (tab_ids.index(self.active_tab) + delta) % len(tab_ids)
            self.active_tab = tab_ids[idx]
        elif event.key in (pygame.K_LEFT, pygame.K_RIGHT):
            delta = 1 if event.key == pygame.K_RIGHT else -1
            idx = (tab_ids.index(self.active_tab) + delta) % len(tab_ids)
            self.active_tab = tab_ids[idx]
        elif pygame.K_1 <= event.key <= pygame.K_1 + len(tab_ids) - 1:
            self.active_tab = tab_ids[event.key - pygame.K_1]
        elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self.close_modal()

    # ---------- 描画 ----------
    def _text(self, screen, text, size, center=None, topleft=None, topright=None, color=None):
        surf = self.fonts[size].render(text, True, C("text") if color is None else color)
        if center is not None:
            rect = surf.get_rect(center=center)
        elif topright is not None:
            rect = surf.get_rect(topright=topright)
        else:
            rect = surf.get_rect(topleft=topleft)
        screen.blit(surf, rect)
        return rect

    def _draw_button(self, screen, rect, label, size=15, enabled=True, primary=False, active=False):
        hovered = enabled and rect.collidepoint(self.mouse)
        if not enabled:
            fill, edge, ink = C("disabled_fill"), C("disabled_edge"), C("disabled_text")
        elif primary:
            fill = C("button_hover") if hovered else C("button")
            edge = C("accent")
            ink = C("text")
        elif active:
            fill = C("button_hover")
            edge = C("accent")
            ink = C("text")
        else:
            fill = C("button_hover") if hovered else C("button")
            edge = C("accent") if hovered else C("button_edge")
            ink = C("text")
        pygame.draw.rect(screen, fill, rect, border_radius=8)
        pygame.draw.rect(screen, edge, rect, 2 if (primary or active) else 1, border_radius=8)
        self._text(screen, label, size, center=rect.center, color=ink)

    def _draw_stepper(self, screen, key, small=False, display_override=None):
        enabled = self.is_enabled(key)
        editing = enabled and self.editing_key == key
        m_rect = self.minus_rects[key]
        v_rect = self.value_rects[key]
        p_rect = self.plus_rects[key]
        btn_size = 15 if small else 18
        val_size = 14 if small else 17

        self._draw_button(screen, m_rect, "−", size=btn_size, enabled=enabled)
        self._draw_button(screen, p_rect, "＋", size=btn_size, enabled=enabled)

        fill = C("input") if enabled else C("disabled_fill")
        edge = C("accent") if editing else (C("button_edge") if enabled else C("disabled_edge"))
        pygame.draw.rect(screen, fill, v_rect, border_radius=7)
        pygame.draw.rect(screen, edge, v_rect, 2 if editing else 1, border_radius=7)

        if editing:
            shown = self.editing_text + "|"
        elif display_override is not None:
            shown = display_override
        else:
            shown = format_value(key, self.s[key])
        self._text(screen, shown, val_size, center=v_rect.center,
                   color=C("text") if enabled else C("disabled_text"))

    def draw(self, screen):
        if not self.open:
            return
        self.mouse = display_manager.get_mouse_pos()

        # 半透明の暗幕
        dim = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
        dim.fill((0, 0, 0, 150))
        screen.blit(dim, (0, 0))

        m = self.MODAL_RECT
        pygame.draw.rect(screen, C("popup"), m, border_radius=14)
        pygame.draw.rect(screen, C("accent"), m, 2, border_radius=14)

        # ヘッダー
        self._text(screen, "詳細設定", 24, topleft=(m.x + 24, m.y + 12))
        self._text(screen, "観察モードの細かい環境・進化・バランス・地形割合を調整できます",
                   13, topleft=(m.x + 136, m.y + 20), color=C("muted"))
        self._draw_button(screen, self.close_rect, "×", size=18)

        # タブバー
        for tab_id, label in TABS:
            rect = self.tab_rects[tab_id]
            active = (tab_id == self.active_tab)
            hovered = (not active) and rect.collidepoint(self.mouse)
            fill = C("button_hover") if active else (C("card_hover") if hovered else C("card_idle"))
            edge = C("accent") if active else (C("button_edge") if hovered else C("surface_edge"))
            pygame.draw.rect(screen, fill, rect, border_radius=8)
            pygame.draw.rect(screen, edge, rect, 2 if active else 1, border_radius=8)
            if active:
                pygame.draw.line(screen, C("accent_bright"),
                                 (rect.x + 12, rect.bottom - 2), (rect.right - 12, rect.bottom - 2), 2)
            shown = f"{label} ●" if has_tab_changes(self.s, tab_id) else label
            self._text(screen, shown, 15, center=rect.center,
                       color=C("text") if active else C("card_text"))

        pygame.draw.line(screen, C("surface_edge"), (m.x + 24, m.y + 93), (m.right - 24, m.y + 93), 1)

        # タブ本体
        if self.active_tab in ("env", "evo", "disease"):
            self._draw_vertical_tab(screen, self.active_tab)
        elif self.active_tab == "balance":
            self._draw_balance_tab(screen)
        elif self.active_tab == "terrain":
            self._draw_terrain_tab(screen)

        # フッター
        pygame.draw.line(screen, C("surface_edge"), (m.x + 24, m.bottom - 65), (m.right - 24, m.bottom - 65), 1)
        self._draw_button(screen, self.reset_tab_rect, "このタブを初期値に戻す", size=14)
        self._draw_button(screen, self.reset_all_rect, "すべて初期値に戻す", size=14)
        self._draw_button(screen, self.done_rect, "完了", size=17, primary=True)

    def _draw_vertical_tab(self, screen, tab_id):
        defaults = default_advanced_settings()
        for key in TAB_KEYS[tab_id]:
            spec = SPEC_BY_KEY[key]
            row = self.row_rects[key]
            enabled = self.is_enabled(key)
            changed = not _values_equal(key, self.s[key], defaults[key])
            pygame.draw.rect(screen, C("surface") if enabled else C("disabled_fill"), row, border_radius=10)
            edge = C("accent") if (enabled and changed) else (C("surface_edge") if enabled else C("disabled_edge"))
            pygame.draw.rect(screen, edge, row, 1, border_radius=10)

            title = f"{spec['label']}  (既定: {format_value(key, defaults[key])})"
            self._text(screen, title, 17, topleft=(row.x + 18, row.y + 11),
                       color=C("text") if enabled else C("disabled_text"))
            desc = spec["desc"] if enabled else self._disabled_reason(key)
            self._text(screen, desc, 13, topleft=(row.x + 18, row.y + 39),
                       color=C("muted") if enabled else C("disabled_text"))
            self._draw_stepper(screen, key, small=False)
        if tab_id == "disease":
            m = self.MODAL_RECT
            note_rect = pygame.Rect(m.x + 24, m.y + 279, m.width - 48, 72)
            pygame.draw.rect(screen, C("card_idle"), note_rect, border_radius=10)
            pygame.draw.rect(screen, C("surface_edge"), note_rect, 1, border_radius=10)
            self._text(screen, "感染症と免疫のしくみ", 15,
                       topleft=(note_rect.x + 18, note_rect.y + 11), color=C("text"))
            self._text(screen, "・感染した個体は潜伏期間のあとに発症し、確率で死亡または回復します。",
                       13, topleft=(note_rect.x + 18, note_rect.y + 32), color=C("muted"))
            self._text(screen, "・免疫遺伝子が高い個体ほど感染しにくくなります（病気のON/OFFは観察モード設定で変更）。",
                       13, topleft=(note_rect.x + 18, note_rect.y + 50), color=C("muted"))

    def _draw_balance_tab(self, screen):
        m = self.MODAL_RECT
        defaults = default_advanced_settings()
        col_w = 398
        headers = (
            ("herb", "草食動物", C("herb"), m.x + 24),
            ("carn", "肉食動物", C("carn"), m.x + 24 + col_w + 16),
        )
        for group, title, badge_color, col_x in headers:
            hdr = pygame.Rect(col_x, m.y + 105, col_w, 32)
            pygame.draw.rect(screen, C("card_idle"), hdr, border_radius=8)
            pygame.draw.rect(screen, C("surface_edge"), hdr, 1, border_radius=8)
            pygame.draw.circle(screen, badge_color, (hdr.x + 16, hdr.centery), 6)
            self._text(screen, title, 17, topleft=(hdr.x + 30, hdr.y + 5), color=C("text"))

            keys = [s["key"] for s in FIELD_SPECS if s["tab"] == "balance" and s.get("group") == group]
            for key in keys:
                spec = SPEC_BY_KEY[key]
                card = self.row_rects[key]
                changed = not _values_equal(key, self.s[key], defaults[key])
                pygame.draw.rect(screen, C("surface"), card, border_radius=10)
                pygame.draw.rect(screen, C("accent") if changed else C("surface_edge"), card, 1, border_radius=10)
                self._text(screen, spec["label"], 15, topleft=(card.x + 14, card.y + 8), color=C("text"))
                lo_txt = format_value(key, spec["lo"])
                hi_txt = format_value(key, spec["hi"])
                self._text(screen, f"{lo_txt}〜{hi_txt}", 12,
                           topright=(card.right - 14, card.y + 10), color=C("muted"))
                self._text(screen, spec["desc"], 12, topleft=(card.x + 14, card.y + 28), color=C("muted"))
                self._draw_stepper(screen, key, small=True)
                self._text(screen, f"既定: {format_value(key, defaults[key])}", 12,
                           topleft=(card.x + 220, card.y + 56), color=C("muted"))

    def _draw_terrain_tab(self, screen):
        defaults = default_advanced_settings()
        land_pct = int(round(self.s["terrain_land_pct"]))
        mountain_pct = int(round(self.s["terrain_mountain_pct"]))
        mountain_count = int(round(self.s["terrain_mountain_count"]))
        river_count = int(round(self.s["terrain_river_count"]))
        desert_pct = int(round(self.s["terrain_desert_pct"]))
        m_max = world_module.mountain_count_max(mountain_pct)
        r_max = world_module.river_count_max(mountain_pct, mountain_count)

        for key in TAB_KEYS["terrain"]:
            spec = SPEC_BY_KEY[key]
            card = self.row_rects[key]
            enabled = self.is_enabled(key)
            changed = not _values_equal(key, self.s[key], defaults[key])
            pygame.draw.rect(screen, C("surface") if enabled else C("disabled_fill"), card, border_radius=9)
            edge = C("accent") if (enabled and changed) else (C("surface_edge") if enabled else C("disabled_edge"))
            pygame.draw.rect(screen, edge, card, 1, border_radius=9)

            self._text(screen, spec["label"], 14, topleft=(card.x + 12, card.y + 6),
                       color=C("text") if enabled else C("disabled_text"))

            if not enabled:
                desc = self._disabled_reason(key)
            elif key == "terrain_land_pct":
                desc = "海なし（全面陸地）" if land_pct >= 100 else f"残りの {100 - land_pct}% は海 (30〜100%)"
            elif key == "terrain_mountain_count":
                desc = f"山の塊の数 (1〜{m_max}個)"
            elif key == "terrain_river_count":
                if mountain_pct >= 80:
                    desc = "山岳地帯を流れる渓谷の川 (0〜3本)"
                else:
                    desc = f"山1つにつき最大3本 (0〜{r_max}本)"
            elif key == "terrain_desert_pct":
                grass_est = max(0, 100 - mountain_pct - desert_pct)
                desc = f"山＋砂漠は100%まで (草原目安 {grass_est}%)"
            else:
                desc = spec["desc"]

            self._text(screen, desc, 11, topleft=(card.x + 12, card.y + 28),
                       color=C("muted") if enabled else C("disabled_text"))

            if key == "terrain_river_width":
                cur_w = self.s[key]
                for opt_val, opt_label in RIVER_WIDTH_OPTIONS:
                    r = self.river_width_rects[opt_val]
                    is_sel = enabled and (cur_w == opt_val)
                    self._draw_button(screen, r, opt_label, size=12, enabled=enabled, active=is_sel)
            else:
                override = None
                if key == "terrain_mountain_count" and mountain_pct <= 0:
                    override = "—"
                elif key == "terrain_mountain_count" and mountain_pct >= 80:
                    override = "1 個"
                self._draw_stepper(screen, key, small=True, display_override=override)

        # 右半分：リアルタイム地形予想図
        pp = self.preview_panel_rect
        pygame.draw.rect(screen, C("surface"), pp, border_radius=10)
        pygame.draw.rect(screen, C("surface_edge"), pp, 1, border_radius=10)
        self._text(screen, "地形の予想図（リアルタイム）", 14, center=(pp.centerx, pp.y + 16), color=C("text"))

        self._ensure_terrain_preview()
        fr = self.preview_frame_rect
        pygame.draw.rect(screen, C("image_bg"), fr, border_radius=8)
        if self._preview_surface is not None:
            screen.blit(self._preview_surface, (fr.x + 3, fr.y + 3))
        pygame.draw.rect(screen, C("image_edge"), fr, 2, border_radius=8)

        # 予想比率＋色凡例（2行に整理）
        counts = (self._preview_info or {}).get("counts", {})
        total_cells = max(1, self.PREVIEW_GRID * self.PREVIEW_GRID)
        row1 = (("sea", "海"), ("grassland", "草原"), ("mountain", "山"))
        row2 = (("desert", "砂漠"), ("river", "川"))
        for row_idx, items in enumerate((row1, row2)):
            ly = fr.bottom + 9 + row_idx * 21
            parts = []
            total_w = 0
            for z, label in items:
                pct = int(round(100.0 * counts.get(z, 0) / total_cells))
                txt_surf = self.fonts[12].render(f"{label} {pct}%", True, C("text"))
                parts.append((z, txt_surf))
                total_w += 14 + txt_surf.get_width() + 14
            total_w -= 14
            lx = pp.centerx - total_w // 2
            for z, txt_surf in parts:
                sw = pygame.Rect(lx, ly + 2, 11, 11)
                pygame.draw.rect(screen, pixel_art.TERRAIN_PALETTE[z]["base"], sw, border_radius=2)
                pygame.draw.rect(screen, C("surface_edge"), sw, 1, border_radius=2)
                screen.blit(txt_surf, (lx + 15, ly))
                lx += 14 + txt_surf.get_width() + 14

        self._draw_button(screen, self.reroll_rect, "別の地形例を見る", size=14)
