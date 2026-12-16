"""群れ率 (herding) の比較実験。

検証ルール.txt のレベル1: 24世代 × 3シード (1000〜1002)
環境変数で条件を変えられる:
    HERD_GENS    世代数 (既定 24)
    HERD_SEEDS   カンマ区切りのシード (既定 1000,1001,1002)
    HERD_SET     l1 / l2 / l3 (条件セット。既定 l1)
    HERD_TAG     出力ファイル名の接尾辞
"""
import copy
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

OUT_DIR = os.path.join(ROOT, "docs", "herding_experiment")

HERD_KEYS = (
    "HERD_ENABLED", "HERDING_RATE", "HERD_RADIUS", "HERD_SEPARATION_RADIUS",
    "HERD_COHESION_CHANCE_SCALE", "HERD_DENSITY_SCALE", "HERD_DILUTION_COEF",
    "HERD_DILUTION_MAX", "HERD_PREDATOR_COMPETITION_COEF", "HERD_PREDATOR_COMPETITION_MAX",
    "HERD_COMPETITION_COEF", "HERD_COMPETITION_MAX",
)

# 条件名 -> config の上書き (HERDING_RATE だけを変える)
OFF = {"HERD_ENABLED": False, "HERDING_RATE": 0.0}
WEAK = {"HERD_ENABLED": True, "HERDING_RATE": 0.25}
STANDARD = {"HERD_ENABLED": True, "HERDING_RATE": 0.5}
STRONG = {"HERD_ENABLED": True, "HERDING_RATE": 0.75}

SETS = {
    "l1": [("off", OFF), ("standard", STANDARD)],
    "l2": [("off", OFF), ("weak", WEAK), ("standard", STANDARD), ("strong", STRONG)],
    "l2core": [("off", OFF), ("standard", STANDARD)],
    "l3": [("off", OFF), ("standard", STANDARD)],
}
DEFAULT_GENS = {"l1": 24, "l2": 50, "l2core": 50, "l3": 100}
DEFAULT_SEEDS = {
    "l1": [1000, 1001, 1002],
    "l2": [2000, 2001, 2002, 2003, 2004],
    "l2core": [2000, 2001, 2002, 2003, 2004],
    "l3": [5000, 5001, 5002, 5003, 5004, 5005, 5006, 5007, 5008, 5009, 5010, 5011],
}

HERD_SET = os.environ.get("HERD_SET", "l1")
GENERATIONS = int(os.environ.get("HERD_GENS", DEFAULT_GENS[HERD_SET]))
SEEDS = [int(x) for x in os.environ.get("HERD_SEEDS", ",".join(map(str, DEFAULT_SEEDS[HERD_SET]))).split(",")]
TAG = os.environ.get("HERD_TAG", "")
CONDITIONS = SETS[HERD_SET]


def _reset_herd_config():
    for key in HERD_KEYS:
        setattr(config, key, copy.deepcopy(config.DEFAULT_VALUES[key]))


def _count(world, kind):
    return sum(1 for o in world.organisms if o.org_type == kind)


def run_one(args):
    label, overrides, seed = args
    _reset_herd_config()
    for key, value in overrides.items():
        setattr(config, key, copy.deepcopy(value))
    np.random.seed(seed)
    world = World()

    steps = []
    extinct_gen, extinct_species = None, ""
    for g in range(GENERATIONS):
        world.run_generation()
        h, c = _count(world, "herbivore"), _count(world, "carnivore")
        rate = world.history["carn_hunt_success_rate"][-1]
        steps.append({
            "gen": g + 1, "herb": h, "carn": c,
            "herb_neighbors": _last(world.history["herb_same_neighbors"]),
            "carn_neighbors": _last(world.history["carn_same_neighbors"]),
            "hunt_rate": None if (rate is None or (isinstance(rate, float) and math.isnan(rate))) else rate,
        })
        if extinct_gen is None and (h == 0 or c == 0):
            extinct_gen = g + 1
            extinct_species = "herbivore" if h == 0 else "carnivore"
            break

    herbs = [o for o in world.organisms if o.org_type == "herbivore"]
    carns = [o for o in world.organisms if o.org_type == "carnivore"]
    return {
        "label": label, "seed": seed, "generations_run": len(steps),
        "herb_final": len(herbs), "carn_final": len(carns),
        "extinct_gen": extinct_gen, "extinct_species": extinct_species,
        "hunt_attempts": world.hunt_attempts, "hunt_successes": world.hunt_successes,
        "hunt_rate_overall": world.hunt_successes / world.hunt_attempts if world.hunt_attempts else None,
        "herding_rate": float(config.HERDING_RATE),
        "herb_speed_final": float(np.mean([o.genes["speed"] for o in herbs])) if herbs else None,
        "carn_speed_final": float(np.mean([o.genes["speed"] for o in carns])) if carns else None,
        "herb_neighbors_final": _last(world.history["herb_same_neighbors"]),
        "carn_neighbors_final": _last(world.history["carn_same_neighbors"]),
        "steps": steps,
    }


