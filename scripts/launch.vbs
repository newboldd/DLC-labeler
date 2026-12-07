' What the DLC Labeler shortcut points at. It only starts launch.ps1,
' which does the work, and does it with the window hidden from the first
' moment: a shortcut straight to powershell.exe flashes a console up
' before -WindowStyle Hidden takes effect, and that console is the very
' thing the shortcut is meant to have got rid of.
Set shell = CreateObject("WScript.Shell")
here = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
shell.Run "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File """ & here & "\launch.ps1""", 0, False
