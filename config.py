# =============================================
# config.py — 実験パラメータの設定ファイル
# ここの数値を変えるだけで実験条件を切り替えられる
# =============================================

# --- 世界の設定 ---
# グリッドを60→80に拡大し、初期個体数・食物も面積比(約1.78倍)でスケール。
# 密度を保ったまま絶対個体数を増やすことで、少数個体による偶発的な
# 共倒れ(特に肉食動物が0になるリスク)を減らす狙い
GRID_SIZE          = 160     # グリッドのサイズ (160x160)
INITIAL_HERBIVORES = 960    # 草食動物の初期個体数
INITIAL_CARNIVORES = 150    # 肉食動物の初期個体数
INITIAL_FOOD       = 600    # 食物の初期数
MAX_FOOD           = 5600   # 食物の上限 (爆発的な増加を防ぐ)

# --- 環境変数 (実験で変える値) ---
TEMPERATURE      = 15.0     # 気温 (°C)  ← ここを変えて実験する

# ニューロエボリューション (Trueで行動選択をルールベースからNNに切り替える)
USE_NEUROEVOLUTION = True

# 季節の演出・表示を使うか (観察モードの設定画面で切り替える。OFFのときはTEMP_SUMMER=TEMP_WINTERで固定気温にする)
SEASONS_ENABLED = True

# 季節変化 (常時有効: 世代ごとに気温をsin波で更新する)
SEASON_CYCLE = 12           # 何世代で1サイクル(春夏秋冬)。1世代=1ヶ月、12世代=1年
TEMP_SUMMER  = 35.0         # 夏の最高気温
TEMP_WINTER  = 5.0          # 冬の最低気温

# 寿命と若年繁殖制限
MAX_AGE           = 300     # この年齢(ステップ数)を超えると死亡
MIN_REPRODUCE_AGE = 10      # この年齢未満の個体は繁殖できない (NNモード)

FOOD_SPAWN_RATE  = 1.0      # 毎ターン食物が生まれる確率
FOOD_SPAWN_COUNT = 48       # 1ターンに生まれる食物の個数 (グリッド拡大に合わせてスケール)
# 季節ごとの食料出現量の倍率 (食物の自然発生の「回数」にかける。季節は season_effects.season_of(世代)で決まる)
SEASON_FOOD_MULT = {"spring": 1.2, "summer": 1.4, "autumn": 1.2, "winter": 0.7}

# 地形: マップを5x5のゾーンに分割し、ゾーンごとに食物出現率や移動コストを変える
# (個体側はゾーンを意識せず、視野内の食物・天敵だけを見て行動する)
GRASSLAND_FOOD_RATE = 0.8   # 草原の食物出現率
DESERT_FOOD_RATE    = 0.1   # 砂漠の食物出現率
MOUNTAIN_FOOD_RATE  = 0.4   # 山の食物出現率
RIVER_FOOD_RATE     = 0.6   # 川(川沿い)の食物出現率
TERRAIN_CUSTOM      = None  # 観察モードの詳細設定で指定する地形割合 (Noneなら既定のランダム生成)

DESERT_TEMP_PENALTY_MULTIPLIER = 1.3   # 砂漠は暑いので気温ペナルティを増幅
CARNIVORE_ENERGY_FROM_FISH     = 5.0   # 肉食動物が川で魚を捕れたときのエネルギー(15だと魚で食いつなぎ増えすぎたため引き下げ)

# 気温ペナルティの係数 (種ごとに別々に調整できるようにする)
# 気温変化 → 草食動物が減る → 肉食動物が連鎖的に餓死する、という
# 不安定さを緩和するため、肉食動物側は係数を低めにしてある
HERBIVORE_TEMP_PENALTY_COEF = 0.5
CARNIVORE_TEMP_PENALTY_COEF = 1.2

# --- 遺伝子の設定 ---
GENE_COLD_RESISTANCE_RANGE  = [0.0, 1.0]
GENE_SPEED_RANGE            = [0.2, 0.8]
GENE_HUNGER_THRESHOLD_RANGE = [0.3, 0.7]
GENE_METABOLISM_RANGE       = [0.0, 1.0]
GENE_RIVER_TOLERANCE_RANGE    = [0.0, 1.0]
GENE_MOUNTAIN_TOLERANCE_RANGE = [0.0, 1.0]

MUTATION_RATE     = 0.05
MUTATION_STRENGTH = 0.1

# --- 病気 (伝染する感染症。DISEASE_ENABLED=False で完全に無効になる) ---
# 感染した個体は潜伏期間を経て発症し、毎ステップ確率で死亡または回復する。
# 免疫遺伝子が高いほど感染しにくい。免疫には維持コストがかかる (下の IMMUNITY_ENERGY_COST)。
DISEASE_ENABLED          = True
DISEASE_CONTACT_RADIUS   = 3      # 感染が届く距離 (マス)
DISEASE_INFECTION_CHANCE = 0.010  # 感染者1匹・1ステップあたりの感染確率 (免疫0の個体)
DISEASE_SPONTANEOUS_CHANCE = 0.00005  # 未感染の個体が環境から感染する確率/ステップ (流行のきっかけ)
DISEASE_INCUBATION_STEPS = 30     # 感染してから発症するまでのステップ数
DISEASE_DEATH_CHANCE     = 0.005  # 発症後、1ステップあたりの死亡確率
DISEASE_RECOVERY_CHANCE  = 0.005  # 発症後、1ステップあたりの回復確率

