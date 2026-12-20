$ErrorActionPreference = "Stop"

$Root = "C:\Users\ADEET\.gemini\antigravity\scratch\jarvis-ai-assistant"
$AlignedApk = Join-Path $Root "android\build_temp\aligned.apk"
$Keystore = Join-Path $Root "android\release.keystore"
$Alias = "adeetai"
$ExpectedShaColon = "E5:B7:4C:3C:EB:E9:35:68:4C:F1:7E:CC:04:36:5E:E0:84:AF:43:2F:F4:12:00:AD:88:44:CA:DC:15:2A:B4:E8"
$ExpectedShaHex = "e5b74c3cebe935684cf17ecc04365ee084af432ff41200ad8844cadc152ab4e8"
$DistApk = Join-Path $Root "dist\Adeet-AI-Android-v2.1.0.apk"
$DefaultApk = Join-Path $Root "dist\Adeet-AI-Android.apk"
$ApkSigner = "C:\Android\build-tools\34.0.0\apksigner.bat"
$Keytool = "C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot\bin\keytool.exe"
if (-not (Test-Path $Keytool)) {
    $Keytool = "C:\Program Files\Microsoft\jdk-17.0.21.102-hotspot\bin\keytool.exe"
}
$Adb = "C:\Users\ADEET\AppData\Local\Microsoft\WinGet\Packages\Google.PlatformTools_Microsoft.Winget.Source_8wekyb3d8bbwe\platform-tools\adb.exe"

