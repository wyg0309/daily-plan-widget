' Daily Plan desktop widget - launcher (no console window)
' Keeps the widget on the Windows desktop; data lives in %APPDATA%\DailyPlan\plan.json

Option Explicit

Dim fso, sh, base, target, candidates, i, cmd, rc, launched
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")

base = fso.GetParentFolderName(WScript.ScriptFullName)
target = fso.BuildPath(base, "daily_plan.pyw")

If Not fso.FileExists(target) Then
    MsgBox "daily_plan.pyw was not found next to this launcher.", 16, "Daily Plan"
    WScript.Quit 1
End If

Dim list(4)
list(0) = sh.ExpandEnvironmentStrings("%LOCALAPPDATA%") & "\Programs\Python\Python312\pythonw.exe"
list(1) = sh.ExpandEnvironmentStrings("%LOCALAPPDATA%") & "\Programs\Python\Python313\pythonw.exe"
list(2) = sh.ExpandEnvironmentStrings("%LOCALAPPDATA%") & "\Programs\Python\Python311\pythonw.exe"
list(3) = "pyw.exe"
list(4) = sh.ExpandEnvironmentStrings("%USERPROFILE%") & "\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\pythonw.exe"

launched = False
For i = 0 To UBound(list)
    If Not launched Then
        rc = -1
        On Error Resume Next
        Err.Clear
        rc = sh.Run("""" & list(i) & """ -c ""import tkinter""", 0, True)
        If Err.Number <> 0 Then rc = -1
        Err.Clear
        On Error GoTo 0

        If rc = 0 Then
            On Error Resume Next
            Err.Clear
            sh.Run """" & list(i) & """ """ & target & """", 0, False
            If Err.Number = 0 Then launched = True
            Err.Clear
            On Error GoTo 0
        End If
    End If
Next

If Not launched Then
    MsgBox "No Python with tkinter was found on this computer." & vbCrLf & vbCrLf & _
           "Install Python 3 from python.org (tick 'Add python.exe to PATH')," & vbCrLf & _
           "then run this launcher again.", 16, "Daily Plan"
    WScript.Quit 1
End If
