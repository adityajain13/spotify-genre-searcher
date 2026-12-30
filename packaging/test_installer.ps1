# End-to-end checks for the compiled installer. Run on Windows from the repo root:
#   pwsh -File packaging/test_installer.ps1
# Exits 1 on the first failed check. Screenshot problems are warnings only.
param(
    [string]$InstallerPath = (Join-Path $PSScriptRoot '..\dist-installer\SpotifyGenreSearcher-Setup.exe'),
    [string]$ScreenshotDir = (Join-Path $PSScriptRoot '..\screenshots')
)

$ErrorActionPreference = 'Stop'

$AppName = 'Spotify Genre Searcher'
$AppExeName = "$AppName.exe"
$AppProcessName = $AppName
$ClientId = '0123456789abcdef0123456789abcdef'
$AppDir = Join-Path $env:LOCALAPPDATA "Programs\$AppName"
$AppExe = Join-Path $AppDir $AppExeName
$Uninstaller = Join-Path $AppDir 'unins000.exe'
$DataDir = Join-Path $env:LOCALAPPDATA 'SpotifyGenreSearcher'
$SettingsIni = Join-Path $DataDir 'settings.ini'
$AppLog = Join-Path $DataDir 'app.log'
$RunKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
$RunValueName = 'SpotifyGenreSearcher'
$StartMenuLink = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\$AppName.lnk"

function Step([string]$Text) { Write-Host "==> $Text" }

function Fail([string]$Message) {
    Write-Host "FAIL: $Message"
    exit 1
}

function Get-RunValue {
    $item = Get-ItemProperty -Path $RunKey -Name $RunValueName -ErrorAction SilentlyContinue
    if ($null -eq $item) { return $null }
    return $item.$RunValueName
}

function Get-AppProcesses {
    return Get-Process -Name $AppProcessName -ErrorAction SilentlyContinue
}

function Wait-Until([scriptblock]$Condition, [int]$Seconds, [string]$What) {
    $deadline = (Get-Date).AddSeconds($Seconds)
    while (-not (& $Condition)) {
        if ((Get-Date) -gt $deadline) { Fail "timed out after $Seconds s waiting for $What" }
        Start-Sleep -Milliseconds 500
    }
}

function Find-WindowProcess([string]$TitlePart, [int]$Seconds) {
    $deadline = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $deadline) {
        $found = Get-Process | Where-Object { $_.MainWindowTitle -like "*$TitlePart*" } | Select-Object -First 1
        if ($found) { return $found }
        Start-Sleep -Milliseconds 500
    }
    return $null
}

function Save-Screenshot([string]$FileName) {
    try {
        Add-Type -AssemblyName System.Drawing
        Add-Type -AssemblyName System.Windows.Forms
        New-Item -ItemType Directory -Force -Path $ScreenshotDir | Out-Null
        $bounds = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
        $bitmap = New-Object System.Drawing.Bitmap $bounds.Width, $bounds.Height
        try {
            $graphics = [System.Drawing.Graphics]::FromImage($bitmap)
            try {
                $graphics.CopyFromScreen($bounds.X, $bounds.Y, 0, 0, $bounds.Size)
            } finally {
                $graphics.Dispose()
            }
            $bitmap.Save((Join-Path $ScreenshotDir $FileName), [System.Drawing.Imaging.ImageFormat]::Png)
        } finally {
            $bitmap.Dispose()
        }
        Write-Host "saved screenshots\$FileName"
    } catch {
        Write-Warning "screenshot $FileName failed: $_"
    }
}

function Stop-ProcessTree($Process) {
    if ($Process -and -not $Process.HasExited) {
        try { & taskkill.exe /PID $Process.Id /T /F | Out-Null } catch { Write-Warning "taskkill failed: $_" }
    }
}

# a. Wizard screenshots. The wizard is driven with Enter; each page is captured before moving on.
function Save-WizardScreenshots {
    $setup = $null
    try {
        $shell = New-Object -ComObject WScript.Shell
        $setup = Start-Process -FilePath $InstallerPath -ArgumentList "/CLIENTID=$ClientId" -PassThru
        $window = Find-WindowProcess "$AppName Setup" 60
        if (-not $window) { throw 'the wizard window did not appear' }
        Start-Sleep -Seconds 2
        $pages = @('welcome', 'client-id', 'tasks', 'ready')
        for ($i = 0; $i -lt $pages.Count; $i++) {
            $null = $shell.AppActivate("$AppName Setup")
            Start-Sleep -Milliseconds 800
            Save-Screenshot ('{0:D2}-{1}.png' -f ($i + 1), $pages[$i])
            if ($i -lt $pages.Count - 1) {
                $shell.SendKeys('{ENTER}')
                Start-Sleep -Seconds 2
            }
        }
    } catch {
        Write-Warning "wizard screenshots skipped: $_"
    } finally {
        Stop-ProcessTree $setup
        Get-Process | Where-Object { $_.MainWindowTitle -like "*$AppName Setup*" } |
            Stop-Process -Force -ErrorAction SilentlyContinue
    }
}

if (-not (Test-Path $InstallerPath)) { Fail "installer not found: $InstallerPath" }
$InstallerPath = (Resolve-Path $InstallerPath).Path

Step 'a. Wizard screenshots (warnings only)'
Save-WizardScreenshots