def _last(values):
    if not values:
        return None
    v = values[-1]
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    return float(v)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    tasks = [(label, overrides, seed)
             for label, overrides in CONDITIONS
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
                  f"rate={_fmt(r['hunt_rate_overall'])}",
                  flush=True)

    prefix = f"herding_g{GENERATIONS}{TAG}"
    out_csv = os.path.join(OUT_DIR, prefix + ".csv")
    with open(out_csv, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["condition", "herding_rate", "seed", "generations_run", "herb_final", "carn_final",
                         "extinct_gen", "extinct_species", "hunt_attempts", "hunt_successes",
                         "hunt_rate_overall", "herb_speed_final", "carn_speed_final",
                         "herb_neighbors_final", "carn_neighbors_final"])
        for r in results:
            writer.writerow([r["label"], _fmt(r["herding_rate"]), r["seed"], r["generations_run"],
                             r["herb_final"], r["carn_final"],
                             r["extinct_gen"] or "", r["extinct_species"],
                             r["hunt_attempts"], r["hunt_successes"],
                             _fmt(r["hunt_rate_overall"]), _fmt(r["herb_speed_final"]),
                             _fmt(r["carn_speed_final"]), _fmt(r["herb_neighbors_final"]),
                             _fmt(r["carn_neighbors_final"])])

    summary = []
    for label, overrides in CONDITIONS:
        rows = [r for r in results if r["label"] == label]
        n = len(rows)
        summary.append({
            "label": label,
            "herding_rate": float(overrides.get("HERDING_RATE", config.DEFAULT_VALUES["HERDING_RATE"])),
            "runs": n,
            "extinctions": sum(1 for r in rows if r["extinct_gen"]),
            "coexistence_rate": sum(1 for r in rows if not r["extinct_gen"]) / n if n else None,
            "extinct_gens": [r["extinct_gen"] for r in rows if r["extinct_gen"]],
            "mean_generations_run": float(np.mean([r["generations_run"] for r in rows])),
            "mean_herb_final": float(np.mean([r["herb_final"] for r in rows])),
            "mean_carn_final": float(np.mean([r["carn_final"] for r in rows])),
            "mean_hunt_rate": float(np.mean([r["hunt_rate_overall"] for r in rows if r["hunt_rate_overall"] is not None])),
            "mean_herb_speed": float(np.mean([r["herb_speed_final"] for r in rows if r["herb_speed_final"] is not None])),
            "mean_carn_speed": float(np.mean([r["carn_speed_final"] for r in rows if r["carn_speed_final"] is not None])),
            "mean_herb_neighbors": float(np.mean([r["herb_neighbors_final"] for r in rows if r["herb_neighbors_final"] is not None])),
            "mean_carn_neighbors": float(np.mean([r["carn_neighbors_final"] for r in rows if r["carn_neighbors_final"] is not None])),
        })

    out_json = os.path.join(OUT_DIR, prefix + "_summary.json")
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump({"generations": GENERATIONS, "seeds": SEEDS, "set": HERD_SET,
                   "conditions": [[lbl, ov] for lbl, ov in CONDITIONS],
                   "summary": summary, "runs": results}, f, ensure_ascii=False, indent=2)

    print("\n=== SUMMARY ===")
    print("condition | rate | extinct | coexist | mean_gen | herb | carn | hunt_rate | herb_nb | carn_nb")
    for s in summary:
        print(f"{s['label']:<10} | {s['herding_rate']:4.2f} | {s['extinctions']}/{s['runs']:<5} | "
              f"{s['coexistence_rate']*100:6.1f}% | {s['mean_generations_run']:8.1f} | "
              f"{s['mean_herb_final']:6.1f} | {s['mean_carn_final']:6.1f} | "
              f"{s['mean_hunt_rate']:9.3f} | {s['mean_herb_neighbors']:7.2f} | {s['mean_carn_neighbors']:7.2f}")
    print(f"\nsaved: {out_csv}\nsaved: {out_json}")


def _fmt(v):
    return "" if v is None else f"{v:.4f}"


if __name__ == "__main__":
    main()
