# =============================================
# experiment.py — 条件を変えた自動比較実験
#   python experiment.py              : 気温を変えた比較 (既定)
#   python experiment.py seasons      : 季節変化 vs 固定気温
#   python experiment.py disease      : 病気なし vs あり (低代謝へのデメリット検証)
#   python experiment.py disease 4 24 : シード4件・24世代で軽く確認
# 結果はCSVと比較グラフに出力する
# =============================================

import os
import csv
import sys
import numpy as np
import matplotlib.pyplot as plt
import japanize_matplotlib
import config
from world import World

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CSV_PATH   = os.path.join(SCRIPT_DIR, "experiment_results.csv")
GRAPH_PATH = os.path.join(SCRIPT_DIR, "experiment_comparison.png")

TEMPERATURES = [5.0, 15.0, 25.0, 35.0]
GENERATIONS  = 50
MAX_RETRIES  = 3   # 絶滅した場合、別シードで最大3回リトライする


# --------------------------------------------------
# 1回分の実験を実行する
# --------------------------------------------------
# 四季は常時有効なので、固定気温の実験ではTEMP_SUMMER=TEMP_WINTER=固定気温にして一時的に無効化する
DEFAULT_TEMP_SUMMER = config.TEMP_SUMMER
DEFAULT_TEMP_WINTER = config.TEMP_WINTER


def _set_fixed_temperature(temp):
    config.TEMP_SUMMER = temp
    config.TEMP_WINTER = temp
    config.TEMPERATURE = temp


def _restore_seasons():
    config.TEMP_SUMMER = DEFAULT_TEMP_SUMMER
    config.TEMP_WINTER = DEFAULT_TEMP_WINTER


def run_once(temp, seed):
    np.random.seed(seed)
    _set_fixed_temperature(temp)
    world = World()
    extinct = False
    try:
        for _ in range(GENERATIONS):
            world.run_generation()
            h = world.history
            if h["herbivore_count"][-1] == 0 or h["carnivore_count"][-1] == 0:
                extinct = True
                break
    finally:
        _restore_seasons()
    return world.history, extinct


# --------------------------------------------------
# 1つの気温条件を実行し、絶滅したら別シードでリトライする
# --------------------------------------------------
def run_temperature(temp_index, temp):
    history, extinct, seed = None, True, None
    for attempt in range(MAX_RETRIES + 1):
        seed = 1000 + temp_index * 100 + attempt
        history, extinct = run_once(temp, seed)
        status = "絶滅" if extinct else "生存"
        print(
            f"  attempt {attempt + 1}/{MAX_RETRIES + 1} (seed={seed}): {status}"
            f" (最終世代 herb={history['herbivore_count'][-1]}"
            f" carn={history['carnivore_count'][-1]})"
        )
        if not extinct:
            break
    return history, extinct, seed


# --------------------------------------------------
# NaNをCSVに書き込みやすい形に変換する
# --------------------------------------------------
def _clean(value):
    if isinstance(value, float) and np.isnan(value):
        return ""
    return value


