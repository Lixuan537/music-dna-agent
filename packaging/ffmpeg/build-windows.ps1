$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

if (-not $IsWindows -or $env:PROCESSOR_ARCHITECTURE -ne "AMD64") {
    throw "Windows Release FFmpeg requires a native Windows x64 runner."
}
if ($env:MSYSTEM -ne "MINGW64") {
    throw "Run this build through the pinned MSYS2 MINGW64 CI environment."
}

$RepositoryRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$BashScript = Join-Path $RepositoryRoot "packaging\ffmpeg\build-windows-msys2.sh"
bash $BashScript
if ($LASTEXITCODE -ne 0) {
    throw "MSYS2 FFmpeg build failed."
}

$Binary = Join-Path $RepositoryRoot "resources\ffmpeg\windows-x64\ffmpeg.exe"
$Manifest = Join-Path $RepositoryRoot "resources\ffmpeg\windows-x64\manifest.json"
python (Join-Path $RepositoryRoot "packaging\ffmpeg\verify_binary.py") `
    $Binary --manifest $Manifest --platform windows --architecture x86_64 --record-build
if ($LASTEXITCODE -ne 0) {
    throw "Windows FFmpeg verification failed."
}
