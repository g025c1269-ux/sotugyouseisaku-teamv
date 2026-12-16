# =============================================
# world.py — ワールドクラス
# 草食・肉食それぞれの個体群と食物を管理する
# =============================================

import math
import numpy as np
import config
from organism import Organism, NeuralNetwork
from season_effects import season_of


# =============================================
# ランダム島形状の地形生成 (numpyのみ。scipy/noiseは使わない)
# 生成順: 海 → 山 → 川 → 砂漠 → 草原(残りの陸地)
# =============================================
_N4 = ((1, 0), (-1, 0), (0, 1), (0, -1))
DEATH_CAUSES = ("starvation", "predation", "disease", "age")


def _fractal_noise(n):
    """バリューノイズを4オクターブ重ねた0〜1のノイズ (n x n)"""
    total = np.zeros((n, n))
    amp, norm = 1.0, 0.0
    for size in (4, 8, 16, 32):
        lattice = np.random.random((size + 1, size + 1))
        coord = np.linspace(0, size, n, endpoint=False)
        i0 = coord.astype(int)
        t = coord - i0
        t = t * t * (3 - 2 * t)                       # smoothstep
        a = lattice[i0][:, i0] * (1 - t)[None, :] + lattice[i0][:, i0 + 1] * t[None, :]
        b = lattice[i0 + 1][:, i0] * (1 - t)[None, :] + lattice[i0 + 1][:, i0 + 1] * t[None, :]
        total += amp * (a * (1 - t)[:, None] + b * t[:, None])
        norm += amp
        amp *= 0.5
    return total / norm


def _components(mask):
    """4近傍の連結成分ごとのセル数リストと、ラベル配列を返す"""
    n = mask.shape[0]
    label = -np.ones((n, n), dtype=int)
    sizes = []
    for sx in range(n):
        for sy in range(n):
            if mask[sx, sy] and label[sx, sy] < 0:
                k = len(sizes)
                label[sx, sy] = k
                stack, count = [(sx, sy)], 0
                while stack:
                    x, y = stack.pop()
                    count += 1
                    for dx, dy in _N4:
                        nx, ny = x + dx, y + dy
                        if 0 <= nx < n and 0 <= ny < n and mask[nx, ny] and label[nx, ny] < 0:
                            label[nx, ny] = k
                            stack.append((nx, ny))
                sizes.append(count)
    return sizes, label


def _distance_to(mask):
    """maskのセルからの4近傍距離 (マルチソースBFS)。maskが空なら全セル大きな値"""
    n = mask.shape[0]
    dist = np.full((n, n), 10 ** 6, dtype=int)
    queue = [(int(x), int(y)) for x, y in np.argwhere(mask)]
    for x, y in queue:
        dist[x, y] = 0
    head = 0
    while head < len(queue):
        x, y = queue[head]
        head += 1
        d = dist[x, y] + 1
        for dx, dy in _N4:
            nx, ny = x + dx, y + dy
            if 0 <= nx < n and 0 <= ny < n and dist[nx, ny] > d:
                dist[nx, ny] = d
                queue.append((nx, ny))
    return dist


def _grow_region(allowed, size, start=None):
    """allowed(bool配列)の内側で、ランダムに広がる塊をsize個分だけ作る。セルの集合を返す"""
    cells = np.argwhere(allowed)
    if len(cells) == 0:
        return set()
    if start is None:
        c = cells[np.random.randint(len(cells))]
        start = (int(c[0]), int(c[1]))
    n = allowed.shape[0]
    region = {start}
    frontier = [start]
    while frontier and len(region) < size:
        i = np.random.randint(len(frontier))
        x, y = frontier[i]
        free = [(x + dx, y + dy) for dx, dy in _N4
                if 0 <= x + dx < n and 0 <= y + dy < n
                and allowed[x + dx, y + dy] and (x + dx, y + dy) not in region]
        if not free:
            frontier[i] = frontier[-1]
            frontier.pop()
            continue
        c = free[np.random.randint(len(free))]
        region.add(c)
        frontier.append(c)
    return region


def mountain_count_max(mountain_pct):
    """山の割合(陸地比%)に応じた自然な山の数の上限を返す。"""
    m = float(mountain_pct)
    if m <= 0.0:
        return 0
    if m < 50.0:
        return 5
    if m < 65.0:
        return 3
    if m < 80.0:
        return 2
    return 1


def river_count_max(mountain_pct, mountain_count):
    """山の割合・山の数に応じた川の本数上限を返す。"""
    m = float(mountain_pct)
    if m <= 0.0:
        return 0
    if m >= 80.0:
        return 3
    mc = max(1, min(mountain_count_max(m), int(round(mountain_count))))
    return mc * 3


def _river_brush_offsets(river_width, n):
    """川の太さ(thin / normal / wide)と解像度に応じた線幅スタンプ用オフセットを返す。"""
    if river_width == "thin":
        return ((0, 0),)
    if river_width == "wide":
        if n >= 100:
            # 直径4マス(角を落とした12マス円形ブラシ: 幅3〜4マス)
            return tuple(
                (dx, dy)
                for dx in range(-1, 3)
                for dy in range(-1, 3)
                if not (dx in (-1, 2) and dy in (-1, 2))
            )
        return ((0, 0), (1, 0), (0, 1), (1, 1))
    # normal (標準)
    if n >= 100:
        return ((0, 0), (1, 0), (0, 1))
    return ((0, 0), (0, 1))


def _trace_river_path(start, n, land, dist_exit, all_land, mountain, carve_mountain, existing_river):
    """start から海またはマップ外周まで蛇行しながら下る流路セル列を返す。"""
    cx, cy = start
    visited = {(cx, cy)}
    path = [(cx, cy)]
    for _ in range(4000):
        if all_land:
            if cx == 0 or cx == n - 1 or cy == 0 or cy == n - 1:
                break
        else:
            if any(not (0 <= cx + dx < n and 0 <= cy + dy < n) or not land[cx + dx, cy + dy] for dx, dy in _N4):
                break
        cur = dist_exit[cx, cy]
        cand, weights = [], []
        for dx, dy in _N4:
            nx, ny = cx + dx, cy + dy
            if not (0 <= nx < n and 0 <= ny < n) or not land[nx, ny] or (nx, ny) in visited:
                continue
            nd = dist_exit[nx, ny]
            if nd < cur:
                w = 1.0
            elif nd == cur:
                w = 0.65
            else:
                continue
            if not carve_mountain and (nx, ny) in mountain:
                w *= 0.04
            if (nx, ny) in existing_river:
                w *= 0.45
            cand.append((nx, ny))
            weights.append(w)
        if not cand:
            break
        w_arr = np.array(weights, dtype=float)
        cx, cy = cand[int(np.random.choice(len(cand), p=w_arr / w_arr.sum()))]
        visited.add((cx, cy))
        path.append((cx, cy))
    return path


