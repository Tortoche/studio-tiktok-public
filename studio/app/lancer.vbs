' The "Studio TikTok" shortcut: runs lancer.mjs with no console window and shows its error, if any.
' ASCII only (VBScript reads this file as ANSI): {e} is an e acute.
Option Explicit
Dim sh, fso, ici, journaux, chemin, cle, dossier, node, code, texte

Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
ici = fso.GetParentFolderName(WScript.ScriptFullName)
journaux = sh.ExpandEnvironmentStrings("%LOCALAPPDATA%") & "\StudioTikTok\journaux"

' PATH from the registry: just after the installation, Explorer still has the old one
chemin = sh.ExpandEnvironmentStrings("%PATH%")
On Error Resume Next
For Each cle In Array("HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Environment\Path", "HKCU\Environment\Path")
  chemin = chemin & ";" & sh.ExpandEnvironmentStrings(sh.RegRead(cle))
Next
On Error GoTo 0
sh.Environment("PROCESS")("PATH") = chemin

node = ""
For Each dossier In Split(sh.ExpandEnvironmentStrings("%ProgramFiles%") & "\nodejs;" & chemin, ";")
  If node = "" And dossier <> "" Then
    If fso.FileExists(fso.BuildPath(dossier, "node.exe")) Then node = fso.BuildPath(dossier, "node.exe")
  End If
Next
If node = "" Then Erreur "Node.js est introuvable. Menu D{e}marrer : Studio TikTok - compl{e}ter l'installation." & _
  vbCrLf & vbCrLf & "Journal : " & journaux & "\installation.log"

' the data folder may not be the default one: node tells where it wrote its error
Dim marque, donnees
donnees = journaux
marque = fso.GetParentFolderName(fso.GetParentFolderName(ici)) & "\dossier-donnees.txt"
If fso.FileExists(marque) Then
  With CreateObject("ADODB.Stream")
    .Charset = "utf-8"
    .Open
    .LoadFromFile marque
    donnees = Trim(Replace(Replace(.ReadText, vbCr, ""), vbLf, "")) & "\journaux"
    .Close
  End With
End If
Effacer donnees & "\erreur.txt"
Effacer donnees & "\arret.txt"

code = sh.Run("""" & node & """ """ & ici & "\lancer.mjs""", 0, True)

' arret.txt: stopped on purpose by arreter.vbs
If code <> 0 And Not fso.FileExists(donnees & "\arret.txt") Then
  If fso.FileExists(donnees & "\erreur.txt") Then
    texte = fso.OpenTextFile(donnees & "\erreur.txt", 1, False, -1).ReadAll
  Else
    texte = "Le Studio TikTok s'est arr{e}t{e} (code " & code & ")." & vbCrLf & vbCrLf & "Journal : " & donnees & "\studio.log"
  End If
  Erreur texte
End If

Sub Effacer(f)
  If fso.FileExists(f) Then fso.DeleteFile f
End Sub

Sub Erreur(message)
  MsgBox Replace(Replace(message, "arr{e}t{e}", "arr" & ChrW(234) & "t" & ChrW(233)), "{e}", ChrW(233)), vbExclamation, "Studio TikTok"
  WScript.Quit 1
End Sub
