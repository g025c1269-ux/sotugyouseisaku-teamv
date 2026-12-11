<#
.SYNOPSIS
    ECOSYSTEM ポータブル版 (dist\ECOSYSTEM\ECOSYSTEM.exe) を PyInstaller でビルドするスクリプト。
.DESCRIPTION
    packaging\ecosystem.ico が存在しない場合は自動生成し、
    packaging\ECOSYSTEM.spec を使って --onedir + --windowed 構成をビルドします。
#>
Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$IconPath    = Join-Path $PSScriptRoot "ecosystem.ico"
$SpecPath    = Join-Path $PSScriptRoot "ECOSYSTEM.spec"
$MakeIcon    = Join-Path $PSScriptRoot "make_icon.py"
$ExePath     = Join-Path $ProjectRoot "dist\ECOSYSTEM\ECOSYSTEM.exe"

Push-Location $ProjectRoot
try {
    Write-Host "==> Python / PyInstaller 環境を確認しています..." -ForegroundColor Cyan
    python -m PyInstaller --version | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller が見つかりません。'pip install pyinstaller' でインストールしてください。"
    }

    if (-not (Test-Path $IconPath)) {
        Write-Host "==> アイコンを生成しています: $IconPath" -ForegroundColor Cyan
        python $MakeIcon --output $IconPath
        if ($LASTEXITCODE -ne 0) {
            throw "アイコンの生成に失敗しました。Pillow ('pip install pillow') が導入されているか確認してください。"
        }
    } else {
        Write-Host "==> 既存のアイコンを使用します: $IconPath" -ForegroundColor Gray
    }

    Write-Host "==> PyInstaller でビルドを実行しています..." -ForegroundColor Cyan
    python -m PyInstaller --noconfirm --clean --distpath dist --workpath build $SpecPath
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller ビルドに失敗しました (終了コード: $LASTEXITCODE)。"
    }

    if (-not (Test-Path $ExePath)) {
        throw "出力ファイルが見つかりません: $ExePath"
    }

    Write-Host ""
    Write-Host "ビルド完了: $ExePath" -ForegroundColor Green
    Write-Host "  - ポータブル版配布: dist\ECOSYSTEM フォルダごと ZIP に圧縮して配布できます。"
    Write-Host "  - インストーラー作成: Inno Setup で packaging\ECOSYSTEM.iss をコンパイルしてください。"
}
finally {
    Pop-Location
}