Step 'b. Silent install with a Client ID'
$install = Start-Process -FilePath $InstallerPath -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', "/CLIENTID=$ClientId" -Wait -PassThru
if ($install.ExitCode -ne 0) { Fail "silent install exited with $($install.ExitCode)" }
if (-not (Test-Path $AppExe)) { Fail "app exe missing after install: $AppExe" }
if (-not (Test-Path $SettingsIni)) { Fail "settings.ini missing after install: $SettingsIni" }
$ini = Get-Content -Raw -Encoding UTF8 $SettingsIni
if ($ini -notmatch "client_id\s*=\s*$ClientId") { Fail 'settings.ini does not contain the Client ID' }
if ($null -eq (Get-RunValue)) { Fail 'Start with Windows value is missing from the Run key' }
if (-not (Test-Path $StartMenuLink)) { Fail "Start menu shortcut missing: $StartMenuLink" }
Write-Host 'ok: installed, settings.ini has the Client ID, Run value and Start menu shortcut exist'

Step 'c. Smoke test of the installed build'
$smokeLog = Join-Path $env:TEMP 'spotify-genre-smoke.log'
Remove-Item $smokeLog -ErrorAction SilentlyContinue
$smoke = Start-Process -FilePath $AppExe -ArgumentList '--smoke-test', "`"$smokeLog`"" -Wait -PassThru
if (Test-Path $smokeLog) { Get-Content $smokeLog | ForEach-Object { Write-Host $_ } } else { Write-Host '(no smoke log written)' }
if ($smoke.ExitCode -ne 0) { Fail "smoke test exited with $($smoke.ExitCode)" }
if (-not (Test-Path $smokeLog) -or -not (Select-String -Path $smokeLog -Pattern 'all Windows smoke checks passed' -Quiet)) {
    Fail 'smoke log does not report success'
}

Step 'd. Run the installed app for 12 seconds'
$app = Start-Process -FilePath $AppExe -PassThru
Start-Sleep -Seconds 12
$app.Refresh()
if ($app.HasExited) { Fail "app exited with code $($app.ExitCode) within 12 seconds" }
if (-not (Test-Path $AppLog)) { Fail "app log not written: $AppLog" }
Write-Host "---- $AppLog ----"
Get-Content $AppLog | ForEach-Object { Write-Host $_ }
Write-Host '----'
if (Select-String -Path $AppLog -Pattern 'ERROR|Traceback' -Quiet) { Fail 'app log contains ERROR or Traceback' }

Step 'e. Upgrade silently while the app is running; the Client ID must survive'
$upgrade = Start-Process -FilePath $InstallerPath -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART' -Wait -PassThru
if ($upgrade.ExitCode -ne 0) { Fail "upgrade exited with $($upgrade.ExitCode)" }
$ini = Get-Content -Raw -Encoding UTF8 $SettingsIni
if ($ini -notmatch "client_id\s*=\s*$ClientId") { Fail 'upgrade lost the Client ID' }
if ($null -eq (Get-RunValue)) { Fail 'upgrade removed the Start with Windows value' }
if (Get-AppProcesses) { Fail 'the running app was not closed before the upgrade' }
Write-Host 'ok: upgrade kept the Client ID and closed the app'

Step 'f. Uninstall: cancel the confirm dialog, then uninstall silently'
Start-Process -FilePath $AppExe | Out-Null
Start-Sleep -Seconds 5
$interactive = Start-Process -FilePath $Uninstaller -PassThru
$shell = New-Object -ComObject WScript.Shell
try {
    $confirm = Find-WindowProcess "$AppName Uninstall" 30
    if ($confirm) {
        Start-Sleep -Seconds 1
        Save-Screenshot 'uninstall-confirm.png'
    } else {
        Write-Warning 'uninstall confirm window not found by title; no screenshot taken'
    }
    # Focus the dialog by title, or by the uninstaller's process id, so ESC never reaches another window.
    $focused = $shell.AppActivate("$AppName Uninstall") -or $shell.AppActivate($interactive.Id)
    if (-not $focused) { Fail 'could not focus the uninstall confirm dialog' }
    Start-Sleep -Milliseconds 500
    $shell.SendKeys('{ESC}')  # ESC answers No on the confirm dialog
    if (-not $interactive.WaitForExit(15000)) { Fail 'the uninstaller did not close after the dialog was cancelled' }
} finally {
    Stop-ProcessTree $interactive
}
if (-not (Test-Path $AppExe)) { Fail 'cancelling the uninstall removed the app' }

$silent = Start-Process -FilePath $Uninstaller -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES' -Wait -PassThru
if ($silent.ExitCode -ne 0) { Fail "silent uninstall exited with $($silent.ExitCode)" }
Wait-Until { -not (Test-Path $AppDir) } 30 'the app folder to be removed'
if ($null -ne (Get-RunValue)) { Fail 'Start with Windows value still present after uninstall' }
if (Test-Path $StartMenuLink) { Fail 'Start menu shortcut still present after uninstall' }
Wait-Until { -not (Get-AppProcesses) } 10 'the app process to exit'
if (-not (Test-Path $SettingsIni)) { Fail 'uninstall without /PURGE removed settings.ini' }
Write-Host 'ok: uninstall removed the app, Run value, shortcut and process; settings.ini kept'

Step 'f2. Reinstall, then uninstall with /PURGE'
$reinstall = Start-Process -FilePath $InstallerPath -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART' -Wait -PassThru
if ($reinstall.ExitCode -ne 0) { Fail "reinstall exited with $($reinstall.ExitCode)" }
$purge = Start-Process -FilePath $Uninstaller -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/PURGE' -Wait -PassThru
if ($purge.ExitCode -ne 0) { Fail "purge uninstall exited with $($purge.ExitCode)" }
Wait-Until { -not (Test-Path $AppDir) } 30 'the app folder to be removed (purge)'
if (Test-Path $DataDir) { Fail "/PURGE left the settings folder behind: $DataDir" }
Write-Host 'ok: /PURGE removed the settings folder'

Write-Host 'All installer checks passed.'
exit 0
