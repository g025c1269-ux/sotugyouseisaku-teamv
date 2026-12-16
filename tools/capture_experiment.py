"""捕獲成功率パラメータの比較実験。

条件ごとに世界を作り直し、世代を進めて個体数・捕食成功率・速度遺伝子を記録する。
結果は docs/capture_experiment/ に CSV と JSON で保存する。

使い方 (Windows):
    python tools/capture_experiment.py
    set "CAPTURE_GENS=60" && set "CAPTURE_SUBSET=long" && set "CAPTURE_TAG=_long" && python tools/capture_experiment.py

環境変数:
    CAPTURE_GENS   世代数 (既定 24)
    CAPTURE_SEEDS  カンマ区切りのシード (既定 1,2)
    CAPTURE_TAG    出力ファイル名の接尾辞
    CAPTURE_SUBSET long / low で条件を絞る
"""
import csv
import json
import math
import os
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import numpy as np

import config
from world import World

OUT_DIR = os.path.join(ROOT, "docs", "capture_experiment")

GENERATIONS = int(os.environ.get("CAPTURE_GENS", "24"))
CONDITIONS = [
    # label, base, speed_coef, min, max
    ("always(旧仕様)", 1.0, 0.0, 1.0, 1.0),
    ("base0.8", 0.8, 0.5, 0.05, 0.95),
    ("base0.7", 0.7, 0.5, 0.05, 0.95),
    ("base0.6", 0.6, 0.5, 0.05, 0.95),
    ("base0.5", 0.5, 0.5, 0.05, 0.95),
    ("base0.3", 0.3, 0.5, 0.05, 0.95),
    ("base0.2", 0.2, 0.5, 0.05, 0.95),
    ("base0.7_coef0", 0.7, 0.0, 0.05, 0.95),
]
SEEDS = [int(x) for x in os.environ.get("CAPTURE_SEEDS", "1,2").split(",")]
TAG = os.environ.get("CAPTURE_TAG", "")
if os.environ.get("CAPTURE_SUBSET") == "long":
    CONDITIONS = [c for c in CONDITIONS if c[0] in ("always(旧仕様)", "base0.7", "base0.5")]
elif os.environ.get("CAPTURE_SUBSET") == "low":
    CONDITIONS = [c for c in CONDITIONS if c[0] in ("base0.3", "base0.2")]


def _count(world, kind):
    return sum(1 for o in world.organisms if o.org_type == kind)


def run_one(args):
    label, base, coef, lo, hi, seed = args
    config.CARNIVORE_CAPTURE_BASE_SUCCESS = base
    config.CARNIVORE_CAPTURE_SPEED_COEF = coef
    config.CARNIVORE_CAPTURE_MIN_SUCCESS = lo
    config.CARNIVORE_CAPTURE_MAX_SUCCESS = hi
    config.HUNT_COOLDOWN_STEPS = 3
    config.HUNT_ESCAPE_DISTANCE = 2

    np.random.seed(seed)
    world = World()

    steps = []
    extinct_gen = None
    extinct_species = ""
    for g in range(GENERATIONS):
        world.run_generation()
        h, c = _count(world, "herbivore"), _count(world, "carnivore")
        rate = world.history["carn_hunt_success_rate"][-1]
        steps.append({
            "gen": g + 1,
            "herb": h,
            "carn": c,
            "hunt_rate": None if (rate is None or (isinstance(rate, float) and math.isnan(rate))) else rate,
        })
        if extinct_gen is None and (h == 0 or c == 0):
            extinct_gen = g + 1
            extinct_species = "herbivore" if h == 0 else "carnivore"
            break

    herbs = [o for o in world.organisms if o.org_type == "herbivore"]
    carns = [o for o in world.organisms if o.org_type == "carnivore"]
    rates = [s["hunt_rate"] for s in steps if s["hunt_rate"] is not None]
    attempts_total = world.hunt_attempts
    successes_total = world.hunt_successes
    return {
        "label": label, "base": base, "coef": coef, "seed": seed,
        "generations_run": len(steps),
        "herb_final": len(herbs), "carn_final": len(carns),
        "extinct_gen": extinct_gen, "extinct_species": extinct_species,
        "hunt_attempts": attempts_total, "hunt_successes": successes_total,
        "hunt_rate_overall": successes_total / attempts_total if attempts_total else None,
        "hunt_rate_gen_mean": float(np.mean(rates)) if rates else None,
        "herb_speed_final": float(np.mean([o.genes["speed"] for o in herbs])) if herbs else None,
        "carn_speed_final": float(np.mean([o.genes["speed"] for o in carns])) if carns else None,
        "steps": steps,
    }


