"""ステージの「始まりの世界」(準備運転を終えた世界) を作って data/presets/<id>.pkl に保存する。

使い方 (プロジェクトのフォルダで):
    python tools/make_preset.py famine

stages.json のそのステージの設定 (terrain_seed / warmup_seed / warmup_generations / food_mult など) から、
build_world で世界を作り直して保存する。40秒ほどかかる。
いつ作り直すか: world.py / organism.py / config.py など、シミュレーションの動きや保存する中身を変えたとき、
または stages.json のそのステージの設定を変えたとき。作り直したら data/presets/ のファイルも一緒にコミットする。
(プリセットが古い・読めないときは、build_world が従来どおりシードから作る。その分ステージ開始に時間がかかる)
保存するのは、世界 (地形・個体・遺伝子・脳の重み・食料) と反映済みのconfigの値と世代の数え方。乱数の状態は保存しない。
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import stage_setup


def main(stage_id):
    with open(ROOT / "data" / "stages.json", encoding="utf-8") as f:
        stages = {s["id"]: s for s in json.load(f)["stages"]}
    if stage_id not in stages:
        sys.exit(f"ステージ '{stage_id}' がありません: {sorted(stages)}")
    stage = stages[stage_id]
    if not stage.get("preset"):
        sys.exit(f"ステージ '{stage_id}' に preset の設定がありません (stages.json に \"preset\" を足してください)")
    t = time.time()
    world = stage_setup.build_world({**stage, "preset": None})      # 必ずシードから作る
    path = ROOT / stage["preset"]
    stage_setup.save_preset(world, path, stage_id)
    stage_setup.restore()
    print(f"保存しました: {path} ({path.stat().st_size / 1e6:.1f} MB, {time.time() - t:.0f}秒)")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("使い方: python tools/make_preset.py <ステージid>")
    main(sys.argv[1])