# --- 免疫 (感染症への抵抗力。高いほど感染しにくいが、維持にエネルギーがかかる) ---
GENE_IMMUNITY_RANGE  = [0.0, 1.0]
IMMUNITY_ENERGY_COST = 0.02       # 免疫1.0あたりの追加基礎消費/ステップ

# --- 草食動物のエネルギー設定 ---
HERBIVORE_INITIAL_ENERGY    = 50.0
HERBIVORE_MAX_ENERGY        = 100.0
HERBIVORE_ENERGY_FROM_FOOD  = 20.0
HERBIVORE_BASE_ENERGY_COST  = 0.4
HERBIVORE_MOVE_ENERGY_COST  = 0.2
HERBIVORE_REPRODUCTION_ENERGY = 80.0  # 繁殖に必要な最低エネルギー(高めに設定)
HERBIVORE_REPRODUCTION_COST   = 40.0

# --- 肉食動物のエネルギー設定 ---
CARNIVORE_INITIAL_ENERGY    = 150.0
CARNIVORE_MAX_ENERGY        = 120.0
CARNIVORE_ENERGY_FROM_PREY  = 30.0   # 高カロリーな肉を食べる想定(20は少なすぎ、40は多すぎたため中間の30)
CARNIVORE_BASE_ENERGY_COST  = 0.55   # 維持コストを下げ、獲物不足時の連鎖絶滅を緩和
CARNIVORE_MOVE_ENERGY_COST  = 0.25
CARNIVORE_REPRODUCTION_ENERGY = 95.0  # 繁殖の閾値(増えすぎて草食を狩り尽くさない程度に調整)
CARNIVORE_REPRODUCTION_COST   = 65.0

# --- 捕食の成功率 ---
# 肉食動物が獲物に隣接したときの捕獲判定。
#   成功率 = 基本成功率 + 速度差係数 * (肉食のspeed - 草食のspeed)
# speed遺伝子の範囲は0.2〜0.8なので、速度差は -0.6〜+0.6 程度。
# 成功率は MIN〜MAX にクリップする (必ず成功/失敗の余地を残す)。
# 失敗した獲物は逃げ切り、捕食者は HUNT_COOLDOWN_STEPS の間は再挑戦できない。
CARNIVORE_CAPTURE_BASE_SUCCESS = 0.70   # 速度差ゼロのときの基本成功率
CARNIVORE_CAPTURE_SPEED_COEF   = 0.50   # 速度差1.0あたり成功率が動く幅
CARNIVORE_CAPTURE_MIN_SUCCESS  = 0.05   # 成功率の下限
CARNIVORE_CAPTURE_MAX_SUCCESS  = 0.95   # 成功率の上限
HUNT_COOLDOWN_STEPS            = 3      # 捕獲失敗後、次の挑戦までのステップ数
HUNT_ESCAPE_DISTANCE           = 2      # 逃げ切り時に獲物が捕食者から離れるマス数

# --- 群れ (herding) ---
# HERDING_RATE は全体の「群れ率」(0〜1)。個体ごとの遺伝子ではなく全個体共通のパラメータ。
# NN入力の同種位置・密度は HERDING_RATE でスケールし、
# 群れ移動の発動確率は HERDING_RATE * HERD_COHESION_CHANCE_SCALE になる。
# 群れには捕食されにくくなる効果 (希釈) と、同種との食料・獲物競争の両方がある。
HERD_ENABLED = True                 # Falseで群れ機能をすべてOFF (検証用の基準条件)
HERDING_RATE = 0.5                  # 全体の群れ率 (0〜1)
HERD_RADIUS = 5                     # 同種を探す距離 (マス)
HERD_SEPARATION_RADIUS = 1          # これ以内の同種がいたら離れる
HERD_COHESION_CHANCE_SCALE = 0.25   # 群れ移動の発動確率 = HERDING_RATE * この係数
HERD_DENSITY_SCALE = 8.0            # 近傍同種数がこの数で密度入力1.0
HERD_DILUTION_COEF = 0.05           # 獲物の近傍同種1匹あたり捕獲成功率を下げる量
HERD_DILUTION_MAX = 0.45            # 希釈効果の上限
HERD_PREDATOR_COMPETITION_COEF = 0.01  # 捕食者の近傍同種1匹あたり捕獲成功率を下げる量
HERD_PREDATOR_COMPETITION_MAX = 0.15
HERD_COMPETITION_COEF = 0.03        # 草食の近傍同種1匹あたり食料回復量を下げる割合
HERD_COMPETITION_MAX = 0.30

# --- シミュレーション設定 ---
MAX_STEPS_PER_GEN = 200     # 1世代あたりの最大ステップ数
MAX_GENERATIONS   = 100

# --- 可視化設定 ---
VISUALIZE        = True
DISPLAY_INTERVAL = 5

# --- 強化学習 (ラマルク型ポリシーグラジェント。USE_NEUROEVOLUTION=Trueのときだけ使う) ---
RL_LEARNING_RATE      = 0.005
RL_REWARD_FOOD        = 0.1
RL_REWARD_HUNT        = 0.1
RL_REWARD_REPRODUCE   = 5.0
RL_PENALTY_PREDATOR   = -0.5
RL_PENALTY_LOW_ENERGY = -0.5
RL_LOW_ENERGY_THRESH  = 0.25   # 最大エネルギーに対する割合

# モジュール読み込み直後の既定値スナップショット
# (PyInstaller 実行環境でも stage_setup が元の既定値へ復元できるように保持)
import copy as _copy
DEFAULT_VALUES = {
    _k: _copy.deepcopy(_v)
    for _k, _v in list(globals().items())
    if _k.isupper() and not _k.startswith("_")
}
del _copy
