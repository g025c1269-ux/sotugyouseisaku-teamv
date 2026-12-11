"""ウィンドウサイズ・フルスクリーン・仮想サーフェススケーリング・座標変換の共通管理モジュール。

各画面は固定の論理サイズ (メニュー系 1000x600 / シミュレーション 1040x640) の仮想サーフェスに
従来どおり描画し、present() で実ウィンドウへアスペクト比維持の拡大縮小を行って表示する。
F11 キーによるフルスクリーン切替とマウス座標変換は poll_events() / get_mouse_pos() で一括処理する。
"""
from contextlib import contextmanager
import ctypes
import json
import math
import os
from pathlib import Path
import sys

import pygame

import theme

CANDIDATE_RESOLUTIONS = (
    (1040, 640),
    (1280, 720),
    (1366, 768),
    (1600, 900),
    (1920, 1080),
    (1920, 1200),
)
DEFAULT_RESOLUTION = (1040, 640)
DEFAULT_FULLSCREEN = False
LETTERBOX_COLOR = (0, 0, 0)
SETTINGS_PATH = theme.SETTINGS_PATH

_dpi_awareness_attempted = False
_icon_applied = False
_resolution = DEFAULT_RESOLUTION
_fullscreen = DEFAULT_FULLSCREEN
_desktop_size = None
_window_surface = None
_logical_surface = None
_logical_size = DEFAULT_RESOLUTION
_viewport = (0, 0, DEFAULT_RESOLUTION[0], DEFAULT_RESOLUTION[1], 1.0)
_shared_session_depth = 0


def enable_dpi_awareness():
    """Windows の高 DPI 環境で物理解像度を取得できるよう DPI Awareness を 1 回だけ有効化する。

    pygame.init() / pygame.display.init() より前に呼び出す必要がある。
    Windows 以外、または SDL_VIDEODRIVER=dummy (オフスクリーンテスト) では何もしない。
    """
    global _dpi_awareness_attempted
    if _dpi_awareness_attempted:
        return False
    if sys.platform != "win32":
        _dpi_awareness_attempted = True
        return False
    if os.environ.get("SDL_VIDEODRIVER", "").lower() == "dummy":
        return False
    _dpi_awareness_attempted = True
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PROCESS_PER_MONITOR_DPI_AWARE
        return True
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
        return True
    except Exception:
        return False


# モジュール読込時点で pygame 初期化前に有効化を試みる
enable_dpi_awareness()


def _is_valid_size_pair(value):
    return (
        isinstance(value, (list, tuple))
        and len(value) == 2
        and isinstance(value[0], int)
        and not isinstance(value[0], bool)
        and isinstance(value[1], int)
        and not isinstance(value[1], bool)
        and value[0] > 0
        and value[1] > 0
    )


def _detect_desktop_size():
    """pygame 初期化済みであれば実モニター解像度を取得する (set_mode 前が最も確実)。"""
    if not pygame.display.get_init():
        return None
    try:
        sizes = pygame.display.get_desktop_sizes()
        if sizes and sizes[0][0] > 0 and sizes[0][1] > 0:
            return (int(sizes[0][0]), int(sizes[0][1]))
    except Exception:
        pass
    try:
        if pygame.display.get_surface() is None:
            info = pygame.display.Info()
            if info.current_w > 0 and info.current_h > 0:
                return (int(info.current_w), int(info.current_h))
    except Exception:
        pass
    return None


def get_desktop_size():
    """起動時に取得した PC モニターの解像度 (w, h) を返す (未取得なら None)。"""
    global _desktop_size
    if _desktop_size is None:
        _desktop_size = _detect_desktop_size()
    return _desktop_size


def available_resolutions(desktop_size=None):
    """モニター解像度以下に収まる解像度候補リストを返す。

    どれも収まらない環境ではフォールバックとして DEFAULT_RESOLUTION を 1 件だけ返す。
    """
    ds = desktop_size if desktop_size is not None else get_desktop_size()
    if ds is None or ds[0] <= 0 or ds[1] <= 0:
        return list(CANDIDATE_RESOLUTIONS)
    dw, dh = int(ds[0]), int(ds[1])
    fits = [res for res in CANDIDATE_RESOLUTIONS if res[0] <= dw and res[1] <= dh]
    if fits:
        return fits
    return [DEFAULT_RESOLUTION]


def _pick_valid_resolution(candidate, desktop_size=None):
    """候補解像度が有効かつモニターに収まるならそのまま、そうでなければ安全な既定値を返す。"""
    avail = available_resolutions(desktop_size)
    if _is_valid_size_pair(candidate):
        pair = (int(candidate[0]), int(candidate[1]))
        if pair in avail:
            return pair
    if DEFAULT_RESOLUTION in avail:
        return DEFAULT_RESOLUTION
    return avail[0]


