"""PyInstaller (frozen) 実行と通常の python 実行の両方で動作する共通パス解決モジュール。

読み取り専用リソース (data/, assets/, fonts/) と、ユーザー書き込みデータ
(saves/, reports/, 結果グラフPNG) の配置先を分離し、Program Files などの
書き込み保護されたディレクトリにインストールしても動作するようにする。
"""
import os
from pathlib import Path
import sys

APP_NAME = "ECOSYSTEM"
PROJECT_ROOT = Path(__file__).resolve().parent


def is_frozen():
    """PyInstaller でパッケージ化された実行ファイルから起動しているか返す。"""
    return bool(getattr(sys, "frozen", False))


def resource_path(*parts):
    """読み取り専用リソースのパスを返す。

    frozen 時は sys._MEIPASS (無ければ exe の親ディレクトリ)、
    通常実行時はプロジェクトルートを基準にする。
    """
    if is_frozen():
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    else:
        base = PROJECT_ROOT
    return base.joinpath(*parts) if parts else base


def user_data_dir():
    """ユーザー書き込みデータの基準フォルダを返す。

    frozen 時は %LOCALAPPDATA%\\ECOSYSTEM、通常実行時はプロジェクトルート。
    """
    if is_frozen():
        local_app_data = os.environ.get("LOCALAPPDATA")
        base = Path(local_app_data) if local_app_data else (Path.home() / "AppData" / "Local")
        return base / APP_NAME
    return PROJECT_ROOT


def saves_dir():
    """セーブデータ・UI設定を保存するフォルダを返す。"""
    return user_data_dir() / "saves"


def reports_dir():
    """年間レポートの保存先フォルダを返す。

    frozen 時は %LOCALAPPDATA%\\ECOSYSTEM\\reports、通常実行時はカレントディレクトリ配下の reports。
    """
    if is_frozen():
        return user_data_dir() / "reports"
    return Path.cwd() / "reports"


def _is_writable_dir(path):
    """指定ディレクトリを作成・書き込みできるか軽量なプローブで確認する。"""
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".ecosystem_write_test"
        with open(probe, "wb"):
            pass
        try:
            probe.unlink()
        except OSError:
            pass
        return True
    except OSError:
        return False


def results_dir():
    """結果グラフPNGの保存先フォルダを返す。

    frozen 時は Documents\\ECOSYSTEM (書き込み不可なら %LOCALAPPDATA%\\ECOSYSTEM\\results へフォールバック)、
    通常実行時はカレントディレクトリ。
    """
    if not is_frozen():
        return Path.cwd()
    preferred = Path.home() / "Documents" / APP_NAME
    if _is_writable_dir(preferred):
        return preferred
    fallback = user_data_dir() / "results"
    try:
        fallback.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return fallback
