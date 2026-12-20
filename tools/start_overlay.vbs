Option Explicit
Dim fso, shell, root, pythonw
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
root = fso.GetParentFolderName(fso.GetParentFolderName(WScript.ScriptFullName))
pythonw = root & "\.venv\Scripts\pythonw.exe"
If Not fso.FileExists(pythonw) Then WScript.Quit 1
shell.CurrentDirectory = root
shell.Run """" & pythonw & """ -m app.main", 0, False