def _grow_separated_mountains(n, land, inland, target_m, n_mount_req):
    """n_mount_req >= 2 の山塊を、谷間(最小隙間 gap)を保ちながらラウンドロビンで並行成長させる。"""
    initial_gap = 4 if n >= 100 else 2
    gap_schedule = (4, 3, 2, 1) if n >= 100 else (2, 1)

    # 始点選び: 十分な距離を空けて n_mount_req 個の始点を確保する
    pts = np.argwhere(inland)
    if len(pts) < n_mount_req:
        pts = np.argwhere(land)
    starts = []
    min_start_dist = initial_gap + 2
    for _ in range(n_mount_req):
        if len(pts) == 0:
            break
        if not starts:
            p = pts[int(np.random.randint(len(pts)))]
            starts.append((int(p[0]), int(p[1])))
        else:
            sample_k = min(len(pts), 60)
            idxs = np.random.choice(len(pts), size=sample_k, replace=False)
            cands = [(int(pts[int(i)][0]), int(pts[int(i)][1])) for i in idxs]
            best_p = max(
                cands,
                key=lambda p: min((p[0] - s[0]) ** 2 + (p[1] - s[1]) ** 2 for s in starts),
            )
            # 始点同士が近すぎる場合は全候補から最遠点を選ぶ
            if min(max(abs(best_p[0] - s[0]), abs(best_p[1] - s[1])) for s in starts) < min_start_dist:
                # ランダム間引きしつつ広域から最遠点を探す
                step = max(1, len(pts) // 200)
                wide_cands = [(int(p[0]), int(p[1])) for p in pts[::step]]
                best_p = max(
                    wide_cands,
                    key=lambda p: min((p[0] - s[0]) ** 2 + (p[1] - s[1]) ** 2 for s in starts),
                )
            # 最低1マス以上の谷間(チェビシェフ距離>=2)が取れない場合のみスキップ
            if min(max(abs(best_p[0] - s[0]), abs(best_p[1] - s[1])) for s in starts) >= 2:
                starts.append(best_p)

    k = len(starts)
    if k == 0:
        return set(), []

    owner = np.full((n, n), -1, dtype=int)
    blobs = [set() for _ in range(k)]
    for bid, (sx, sy) in enumerate(starts):
        owner[sx, sy] = bid
        blobs[bid].add((sx, sy))
    total_cells = k

    def _run_phase(allowed_mask, gap):
        nonlocal total_cells
        if total_cells >= target_m:
            return
        # 各山 bid からチェビシェフ距離 gap 以内を示す禁止マスクを構築
        near = [np.zeros((n, n), dtype=bool) for _ in range(k)]
        for bid, blob in enumerate(blobs):
            nm = near[bid]
            for bx, by in blob:
                nm[max(0, bx - gap):min(n, bx + gap + 1), max(0, by - gap):min(n, by + gap + 1)] = True

        frontiers = [list(blob) for blob in blobs]
        while total_cells < target_m and any(frontiers):
            progressed = False
            for bid in range(k):
                if total_cells >= target_m:
                    break
                fr = frontiers[bid]
                while fr:
                    fi = int(np.random.randint(len(fr)))
                    fx, fy = fr[fi]
                    free = []
                    for dx, dy in _N4:
                        nx, ny = fx + dx, fy + dy
                        if (0 <= nx < n and 0 <= ny < n
                                and allowed_mask[nx, ny] and owner[nx, ny] < 0):
                            # 他山の gap 範囲に入っていないセルのみ拡張可
                            blocked = False
                            for o in range(k):
                                if o != bid and near[o][nx, ny]:
                                    blocked = True
                                    break
                            if not blocked:
                                free.append((nx, ny))
                    if not free:
                        fr[fi] = fr[-1]
                        fr.pop()
                        continue
                    nx, ny = free[int(np.random.randint(len(free)))]
                    owner[nx, ny] = bid
                    blobs[bid].add((nx, ny))
                    fr.append((nx, ny))
                    near[bid][max(0, nx - gap):min(n, nx + gap + 1), max(0, ny - gap):min(n, ny + gap + 1)] = True
                    total_cells += 1
                    progressed = True
                    break
            if not progressed:
                break

    # 1) まず内陸領域 + 既定の谷間幅で成長
    _run_phase(inland, initial_gap)
    # 2) 不足分は谷間幅を保ったまま外周側(land全体)へ拡張
    if total_cells < target_m:
        _run_phase(land, initial_gap)
    # 3) それでも目標に届かない場合のみ谷間幅を段階緩和 (最小 gap=1 は維持し融合を防ぐ)
    for g in gap_schedule[1:]:
        if total_cells >= int(target_m * 0.96):
            break
        _run_phase(land, g)

    mountain = set()
    non_empty = []
    for blob in blobs:
        if blob:
            non_empty.append(blob)
            mountain |= blob
    return mountain, non_empty


def _generate_custom_zone_map(n, terrain_cfg):
    """詳細設定の地形パラメータ(terrain_cfg)に従って n x n の zone_map と info を生成する。

    terrain_cfg のキー:
      land_pct       : 全体の陸地割合 (30〜100%、100%で海なし全面陸地)
      mountain_pct   : 陸地に対する山の割合 (0〜100%)
      mountain_count : 山の数 (mountain_pctに応じた上限で自動クランプ)
      river_count    : 川の本数 (山0%で0、山80%以上で最大3、それ以外は山の数×3まで)
      river_width    : 川の太さ ("thin" / "normal" / "wide")
      desert_pct     : 陸地に対する砂漠の割合 (0〜100%、山+砂漠<=100%)
    """
    target_land = max(0.25, min(1.0, float(terrain_cfg.get("land_pct", 60)) / 100.0))
    m_pct = max(0.0, min(100.0, float(terrain_cfg.get("mountain_pct", 15))))
    d_pct = max(0.0, min(100.0 - m_pct, float(terrain_cfg.get("desert_pct", 10))))

    m_max = mountain_count_max(m_pct)
    n_mount_req = 0 if m_max == 0 else max(1, min(m_max, int(round(terrain_cfg.get("mountain_count", 2)))))

    # 川本数: 旧キー river_pct のみが渡された場合も安全にフォールバック
    if "river_count" in terrain_cfg:
        raw_rc = int(round(terrain_cfg["river_count"]))
    elif "river_pct" in terrain_cfg:
        rp = float(terrain_cfg["river_pct"])
        raw_rc = 0 if rp <= 0.0 else max(1, int(round(rp / 3.0)))
    else:
        raw_rc = 2
    r_max = river_count_max(m_pct, n_mount_req)
    n_river_req = max(0, min(r_max, raw_rc))

    river_width = str(terrain_cfg.get("river_width", "normal"))
    if river_width not in ("thin", "normal", "wide"):
        river_width = "normal"

    # --- 1. 海・陸地: 100%なら海なしの全面陸地、それ未満はノイズ+中心距離の島 ---
    all_land = (target_land >= 0.999)
    if all_land:
        land = np.ones((n, n), dtype=bool)
        xs = np.arange(n)
        dist_x = np.minimum(xs, n - 1 - xs) + 1
        dist_exit = np.minimum(dist_x[:, None], dist_x[None, :]).astype(int)
    else:
        if target_land >= 0.85:
            border = 1
        else:
            border = 3 if n >= 100 else max(1, min(2, n // 32))
        idx = (np.arange(n) + 0.5) / n * 2 - 1
        d = np.sqrt(idx[:, None] ** 2 + idx[None, :] ** 2)
        best_land = None
        best_err = 999.0

        for _ in range(4):
            score = 0.65 * _fractal_noise(n) + 0.55 * (1.0 - np.minimum(d, 1.3) / 1.3)
            score[:border, :] = score[-border:, :] = -1.0
            score[:, :border] = score[:, -border:] = -1.0
            interior = score[border:n - border, border:n - border]
            lo, hi = float(interior.min()), float(interior.max())
            for _step in range(10):
                mid = 0.5 * (lo + hi)
                cand = score >= mid
                sizes, label = _components(cand)
                if not sizes:
                    hi = mid
                    continue
                cand = label == int(np.argmax(sizes))
                _, label_s = _components(~cand)
                cand = ~(label_s == label_s[0, 0])
                ratio = float(cand.mean())
                err = abs(ratio - target_land)
                if err < best_err:
                    best_err = err
                    best_land = cand
                if err <= 0.015:
                    break
                if ratio > target_land:
                    lo = mid
                else:
                    hi = mid
            if best_err <= 0.025:
                break

        land = best_land
        if land is None or not land.any():
            land = np.zeros((n, n), dtype=bool)
            land[border:n - border, border:n - border] = True
        dist_exit = _distance_to(~land)

    land_area = int(land.sum())
    max_d = int(dist_exit[land].max())
    kind = np.full((n, n), "sea", dtype=object)
    kind[land] = "grassland"

    # --- 2. 山: mountain_pct / mountain_count に応じて生成 (各塊の座標集合を保持) ---
    mountain = set()
    mountain_blobs = []
    if m_pct >= 100.0:
        kind[land] = "mountain"
        mountain = {(int(x), int(y)) for x, y in np.argwhere(land)}
        mountain_blobs = [mountain]
    elif m_pct > 0.0 and n_mount_req > 0:
        target_m = max(1, int(round(land_area * m_pct / 100.0)))
        # 陸地100%のときは外周距離が正方形になるため、軽いノイズを足して山の輪郭が直線にならないようにする
        if all_land:
            inland_metric = dist_exit.astype(float) + (_fractal_noise(n) - 0.5) * max(4.0, max_d * 0.45)
        else:
            inland_metric = dist_exit
        inland = land
        for frac, min_floor in ((0.36, 4 if n >= 100 else 2),
                                (0.24, 3 if n >= 100 else 2),
                                (0.14, 2),
                                (0.06, 1),
                                (0.0, 0)):
            thresh = max(min_floor, int(max_d * frac)) if frac > 0 else min_floor
            cand_mask = land & (inland_metric >= thresh)
            if int(cand_mask.sum()) >= max(target_m, min(land_area, int(target_m * 1.15))):
                inland = cand_mask
                break

        if n_mount_req >= 2:
            mountain, mountain_blobs = _grow_separated_mountains(n, land, inland, target_m, n_mount_req)
        else:
            # 山1つ(または山80%以上の山岳地帯): 従来通り単一塊で目標面積まで生成
            pts = np.argwhere(inland)
            if len(pts) == 0:
                pts = np.argwhere(land)
            taken = np.zeros((n, n), dtype=bool)
            if len(pts) > 0:
                p = pts[int(np.random.randint(len(pts)))]
                st = (int(p[0]), int(p[1]))
                blob = _grow_region(inland, target_m, start=st)
                if blob:
                    mountain_blobs.append(blob)
                    for x, y in blob:
                        taken[x, y] = True
                        mountain.add((x, y))
            if len(mountain) < int(target_m * 0.94) and mountain_blobs:
                for _ in range(8):
                    if len(mountain) >= int(target_m * 0.96):
                        break
                    rem_mask = inland & (~taken)
                    if not rem_mask.any():
                        rem_mask = land & (~taken)
                    if not rem_mask.any():
                        break
                    adj = [
                        (x + dx, y + dy)
                        for x, y in mountain_blobs[0]
                        for dx, dy in _N4
                        if 0 <= x + dx < n and 0 <= y + dy < n and rem_mask[x + dx, y + dy]
                    ]
                    st = adj[int(np.random.randint(len(adj)))] if adj else None
                    extra = _grow_region(rem_mask, target_m - len(mountain), start=st)
                    if not extra:
                        break
                    for x, y in extra:
                        taken[x, y] = True
                        mountain_blobs[0].add((x, y))
                        mountain.add((x, y))

        for x, y in mountain:
            kind[x, y] = "mountain"

    # --- 3. 川: 線(流れ)として生成。山80%以上は渓谷の川(山を上書き)、それ未満は各山最大3本 ---
    brush = _river_brush_offsets(river_width, n)
    river = set()
    n_river = 0
    if n_river_req > 0 and mountain:
        carve_mountain = (m_pct >= 80.0)
        if carve_mountain:
            # 山岳地帯モード: 内陸の互いに離れた源流から最大3本の渓谷の川を通す
            src_mask = land & (dist_exit >= max(2, int(max_d * 0.55)))
            src_pts = np.argwhere(src_mask)
            if len(src_pts) == 0:
                src_pts = np.argwhere(land)
            used_starts = []
            for _ in range(n_river_req):
                if len(src_pts) == 0:
                    break
                if not used_starts:
                    p = src_pts[int(np.random.randint(len(src_pts)))]
                    st = (int(p[0]), int(p[1]))
                else:
                    sample_k = min(len(src_pts), 30)
                    idxs = np.random.choice(len(src_pts), size=sample_k, replace=False)
                    st = max(
                        ((int(src_pts[int(i)][0]), int(src_pts[int(i)][1])) for i in idxs),
                        key=lambda p: min((p[0] - u[0]) ** 2 + (p[1] - u[1]) ** 2 for u in used_starts),
                    )
                used_starts.append(st)
                path = _trace_river_path(st, n, land, dist_exit, all_land, mountain, True, river)
                n_river += 1
                for x, y in path:
                    for dx, dy in brush:
                        nx, ny = x + dx, y + dy
                        if 0 <= nx < n and 0 <= ny < n and land[nx, ny]:
                            river.add((nx, ny))
        else:
            # 通常の山モード: 各山塊に最大3本まで均等割り当てし、山のふちから異なる方向へ流す
            k_blobs = len(mountain_blobs)
            alloc = [0] * k_blobs
            rem_r = n_river_req
            idx_b = 0
            while rem_r > 0 and any(a < 3 for a in alloc):
                if alloc[idx_b] < 3:
                    alloc[idx_b] += 1
                    rem_r -= 1
                idx_b = (idx_b + 1) % k_blobs

            for blob, cnt in zip(mountain_blobs, alloc):
                if cnt <= 0:
                    continue
                # 山のすぐ外側の非山陸地セルを源流候補にする (山の中に閉じ込められない)
                foot_cells = sorted({
                    (x + dx, y + dy)
                    for x, y in blob
                    for dx, dy in _N4
                    if 0 <= x + dx < n and 0 <= y + dy < n and land[x + dx, y + dy]
                    and (x + dx, y + dy) not in mountain
                })
                if not foot_cells:
                    foot_cells = sorted(blob)
                if not foot_cells:
                    continue
                mx = sum(p[0] for p in blob) / len(blob)
                my = sum(p[1] for p in blob) / len(blob)
                chosen_starts = []
                for _ in range(cnt):
                    if not chosen_starts:
                        st = foot_cells[int(np.random.randint(len(foot_cells)))]
                    else:
                        sample_k = min(len(foot_cells), 24)
                        idxs = np.random.choice(len(foot_cells), size=sample_k, replace=False)
                        def _sep_score(p):
                            a1 = math.atan2(p[1] - my, p[0] - mx)
                            best_min = 1e9
                            for u in chosen_starts:
                                a2 = math.atan2(u[1] - my, u[0] - mx)
                                da = abs(math.atan2(math.sin(a1 - a2), math.cos(a1 - a2)))
                                dist2 = (p[0] - u[0]) ** 2 + (p[1] - u[1]) ** 2
                                best_min = min(best_min, da * 10.0 + math.sqrt(dist2))
                            return best_min
                        st = max((foot_cells[int(i)] for i in idxs), key=_sep_score)
                    chosen_starts.append(st)
                    path = _trace_river_path(st, n, land, dist_exit, all_land, mountain, False, river)
                    n_river += 1
                    for x, y in path:
                        for dx, dy in brush:
                            nx, ny = x + dx, y + dy
                            if 0 <= nx < n and 0 <= ny < n and land[nx, ny] and (nx, ny) not in mountain:
                                river.add((nx, ny))

        for x, y in river:
            if carve_mountain or kind[x, y] != "mountain":
                kind[x, y] = "river"

        # 出口(海またはマップ外周)に届いておらず5マス以下の孤立した川片を整理する
        sizes_r, label_r = _components(kind == "river")
        for k, size in enumerate(sizes_r):
            if size > 5:
                continue
            cells = np.argwhere(label_r == k)
            if all_land:
                reaches_exit = any(x == 0 or x == n - 1 or y == 0 or y == n - 1 for x, y in cells)
            else:
                reaches_exit = any(
                    0 <= x + dx < n and 0 <= y + dy < n and kind[x + dx, y + dy] == "sea"
                    for x, y in cells for dx, dy in _N4
                )
            if not reaches_exit:
                for x, y in cells:
                    kind[x, y] = "mountain" if carve_mountain else "grassland"

    # --- 4. 砂漠: desert_pct == 0 ならなし、100%や山+砂漠=100%なら残り草原をすべて砂漠に ---
    n_desert = 0
    if d_pct >= 100.0 and m_pct <= 0.0:
        kind[land] = "desert"
        n_desert = 1
    elif d_pct > 0.0:
        grass_mask = (kind == "grassland")
        if m_pct + d_pct >= 100.0:
            if grass_mask.any():
                kind[grass_mask] = "desert"
                n_desert = 1
        else:
            target_d = max(1, int(round(land_area * d_pct / 100.0)))
            river_mask = (kind == "river")
            dist_river = _distance_to(river_mask)
            ok = grass_mask
            relax_steps = ((4, 6), (3, 4), (2, 2), (1, 1), (0, 0)) if n >= 100 else ((3, 4), (2, 2), (1, 1), (0, 0))
            for min_exit, min_riv in relax_steps:
                cand_mask = grass_mask & (dist_exit >= min_exit) & (dist_river >= min_riv)
                if int(cand_mask.sum()) >= target_d:
                    ok = cand_mask
                    break
            if ok.sum() > 0:
                n_desert = 1 if d_pct <= 15 else (2 if d_pct <= 35 else 3)
                per_blob = max(1, target_d // n_desert)
                desert = set()
                for _ in range(n_desert):
                    desert |= _grow_region(ok, per_blob)
                for _ in range(8):
                    if len(desert) >= int(target_d * 0.94):
                        break
                    rem_mask = ok.copy()
                    for x, y in desert:
                        rem_mask[x, y] = False
                    if not rem_mask.any():
                        rem_mask = grass_mask.copy()
                        for x, y in desert:
                            rem_mask[x, y] = False
                    if not rem_mask.any():
                        break
                    grown = _grow_region(rem_mask, target_d - len(desert))
                    if not grown:
                        break
                    desert |= grown
                for x, y in desert:
                    kind[x, y] = "desert"

    counts = {z: int((kind == z).sum()) for z in ("sea", "mountain", "river", "desert", "grassland")}
    info = {
        "land_pct": round(100.0 * land_area / (n * n), 1),
        "mountain_blobs": len(mountain_blobs) if counts["mountain"] else 0,
        "mountain_pct_of_land": round(100.0 * counts["mountain"] / land_area, 1),
        "rivers": n_river,
        "river_width": river_width,
        "river_pct_of_land": round(100.0 * counts["river"] / land_area, 1),
        "desert_blobs": n_desert if counts["desert"] else 0,
        "desert_pct_of_land": round(100.0 * counts["desert"] / land_area, 1),
        "counts": counts,
    }
    return kind.tolist(), info


def generate_zone_map(n, terrain_cfg=None):
    """n x nのzone_map(文字列の2次元リスト)と、地形の概要(dict)を返す。
    terrain_cfg が None のときは従来と100%同一のアルゴリズム・乱数消費順で生成する。"""
    if terrain_cfg is not None:
        return _generate_custom_zone_map(n, terrain_cfg)
    # --- 1. 海: ノイズ + 中心からの距離で島の輪郭を決める。陸地が全体の50〜70%になるよう閾値を調整 ---
    for _ in range(30):
        target = np.random.uniform(0.55, 0.72)
        idx = (np.arange(n) + 0.5) / n * 2 - 1
        d = np.sqrt(idx[:, None] ** 2 + idx[None, :] ** 2)
        score = 0.65 * _fractal_noise(n) + 0.55 * (1.0 - np.minimum(d, 1.3) / 1.3)
        score[:3, :] = score[-3:, :] = -1.0           # 外周は必ず海
        score[:, :3] = score[:, -3:] = -1.0
        land = score >= np.quantile(score, 1.0 - target)
        sizes, label = _components(land)               # 最大の島だけ残す
        land = label == int(np.argmax(sizes))
        sizes_s, label_s = _components(~land)          # 内陸の湖(外海とつながらない海)は陸地に埋める
        land = ~(label_s == label_s[0, 0])
        if 0.50 <= land.mean() <= 0.70:
            break
    land_area = int(land.sum())
    dist_sea = _distance_to(~land)

    kind = np.full((n, n), "sea", dtype=object)
    kind[land] = "grassland"

    # --- 2. 山: 1〜3塊、島面積の10〜20%、海岸から離れた内陸のみ ---
    max_d = int(dist_sea[land].max())
    inland = land & (dist_sea >= max(4, int(max_d * 0.4)))     # 海岸から十分離れた内陸 (川が長く流れる余地を残す)
    if inland.sum() < 30:
        inland = land & (dist_sea >= max(2, int(dist_sea[land].max()) // 2))
    n_mount = int(np.random.randint(1, 4))
    total = int(land_area * np.random.uniform(0.10, 0.20))
    total = max(n_mount * 8, min(total, int(inland.sum() * 0.7)))
    mountain = set()
    for _ in range(n_mount):
        mountain |= _grow_region(inland, total // n_mount)
    if not mountain:                                   # 保険: 最も内陸のセルを山にする
        a = np.unravel_index(np.argmax(np.where(land, dist_sea, -1)), (n, n))
        mountain = {(int(a[0]), int(a[1]))}
    for x, y in mountain:
        kind[x, y] = "mountain"

    # --- 3. 川: 山から海まで蛇行しながら流れる。1〜3本 ---
    # 山のふち(山でない陸地と接する山マス)を川の源流にする
    mlist = sorted(c for c in mountain
                   if any(0 <= c[0] + dx < n and 0 <= c[1] + dy < n and land[c[0] + dx, c[1] + dy]
                          and (c[0] + dx, c[1] + dy) not in mountain for dx, dy in _N4)) or sorted(mountain)
    n_river = int(np.random.randint(1, 4))
    river = set()
    river_legacy = set()    # 砂漠の位置を決めるための川の距離計算は、これまでと同じ川(山の中の右隣も含む)で行う
    for _ in range(n_river):
        cx, cy = mlist[np.random.randint(len(mlist))]
        visited = {(cx, cy)}
        path = [(cx, cy)]
        for _s in range(4000):
            if any(not (0 <= cx + dx < n and 0 <= cy + dy < n) or not land[cx + dx, cy + dy] for dx, dy in _N4):
                break                                  # 海に到達
            cur = dist_sea[cx, cy]
            cand, weights = [], []
            for dx, dy in _N4:
                nx, ny = cx + dx, cy + dy
                if (nx, ny) in visited:
                    continue
                if dist_sea[nx, ny] < cur:
                    cand.append((nx, ny))
                    weights.append(1.0)
                elif dist_sea[nx, ny] == cur:
                    cand.append((nx, ny))
                    weights.append(0.8)                # 横に逸れて蛇行する
            if not cand:
                break
            w = np.array(weights)
            cx, cy = cand[np.random.choice(len(cand), p=w / w.sum())]
            visited.add((cx, cy))
            path.append((cx, cy))
        for x, y in path:
            river.add((x, y))
            river_legacy.add((x, y))
            if y + 1 < n and land[x, y + 1]:
                river_legacy.add((x, y + 1))
                if (x, y) not in mountain:             # 道筋が山のマスのときは右隣を川にしない (1マスだけ孤立するため)
                    river.add((x, y + 1))              # 川幅は2マス
    river_mask = np.zeros((n, n), dtype=bool)
    for x, y in river_legacy:
        river_mask[x, y] = True
    for x, y in river:
        if kind[x, y] != "mountain":
            kind[x, y] = "river"

    # --- 4. 砂漠: 50%の確率で出現。川から遠い内陸に1〜2塊 ---
    n_desert = 0
    if np.random.random() < 0.5:
        dist_river = _distance_to(river_mask)
        ok = (kind == "grassland") & (dist_sea >= 4) & (dist_river >= 6)
        if ok.sum() > 0:
            n_desert = int(np.random.randint(1, 3))
            for _ in range(n_desert):
                size = max(10, int(land_area * np.random.uniform(0.04, 0.08)))
                for x, y in _grow_region(ok, size):
                    kind[x, y] = "desert"
    # --- 5. 草原: 残りの陸地はそのままgrassland ---

    # --- 後処理: 海に届いておらず5マス以下の孤立した川の成分は、元の地形(草原)に戻す (6マス以上は残す) ---
    sizes_r, label_r = _components(kind == "river")
    for k, size in enumerate(sizes_r):
        if size > 5:
            continue
        cells = np.argwhere(label_r == k)
        reaches_sea = any(0 <= x + dx < n and 0 <= y + dy < n and kind[x + dx, y + dy] == "sea"
                          for x, y in cells for dx, dy in _N4)
        if not reaches_sea:
            for x, y in cells:
                kind[x, y] = "grassland"

    counts = {z: int((kind == z).sum()) for z in ("sea", "mountain", "river", "desert", "grassland")}
    info = {
        "land_pct": round(100.0 * land_area / (n * n), 1),
        "mountain_blobs": n_mount,
        "mountain_pct_of_land": round(100.0 * counts["mountain"] / land_area, 1),
        "rivers": n_river,
        "desert_blobs": n_desert if counts["desert"] else 0,
        "desert_pct_of_land": round(100.0 * counts["desert"] / land_area, 1),
        "counts": counts,
    }
    return kind.tolist(), info


def migrate_world(world):
    """古いセーブ/プリセットを現在の形式に合わせる。

    immunity 遺伝子や感染状態が無い個体、病気の記録が無い World を、
    読み込んだ直後に補う。プリセットは pickle なので、これが無いと KeyError になる。
    """
    history = getattr(world, "history", None)
    if history is None:
        history = {}
        world.history = history
    length = len(history.get("generation", []))
    for org in getattr(world, "organisms", []):
        if "immunity" not in org.genes:
            org.genes["immunity"] = 0.5
        # 旧・遺伝子版の herding が残っていれば除去 (全体パラメータ HERDING_RATE に移行)
        org.genes.pop("herding", None)
        if not hasattr(org, "infected"):
            org.infected = False
        if not hasattr(org, "illness_steps"):
            org.illness_steps = 0
        if not hasattr(org, "_hunt_cooldown"):
            org._hunt_cooldown = 0
        # 旧NN (入力8) の重みを、新しい入力数に合わせて0でパディングする
        brain = getattr(org, "brain", None)
        w1 = getattr(brain, "w1", None) if brain is not None else None
        if w1 is not None and getattr(w1, "ndim", 0) == 2:
            if w1.shape[0] < NeuralNetwork.N_IN:
                padded = np.zeros((NeuralNetwork.N_IN, w1.shape[1]), dtype=w1.dtype)
                padded[:w1.shape[0]] = w1
                brain.w1 = padded
            elif w1.shape[0] > NeuralNetwork.N_IN:
                brain.w1 = w1[:NeuralNetwork.N_IN]
    if not hasattr(world, "disease_deaths"):
        world.disease_deaths = {"herbivore": 0, "carnivore": 0}
    if not hasattr(world, "_disease_prev"):
        world._disease_prev = {"herbivore": 0, "carnivore": 0}
    if not hasattr(world, "deaths"):
        world.deaths = {
            sp: {c: (int(world.disease_deaths.get(sp, 0)) if c == "disease" else 0) for c in DEATH_CAUSES}
            for sp in ("herbivore", "carnivore")
        }
    else:
        for sp in ("herbivore", "carnivore"):
            row = world.deaths.setdefault(sp, {})
            for c in DEATH_CAUSES:
                row.setdefault(c, 0)
    if not hasattr(world, "_deaths_prev"):
        world._deaths_prev = {sp: dict(world.deaths[sp]) for sp in ("herbivore", "carnivore")}
    if not hasattr(world, "hunt_attempts"):
        world.hunt_attempts = 0
    if not hasattr(world, "hunt_successes"):
        world.hunt_successes = 0
    if not hasattr(world, "_hunt_prev"):
        world._hunt_prev = (0, 0)
    if not hasattr(world, "_infected_prefix"):
        world._infected_prefix = None
    # 旧・遺伝子版の履歴キーは削除する
    history.pop("herb_herding", None)
    history.pop("carn_herding", None)
    for key in (
        "herb_immunity", "carn_immunity", "herb_disease_deaths", "carn_disease_deaths",
        "herb_deaths_starvation", "herb_deaths_predation", "herb_deaths_disease", "herb_deaths_age",
        "carn_deaths_starvation", "carn_deaths_disease", "carn_deaths_age",
        "herb_infected", "carn_infected",
        "carn_hunt_attempts", "carn_hunt_successes", "carn_hunt_success_rate",
        "herb_same_neighbors", "carn_same_neighbors",
    ):
        if key not in history:
            history[key] = [float("nan")] * length
    return world


class World:

    # 近傍探索用の空間分割(グリッド索引)のブロックサイズ
    BLOCK_SIZE = 5

    def __init__(self):
        # ランダム島形状の地形 (zone_map[x][y]: sea / mountain / river / desert / grassland)
        self.zone_map, self.map_info = generate_zone_map(
            config.GRID_SIZE,
            terrain_cfg=getattr(config, "TERRAIN_CUSTOM", None),
        )
        self._land_cells = [(x, y) for x in range(config.GRID_SIZE) for y in range(config.GRID_SIZE)
                            if self.zone_map[x][y] != "sea"]
        # 食料は陸地比率に応じて自動スケールする (config.pyの値は陸地100%のときの基準値)
        land_ratio = len(self._land_cells) / (config.GRID_SIZE * config.GRID_SIZE)
        self.land_ratio = land_ratio
        self.effective_food_spawn = int(config.FOOD_SPAWN_COUNT / land_ratio)
        self.effective_initial_food = int(config.INITIAL_FOOD / land_ratio)
        self.food_grid  = np.zeros((config.GRID_SIZE, config.GRID_SIZE), dtype=bool)
        self.organisms  = []
        self.generation = 0
        self.step_count = 0
        self._new_offspring = []
        self._herb_grid = {}
        self._carn_grid = {}
        self._food_buckets = {}   # ブロックごとの食物座標 (集合)
        self._food_count = 0
        self._infected_prefix = None    # 感染者の累積和 (四角い範囲を O(1) で数える)
        self.disease_deaths = {"herbivore": 0, "carnivore": 0}       # 病気での死亡数 (累計・後方互換)
        self._disease_prev = {"herbivore": 0, "carnivore": 0}        # 1世代前の累計 (差を記録する)
        self.deaths = {
            "herbivore": {c: 0 for c in DEATH_CAUSES},
            "carnivore": {c: 0 for c in DEATH_CAUSES},
        }
        self._deaths_prev = {
            "herbivore": {c: 0 for c in DEATH_CAUSES},
            "carnivore": {c: 0 for c in DEATH_CAUSES},
        }
        self.hunt_attempts = 0        # 肉食動物の捕獲試行回数 (累計)
        self.hunt_successes = 0       # 捕獲成功回数 (累計)
        self._hunt_prev = (0, 0)      # 1世代前の累計 (差を記録する)
        self._same_stats_cache = {}   # 同種近傍の集計キャッシュ (1ステップ内)
        self._same_stats_step = None

        # 草食・肉食それぞれを別々に記録
        self.history = {
            "generation":             [],
            "temperature":            [],
            "herbivore_count":        [],
            "carnivore_count":        [],
            "herb_cold_resistance":   [],
            "herb_speed":             [],
            "herb_metabolism":        [],
            "herb_river_tolerance":   [],
            "herb_mountain_tolerance": [],
            "herb_mountain_tolerance_in_zone": [],
            "herb_river_tolerance_in_zone":    [],
            "herb_immunity":          [],
            "herb_disease_deaths":    [],
            "herb_deaths_starvation": [],
            "herb_deaths_predation":  [],
            "herb_deaths_disease":    [],
            "herb_deaths_age":        [],
            "herb_infected":          [],
            "carn_cold_resistance":   [],
            "carn_speed":             [],
            "carn_metabolism":        [],
            "carn_river_tolerance":   [],
            "carn_mountain_tolerance": [],
            "carn_mountain_tolerance_in_zone": [],
            "carn_river_tolerance_in_zone":    [],
            "carn_immunity":          [],
            "carn_disease_deaths":    [],
            "carn_deaths_starvation": [],
            "carn_deaths_disease":    [],
            "carn_deaths_age":        [],
            "carn_infected":          [],
            "carn_hunt_attempts":     [],
            "carn_hunt_successes":    [],
            "carn_hunt_success_rate": [],
            "herb_same_neighbors":    [],
            "carn_same_neighbors":    [],
        }
        self._initialize()

    # 一時キャッシュ (同種近傍の集計) は pickle に含めない。
    # id() を含むため、保存データの比較や再現性を乱さないようにする。
    def __getstate__(self):
        state = self.__dict__.copy()
        state.pop("_same_stats_cache", None)
        state.pop("_same_stats_step", None)
        return state

    def __setstate__(self, state):
        self.__dict__.update(state)
        self._same_stats_cache = {}
        self._same_stats_step = None

    # --------------------------------------------------
    # 座標からゾーン名を返す ("sea"/"grassland"/"desert"/"mountain"/"river")
    # --------------------------------------------------
    def get_zone(self, x, y):
        return self.zone_map[x][y]

    # --------------------------------------------------
    # ゾーンごとの食物出現率
    # --------------------------------------------------
    def _zone_food_rate(self, zone):
        return {
            "grassland": config.GRASSLAND_FOOD_RATE,
            "desert":    config.DESERT_FOOD_RATE,
            "mountain":  config.MOUNTAIN_FOOD_RATE,
            "river":     config.RIVER_FOOD_RATE,
            "sea":       0.0,
        }[zone]

    # --------------------------------------------------
    # 陸地(海以外)のマスをランダムに1つ選ぶ
    # --------------------------------------------------
    def _random_land_cell(self):
        return self._land_cells[np.random.randint(len(self._land_cells))]

    # --------------------------------------------------
    # 初期化
    # --------------------------------------------------
    def _initialize(self):
        for _ in range(self.effective_initial_food):
            x, y = self._random_land_cell()
            self._add_food(x, y)

        for _ in range(config.INITIAL_HERBIVORES):
            x, y = self._random_land_cell()
            org = Organism(x, y, org_type="herbivore")
            org.age = np.random.randint(0, config.MAX_AGE // 2)   # 初期個体の年齢をばらつかせる
            self.organisms.append(org)

        for _ in range(config.INITIAL_CARNIVORES):
            x, y = self._random_land_cell()
            org = Organism(x, y, org_type="carnivore")
            org.age = np.random.randint(0, config.MAX_AGE // 2)   # 初期個体の年齢をばらつかせる
            self.organisms.append(org)

    # --------------------------------------------------
    # 1ステップ進める
    # --------------------------------------------------
    def step(self):
        self.step_count += 1

        if (np.random.random() < config.FOOD_SPAWN_RATE
                and self._food_count < config.MAX_FOOD):
            season_mult = config.SEASON_FOOD_MULT[season_of(self.generation)]
            for _ in range(int(round(self.effective_food_spawn * season_mult))):
                x = np.random.randint(0, config.GRID_SIZE)
                y = np.random.randint(0, config.GRID_SIZE)
                zone_rate = self._zone_food_rate(self.get_zone(x, y))
                if np.random.random() < zone_rate:
                    self._add_food(x, y)

        # ランダム順で行動させる (草食が先に逃げないようにシャッフル)
        self._new_offspring = []
        np.random.shuffle(self.organisms)
        self._build_spatial_index()
        self._build_infection_field()
        if config.USE_NEUROEVOLUTION:
            self._step_organisms_batched()
        else:
            for org in self.organisms:
                org.step(self)

        self.organisms = [o for o in self.organisms if o.alive]
        self.organisms.extend(self._new_offspring)

    # --------------------------------------------------
    # 1世代分のステップを実行してデータを記録する
    # --------------------------------------------------
    # --------------------------------------------------
    # NNモードの個体行動 (行動決定フェーズをバッチ処理)
    #  1) 全個体の加齢・基本コスト・魚捕りを済ませ、生き残った個体を集める
    #  2) 生き残り全員のNN入力をステップ開始時点の盤面でまとめて作り、batch_forwardで一括推論
    #  3) 各個体に行動確率を配り、順番に行動を選んで実行する (他の個体に先に食べられた/殺された個体は行動しない)
    # --------------------------------------------------
    def _step_organisms_batched(self):
        active = [o for o in self.organisms if o._pre_decision(self)]
        if not active:
            return
        all_inputs = np.array([o.build_nn_inputs(self) for o in active])
        all_probs, all_hidden = NeuralNetwork.batch_forward(active, all_inputs)
        for i, org in enumerate(active):
            if not org.alive:
                continue
            # 強化学習用に、このステップの入力・隠れ層・確率・選んだ行動を保存する
            choice = org.sample_choice(all_probs[i])
            org._rl_inp, org._rl_hidden, org._rl_probs, org._rl_action = (
                all_inputs[i], all_hidden[i], all_probs[i], choice)
            org._ate_food = org._ate_prey = org._reproduced = False

            action, target = org.action_from_choice(self, choice)
            org._execute_action(action, target, self)

            # 行動の結果から報酬を計算し、ポリシーグラジェントで重みを更新する (学習した重みは子に遺伝する)
            reward = self._compute_reward(org)
            org.brain.rl_update(org._rl_inp, org._rl_hidden, org._rl_probs, org._rl_action,
                                reward, config.RL_LEARNING_RATE)

    # --------------------------------------------------
    # 強化学習の報酬 (行動後の状態から計算する)
    #  食物/捕食/繁殖の報酬 + 捕食者が隣接しているペナルティ(草食のみ) + 低エネルギーペナルティ
    # --------------------------------------------------
    def _compute_reward(self, o):
        r = 0.0
        if o._ate_food:
            r += config.RL_REWARD_FOOD
        if o._ate_prey:
            r += config.RL_REWARD_HUNT
        if o._reproduced:
            r += config.RL_REWARD_REPRODUCE
        if o.org_type == "herbivore" and self.get_nearest_carnivore(o.x, o.y, radius=1) is not None:
            r += config.RL_PENALTY_PREDATOR
        if o.energy < o.max_energy * config.RL_LOW_ENERGY_THRESH:
            r += config.RL_PENALTY_LOW_ENERGY
        return r

    # --------------------------------------------------
    def update_temperature(self):
        """現在の世代から気温を計算してconfig.TEMPERATUREに反映する (TEMP_SUMMER==TEMP_WINTERなら固定気温)"""
        # 季節の区切り(1世代目=春の始まり)に合わせ、夏の中央で最高、冬の中央で最低になる位相。
        # 季節kの中央は 0.5 + (k + 0.5) * SEASON_CYCLE / 4 世代目 (SEASON_CYCLE=12なら夏=5・冬=11、20なら夏=8・冬=18)
        phase = (self.generation - 0.5) / config.SEASON_CYCLE - 0.125
        config.TEMPERATURE = (config.TEMP_SUMMER + config.TEMP_WINTER) / 2 + \
            (config.TEMP_SUMMER - config.TEMP_WINTER) / 2 * math.sin(2 * math.pi * phase)

    def run_generation(self):
        self.generation += 1
        self.update_temperature()
        for _ in range(config.MAX_STEPS_PER_GEN):
            self.step()
            if len(self.organisms) == 0:
                break
        self._record_data()
        return len(self.organisms) > 0

    # --------------------------------------------------
    # データ記録
    # --------------------------------------------------
    def _record_data(self):
        herbs  = [o for o in self.organisms if o.org_type == "herbivore"]
        carns  = [o for o in self.organisms if o.org_type == "carnivore"]

        herb_in_mountain = [o for o in herbs if self.get_zone(o.x, o.y) == "mountain"]
        carn_in_mountain = [o for o in carns if self.get_zone(o.x, o.y) == "mountain"]
        herb_in_river    = [o for o in herbs if self.get_zone(o.x, o.y) == "river"]
        carn_in_river    = [o for o in carns if self.get_zone(o.x, o.y) == "river"]

        self.history["generation"].append(self.generation)
        self.history["temperature"].append(config.TEMPERATURE)
        self.history["herbivore_count"].append(len(herbs))
        self.history["carnivore_count"].append(len(carns))

        self.history["herb_cold_resistance"].append(
            np.mean([o.genes["cold_resistance"] for o in herbs]) if herbs else np.nan)
        self.history["herb_speed"].append(
            np.mean([o.genes["speed"] for o in herbs]) if herbs else np.nan)
        self.history["herb_metabolism"].append(
            np.mean([o.genes["metabolism"] for o in herbs]) if herbs else np.nan)
        self.history["herb_river_tolerance"].append(
            np.mean([o.genes["river_tolerance"] for o in herbs]) if herbs else np.nan)
        self.history["herb_mountain_tolerance"].append(
            np.mean([o.genes["mountain_tolerance"] for o in herbs]) if herbs else np.nan)
        self.history["herb_mountain_tolerance_in_zone"].append(
            np.mean([o.genes["mountain_tolerance"] for o in herb_in_mountain]) if herb_in_mountain else np.nan)
        self.history["herb_river_tolerance_in_zone"].append(
            np.mean([o.genes["river_tolerance"] for o in herb_in_river]) if herb_in_river else np.nan)
        self.history["herb_immunity"].append(
            np.mean([o.genes["immunity"] for o in herbs]) if herbs else np.nan)
        self.history["herb_disease_deaths"].append(
            self.disease_deaths["herbivore"] - self._disease_prev["herbivore"])
        for cause in DEATH_CAUSES:
            self.history[f"herb_deaths_{cause}"].append(
                self.deaths["herbivore"][cause] - self._deaths_prev["herbivore"][cause])
        infected_now = self.count_infected()
        self.history["herb_infected"].append(infected_now["herbivore"])
        self.history["carn_cold_resistance"].append(
            np.mean([o.genes["cold_resistance"] for o in carns]) if carns else np.nan)
        self.history["carn_speed"].append(
            np.mean([o.genes["speed"] for o in carns]) if carns else np.nan)
        self.history["carn_metabolism"].append(
            np.mean([o.genes["metabolism"] for o in carns]) if carns else np.nan)
        self.history["carn_river_tolerance"].append(
            np.mean([o.genes["river_tolerance"] for o in carns]) if carns else np.nan)
        self.history["carn_mountain_tolerance"].append(
            np.mean([o.genes["mountain_tolerance"] for o in carns]) if carns else np.nan)
        self.history["carn_mountain_tolerance_in_zone"].append(
            np.mean([o.genes["mountain_tolerance"] for o in carn_in_mountain]) if carn_in_mountain else np.nan)
        self.history["carn_river_tolerance_in_zone"].append(
            np.mean([o.genes["river_tolerance"] for o in carn_in_river]) if carn_in_river else np.nan)
        self.history["carn_immunity"].append(
            np.mean([o.genes["immunity"] for o in carns]) if carns else np.nan)
        self.history["carn_disease_deaths"].append(
            self.disease_deaths["carnivore"] - self._disease_prev["carnivore"])
        for cause in ("starvation", "disease", "age"):
            self.history[f"carn_deaths_{cause}"].append(
                self.deaths["carnivore"][cause] - self._deaths_prev["carnivore"][cause])
        self.history["carn_infected"].append(infected_now["carnivore"])
        self._disease_prev = dict(self.disease_deaths)
        self._deaths_prev = {sp: dict(d) for sp, d in self.deaths.items()}

        # 捕食成功率 (この世代の捕獲試行と成功。試行0ならNaN)
        attempts = self.hunt_attempts - self._hunt_prev[0]
        successes = self.hunt_successes - self._hunt_prev[1]
        self.history["carn_hunt_attempts"].append(attempts)
        self.history["carn_hunt_successes"].append(successes)
        self.history["carn_hunt_success_rate"].append(successes / attempts if attempts else np.nan)
        self._hunt_prev = (self.hunt_attempts, self.hunt_successes)

        # 同種近傍数の平均 (群れの測度)
        self._build_spatial_index()
        self._same_stats_cache = {}
        self._same_stats_step = None
        herb_neighbors = [self.same_species_stats(o, config.HERD_RADIUS)[1] for o in herbs]
        carn_neighbors = [self.same_species_stats(o, config.HERD_RADIUS)[1] for o in carns]
        self.history["herb_same_neighbors"].append(
            np.mean(herb_neighbors) if herb_neighbors else np.nan)
        self.history["carn_same_neighbors"].append(
            np.mean(carn_neighbors) if carn_neighbors else np.nan)

    # --------------------------------------------------
    # 食物をブロック索引に追加する
    # --------------------------------------------------
    def _add_food(self, x, y):
        if not self.food_grid[x, y]:
            self.food_grid[x, y] = True
            self._food_count += 1
            key = (x // self.BLOCK_SIZE, y // self.BLOCK_SIZE)
            self._food_buckets.setdefault(key, set()).add((x, y))

    # --------------------------------------------------
    # 近くの食物を探す (食物はブロックごとの索引から探す)
    # --------------------------------------------------
    def get_nearest_food(self, x, y, radius=4):
        bs = self.BLOCK_SIZE
        block_radius = radius // bs + 1
        bx, by = x // bs, y // bs
        best_dist = float("inf")
        best_pos  = None
        for dbx in range(-block_radius, block_radius + 1):
            for dby in range(-block_radius, block_radius + 1):
                bucket = self._food_buckets.get((bx + dbx, by + dby))
                if not bucket:
                    continue
                for (fx, fy) in bucket:
                    dist = abs(fx - x) + abs(fy - y)
                    if dist <= radius and dist < best_dist:
                        best_dist = dist
                        best_pos  = (fx, fy)
                        if best_dist == 0:
                            return best_pos
        return best_pos

    # --------------------------------------------------
    # 空間分割 (グリッド索引) の構築
    # 1ステップの最初に1回だけ作り直し、各個体をブロックごとのリストに振り分ける。
    # これにより近傍探索が全個体を舐めるO(n)ではなく、近隣ブロックだけを見る
    # O(1)相当(局所密度に比例)で済むようになる。
    # --------------------------------------------------
    def _build_spatial_index(self):
        self._herb_grid = {}
        self._carn_grid = {}
        bs = self.BLOCK_SIZE
        for org in self.organisms:
            if not org.alive:
                continue
            key = (org.x // bs, org.y // bs)
            grid = self._herb_grid if org.org_type == "herbivore" else self._carn_grid
            grid.setdefault(key, []).append(org)

    # --------------------------------------------------
    # 死因・感染者数の記録/集計
    # --------------------------------------------------
    def record_death(self, org_type, cause):
        """種別ごとの死因累計を加算する (病死は後方互換のため disease_deaths にも同期)。"""
        if org_type in self.deaths and cause in self.deaths[org_type]:
            self.deaths[org_type][cause] += 1
        if cause == "disease" and org_type in self.disease_deaths:
            self.disease_deaths[org_type] += 1

    def count_infected(self):
        """現在生存中の感染個体数を種別辞書で返す。"""
        counts = {"herbivore": 0, "carnivore": 0}
        for org in self.organisms:
            if org.alive and getattr(org, "infected", False) and org.org_type in counts:
                counts[org.org_type] += 1
        return counts

    # --------------------------------------------------
    # 感染症: 感染者の累積和を作る (四角い範囲の人数を O(1) で数えるため)
    # --------------------------------------------------
    def _build_infection_field(self):
        if not config.DISEASE_ENABLED:
            self._infected_prefix = None
            return
        n = config.GRID_SIZE
        mask = np.zeros((n, n), dtype=np.int32)
        for org in self.organisms:
            if org.alive and getattr(org, "infected", False):
                mask[org.x, org.y] += 1
        self._infected_prefix = mask.cumsum(axis=0).cumsum(axis=1)

    def count_infected_near(self, x, y, radius):
        """(x, y) から半径 radius マス以内 (四角い範囲) の感染者数。"""
        prefix = self._infected_prefix
        if prefix is None:
            return 0
        n = config.GRID_SIZE
        x0, x1 = max(0, x - radius), min(n - 1, x + radius)
        y0, y1 = max(0, y - radius), min(n - 1, y + radius)
        total = int(prefix[x1, y1])
        if x0 > 0:
            total -= int(prefix[x0 - 1, y1])
        if y0 > 0:
            total -= int(prefix[x1, y0 - 1])
        if x0 > 0 and y0 > 0:
            total += int(prefix[x0 - 1, y0 - 1])
        return total

    # --------------------------------------------------
    # グリッド全体の 肉食数/草食数 の比 (ステップごとに1回だけ数える。NNの肉食繁殖の密度抑制に使う)
    # --------------------------------------------------
    def get_carn_herb_ratio(self):
        if getattr(self, "_ratio_step", None) != self.step_count:
            herbs = sum(len(b) for b in self._herb_grid.values())
            carns = sum(len(b) for b in self._carn_grid.values())
            self._ratio_cache = carns / herbs if herbs else float("inf")
            self._ratio_step = self.step_count
        return self._ratio_cache

    # --------------------------------------------------
    # 指定座標から半径radius以内が入りうる近隣ブロックの個体を集める
    # --------------------------------------------------
    def _nearby_candidates(self, grid, x, y, radius):
        bs = self.BLOCK_SIZE
        block_radius = radius // bs + 1
        bx, by = x // bs, y // bs
        candidates = []
        for dbx in range(-block_radius, block_radius + 1):
            for dby in range(-block_radius, block_radius + 1):
                bucket = grid.get((bx + dbx, by + dby))
                if bucket:
                    candidates.extend(bucket)
        return candidates

    # --------------------------------------------------
    # 近くの草食動物を探す (肉食動物が使う)
    # --------------------------------------------------
    def get_nearest_herbivore(self, x, y, radius=5):
        best_dist = float("inf")
        best_org  = None
        for org in self._nearby_candidates(self._herb_grid, x, y, radius):
            if org.alive:
                dist = abs(org.x - x) + abs(org.y - y)
                if dist <= radius and dist < best_dist:
                    best_dist = dist
                    best_org  = org
        return best_org

    # --------------------------------------------------
    # 視野範囲内の草食動物の数を数える (肉食動物の繁殖判断に使う)
    # --------------------------------------------------
    def count_nearby_herbivores(self, x, y, radius=5):
        count = 0
        for org in self._nearby_candidates(self._herb_grid, x, y, radius):
            if org.alive:
                dist = abs(org.x - x) + abs(org.y - y)
                if dist <= radius:
                    count += 1
        return count

    # --------------------------------------------------
    # マップ全体の草食動物の割合 (肉食動物の繁殖判断に使う)
    # グリッド全体の3%以上の草食がいれば1.0(通常通り繁殖可能)、
    # それ未満なら比例して繁殖が抑制される
    # --------------------------------------------------
    def get_global_herb_ratio(self):
        total_herb = len([o for o in self.organisms if o.org_type == "herbivore"])
        return min(total_herb / (config.GRID_SIZE * config.GRID_SIZE * 0.03), 1.0)

    # --------------------------------------------------
    # 近くの肉食動物を探す (草食動物が使う)
    # --------------------------------------------------
    def get_nearest_carnivore(self, x, y, radius=3):
        best_dist = float("inf")
        best_org  = None
        for org in self._nearby_candidates(self._carn_grid, x, y, radius):
            if org.alive:
                dist = abs(org.x - x) + abs(org.y - y)
                if dist <= radius and dist < best_dist:
                    best_dist = dist
                    best_org  = org
        return best_org

    # --------------------------------------------------
    # 近くの同種個体をパートナーとして探す (繁殖の交叉に使う)
    # --------------------------------------------------
    def get_nearby_partner(self, organism, radius=3):
        grid = self._herb_grid if organism.org_type == "herbivore" else self._carn_grid
        best_dist = float("inf")
        best_org  = None
        for org in self._nearby_candidates(grid, organism.x, organism.y, radius):
            if org is organism:
                continue
            if org.alive:
                dist = abs(org.x - organism.x) + abs(org.y - organism.y)
                if dist <= radius and dist < best_dist:
                    best_dist = dist
                    best_org  = org
        return best_org

    # --------------------------------------------------
    # 同種の近傍個体数と最寄り個体をまとめて返す (群れ・NN入力・捕食希釈に使う)
    # 同じステップ・同じ位置の結果はキャッシュする
    # --------------------------------------------------
    def same_species_stats(self, organism, radius=5):
        cache = getattr(self, "_same_stats_cache", None)
        if cache is None or getattr(self, "_same_stats_step", None) != self.step_count:
            cache = {}
            self._same_stats_cache = cache
            self._same_stats_step = self.step_count
        key = (id(organism), radius, organism.x, organism.y)
        cached = cache.get(key)
        if cached is not None:
            return cached
        grid = self._herb_grid if organism.org_type == "herbivore" else self._carn_grid
        best_dist = float("inf")
        best_org = None
        count = 0
        for org in self._nearby_candidates(grid, organism.x, organism.y, radius):
            if org is organism or not org.alive:
                continue
            dist = abs(org.x - organism.x) + abs(org.y - organism.y)
            if dist <= radius:
                count += 1
                if dist < best_dist:
                    best_dist = dist
                    best_org = org
        result = (best_org, count)
        cache[key] = result
        return result

    def count_nearby_same_species(self, organism, radius=5):
        return self.same_species_stats(organism, radius)[1]

    # --------------------------------------------------
    # 食物を消費する
    # --------------------------------------------------
    def consume_food(self, x, y):
        key = (x // self.BLOCK_SIZE, y // self.BLOCK_SIZE)
        bucket = self._food_buckets.get(key)
        if bucket and (x, y) in bucket:
            bucket.discard((x, y))
            self.food_grid[x, y] = False
            self._food_count -= 1
            return True
        return False

    # --------------------------------------------------
    # 子個体を生成してバッファに追加
    # --------------------------------------------------
    def spawn_offspring(self, parent):
        partner = self.get_nearby_partner(parent, radius=3)
        child_genes = parent.create_offspring_genes(partner)
        cx = max(0, min(config.GRID_SIZE - 1, parent.x + np.random.randint(-2, 3)))
        cy = max(0, min(config.GRID_SIZE - 1, parent.y + np.random.randint(-2, 3)))
        if self.get_zone(cx, cy) == "sea":
            cx, cy = parent.x, parent.y
        child_brain = parent.create_offspring_brain(partner) if config.USE_NEUROEVOLUTION else None
        child = Organism(cx, cy, org_type=parent.org_type, genes=child_genes, brain=child_brain)
        # 子の初期エネルギー (子自身のmax_energyを超えないようにする)
        if parent.org_type == "herbivore":
            child.energy = min(config.HERBIVORE_REPRODUCTION_COST, child.max_energy)
        else:
            child.energy = min(config.CARNIVORE_REPRODUCTION_COST, child.max_energy)
        self._new_offspring.append(child)