def get_resolution():
    return _resolution


def is_fullscreen():
    return _fullscreen


def get_logical_size():
    return _logical_size


def get_viewport():
    return _viewport


def compute_viewport(window_size, logical_size):
    """実ウィンドウ内に論理サーフェスを縦横比維持・中央配置する矩形と倍率を返す。

    戻り値: (offset_x, offset_y, scaled_w, scaled_h, scale)
    """
    win_w = max(1, int(window_size[0]))
    win_h = max(1, int(window_size[1]))
    log_w = max(1, int(logical_size[0]))
    log_h = max(1, int(logical_size[1]))
    scale = min(win_w / log_w, win_h / log_h)
    scaled_w = max(1, min(win_w, int(round(log_w * scale))))
    scaled_h = max(1, min(win_h, int(round(log_h * scale))))
    offset_x = (win_w - scaled_w) // 2
    offset_y = (win_h - scaled_h) // 2
    return (offset_x, offset_y, scaled_w, scaled_h, scale)


def window_to_logical(pos, viewport=None, logical_size=None):
    """実ウィンドウ座標を論理サーフェス座標へ変換する。"""
    ox, oy, sw, sh, _ = _viewport if viewport is None else viewport
    lw, lh = _logical_size if logical_size is None else logical_size
    lx = math.floor((pos[0] - ox) * lw / sw)
    ly = math.floor((pos[1] - oy) * lh / sh)
    return (lx, ly)


def logical_to_window(pos, viewport=None, logical_size=None):
    """論理サーフェス座標を実ウィンドウ座標へ変換する。"""
    ox, oy, sw, sh, _ = _viewport if viewport is None else viewport
    lw, lh = _logical_size if logical_size is None else logical_size
    wx = int(round(ox + pos[0] * sw / lw))
    wy = int(round(oy + pos[1] * sh / lh))
    return (wx, wy)


def _window_active():
    return (
        _window_surface is not None
        and pygame.display.get_init()
        and pygame.display.get_surface() is _window_surface
    )


_sdl2_window_refs = []


def _set_window_position(x, y):
    """既存ウィンドウの位置を即座に移動する (dummy ドライバ・例外時は安全に無視)。

    Windows では pygame._sdl2.video.Window の GC 時に起きる SDL_WINDOWEVENT の
    use-after-free バグを避けるため、Win32 SetWindowPos を直接使用する。
    """
    if os.environ.get("SDL_VIDEODRIVER", "").lower() == "dummy":
        return False
    if sys.platform == "win32":
        try:
            from ctypes import wintypes
            hwnd = pygame.display.get_wm_info().get("window")
            if not hwnd:
                return False
            swp = ctypes.windll.user32.SetWindowPos
            swp.argtypes = [
                wintypes.HWND,
                wintypes.HWND,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_uint,
            ]
            swp.restype = wintypes.BOOL
            # SWP_NOSIZE (0x0001) | SWP_NOZORDER (0x0004) | SWP_NOACTIVATE (0x0010) | SWP_FRAMECHANGED (0x0020)
            return bool(swp(wintypes.HWND(hwnd), None, int(x), int(y), 0, 0, 0x0035))
        except Exception:
            return False
    try:
        from pygame._sdl2.video import Window
        win = Window.from_display_module()
        _sdl2_window_refs.append(win)  # SDL 内部ポインタのダングリングを防ぐため参照を保持
        win.position = (int(x), int(y))
        return True
    except Exception:
        return False