def _fmt(v):
    return "" if v is None else f"{v:.4f}"


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    tasks = [(label, base, coef, lo, hi, seed)
             for label, base, coef, lo, hi in CONDITIONS
             for seed in SEEDS]
    workers = max(1, min(4, os.cpu_count() or 1))
    print(f"running {len(tasks)} runs on {workers} workers...", flush=True)
    results = []
    with ProcessPoolExecutor(max_workers=workers) as ex:
        futures = {ex.submit(run_one, t): t for t in tasks}
        for fut in as_completed(futures):
            r = fut.result()
            results.append(r)
            print(f"done {r['label']} seed={r['seed']} gens={r['generations_run']} "
                  f"h={r['herb_final']} c={r['carn_final']} "
                  f"rate={_fmt(r['hunt_rate_overall'])}", flush=True)

    prefix = f"capture_g{GENERATIONS}{TAG}"
    out_csv = os.path.join(OUT_DIR, prefix + ".csv")
    with open(out_csv, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["condition", "base", "speed_coef", "seed", "generations_run",
                         "herb_final", "carn_final", "extinct_gen", "extinct_species",
                         "hunt_attempts", "hunt_successes", "hunt_rate_overall",
                         "hunt_rate_gen_mean", "herb_speed_final", "carn_speed_final"])
        for r in results:
            writer.writerow([r["label"], r["base"], r["coef"], r["seed"], r["generations_run"],
                             r["herb_final"], r["carn_final"], r["extinct_gen"] or "",
                             r["extinct_species"], r["hunt_attempts"], r["hunt_successes"],
                             _fmt(r["hunt_rate_overall"]), _fmt(r["hunt_rate_gen_mean"]),
                             _fmt(r["herb_speed_final"]), _fmt(r["carn_speed_final"])])

    summary = []
    for label, base, coef, lo, hi in CONDITIONS:
        rows = [r for r in results if r["label"] == label]
        summary.append({
            "label": label, "base": base, "speed_coef": coef, "runs": len(rows),
            "extinctions": sum(1 for r in rows if r["extinct_gen"]),
            "extinct_gens": [r["extinct_gen"] for r in rows if r["extinct_gen"]],
            "mean_generations_run": float(np.mean([r["generations_run"] for r in rows])),
            "mean_herb_final": float(np.mean([r["herb_final"] for r in rows])),
            "mean_carn_final": float(np.mean([r["carn_final"] for r in rows])),
            "mean_hunt_rate": float(np.mean([r["hunt_rate_overall"] for r in rows if r["hunt_rate_overall"] is not None])),
            "mean_herb_speed": float(np.mean([r["herb_speed_final"] for r in rows if r["herb_speed_final"] is not None])),
            "mean_carn_speed": float(np.mean([r["carn_speed_final"] for r in rows if r["carn_speed_final"] is not None])),
        })

    out_json = os.path.join(OUT_DIR, prefix + "_summary.json")
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump({"generations": GENERATIONS, "seeds": SEEDS,
                   "conditions": CONDITIONS, "summary": summary, "runs": results},
                  f, ensure_ascii=False, indent=2)

    print("\n=== SUMMARY ===")
    print("condition          | extinct | mean_gen | herb_final | carn_final | hunt_rate | herb_speed | carn_speed")
    for s in summary:
        print(f"{s['label']:<18} | {s['extinctions']}/{s['runs']:<5} | {s['mean_generations_run']:8.1f} | "
              f"{s['mean_herb_final']:10.1f} | {s['mean_carn_final']:10.1f} | "
              f"{s['mean_hunt_rate']:9.3f} | {s['mean_herb_speed']:10.3f} | {s['mean_carn_speed']:10.3f}")
    print(f"\nsaved: {out_csv}\nsaved: {out_json}")


if __name__ == "__main__":
    main()
