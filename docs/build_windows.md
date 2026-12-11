# Windows 向けビルド・配布手順（ECOSYSTEM）

Python 環境が入っていない Windows PC でもダブルクリックで起動できる、2種類の配布形式を作成できます。

| 配布形式 | 出力ファイル | 特徴 |
|---|---|---|
| **ポータブル版** | `dist/ECOSYSTEM/ECOSYSTEM.exe`（フォルダごとZIP圧縮） | インストール不要。USB メモリや展開先フォルダからそのまま起動可能 |
| **インストーラー版** | `dist/installer/ECOSYSTEM_Setup.exe` | 日本語ウィザード・`Program Files` 導入（UAC確認あり）・スタートメニュー／デスクトップアイコン・アンインストール対応 |

---

## 1. 事前準備（ビルド用 PC）

1. **Python 依存パッケージと PyInstaller の導入**
   ```powershell
   pip install -r requirements.txt
   pip install pyinstaller pillow
   ```
2. **Inno Setup 6 の導入（インストーラー版を作る場合のみ）**
   - [Inno Setup 公式サイト](https://jrsoftware.org/isdl.php) から Inno Setup 6 をインストールします。
   - インストール時に日本語言語ファイル（`Japanese.isl`）を含めた標準構成のまま導入してください。

---

## 2. ポータブル版（`ECOSYSTEM.exe`）のビルド

プロジェクトルートで PowerShell を開き、以下を実行します。

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build_exe.ps1
```

- `packaging\ecosystem.ico` が未作成の場合は、`packaging\make_icon.py` によって葉っぱモチーフのマルチ解像度アイコンが自動生成されます。
  - **アイコンを差し替えたい場合**：独自の `.ico` ファイルを `packaging\ecosystem.ico` として上書き配置してからビルドしてください（既存ファイルがある場合は上書きされません）。
- 成功すると `dist\ECOSYSTEM\ECOSYSTEM.exe` と依存ファイル群が出力されます。
- ポータブル版として配布する場合は、`dist\ECOSYSTEM` フォルダごと ZIP に圧縮して渡してください（`ECOSYSTEM.exe` 単体だけでは動きません）。

---

## 3. インストーラー版（`ECOSYSTEM_Setup.exe`）の作成

ポータブル版のビルド完了後、Inno Setup で `packaging\ECOSYSTEM.iss` をコンパイルします。

- **コマンドライン（ISCC）を使う場合**：
  ```powershell
  & "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" packaging\ECOSYSTEM.iss
  ```
- **GUI（Inno Setup Compiler）を使う場合**：
  1. `packaging\ECOSYSTEM.iss` を Inno Setup Compiler で開く。
  2. メニューの `Build` → `Compile`（または `Ctrl + F9`）を実行する。

成功すると `dist\installer\ECOSYSTEM_Setup.exe` が生成されます。

### 管理者権限のない PC（学校の共有 PC など）向けにする場合
`packaging\ECOSYSTEM.iss` の `[Setup]` にある `PrivilegesRequired=admin` を以下のように変更して再コンパイルすると、UAC 確認なしでユーザー領域（`%LOCALAPPDATA%\Programs\ECOSYSTEM`）にインストールできます。

```ini
PrivilegesRequired=lowest
```

---

## 4. パッケージ版でのデータ保存先

`Program Files` などの書き込み保護フォルダにインストールしても動作するよう、`.exe` 版ではユーザーデータを以下の場所へ自動保存します（通常の `python main.py` 実行時は従来どおりプロジェクトフォルダ内に保存されます）。

- **セーブデータ・画面/配色設定**：`%LOCALAPPDATA%\ECOSYSTEM\saves\`
  - `savegame.pkl`（観察モードのセーブ）
  - `ui_settings.json`（配色・画面解像度・フルスクリーン設定）
- **年間観察レポート**：`%LOCALAPPDATA%\ECOSYSTEM\reports\`
- **結果グラフ PNG**：`ドキュメント\ECOSYSTEM\`（書き込み不可の場合は `%LOCALAPPDATA%\ECOSYSTEM\results\` へ自動フォールバック）

---

## 5. 別の Windows PC で初めて起動したときの SmartScreen 警告について

コード署名証明書を付与していない自作 `.exe` / インストーラーを別の PC で初めて実行すると、Windows Defender SmartScreen の青い画面で **「Windows によって PC が保護されました」** と表示される場合があります。

これはウイルスではなく「Microsoft に未登録の新しいアプリ」であることを示す警告です。以下の手順でそのまま実行できます。

1. 警告ダイアログ内の **「詳細情報」** をクリックする。
2. 下部に表示される **「実行」** ボタンをクリックする。

（※一度実行すると、同じ PC では次回以降この警告は表示されなくなります。）