def _centered_window_pos(window_size, desktop_size):
    """ウィンドウをモニター中央付近へ配置する左上座標 (x, y) を計算する。"""
    if desktop_size is None or desktop_size[0] <= 0 or desktop_size[1] <= 0:
        return None
    dw, dh = int(desktop_size[0]), int(desktop_size[1])
    w, h = int(window_size[0]), int(window_size[1])
    x = max(0, (dw - w) // 2)
    y = max(0, (dh - h) // 2)
    if dh - h >= 32 and y < 32:
        y = 32
    return (x, y)


def _create_leaf_icon_surface(size=64):
    """タイトル画面と同じ葉っぱモチーフのウィンドウアイコン Surface を生成する。"""
    surf = pygame.Surface((size, size), pygame.SRCALPHA)
    c = size // 2
    r = size // 2 - 3
    # 草原テーマの背景円 + 緑のリング
    pygame.draw.circle(surf, (222, 238, 184, 255), (c, c), r)
    pygame.draw.circle(surf, (76, 146, 52, 255), (c, c), r, max(2, size // 18))
    # 葉っぱ本体 + 葉脈・茎
    leaf_w = max(8, int(size * 0.34))
    leaf_h = max(12, int(size * 0.56))
    leaf_rect = pygame.Rect(c - leaf_w // 2, int(size * 0.17), leaf_w, leaf_h)
    pygame.draw.ellipse(surf, (76, 146, 52, 255), leaf_rect)
    stem_w = max(2, size // 24)
    pygame.draw.line(surf, (28, 66, 34, 255), (c, int(size * 0.36)), (c, int(size * 0.84)), stem_w)
    return surf


def _apply_window_icon():
    """ウィンドウ左上・タスクバー用に葉っぱアイコンを設定する (オフスクリーンや失敗時は安全に無視)。"""
    global _icon_applied
    if _icon_applied or os.environ.get("SDL_VIDEODRIVER", "").lower() == "dummy":
        return False
    try:
        pygame.display.set_icon(_create_leaf_icon_surface(64))
        _icon_applied = True
        return True
    except Exception:
        return False


def _apply_display_mode():
    """現在の _fullscreen / _resolution に合わせて実ウィンドウを生成・更新する。

    フルスクリーン時は排他モード (pygame.FULLSCREEN) による信号再同期・暗転を避けるため、
    デスクトップ実解像度のボーダレス全画面 (pygame.NOFRAME + 左上 (0, 0)) を使用する。
    """
    global _window_surface, _viewport
    enable_dpi_awareness()
    if not pygame.display.get_init():
        pygame.display.init()
    _apply_window_icon()
    # フルスクリーン切替前に実モニター解像度を確保しておく
    ds = get_desktop_size()
    if _fullscreen:
        if ds is not None and ds[0] > 0 and ds[1] > 0:
            os.environ["SDL_VIDEO_WINDOW_POS"] = "0,0"
            os.environ.pop("SDL_VIDEO_CENTERED", None)
            try:
                _window_surface = pygame.display.set_mode(ds, pygame.NOFRAME)
                _set_window_position(0, 0)
            except pygame.error:
                _window_surface = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
        else:
            try:
                _window_surface = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
            except pygame.error:
                _window_surface = pygame.display.set_mode(_resolution, 0)
    else:
        os.environ.pop("SDL_VIDEO_WINDOW_POS", None)
        os.environ["SDL_VIDEO_CENTERED"] = "1"
        _window_surface = pygame.display.set_mode(_resolution, 0)
        pos = _centered_window_pos(_window_surface.get_size(), ds)
        if pos is not None:
            _set_window_position(pos[0], pos[1])
    _viewport = compute_viewport(_window_surface.get_size(), _logical_size)
    return _window_surface


def load_settings(path=None, desktop_size=None):
    """saves/ui_settings.json から resolution / fullscreen を読み込む。

    ファイルがない・壊れている・モニターサイズより大きい値が入っている場合は安全に既定値へ戻す。
    """
    global _resolution, _fullscreen
    target = Path(path) if path is not None else SETTINGS_PATH
    res = DEFAULT_RESOLUTION
    fs = DEFAULT_FULLSCREEN
    try:
        with open(target, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            raw_res = data.get("resolution")
            if _is_valid_size_pair(raw_res):
                res = (int(raw_res[0]), int(raw_res[1]))
            raw_fs = data.get("fullscreen")
            if isinstance(raw_fs, bool):
                fs = raw_fs
    except Exception:
        pass
    ds = desktop_size if desktop_size is not None else _desktop_size
    _resolution = _pick_valid_resolution(res, desktop_size=ds)
    _fullscreen = fs


def save_settings(path=None):
    """resolution / fullscreen を saves/ui_settings.json にマージ保存する (他キーは保持)。"""
    target = Path(path) if path is not None else SETTINGS_PATH
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        saved = {}
        try:
            with open(target, encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                saved = loaded
        except Exception:
            pass
        saved["resolution"] = [int(_resolution[0]), int(_resolution[1])]
        saved["fullscreen"] = bool(_fullscreen)
        tmp = target.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(saved, f, ensure_ascii=False)
        os.replace(tmp, target)
    except Exception:
        pass


def get_surface(logical_size):
    """指定の論理サイズで描画できる仮想サーフェスを返す。

    実ウィンドウが未作成の場合だけ set_mode() し、既に管理中ならウィンドウを再生成しない。
    """
    global _resolution, _logical_surface, _logical_size, _viewport
    enable_dpi_awareness()
    if not pygame.display.get_init():
        pygame.display.init()
    ds = get_desktop_size()
    if ds is not None:
        _resolution = _pick_valid_resolution(_resolution, desktop_size=ds)
    _logical_size = (int(logical_size[0]), int(logical_size[1]))
    if not _window_active():
        _apply_display_mode()
    else:
        _viewport = compute_viewport(_window_surface.get_size(), _logical_size)
    if _logical_surface is None or _logical_surface.get_size() != _logical_size:
        surf = pygame.Surface(_logical_size)
        try:
            surf = surf.convert()
        except pygame.error:
            pass
        _logical_surface = surf
    return _logical_surface


def set_resolution(size, save=True):
    """ウィンドウモード時の解像度を変更する。フルスクリーン中は次回ウィンドウ復帰用の設定として保存する。"""
    global _resolution
    _resolution = _pick_valid_resolution(size)
    if not _fullscreen and _window_active():
        _apply_display_mode()
    if save:
        save_settings()
    return _resolution


def set_fullscreen(enabled, save=True):
    """フルスクリーンの ON/OFF を即座に切り替えて保存する。"""
    global _fullscreen
    enabled = bool(enabled)
    changed = enabled != _fullscreen
    _fullscreen = enabled
    if changed and _window_active():
        _apply_display_mode()
    if save:
        save_settings()
    return _fullscreen


def toggle_fullscreen(save=True):
    """フルスクリーンの ON/OFF をトグルして保存する。"""
    return set_fullscreen(not _fullscreen, save=save)


def present(flip=True):
    """仮想サーフェスを実ウィンドウへ縦横比維持・中央配置で拡大縮小描画し、必要なら flip する。"""
    global _viewport
    if not _window_active() or _logical_surface is None:
        if flip and pygame.display.get_init():
            pygame.display.flip()
        return
    _viewport = compute_viewport(_window_surface.get_size(), _logical_size)
    ox, oy, sw, sh, _ = _viewport
    _window_surface.fill(LETTERBOX_COLOR)
    if (sw, sh) == _logical_size:
        _window_surface.blit(_logical_surface, (ox, oy))
    else:
        scaled = pygame.transform.smoothscale(_logical_surface, (sw, sh))
        _window_surface.blit(scaled, (ox, oy))
    if flip:
        pygame.display.flip()


def _transform_mouse_event(event):
    data = dict(event.dict)
    if "pos" in data:
        data["pos"] = window_to_logical(data["pos"])
    if event.type == pygame.MOUSEMOTION and "rel" in data:
        _, _, sw, sh, _ = _viewport
        lw, lh = _logical_size
        rx, ry = data["rel"]
        data["rel"] = (int(round(rx * lw / sw)), int(round(ry * lh / sh)))
    return pygame.event.Event(event.type, data)


def poll_events():
    """pygame.event.get() を取得し、F11 切替とマウス座標変換を適用して返す。"""
    global _viewport
    raw_events = pygame.event.get()
    active = _window_active()
    events = []
    for event in raw_events:
        if event.type == pygame.KEYDOWN and event.key == pygame.K_F11:
            toggle_fullscreen(save=True)
            active = _window_active()
            continue
        if active and event.type in (
            getattr(pygame, "WINDOWSIZECHANGED", -1),
            pygame.VIDEORESIZE,
        ):
            _viewport = compute_viewport(_window_surface.get_size(), _logical_size)
        if active and event.type in (
            pygame.MOUSEMOTION,
            pygame.MOUSEBUTTONDOWN,
            pygame.MOUSEBUTTONUP,
        ):
            events.append(_transform_mouse_event(event))
        else:
            events.append(event)
    return events


def get_mouse_pos():
    """現在のマウス座標を論理サーフェス座標に変換して返す。"""
    pos = pygame.mouse.get_pos()
    if _window_active():
        return window_to_logical(pos)
    return pos


def reset_window_state():
    """pygame.quit() 後などに内部サーフェス参照をクリアする。"""
    global _window_surface, _logical_surface, _icon_applied
    _window_surface = None
    _logical_surface = None
    _icon_applied = False


def is_shared_session():
    return _shared_session_depth > 0


@contextmanager
def shared_session():
    """main.py 全体で 1 つの pygame ウィンドウを共有し、終了時にまとめて pygame.quit() する。"""
    global _shared_session_depth
    _shared_session_depth += 1
    try:
        yield
    finally:
        _shared_session_depth = max(0, _shared_session_depth - 1)
        if _shared_session_depth == 0:
            reset_window_state()
            if pygame.get_init():
                pygame.quit()
