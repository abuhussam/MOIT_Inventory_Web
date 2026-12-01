Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
baseDir = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = baseDir
sh.Run """" & baseDir & "\start_background_worker.bat""", 0, False
If WScript.Arguments.Count = 0 Then
  WScript.Sleep 2200
  sh.Run "http://localhost:8090", 1, False
End If
