<#
    Puts a DLC Labeler shortcut on the desktop and in the Start menu, with
    the app's own icon, ready to pin to the taskbar.

    Double-click make_shortcut.bat in the folder above, or run:
      powershell -ExecutionPolicy Bypass -File scripts\make_shortcut.ps1

    run.bat also runs it on a first launch, so most people never see it.

    Four details are deliberate.

    The shortcut starts scripts\launch.vbs through wscript.exe, which runs
    launch.ps1 with no window: the server out of sight, and the app in a
    window of its own that stops it when closed (see launch.ps1).
    wscript.exe is a program, so the shortcut pins like any other --
    Windows will not offer "Pin to taskbar" on one that points straight at
    a script.

    It carries the app's AppUserModelID, the same one the launcher gives
    the app's window (see AppIdentity.cs). That is what makes the pinned
    icon and the open window one taskbar button, drawn with this icon,
    instead of a shortcut, a console and a browser window side by side.

    It is written three times: the desktop copy to double-click, the Start
    menu copy for Windows search, and one in the app folder beside
    run.bat, which is where somebody who unzipped it goes looking.

    And it clears the icon cache afterwards. Windows remembers the picture
    it drew for a file, not the file, so rewriting a shortcut whose icon
    has changed often changes nothing on screen -- which looks exactly
    like the script having failed. ie4uinit is the supported way to tell
    Explorer to forget.

    What this cannot do is pin anything: Windows removed the programmatic
    pin verb years ago, on purpose. So it says what to do by hand.
#>

$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $PSScriptRoot
$target = Join-Path $PSScriptRoot 'launch.vbs'
$icon = Join-Path $root 'icon.ico'
# The launcher gives the app's window the same one -- see launch.ps1.
$appId = 'Newboldd.DLCLabeler'

if (-not (Test-Path $target)) { throw "No launch.vbs in $PSScriptRoot -- re-download or re-pull the app." }
if (-not (Test-Path $icon)) { throw "No icon at $icon -- re-download or re-pull the app." }

Add-Type -Path (Join-Path $PSScriptRoot 'AppIdentity.cs')

$wscript = Join-Path $env:SystemRoot 'System32\wscript.exe'
$places = @(
    (Join-Path ([Environment]::GetFolderPath('Desktop')) 'DLC Labeler.lnk'),
    (Join-Path ([Environment]::GetFolderPath('Programs')) 'DLC Labeler.lnk'),
    (Join-Path $root 'DLC Labeler.lnk')
)

$shell = New-Object -ComObject WScript.Shell
foreach ($place in $places) {
    $dir = Split-Path -Parent $place
    if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
    $link = $shell.CreateShortcut($place)
    $link.TargetPath = $wscript
    $link.Arguments = '"' + $target + '"'
    $link.WorkingDirectory = $root
    $link.IconLocation = "$icon,0"
    $link.Description = 'DLC Labeler'
    $link.Save()
    # The ID goes on after Save: it is a shell property, not a shortcut
    # field, and saving again would drop it.
    [DlcLabeler.AppIdentity]::TagShortcut($place, $appId)
    Write-Host "Wrote $place"
}

& (Join-Path $env:SystemRoot 'System32\ie4uinit.exe') -show 2>$null

Write-Host ''
Write-Host 'To pin it: right-click the desktop shortcut and choose "Pin to taskbar".'
Write-Host 'If an older DLC Labeler is already pinned, unpin that one first --'
Write-Host 'a pinned copy is its own file and goes on starting what it always did.'
