<#
    What the taskbar shortcut runs (through launch.vbs, so nothing flashes
    up first): DLC Labeler as one app, in one window, under one taskbar
    button with the app's own icon.

    It starts the server out of sight -- run.bat --background, with what it
    says written to %LOCALAPPDATA%\DLCLabeler\launch.log -- waits for it to
    answer, and opens the app in a window of its own. The window is given
    the app's AppUserModelID, the same one make_shortcut.ps1 stamps on the
    shortcut (see AppIdentity.cs), which is what puts it under the pinned
    button instead of under the browser's. Closing the window stops the
    server: it is the app, and there is no console to close any more.

    A console does come up when there is something to read:

      * the first run, which installs Python and the packages and takes
        minutes -- shown as it happens, since that is a long time to look
        at nothing;
      * a server that stopped, or never answered.

    Clicking the icon again while the app is open opens another window on
    the same server.

    The window is Edge's (or Chrome's) in app mode, run with a profile of
    its own in %LOCALAPPDATA%\DLCLabeler\browser. Its own browser process
    is what lets this tell the app's window from every other browser
    window, and lets closing it close everything that went with it.

    Movement Tracker defaults to the same port and serves a similar API,
    so "something answered" is never enough here: every check asks /__app,
    which only this app has.
#>

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$root = Split-Path -Parent $PSScriptRoot
$appId = 'Newboldd.DLCLabeler'
# Overridable, for running a second copy beside one that is open -- which
# is how this gets tested without closing the app somebody is using.
# run.bat reads the same DLC_PORT, since it inherits this environment.
$port = if ($env:DLC_PORT) { $env:DLC_PORT } else { '8080' }
$env:DLC_PORT = $port
$url = "http://localhost:$port"
# The page's own title, and so the window's: see static/*.html.
$title = 'DLC Labeler'
$icon = Join-Path $root 'icon.ico'
$relaunch = '"' + (Join-Path $env:SystemRoot 'System32\wscript.exe') + '" "' + (Join-Path $PSScriptRoot 'launch.vbs') + '"'
$state = if ($env:DLC_STATE) { $env:DLC_STATE } else { Join-Path $env:LOCALAPPDATA 'DLCLabeler' }
$log = Join-Path $state 'launch.log'
$profileDir = Join-Path $state 'browser'
New-Item -ItemType Directory -Force -Path $state | Out-Null

Add-Type -Path (Join-Path $PSScriptRoot 'AppIdentity.cs')

# Whether this app's server is the one answering -- asked of a route only
# it has, so Movement Tracker on the same port doesn't count.
function Test-Server {
    try {
        $r = Invoke-WebRequest -Uri "$url/__app" -UseBasicParsing -TimeoutSec 2
        ($r.StatusCode -eq 200) -and ($r.Content -match 'dlc-labeler')
    } catch {
        $false
    }
}

# A console with something worth reading in it: what went wrong, and the
# log of the run it went wrong in.
function Show-Problem([string]$headline) {
    $q = { param($s) $s.Replace("'", "''") }
    $command = @(
        "`$Host.UI.RawUI.WindowTitle = 'DLC Labeler - needs a look'",
        "Write-Host '$(& $q $headline)' -ForegroundColor Yellow",
        "Write-Host ''",
        "if (Test-Path -LiteralPath '$(& $q $log)') { Get-Content -LiteralPath '$(& $q $log)' }",
        "Write-Host ''",
        "Write-Host 'This is $(& $q $log). Close this window when you have read it.'"
    ) -join '; '
    Start-Process -FilePath 'powershell.exe' -ArgumentList '-NoProfile', '-NoExit', '-Command', $command | Out-Null
}

# The processes of the app's own browser: the ones started with its
# profile.
function Get-AppBrowser {
    @(Get-CimInstance Win32_Process -Filter "Name = 'msedge.exe' OR Name = 'chrome.exe'" |
        Where-Object { $_.CommandLine -and $_.CommandLine.Contains($profileDir) })
}

# Give every app window the app's identity, where it hasn't got it --
# a new window, or one the browser has since given its own back.
function Set-WindowIdentity {
    $owners = [int[]]@(Get-AppBrowser | ForEach-Object { [int]$_.ProcessId })
    $windows = [DlcLabeler.AppIdentity]::FindWindows($title, $owners)
    foreach ($w in $windows) {
        if ([DlcLabeler.AppIdentity]::WindowId($w) -ne $appId) {
            try {
                [DlcLabeler.AppIdentity]::TagWindow($w, $appId, $relaunch, 'DLC Labeler', "$icon,0")
            } catch {
                # A window that closed between being found and being tagged.
            }
        }
    }
    return $windows.Length
}

