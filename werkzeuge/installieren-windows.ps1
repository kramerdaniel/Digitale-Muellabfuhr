# Digitale Muellabfuhr (frueher Mailsammler) unter Windows einrichten (keine Administratorrechte noetig).
# Legt Verknuepfungen im Startmenue und auf dem Desktop an. Das Programm bleibt in seinem Ordner.
param([switch]$Entfernen)
$ErrorActionPreference = 'Stop'
$dir     = Split-Path -Parent $PSScriptRoot
$starter = Join-Path $dir 'Mailsammler starten.pyw'
$icon    = Join-Path $dir 'symbol\mailsammler.ico'
# Name mit Umlaut ueber Zeichencode, damit die Datei reines ASCII bleibt (Windows PowerShell 5.1)
$appName = 'Digitale M' + [char]0x00FC + 'llabfuhr'
$progDir = [Environment]::GetFolderPath('Programs')
$deskDir = [Environment]::GetFolderPath('Desktop')
$links   = @((Join-Path $progDir "$appName.lnk"), (Join-Path $deskDir "$appName.lnk"))
$oldLinks = @((Join-Path $progDir 'Mailsammler.lnk'), (Join-Path $deskDir 'Mailsammler.lnk'))
$startup = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\Startup'
$auto    = Join-Path $startup "$appName.cmd"
$oldAuto = Join-Path $startup 'Mailsammler.cmd'

if ($Entfernen) {
    foreach ($l in $links + $oldLinks) { if (Test-Path -LiteralPath $l) { Remove-Item -LiteralPath $l -Confirm:$false; "Entfernt: $l" } }
    foreach ($a in $auto, $oldAuto) { if (Test-Path -LiteralPath $a) { Remove-Item -LiteralPath $a -Confirm:$false; "Autostart entfernt: $a" } }
    'Daten (daten\) und Ablage (ablage\) im Programmordner wurden nicht angetastet.'
    return
}

# Python suchen (ab 3.10); den Platzhalter aus dem Microsoft Store auslassen
function Find-Python {
    # Mitgeliefertes Python (Windows-Paket mit eingebettetem Python) hat Vorrang
    $own = Join-Path $dir 'python\python.exe'
    if (Test-Path -LiteralPath $own) { return $own }
    $cands = @()
    if (Get-Command py -ErrorAction SilentlyContinue) {
        try { $cands += (& py -3 -c 'import sys; print(sys.executable)' 2>$null) } catch {}
    }
    foreach ($n in 'pythonw', 'python') {
        Get-Command $n -All -ErrorAction SilentlyContinue | ForEach-Object { $cands += $_.Source }
    }
    foreach ($c in $cands) {
        if (-not $c -or $c -match 'WindowsApps') { continue }
        $exe = Join-Path (Split-Path $c) 'python.exe'
        if (-not (Test-Path $exe)) { continue }
        & $exe -c 'import sys; sys.exit(sys.version_info < (3, 10))'
        if ($LASTEXITCODE -eq 0) { return $exe }
    }
    return $null
}

$py = Find-Python
if (-not $py) {
    Write-Host 'Python 3.10 oder neuer wurde nicht gefunden.' -ForegroundColor Red
    Write-Host 'Bitte Python von https://www.python.org/downloads/windows/ installieren (Haken bei "Add python.exe to PATH") und danach erneut starten.'
    exit 1
}
$pyw = Join-Path (Split-Path $py) 'pythonw.exe'
if (-not (Test-Path $pyw)) { $pyw = $py }

$shell = New-Object -ComObject WScript.Shell
foreach ($l in $links) {
    $s = $shell.CreateShortcut($l)
    $s.TargetPath       = $pyw
    $s.Arguments        = '"' + $starter + '"'
    $s.WorkingDirectory = $dir
    $s.IconLocation     = "$icon,0"
    $s.Description      = "$appName - alle Postfaecher in einem Posteingang"
    $s.Save()
    "Verknuepfung angelegt: $l"
}
# Alte Verknuepfungen aus der Zeit als 'Mailsammler' entfernen
foreach ($l in $oldLinks) { if (Test-Path -LiteralPath $l) { Remove-Item -LiteralPath $l -Confirm:$false; "Alte Verknuepfung entfernt: $l" } }
# Vorhandenen Autostart auf den neuen Namen umstellen (Inhalt bleibt gueltig)
if (Test-Path -LiteralPath $oldAuto) {
    if (Test-Path -LiteralPath $auto) { Remove-Item -LiteralPath $oldAuto -Confirm:$false }
    else { Move-Item -LiteralPath $oldAuto -Destination $auto }
    "Autostart umgestellt: $auto"
}
"Python: $pyw"
"Fertig. $appName ueber das Startmenue oder den Desktop starten."
