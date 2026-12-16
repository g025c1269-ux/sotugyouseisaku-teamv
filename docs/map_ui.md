# マップ上の群れ・捕食成功率 UI

群れ率と捕食成功率を、マップ左上の状況チップだけで表示する。
マップ上の線・輪・「群れ N」スタンプ・「捕食/逃走」スタンプは表示しない。

## 表示内容

左上に2つのチップを並べる。

- **群れ率 XX%**
  - `HERD_ENABLED` と `HERDING_RATE` から表示。
  - 群れ機能がOFF、または `HERDING_RATE=0` のときは「群れ OFF」。
- **捕食成功率 XX%**
  - 累計の `hunt_successes / hunt_attempts`。
  - 試行がまだ0のときは「--」。

## 実装箇所

| ファイル | 内容 |
|---|---|
| `pixel_art.py` | `_draw_activity_hud`（左上チップのみ）。`hud_font` 引数を追加 |
| `main.py` | `PixelRenderer(pygame, world, small_font, hud_font=font)` で少し大きい文字を渡す |

群れや捕食のイベント記録は描画用に持たない（`World.capture_events` は廃止）。

## 確認画像

- `screenshots/23_herding_map_ui_zoom4.png`（俯瞰）
- `screenshots/24_herding_map_ui_zoom16.png`（標準ズーム）