$browser = @(
    (Join-Path ${env:ProgramFiles(x86)} 'Microsoft\Edge\Application\msedge.exe'),
    (Join-Path $env:ProgramFiles 'Microsoft\Edge\Application\msedge.exe'),
    (Join-Path $env:ProgramFiles 'Google\Chrome\Application\chrome.exe'),
    (Join-Path ${env:ProgramFiles(x86)} 'Google\Chrome\Application\chrome.exe'),
    (Join-Path $env:LOCALAPPDATA 'Google\Chrome\Application\chrome.exe')
) | Where-Object { $_ -and (Test-Path -LiteralPath $_) } | Select-Object -First 1

if (-not $browser) {
    # Nothing that has an app mode: run.bat as it always was, console and
    # default browser and all.
    Start-Process -FilePath $env:ComSpec -ArgumentList '/c', ('"' + (Join-Path $root 'run.bat') + '"') -WorkingDirectory $root | Out-Null
    exit 0
}

# --- The server ------------------------------------------------------------

$server = $null
if (-not (Test-Server)) {
    $firstRun = -not (Test-Path -LiteralPath (Join-Path $root '.venv')) -and
                -not (Test-Path -LiteralPath (Join-Path $env:LOCALAPPDATA 'DLCLabeler\python'))
    if (Test-Path -LiteralPath $log) { Copy-Item -LiteralPath $log -Destination "$log.previous" -Force }
    $bat = Join-Path $root 'run.bat'
    if ($firstRun) {
        # Shown, not logged: minutes of installing deserve to be watched,
        # and a prompt in the middle of them has to be answerable.
        Remove-Item -LiteralPath $log -ErrorAction SilentlyContinue
        $server = Start-Process -FilePath $env:ComSpec -ArgumentList '/c', ('""' + $bat + '" --background"') -WorkingDirectory $root -PassThru
    } else {
        $server = Start-Process -FilePath $env:ComSpec -ArgumentList '/s', '/c', ('""' + $bat + '" --background > "' + $log + '" 2>&1"') -WorkingDirectory $root -WindowStyle Hidden -PassThru
    }

    $limit = if ($firstRun) { 1800 } else { 300 }
    $began = Get-Date
    while (-not (Test-Server)) {
        if ($server.HasExited) {
            Show-Problem 'DLC Labeler stopped before it started. What it said is below.'
            exit 1
        }
        if (((Get-Date) - $began).TotalSeconds -gt $limit) {
            & taskkill.exe /T /F /PID $server.Id | Out-Null
            Show-Problem "DLC Labeler didn't start within $([int]($limit / 60)) minutes, so it was stopped. What it said is below."
            exit 1
        }
        Start-Sleep -Milliseconds 500
    }

    # run.bat moves off a busy port -- Movement Tracker holds this one
    # often enough -- and says where it went. The window has to follow it.
    $said = if (Test-Path -LiteralPath $log) { Get-Content -LiteralPath $log -Raw } else { '' }
    if ($said -match '\[dlc\] port (\d+)') {
        $moved = $Matches[1]
        if ($moved -ne $port) {
            $port = $moved
            $url = "http://localhost:$port"
        }
    }
}

# --- The window ------------------------------------------------------------

Start-Process -FilePath $browser -ArgumentList "--app=$url", ('--user-data-dir="' + $profileDir + '"'), '--no-first-run', '--no-default-browser-check' | Out-Null

if (-not $server) {
    # Somebody else's server -- an earlier click, or run.bat run by hand.
    # Tag the new window and leave the rest to whoever started it.
    for ($i = 0; $i -lt 60; $i++) {
        Start-Sleep -Milliseconds 500
        if ((Set-WindowIdentity) -gt 0) { Start-Sleep -Seconds 2; [void](Set-WindowIdentity); break }
    }
    exit 0
}

# Watch the windows for as long as there are any: tagging each one as it
# appears, and stopping the server once the last has been closed for a
# few seconds -- long enough that the page reloading after an update, and
# its title going blank for a moment, isn't mistaken for the app closing.
$seen = $false
$goneSince = $null
$opened = Get-Date
while ($true) {
    Start-Sleep -Milliseconds 700
    $count = Set-WindowIdentity
    if ($count -gt 0) {
        $seen = $true
        $goneSince = $null
    } elseif (-not $seen) {
        if (((Get-Date) - $opened).TotalSeconds -gt 90) {
            Show-Problem "DLC Labeler's server is running, but its window never opened. Open $url in a browser to use it, or close this and click the icon again."
            break
        }
    } else {
        if (-not $goneSince) { $goneSince = Get-Date }
        elseif (((Get-Date) - $goneSince).TotalSeconds -gt 8) { break }
    }
    if ($server.HasExited) {
        Show-Problem 'The DLC Labeler server stopped while the app was open. What it said is below.'
        break
    }
}

if (-not $server.HasExited) { & taskkill.exe /T /F /PID $server.Id | Out-Null }
# And the browser that held the window, which would otherwise go on
# running in the background with nothing to show.
Get-AppBrowser | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
