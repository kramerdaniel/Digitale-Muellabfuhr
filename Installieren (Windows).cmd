@echo off
rem Digitale Muellabfuhr unter Windows einrichten: Verknuepfungen im Startmenue und auf dem Desktop.
rem Entfernen:  "Installieren (Windows).cmd" -Entfernen
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0werkzeuge\installieren-windows.ps1" %*
pause
