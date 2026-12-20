Option Explicit
Dim fso, shell, home, venv, exe, launcher
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")

home = shell.ExpandEnvironmentStrings("%KIMI_VOICE_HOME%")
If home = "%KIMI_VOICE_HOME%" Or home = "" Then
    home = "D:\Kimi-Voice"
End If

venv = home & "\.venv\Scripts\pythonw.exe"
exe = home & "\KimiVoice.exe"

If fso.FileExists(venv) Then
    shell.CurrentDirectory = home
    shell.Run """" & venv & """ -m app.main", 0, False
ElseIf fso.FileExists(exe) Then
    shell.CurrentDirectory = home
    shell.Run """" & exe & """", 0, False
Else
    launcher = home & "\tools\start_overlay.vbs"
    If fso.FileExists(launcher) Then
        shell.Run "wscript.exe //B //Nologo """ & launcher & """", 0, False
    End If
End If
