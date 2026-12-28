param([string]$Root="D:\Codex\Finora\v2\windows")
$ErrorActionPreference="Stop"
$PSNativeCommandUseErrorActionPreference=$true
New-Item -ItemType Directory -Force $Root | Out-Null
$env:TEMP=$Root
$env:TMP=$Root
$env:PYINSTALLER_CONFIG_DIR="$Root\cache"
python -B -m PyInstaller --noconfirm --onedir --exclude-module openpyxl --exclude-module numpy --exclude-module pandas --name FinoraSync --distpath "$Root\dist" --specpath $Root --workpath "$Root\work" "$PSScriptRoot\skills\finora\scripts\sync_pc.py"
