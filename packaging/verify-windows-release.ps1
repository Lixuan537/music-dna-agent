param(
    [Parameter(Mandatory = $true)]
    [string]$InstallerPath
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$ExpectedName = "Music-DNA-Agent-v0.3.0-beta.1-windows-x64.exe"
$ExpectedVersion = "0.3.0"
$ResolvedInstaller = (Resolve-Path $InstallerPath).Path
if ([System.IO.Path]::GetFileName($ResolvedInstaller) -ne $ExpectedName) {
    throw "Unexpected Windows installer filename."
}
$InstallerVersion = (Get-Item $ResolvedInstaller).VersionInfo.ProductVersion
if (-not $InstallerVersion -or -not $InstallerVersion.StartsWith($ExpectedVersion)) {
    throw "Unexpected Windows installer version."
}

$InstallRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("music-dna-agent-verify-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $InstallRoot | Out-Null
try {
    $Arguments = @(
        "/VERYSILENT",
        "/SUPPRESSMSGBOXES",
        "/NORESTART",
        "/NOICONS",
        "/DIR=$InstallRoot"
    )
    $Process = Start-Process -FilePath $ResolvedInstaller -ArgumentList $Arguments -Wait -PassThru
    if ($Process.ExitCode -ne 0) {
        throw "Windows installer returned exit code $($Process.ExitCode)."
    }

    $AppExecutable = Join-Path $InstallRoot "Music DNA Agent.exe"
    $ResourceRoot = Join-Path $InstallRoot "_internal"
    $FFmpeg = Join-Path $ResourceRoot "resources\ffmpeg\ffmpeg.exe"
    $Manifest = Join-Path $ResourceRoot "resources\ffmpeg\manifest.json"
    foreach ($Required in @($AppExecutable, $FFmpeg, $Manifest)) {
        if (-not (Test-Path -Path $Required -PathType Leaf)) {
            throw "Installed Release file is missing: $Required"
        }
    }

    python packaging/verify_release_config.py $ResourceRoot `
        --expected-url "https://api.musicdnaai.com"
    if ($LASTEXITCODE -ne 0) { throw "Production release config verification failed." }

    python packaging/ffmpeg/verify_binary.py $FFmpeg `
        --manifest $Manifest --platform windows --architecture x86_64
    if ($LASTEXITCODE -ne 0) { throw "Bundled Windows FFmpeg verification failed." }
}
finally {
    $Uninstaller = Join-Path $InstallRoot "unins000.exe"
    if (Test-Path $Uninstaller) {
        Start-Process -FilePath $Uninstaller `
            -ArgumentList @("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART") `
            -Wait | Out-Null
    }
    if (Test-Path $InstallRoot) {
        Remove-Item -Recurse -Force $InstallRoot
    }
}

Write-Output "Verified Windows installer: $ResolvedInstaller"
