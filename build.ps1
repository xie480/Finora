param([string]$Sdk="E:\AndroidSDK",[string]$Root="D:\Codex\Finora")
$ErrorActionPreference="Stop"
$PSNativeCommandUseErrorActionPreference=$true
$tools=Join-Path $Sdk "build-tools\36.1.0"
$android=Join-Path $Sdk "platforms\android-35\android.jar"
$out=Join-Path $Root ([guid]::NewGuid().ToString())
New-Item -ItemType Directory "$out\classes","$out\dex" | Out-Null
$env:TEMP=$out
$env:TMP=$out
$env:JAVA_TOOL_OPTIONS="-Djava.io.tmpdir=$out -Duser.home=$out"
$files=(Get-ChildItem "$PSScriptRoot\android\*.java").FullName
javac -encoding UTF-8 --release 11 -classpath $android -d "$out\classes" $files
jar cf "$out\app.jar" -C "$out\classes" .
& "$tools\d8.bat" --min-api 27 --lib $android --output "$out\dex" "$out\app.jar"
& "$tools\aapt2.exe" compile --dir "$PSScriptRoot\android\res" -o "$out\resources.zip"
& "$tools\aapt2.exe" link -I $android --manifest "$PSScriptRoot\android\AndroidManifest.xml" -R "$out\resources.zip" --auto-add-overlay -o "$out\base.apk"
jar uf "$out\base.apk" -C "$out\dex" classes.dex
& "$tools\zipalign.exe" 4 "$out\base.apk" "$out\aligned.apk"
$key="$Root\debug.jks"
if (!(Test-Path $key)) {
    keytool -genkeypair -alias androiddebugkey -keystore $key -storepass android -keypass android -dname "CN=Android Debug" -keyalg RSA -validity 3650
}
& "$tools\apksigner.bat" sign --ks $key --ks-pass pass:android --out "$out\Finora.apk" "$out\aligned.apk"
& "$tools\apksigner.bat" verify --verbose "$out\Finora.apk"
& "$tools\aapt.exe" dump permissions "$out\Finora.apk"
Get-Item "$out\Finora.apk" | Select-Object FullName,Length
