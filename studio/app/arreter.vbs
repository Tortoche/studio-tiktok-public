' The "Arreter Studio TikTok" shortcut (and the uninstaller, with /silencieux): stops only the node and python processes
' started from this copy of the studio, with what they started. ASCII only, like lancer.vbs.
Option Explicit
Dim sh, fso, app, p, arretes, donnees, marque

Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
app = fso.GetParentFolderName(fso.GetParentFolderName(fso.GetParentFolderName(WScript.ScriptFullName)))

donnees = sh.ExpandEnvironmentStrings("%LOCALAPPDATA%") & "\StudioTikTok"
marque = app & "\dossier-donnees.txt"
If fso.FileExists(marque) Then
  With CreateObject("ADODB.Stream")
    .Charset = "utf-8"
    .Open
    .LoadFromFile marque
    donnees = Trim(Replace(Replace(.ReadText, vbCr, ""), vbLf, ""))
    .Close
  End With
End If
' tells lancer.vbs this stop is wanted
If fso.FolderExists(donnees & "\journaux") Then fso.CreateTextFile(donnees & "\journaux\arret.txt", True).Close

arretes = 0
For Each p In GetObject("winmgmts:\\.\root\cimv2").ExecQuery("SELECT ProcessId, CommandLine FROM Win32_Process WHERE Name='node.exe' OR Name='python.exe'")
  If Not IsNull(p.CommandLine) Then
    If InStr(1, Replace(p.CommandLine, "/", "\"), app & "\", vbTextCompare) > 0 Then
      ' a child may already be gone with its parent's tree
      If sh.Run("taskkill /PID " & p.ProcessId & " /T /F", 0, True) = 0 Then arretes = arretes + 1
    End If
  End If
Next

If WScript.Arguments.Count = 0 Then
  If arretes > 0 Then
    MsgBox "Le Studio TikTok est arr" & ChrW(234) & "t" & ChrW(233) & ".", vbInformation, "Studio TikTok"
  Else
    MsgBox "Le Studio TikTok n'" & ChrW(233) & "tait pas lanc" & ChrW(233) & ".", vbInformation, "Studio TikTok"
  End If
End If
