Option Explicit

Dim fso, shell, base, hiddenLauncher, launchCommand
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")

base = fso.GetParentFolderName(WScript.ScriptFullName)
hiddenLauncher = base & "\FrostlineHidden.cmd"

If Not fso.FileExists(base & "\.venv\Scripts\pythonw.exe") Then
    MsgBox "Frostline cannot find its prepared Python environment (.venv)." & vbCrLf & _
           "Please recreate it from requirements.txt and try again.", 16, "Frostline"
    WScript.Quit 1
End If

If Not fso.FileExists(base & "\main.py") Then
    MsgBox "Frostline cannot find main.py.", 16, "Frostline"
    WScript.Quit 1
End If

If Not fso.FileExists(hiddenLauncher) Then
    MsgBox "Frostline cannot find FrostlineHidden.cmd.", 16, "Frostline"
    WScript.Quit 1
End If

' Run through cmd.exe so Windows does not show an "Open File - Security
' Warning" for pythonw.exe on machines that mark the Python runtime as
' downloaded. The cmd window itself stays hidden.
launchCommand = "cmd.exe /c """ & hiddenLauncher & """"
shell.CurrentDirectory = base
shell.Run launchCommand, 0, False