# --------------------------------------------------
# CSVに保存
# --------------------------------------------------
def save_csv(rows):
    fieldnames = [
        "temperature", "seed", "generation",
        "herbivore_count", "carnivore_count",
        "herb_cold_resistance", "carn_cold_resistance",
        "herb_speed", "carn_speed",
        "herb_metabolism", "carn_metabolism",
        "herb_river_tolerance", "carn_river_tolerance",
        "herb_mountain_tolerance", "carn_mountain_tolerance",
        "extinct",
    ]
    with open(CSV_PATH, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    print(f"\nCSVを保存しました: {CSV_PATH}")


# --------------------------------------------------
# 4条件を重ねた比較グラフを保存
# --------------------------------------------------
def save_graph(all_histories):
    colors = {5.0: "#1976d2", 15.0: "#388e3c", 25.0: "#f57c00", 35.0: "#d32f2f"}
    fig, axes = plt.subplots(8, 2, figsize=(13, 33))
    fig.suptitle("気温別 比較実験結果", fontsize=14)

    for temp, h in all_histories.items():
        color = colors.get(temp)
        label = f"{int(temp)}°C"
        axes[0, 0].plot(h["generation"], h["herbivore_count"], color=color, label=label, linewidth=1.8)
        axes[0, 1].plot(h["generation"], h["carnivore_count"], color=color, label=label, linewidth=1.8)
        axes[1, 0].plot(h["generation"], h["herb_cold_resistance"], color=color, label=label, linewidth=1.8)
        axes[1, 1].plot(h["generation"], h["carn_cold_resistance"], color=color, label=label, linewidth=1.8)
        axes[2, 0].plot(h["generation"], h["herb_speed"], color=color, label=label, linewidth=1.8)
        axes[2, 1].plot(h["generation"], h["carn_speed"], color=color, label=label, linewidth=1.8)
        axes[3, 0].plot(h["generation"], h["herb_metabolism"], color=color, label=label, linewidth=1.8)
        axes[3, 1].plot(h["generation"], h["carn_metabolism"], color=color, label=label, linewidth=1.8)
        axes[4, 0].plot(h["generation"], h["herb_river_tolerance"], color=color, label=label, linewidth=1.8)
        axes[4, 1].plot(h["generation"], h["carn_river_tolerance"], color=color, label=label, linewidth=1.8)
        axes[5, 0].plot(h["generation"], h["herb_mountain_tolerance"], color=color, label=label, linewidth=1.8)
        axes[5, 1].plot(h["generation"], h["carn_mountain_tolerance"], color=color, label=label, linewidth=1.8)

        # ゾーン適応の比較: 全体平均(実線) vs ゾーン内平均(破線)
        axes[6, 0].plot(h["generation"], h["herb_mountain_tolerance"], color=color,
                         linestyle="-", linewidth=1.8, label=f"{label} 全体")
        axes[6, 0].plot(h["generation"], h["herb_mountain_tolerance_in_zone"], color=color,
                         linestyle="--", linewidth=1.8, label=f"{label} 山ゾーン内")
        axes[6, 1].plot(h["generation"], h["carn_mountain_tolerance"], color=color,
                         linestyle="-", linewidth=1.8, label=f"{label} 全体")
        axes[6, 1].plot(h["generation"], h["carn_mountain_tolerance_in_zone"], color=color,
                         linestyle="--", linewidth=1.8, label=f"{label} 山ゾーン内")
        axes[7, 0].plot(h["generation"], h["herb_river_tolerance"], color=color,
                         linestyle="-", linewidth=1.8, label=f"{label} 全体")
        axes[7, 0].plot(h["generation"], h["herb_river_tolerance_in_zone"], color=color,
                         linestyle="--", linewidth=1.8, label=f"{label} 川ゾーン内")
        axes[7, 1].plot(h["generation"], h["carn_river_tolerance"], color=color,
                         linestyle="-", linewidth=1.8, label=f"{label} 全体")
        axes[7, 1].plot(h["generation"], h["carn_river_tolerance_in_zone"], color=color,
                         linestyle="--", linewidth=1.8, label=f"{label} 川ゾーン内")

    axes[0, 0].set_title("草食動物の個体数")
    axes[0, 1].set_title("肉食動物の個体数")
    axes[1, 0].set_title("草食動物の耐寒性(平均)")
    axes[1, 1].set_title("肉食動物の耐寒性(平均)")
    axes[2, 0].set_title("草食動物のspeed(平均)")
    axes[2, 1].set_title("肉食動物のspeed(平均)")
    axes[3, 0].set_title("草食動物のmetabolism(平均)")
    axes[3, 1].set_title("肉食動物のmetabolism(平均)")
    axes[4, 0].set_title("草食動物のriver_tolerance(平均)")
    axes[4, 1].set_title("肉食動物のriver_tolerance(平均)")
    axes[5, 0].set_title("草食動物のmountain_tolerance(平均)")
    axes[5, 1].set_title("肉食動物のmountain_tolerance(平均)")
    axes[6, 0].set_title("草食動物の山耐性: 全体 vs 山ゾーン内")
    axes[6, 1].set_title("肉食動物の山耐性: 全体 vs 山ゾーン内")
    axes[7, 0].set_title("草食動物の川耐性: 全体 vs 川ゾーン内")
    axes[7, 1].set_title("肉食動物の川耐性: 全体 vs 川ゾーン内")

    axes[0, 0].set_ylabel("個体数")
    axes[0, 1].set_ylabel("個体数")
    for row in range(1, 8):
        axes[row, 0].set_ylabel("遺伝子の値 (0〜1)")
        axes[row, 1].set_ylabel("遺伝子の値 (0〜1)")
        axes[row, 0].set_ylim(0, 1)
        axes[row, 1].set_ylim(0, 1)

    for ax in axes.flat:
        ax.set_xlabel("世代")
        ax.legend(fontsize=7)
        ax.grid(alpha=0.3)

    plt.tight_layout()
    plt.savefig(GRAPH_PATH, dpi=150, bbox_inches="tight")
    print(f"比較グラフを保存しました: {GRAPH_PATH}")


# --------------------------------------------------
# エントリーポイント
# --------------------------------------------------
def main():
    all_rows = []
    all_histories = {}

    for temp_index, temp in enumerate(TEMPERATURES):
        print(f"\n=== 気温 {temp}°C の実験開始 ===")
        history, extinct, seed = run_temperature(temp_index, temp)
        all_histories[temp] = history

        for i, gen in enumerate(history["generation"]):
            all_rows.append({
                "temperature":          temp,
                "seed":                 seed,
                "generation":           gen,
                "herbivore_count":      history["herbivore_count"][i],
                "carnivore_count":      history["carnivore_count"][i],
                "herb_cold_resistance": _clean(history["herb_cold_resistance"][i]),
                "carn_cold_resistance": _clean(history["carn_cold_resistance"][i]),
                "herb_speed":           _clean(history["herb_speed"][i]),
                "carn_speed":           _clean(history["carn_speed"][i]),
                "herb_metabolism":      _clean(history["herb_metabolism"][i]),
                "carn_metabolism":      _clean(history["carn_metabolism"][i]),
                "herb_river_tolerance": _clean(history["herb_river_tolerance"][i]),
                "carn_river_tolerance": _clean(history["carn_river_tolerance"][i]),
                "herb_mountain_tolerance": _clean(history["herb_mountain_tolerance"][i]),
                "carn_mountain_tolerance": _clean(history["carn_mountain_tolerance"][i]),
                "extinct":              extinct,
            })

        if extinct:
            print(f"-> 気温{temp}°C: {MAX_RETRIES + 1}回試行してもすべて絶滅 (絶滅として記録)")
        else:
            print(
                f"-> 気温{temp}°C: 生存 (最終世代 "
                f"herb={history['herbivore_count'][-1]} "
                f"carn={history['carnivore_count'][-1]})"
            )

    save_csv(all_rows)
    save_graph(all_histories)


# =============================================
# 季節変化モードの実験 (python experiment.py seasons)
# 季節変化(TEMP_SUMMER/WINTERそのまま)で100世代走らせ、固定気温(15℃・35℃)と比較する
# =============================================
SEASON_GENERATIONS = 100
SEASON_SEEDS       = 5
SEASON_CSV_PATH    = os.path.join(SCRIPT_DIR, "experiment_seasons.csv")
SEASON_GRAPH_PATH  = os.path.join(SCRIPT_DIR, "experiment_seasons.png")
SEASON_CONDITIONS  = [("季節変化", None), ("固定15°C", 15.0), ("固定35°C", 35.0)]
SEASON_COLORS      = {"季節変化": "#d81b60", "固定15°C": "#388e3c", "固定35°C": "#d32f2f"}


def run_season_once(temp, seed):
    """temp=Noneなら季節変化ON、数値なら固定気温。戻り値: (history, 絶滅したか)"""
    np.random.seed(seed)
    if temp is not None:
        _set_fixed_temperature(temp)
    world = World()
    extinct = False
    try:
        for _ in range(SEASON_GENERATIONS):
            world.run_generation()
            h = world.history
            if h["herbivore_count"][-1] == 0 or h["carnivore_count"][-1] == 0:
                extinct = True
                break
    finally:
        _restore_seasons()
    return world.history, extinct


def _mean_over_seeds(histories, key):
    arr = np.full((len(histories), SEASON_GENERATIONS), np.nan)
    for i, h in enumerate(histories):
        vals = h[key]
        arr[i, :len(vals)] = vals
    with np.errstate(all="ignore"):
        return np.nanmean(arr, axis=0)


def season_main():
    rows = []
    results = {}
    original_temp = config.TEMPERATURE
    for name, temp in SEASON_CONDITIONS:
        print(f"\n=== {name} ({SEASON_GENERATIONS}世代 x {SEASON_SEEDS}シード) ===")
        histories, survived = [], 0
        for s in range(SEASON_SEEDS):
            seed = 5000 + s
            history, extinct = run_season_once(temp, seed)
            histories.append(history)
            survived += (not extinct)
            print(f"  seed={seed}: {'絶滅' if extinct else '共存'}"
                  f" (最終 herb={history['herbivore_count'][-1]} carn={history['carnivore_count'][-1]}"
                  f" / {len(history['generation'])}世代)")
            for i, gen in enumerate(history["generation"]):
                rows.append({
                    "condition": name, "seed": seed, "generation": gen,
                    "temperature": round(history["temperature"][i], 3),
                    "herbivore_count": history["herbivore_count"][i],
                    "carnivore_count": history["carnivore_count"][i],
                    "herb_cold_resistance": _clean(history["herb_cold_resistance"][i]),
                    "carn_cold_resistance": _clean(history["carn_cold_resistance"][i]),
                    "extinct": extinct,
                })
        results[name] = histories
        print(f"-> {name}: 共存率 {survived}/{SEASON_SEEDS} ({survived / SEASON_SEEDS * 100:.0f}%)")
    config.TEMPERATURE = original_temp

    with open(SEASON_CSV_PATH, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    print(f"\nCSVを保存しました: {SEASON_CSV_PATH}")

    gens = np.arange(1, SEASON_GENERATIONS + 1)
    fig, axes = plt.subplots(4, 1, figsize=(11, 16), sharex=True)
    fig.suptitle(f"季節変化 vs 固定気温 (平均, {SEASON_SEEDS}シード)", fontsize=14)
    panels = [
        ("temperature", "気温 (°C)", axes[0]),
        ("herbivore_count", "草食動物の個体数", axes[1]),
        ("carnivore_count", "肉食動物の個体数", axes[2]),
    ]
    for name, histories in results.items():
        color = SEASON_COLORS[name]
        for key, ylabel, ax in panels:
            ax.plot(gens, _mean_over_seeds(histories, key), color=color, label=name, linewidth=1.8)
            ax.set_ylabel(ylabel)
        axes[3].plot(gens, _mean_over_seeds(histories, "herb_cold_resistance"), color=color,
                     linestyle="-", label=f"{name} 草食", linewidth=1.8)
        axes[3].plot(gens, _mean_over_seeds(histories, "carn_cold_resistance"), color=color,
                     linestyle="--", label=f"{name} 肉食", linewidth=1.8)
    axes[3].set_ylabel("耐寒性(平均)")
    axes[3].set_ylim(0, 1)
    axes[3].set_xlabel("世代")
    for ax in axes:
        ax.legend(fontsize=8)
        ax.grid(alpha=0.3)
    plt.tight_layout()
    plt.savefig(SEASON_GRAPH_PATH, dpi=150, bbox_inches="tight")
    print(f"グラフを保存しました: {SEASON_GRAPH_PATH}")


# =============================================
# 病気の比較実験 (python experiment.py disease)
# 同じシードで「病気なし／あり」を走らせ、低代謝へのデメリットを測る。
# 条件を揃えるため、両条件でシードを共通にしている。
# =============================================
DISEASE_GENERATIONS = 60          # 5年 (1年 = 12世代)
DISEASE_SEEDS       = 10
DISEASE_SEED_BASE   = 20000
DISEASE_CSV_PATH    = os.path.join(SCRIPT_DIR, "experiment_disease.csv")
DISEASE_GRAPH_PATH  = os.path.join(SCRIPT_DIR, "experiment_disease.png")
DISEASE_CONDITIONS  = (("病気なし", False), ("病気あり", True))
DISEASE_COLORS      = {"病気なし": "#1565c0", "病気あり": "#c62828"}


def run_disease_once(seed, disease_enabled, generations=DISEASE_GENERATIONS):
    """1回分。np.random.seed を固定し、DISEASE_ENABLED だけを変えて走らせる。"""
    np.random.seed(seed)
    original = config.DISEASE_ENABLED
    config.DISEASE_ENABLED = disease_enabled
    try:
        world = World()
        extinct_at = None
        for gen in range(generations):
            world.run_generation()
            h = world.history
            if h["herbivore_count"][-1] == 0 or h["carnivore_count"][-1] == 0:
                extinct_at = gen + 1
                break
        return world.history, extinct_at
    finally:
        config.DISEASE_ENABLED = original


def _disease_worker(job):
    """並列実行用 (モジュール先頭レベルの関数であること)。"""
    condition, seed, generations = job
    history, extinct_at = run_disease_once(seed, condition == "病気あり", generations)
    return condition, seed, history, extinct_at


def _series(history, key, generations, fill=0):
    """世代ごとの値を長さ generations に揃える。

    fill=0 は個体数 (絶滅後は0匹)。代謝など「不明」を表したい系列は fill=float("nan")。
    """
    values = list(history[key])
    filled = values + [fill] * (generations - len(values))
    return filled[:generations]


def _mean_series(results, key, generations, fill=0):
    """シード平均。NaN は「その世代の記録なし」として無視する。"""
    if not results:
        return np.zeros(generations)
    with np.errstate(all="ignore"):
        return np.nanmean([_series(h, key, generations, fill) for _, _, h, _ in results], axis=0)


def disease_main(seeds=DISEASE_SEEDS, generations=DISEASE_GENERATIONS):
    from concurrent.futures import ProcessPoolExecutor

    print(f"\n=== 病気の比較: {seeds}シード x {generations}世代 ===")
    print(f"感染: 半径{config.DISEASE_CONTACT_RADIUS}マス / "
          f"感染者1匹あたり {config.DISEASE_INFECTION_CHANCE}/ステップ (免疫0) / "
          f"潜伏 {config.DISEASE_INCUBATION_STEPS}ステップ / "
          f"発症後 死亡{config.DISEASE_DEATH_CHANCE}・回復{config.DISEASE_RECOVERY_CHANCE} per step")
    print(f"免疫: 維持コスト {config.IMMUNITY_ENERGY_COST}/ステップ (免疫1.0)")

    # 同じシードを両条件で使う
    jobs = [(name, DISEASE_SEED_BASE + i, generations)
            for name, _ in DISEASE_CONDITIONS for i in range(seeds)]
    workers = min(8, os.cpu_count() or 1)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        rows = list(pool.map(_disease_worker, jobs))

    results = {name: [r for r in rows if r[0] == name] for name, _ in DISEASE_CONDITIONS}
    summary = {}
    for name, _ in DISEASE_CONDITIONS:
        group = results[name]
        finals_h = [_series(h, "herbivore_count", generations)[-1] for _, _, h, _ in group]
        finals_c = [_series(h, "carnivore_count", generations)[-1] for _, _, h, _ in group]
        metab_h = [np.nanmean(_series(h, "herb_metabolism", generations)[-12:]) for _, _, h, _ in group]
        metab_c = [np.nanmean(_series(h, "carn_metabolism", generations)[-12:]) for _, _, h, _ in group]
        immune_h = [np.nanmean(_series(h, "herb_immunity", generations, float("nan"))[-12:]) for _, _, h, _ in group]
        immune_c = [np.nanmean(_series(h, "carn_immunity", generations, float("nan"))[-12:]) for _, _, h, _ in group]
        deaths_h = [np.nansum(_series(h, "herb_disease_deaths", generations)) for _, _, h, _ in group]
        deaths_c = [np.nansum(_series(h, "carn_disease_deaths", generations)) for _, _, h, _ in group]
        extinct = [a for _, _, _, a in group if a]
        summary[name] = {"herb": np.mean(finals_h), "carn": np.mean(finals_c),
                         "metab_h": np.nanmean(metab_h), "metab_c": np.nanmean(metab_c),
                         "immune_h": np.nanmean(immune_h), "immune_c": np.nanmean(immune_c)}
        print(f"\n--- {name} ---")
        print(f"  最終 草食 平均 {np.mean(finals_h):7.1f} (最小 {min(finals_h)} / 最大 {max(finals_h)})")
        print(f"  最終 肉食 平均 {np.mean(finals_c):7.1f} (最小 {min(finals_c)} / 最大 {max(finals_c)})")
        print(f"  最後の1年の平均: 代謝 草食 {np.nanmean(metab_h):.3f} / 肉食 {np.nanmean(metab_c):.3f}"
              f"  免疫 草食 {np.nanmean(immune_h):.3f} / 肉食 {np.nanmean(immune_c):.3f}")
        print(f"  病気での死亡 (1回あたり平均): 草食 {np.mean(deaths_h):.0f} / 肉食 {np.mean(deaths_c):.0f}")
        print(f"  途中絶滅: {len(extinct)}/{seeds}" + (f" (世代 {sorted(extinct)})" if extinct else ""))

    a, b = summary["病気なし"], summary["病気あり"]
    print("\n--- 病気の効果 (なし → あり) ---")
    print(f"  草食: {a['herb']:.1f} → {b['herb']:.1f} ({b['herb'] - a['herb']:+.1f})")
    print(f"  肉食: {a['carn']:.1f} → {b['carn']:.1f} ({b['carn'] - a['carn']:+.1f})")
    print(f"  代謝 草食: {a['metab_h']:.3f} → {b['metab_h']:.3f} "
          f"({b['metab_h'] - a['metab_h']:+.3f}、上がれば狙い通り)")
    print(f"  代謝 肉食: {a['metab_c']:.3f} → {b['metab_c']:.3f} "
          f"({b['metab_c'] - a['metab_c']:+.3f})")
    print(f"  免疫 草食: {a['immune_h']:.3f} → {b['immune_h']:.3f} "
          f"({b['immune_h'] - a['immune_h']:+.3f}、上がれば病気が効いている)")
    print(f"  免疫 肉食: {a['immune_c']:.3f} → {b['immune_c']:.3f} "
          f"({b['immune_c'] - a['immune_c']:+.3f})")

    with open(DISEASE_CSV_PATH, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["condition", "seed", "generation", "herbivore_count", "carnivore_count",
                         "herb_metabolism", "carn_metabolism",
                         "herb_immunity", "carn_immunity",
                         "herb_disease_deaths", "carn_disease_deaths", "extinct_at"])
        for name, _ in DISEASE_CONDITIONS:
            for _, seed, history, extinct_at in results[name]:
                for i in range(len(history["generation"])):
                    writer.writerow([name, seed, history["generation"][i],
                                     history["herbivore_count"][i], history["carnivore_count"][i],
                                     _clean(history["herb_metabolism"][i]),
                                     _clean(history["carn_metabolism"][i]),
                                     _clean(history["herb_immunity"][i]),
                                     _clean(history["carn_immunity"][i]),
                                     history["herb_disease_deaths"][i],
                                     history["carn_disease_deaths"][i], extinct_at or ""])
    print(f"\nCSVを保存しました: {DISEASE_CSV_PATH}")

    gens = np.arange(1, generations + 1)
    fig, axes = plt.subplots(6, 1, figsize=(11, 22), sharex=True)
    fig.suptitle(f"病気なし vs あり ({seeds}シード平均)", fontsize=14)
    panels = (("herbivore_count", "草食動物の個体数", axes[0]),
              ("carnivore_count", "肉食動物の個体数", axes[1]),
              ("herb_immunity", "草食動物の免疫(平均)", axes[2]),
              ("carn_immunity", "肉食動物の免疫(平均)", axes[3]),
              ("herb_metabolism", "草食動物の代謝(平均)", axes[4]),
              ("carn_metabolism", "肉食動物の代謝(平均)", axes[5]))
    for name, _ in DISEASE_CONDITIONS:
        for key, ylabel, ax in panels:
            fill = 0 if key.endswith("_count") else float("nan")
            ax.plot(gens, _mean_series(results[name], key, generations, fill),
                    color=DISEASE_COLORS[name], label=name, linewidth=1.8)
            ax.set_ylabel(ylabel)
    for ax in axes:
        ax.legend(fontsize=8)
        ax.grid(alpha=0.3)
    axes[-1].set_xlabel("世代")
    plt.tight_layout()
    plt.savefig(DISEASE_GRAPH_PATH, dpi=150, bbox_inches="tight")
    print(f"比較グラフを保存しました: {DISEASE_GRAPH_PATH}")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "seasons":
        season_main()
    elif len(sys.argv) > 1 and sys.argv[1] == "disease":
        # 任意: python experiment.py disease [シード数] [世代数]
        seeds = int(sys.argv[2]) if len(sys.argv) > 2 else DISEASE_SEEDS
        gens = int(sys.argv[3]) if len(sys.argv) > 3 else DISEASE_GENERATIONS
        disease_main(seeds, gens)
    else:
        main()