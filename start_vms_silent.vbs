Set WshShell = CreateObject("WScript.Shell")
WshShell.CurrentDirectory = "D:\Backup\VMS"
WshShell.Run """D:\Backup\VMS\start_vms.bat""", 0, False
