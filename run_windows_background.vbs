' LUMINA Silent Background Launcher for Windows
' Launches tray_app or standalone LUMINA.exe completely detached from terminal/IDE

Set WshShell = CreateObject("WScript.Shell")
Set FSO = CreateObject("Scripting.FileSystemObject")
ScriptDir = FSO.GetParentFolderName(WScript.ScriptFullName)
WshShell.CurrentDirectory = ScriptDir

ExePath = ScriptDir & "\dist\LUMINA\LUMINA.exe"
DotVenvPythonw = ScriptDir & "\.venv\Scripts\pythonw.exe"
VenvPythonw = ScriptDir & "\venv\Scripts\pythonw.exe"
TrayScript = ScriptDir & "\tray_app.py"

' True when any source file is newer than the built executable.
Function ExeIsStale()
    Dim ExeTime, File
    ExeTime = FSO.GetFile(ExePath).DateLastModified
    ExeIsStale = FSO.GetFile(TrayScript).DateLastModified > ExeTime _
        Or FSO.GetFile(ScriptDir & "\app.py").DateLastModified > ExeTime
    For Each File In FSO.GetFolder(ScriptDir & "\engine").Files
        If File.DateLastModified > ExeTime Then ExeIsStale = True
    Next
End Function

HasVenv = FSO.FileExists(DotVenvPythonw) Or FSO.FileExists(VenvPythonw)
UseExe = FSO.FileExists(ExePath)
If UseExe Then
    If ExeIsStale() Then
        If HasVenv Then
            UseExe = False      ' run the newer source instead of the old build
        Else
            WshShell.Popup "dist\LUMINA\LUMINA.exe is older than the source. " & _
                "Run scripts\build_windows.bat to rebuild it.", 8, "LUMINA", 48
        End If
    End If
End If

If UseExe Then
    WshShell.Run """" & ExePath & """", 0, False
ElseIf FSO.FileExists(DotVenvPythonw) Then
    WshShell.Run """" & DotVenvPythonw & """ """ & TrayScript & """", 0, False
ElseIf FSO.FileExists(VenvPythonw) Then
    WshShell.Run """" & VenvPythonw & """ """ & TrayScript & """", 0, False
Else
    WshShell.Run "pythonw.exe """ & TrayScript & """", 0, False
End If
