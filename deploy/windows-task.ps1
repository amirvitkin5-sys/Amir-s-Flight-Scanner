# Windows Task Scheduler — ריצה מתוזמנת ב-08:30 ו-18:30 (שעון המחשב).
# הרצה ב-PowerShell מתוך תיקיית הפרויקט:  powershell -ExecutionPolicy Bypass -File deploy\windows-task.ps1
$dir = (Resolve-Path "$PSScriptRoot\..").Path
$py = Join-Path $dir ".venv\Scripts\python.exe"
$action = New-ScheduledTaskAction -Execute $py -Argument "-m app.cli run-scheduled" -WorkingDirectory $dir
$triggers = @((New-ScheduledTaskTrigger -Daily -At 08:30), (New-ScheduledTaskTrigger -Daily -At 18:30))
Register-ScheduledTask -TaskName "FlightTracker" -Action $action -Trigger $triggers -Description "Flight deals check" -Force