function Invoke-ToolSafe {
    param(
        [Parameter(Mandatory=$true)][string]$FilePath,
        [Parameter(Mandatory=$true)][string[]]$Args
    )
    $outFile = [System.IO.Path]::GetTempFileName()
    $errFile = [System.IO.Path]::GetTempFileName()
    try {
        $argStr = ($Args | ForEach-Object {
            if ($_ -match '[\s"]') { '"' + ($_ -replace '"', '\"') + '"' } else { $_ }
        }) -join ' '
        $proc = Start-Process -FilePath $FilePath -ArgumentList $argStr -Wait -PassThru -NoNewWindow `
            -RedirectStandardOutput $outFile -RedirectStandardError $errFile
        $stdout = if (Test-Path $outFile) { [System.IO.File]::ReadAllText($outFile) } else { "" }
        $stderr = if (Test-Path $errFile) { [System.IO.File]::ReadAllText($errFile) } else { "" }
        return [PSCustomObject]@{
            ExitCode = [int]$proc.ExitCode
            StdOut   = $stdout
            StdErr   = $stderr
        }
    } finally {
        if (Test-Path $outFile) { Remove-Item -Force $outFile -ErrorAction SilentlyContinue }
        if (Test-Path $errFile) { Remove-Item -Force $errFile -ErrorAction SilentlyContinue }
    }
}

if (-not (Test-Path $AlignedApk)) {
    throw "Pre-sign APK missing at $AlignedApk. Run build_apk.py first."
}
if (-not (Test-Path $Keystore)) {
    throw "Release keystore missing at $Keystore."
}

$bstrStore = [IntPtr]::Zero
$bstrKey = [IntPtr]::Zero
$secStore = Read-Host "Enter release.keystore password (input hidden)" -AsSecureString
$secKey = Read-Host "Enter key password for alias '$Alias' (press Enter if same as keystore)" -AsSecureString

try {
    $bstrStore = [System.Runtime.InteropServices.Marshal]::SecureStringToBSTR($secStore)
    $bstrKey = [System.Runtime.InteropServices.Marshal]::SecureStringToBSTR($secKey)
    $storePlain = [System.Runtime.InteropServices.Marshal]::PtrToStringAuto($bstrStore)
    $keyPlain = [System.Runtime.InteropServices.Marshal]::PtrToStringAuto($bstrKey)
    if ([string]::IsNullOrEmpty($storePlain)) {
        throw "Empty keystore password; aborting."
    }
    if ([string]::IsNullOrEmpty($keyPlain)) {
        $keyPlain = $storePlain
    }

    $env:ADEET_KEYSTORE_PASS = $storePlain
    $env:ADEET_KEY_PASS = $keyPlain

    $ktRes = Invoke-ToolSafe -FilePath $Keytool -Args @(
        "-list", "-v", "-keystore", $Keystore, "-alias", $Alias, "-storepass:env", "ADEET_KEYSTORE_PASS"
    )
    if ($ktRes.ExitCode -ne 0) {
        throw "Keystore verification failed (ExitCode=$($ktRes.ExitCode)). Check password/alias and try again."
    }
    if (($ktRes.StdOut + "`n" + $ktRes.StdErr).ToUpper() -notlike "*$ExpectedShaColon*") {
        throw "Keystore certificate SHA-256 fingerprint mismatch! Expected $ExpectedShaColon. Aborting."
    }

    $signRes = Invoke-ToolSafe -FilePath $ApkSigner -Args @(
        "sign",
        "--ks", $Keystore,
        "--ks-pass", "env:ADEET_KEYSTORE_PASS",
        "--key-pass", "env:ADEET_KEY_PASS",
        "--ks-key-alias", $Alias,
        "--min-sdk-version", "24",
        "--v1-signing-enabled", "true",
        "--v2-signing-enabled", "true",
        "--v3-signing-enabled", "true",
        "--out", $DistApk,
        $AlignedApk
    )
    if ($signRes.ExitCode -ne 0) {
        throw "apksigner sign failed (ExitCode=$($signRes.ExitCode)):`n$($signRes.StdErr)"
    }

    Copy-Item -Force $DistApk $DefaultApk

    $verRes = Invoke-ToolSafe -FilePath $ApkSigner -Args @("verify", "--verbose", "--print-certs", $DistApk)
    if ($verRes.ExitCode -ne 0) {
        throw "APK signature verification failed (ExitCode=$($verRes.ExitCode)):`n$($verRes.StdErr)`n$($verRes.StdOut)"
    }
    if ($verRes.StdOut.ToLower() -notlike "*$ExpectedShaHex*") {
        throw "Verified APK certificate SHA-256 does not match $ExpectedShaHex. Aborting installation."
    }
    Write-Host "Verified signed release APK ($ExpectedShaHex): $DistApk"

    $srvRes = Invoke-ToolSafe -FilePath $Adb -Args @("start-server")
    if ($srvRes.ExitCode -ne 0) {
        throw "adb start-server failed (ExitCode=$($srvRes.ExitCode))"
    }
    $devRes = Invoke-ToolSafe -FilePath $Adb -Args @("devices", "-l")
    if ($devRes.ExitCode -ne 0 -or ($devRes.StdOut -notmatch "f60c4cef\s+device")) {
        throw "Target device f60c4cef not ready via ADB:`n$($devRes.StdOut)`n$($devRes.StdErr)"
    }

    $null = Invoke-ToolSafe -FilePath $Adb -Args @("-s", "f60c4cef", "logcat", "-c")

    $instRes = Invoke-ToolSafe -FilePath $Adb -Args @("-s", "f60c4cef", "install", "-r", $DistApk)
    if ($instRes.ExitCode -ne 0 -or ($instRes.StdOut + $instRes.StdErr) -notmatch "Success") {
        throw "adb install -r failed (ExitCode=$($instRes.ExitCode)):`n$($instRes.StdOut)`n$($instRes.StdErr)"
    }
    Write-Host ($instRes.StdOut.Trim())

    $monkRes = Invoke-ToolSafe -FilePath $Adb -Args @("-s", "f60c4cef", "shell", "monkey", "-p", "com.adeet.ai", "-c", "android.intent.category.LAUNCHER", "1")
    if ($monkRes.ExitCode -ne 0) {
        Write-Warning "Launcher trigger returned ExitCode=$($monkRes.ExitCode)"
    }
    Start-Sleep -Seconds 3

    $pkgRes = Invoke-ToolSafe -FilePath $Adb -Args @("-s", "f60c4cef", "shell", "dumpsys", "package", "com.adeet.ai")
    $pkgLines = ($pkgRes.StdOut -split "`r?`n") | Where-Object { $_ -match "Package \[|versionCode=|versionName=|lastUpdateTime=|firstInstallTime=" }
    $pkgLines | ForEach-Object { Write-Host $_ }
    if (($pkgRes.StdOut -notmatch "versionCode=33\b") -or ($pkgRes.StdOut -notmatch "versionName=2\.1\.0\b")) {
        throw "Post-install verification failed: expected versionCode=33 and versionName=2.1.0."
    }

    $logRes = Invoke-ToolSafe -FilePath $Adb -Args @("-s", "f60c4cef", "logcat", "-d", "-s", "AndroidRuntime:E", "chromium:W", "AdeetAI:D")
    if ($logRes.StdOut) {
        Write-Host "--- Filtered Logcat ---"
        Write-Host $logRes.StdOut
    }
    Write-Host "SUCCESS: Adeet AI v2.1.0 (versionCode 33) verified, installed in-place on RMX5101, and launched."
} finally {
    $env:ADEET_KEYSTORE_PASS = $null
    $env:ADEET_KEY_PASS = $null
    $storePlain = $null
    $keyPlain = $null
    if ($bstrStore -ne [IntPtr]::Zero) { [System.Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstrStore) }
    if ($bstrKey -ne [IntPtr]::Zero) { [System.Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstrKey) }
}
