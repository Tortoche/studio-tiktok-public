# Installe le Studio TikTok sur ce PC Windows (Installer.cmd, StudioTikTok-Setup.exe et la page Connexions).
# Sûr à relancer : ce qui est déjà là est gardé ; un composant qui échoue n'arrête pas les autres.
# La liste des composants est studio/setup/composants.json ; rien d'autre ne peut être installé.
#   install.ps1                         demande confirmation, puis installe l'obligatoire et l'optionnel léger
#   install.ps1 -Oui -Optionnels a,b    obligatoire + ces optionnels (l'installateur)
#   install.ps1 -Oui -Composants a      seulement ceux-là (bouton Installer ; -Forcer : mise à jour)
#   install.ps1 -Etat [-Maj]            état en JSON, sans rien changer (-Maj : cherche les mises à jour)
param([switch]$Oui, [switch]$Etat, [switch]$Maj, [switch]$Forcer, [switch]$Pause, [switch]$Raccourci,
  [string]$Composants = '', [string]$Optionnels = '')
# StudioTikTok-Setup.exe is 32-bit, so is the PowerShell it starts: there $env:ProgramFiles is "(x86)" and Blender is not found
if (-not [Environment]::Is64BitProcess -and [Environment]::Is64BitOperatingSystem) {
  $suite = @(foreach ($p in $PSBoundParameters.GetEnumerator()) {
    if ($p.Value -is [switch]) { if ($p.Value) { "-$($p.Key)" } } elseif ($p.Value) { "-$($p.Key)"; $p.Value }
  })
  & "$env:SystemRoot\Sysnative\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File $PSCommandPath @suite
  exit $LASTEXITCODE
}
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$Repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
Set-Location $Repo
$Liste = Get-Content (Join-Path $PSScriptRoot 'composants.json') -Raw -Encoding UTF8 | ConvertFrom-Json

function Has($cmd) { [bool](Get-Command $cmd -ErrorAction SilentlyContinue) }
# keeps what this process added to PATH, adds what an installer just wrote; never the engine's venv (server jobs prepend it)
function Refresh-Path {
  $all = @($env:Path, [Environment]::GetEnvironmentVariable('Path', 'Machine'), [Environment]::GetEnvironmentVariable('Path', 'User')) -join ';'
  $env:Path = ($all -split ';' | Where-Object { $_ -and $_ -notlike '*\.venv\*' } | Select-Object -Unique) -join ';'
}
# the Microsoft Store leaves a "python" that only opens the Store: it must answer
function PythonOk { try { (Has python) -and ((& python --version 2>$null) -match 'Python 3\.(1[1-9]|[2-9]\d)') } catch { $false } }

function Dossiers {
  if (PythonOk) {
    $d = @{}
    & python (Join-Path $Repo 'studio\pipeline\paths.py') | ForEach-Object { $k, $v = $_ -split '\s+', 2; $d[$k] = $v }
    return $d
  }
  $marque = Join-Path $Repo 'dossier-donnees.txt'
  $data = if ($env:STUDIO_DATA) { $env:STUDIO_DATA } elseif (Test-Path $marque) { (Get-Content $marque -Raw -Encoding UTF8).Trim() } else { Join-Path $env:LOCALAPPDATA 'StudioTikTok' }
  @{ DATA = $data; TS = (Join-Path $data 'town-story-engine'); ASSETS = (Join-Path $data 'assets-libres') }
}
function VenvPy { Join-Path (Dossiers).TS '.venv\Scripts\python.exe' }

function Installe($c) {
  switch ($c.id) {
    'vcredist' { return (Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64' -ErrorAction SilentlyContinue).Installed -eq 1 }
    'git' { return Has git }
    'node' { return (Has node) -and ([int]((node --version).TrimStart('v').Split('.')[0]) -ge 22) }
    'python' { return PythonOk }
    'ffmpeg' { return (Has ffmpeg) -and (Has ffprobe) }
    'blender' {
      return [bool](Get-ChildItem "$env:ProgramFiles\Blender Foundation\Blender *\blender.exe" -ErrorAction SilentlyContinue |
        Where-Object { $_.Directory.Name -match '(\d+\.\d+)' -and [version]$Matches[1] -ge [version]'5.1' }) -or (Has blender)
    }
    'pnpm' { return Has pnpm }
    'claude' { return Has claude }
    'openfilm' { return Test-Path (Join-Path $Repo 'openfilm\node_modules\.modules.yaml') }
    'chromium' { return [bool](Get-ChildItem "$env:LOCALAPPDATA\ms-playwright\chromium_headless_shell-*" -ErrorAction SilentlyContinue) }
    'moteur' {
      if (-not ((PythonOk) -and (Has git) -and (Test-Path (VenvPy)))) { return $false }
      $faits = @(& python (Join-Path $Repo 'engine\patching.py'))
      return -not (Get-ChildItem (Join-Path $Repo 'engine\patches') | Where-Object { $faits -notcontains $_.Name })
    }
    'banques' { return Test-Path (Join-Path (Dossiers).ASSETS 'catalogue.json') }
    'rhubarb' { return (Has rhubarb) -or [bool](Get-ChildItem (Join-Path (Dossiers).DATA 'outils\Rhubarb*\rhubarb.exe') -ErrorAction SilentlyContinue) }
    'ssh' { return Has ssh }
    'kokoro' { return Test-Path (Join-Path (Dossiers).TS '.venv\Lib\site-packages\kokoro_onnx') }
    default { return Test-Path (Join-Path (Dossiers).TS ".venv\Lib\site-packages\$($c.module)") }
  }
}

function Verifie($what) { if ($LASTEXITCODE -ne 0) { throw "$what a échoué (code $LASTEXITCODE)." } }
# PowerShell 5.1 leaves a program's own output out of the journal unless it goes through the pipeline
function Journalise([scriptblock]$commande) { $ErrorActionPreference = 'Continue'; & $commande 2>&1 | ForEach-Object { "$_" } | Out-Host }

function Installer1($c, [bool]$deja) {
  switch ($c.type) {
    'winget' {
      if (-not (Has winget)) { throw "winget est absent : installe « App Installer » depuis le Microsoft Store, puis relance." }
      $verbe = if ($deja) { 'upgrade' } else { 'install' }
      winget $verbe -e --id $c.paquet --accept-source-agreements --accept-package-agreements --silent
      # already there with nothing newer (0x8A15002B, 0x8A150061) is not a failure; Installe is checked after
      if (@(-1978335189, -1978335135) -notcontains $LASTEXITCODE) { Verifie "winget $verbe" }
    }
    'npm' { Journalise { npm install -g "$($c.paquet)@latest" }; Verifie 'npm' }
    'pip' {
      if (-not (Test-Path (VenvPy))) { throw "le moteur 3D n'est pas installé (composant « moteur »)." }
      Journalise { & (VenvPy) -m pip install -U $c.paquet }; Verifie 'pip'
    }
    default {
      switch ($c.id) {
        'openfilm' {
          Journalise { pnpm --dir openfilm install }
          # a locked file (antivirus, indexer) makes pnpm stop halfway: the second run finishes from its store
          foreach ($attente in 10, 30) { if ($LASTEXITCODE -ne 0) { Write-Host 'Nouvel essai...'; Start-Sleep $attente; Journalise { pnpm --dir openfilm install } } }
          Verifie 'pnpm install'
        }
        'chromium' { Journalise { pnpm --dir openfilm --filter openfilm exec playwright-core install chromium-headless-shell }; Verifie 'playwright' }
        'moteur' { Journalise { python engine/setup.py --fix }; Verifie 'engine/setup.py' }
        'banques' { python studio/assets/fetch_polyhaven.py; Verifie 'fetch_polyhaven.py' }
        'kokoro' {
          Push-Location (Dossiers).TS
          try { & (VenvPy) setup_check.py --kokoro; Verifie 'setup_check.py' } finally { Pop-Location }
        }
        'rhubarb' {
          # official release, fixed version and address
          $v = '1.14.0'
          $outils = Join-Path (Dossiers).DATA 'outils'
          $zip = Join-Path $env:TEMP "rhubarb-$v.zip"
          New-Item -ItemType Directory -Force $outils | Out-Null
          [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
          $ProgressPreference = 'SilentlyContinue'
          Invoke-WebRequest "https://github.com/DanielSWolf/rhubarb-lip-sync/releases/download/v$v/Rhubarb-Lip-Sync-$v-Windows.zip" -OutFile $zip -UseBasicParsing
          # Windows' own tar, not Expand-Archive: that one fails here when PowerShell 7 module paths are inherited
          New-Item -ItemType Directory -Force $outils | Out-Null
          & "$env:SystemRoot\System32\tar.exe" -xf $zip -C $outils
          if ($LASTEXITCODE -ne 0) { throw "extraction de Rhubarb échouée (code $LASTEXITCODE)" }
          Remove-Item $zip
        }
      }
    }
  }
  Refresh-Path
}

# one listing per source, only when asked: they need the network
function Nouveautes {
  $ErrorActionPreference = 'Continue'  # PowerShell 5.1 would stop on a warning pip or npm writes to stderr
  $n = @{}
  if (Has winget) {
    foreach ($c in $Liste | Where-Object type -eq 'winget') {
      $o = winget list -e --id $c.paquet --upgrade-available --accept-source-agreements 2>$null
      if ($LASTEXITCODE -eq 0 -and ($o -join "`n") -like "*$($c.paquet)*") { $n[$c.id] = $true }
    }
  }
  if (Has npm) {
    $o = (npm outdated -g --json 2>$null) -join "`n"
    if ($o) { $j = $o | ConvertFrom-Json; foreach ($c in $Liste | Where-Object type -eq 'npm') { if ($j.PSObject.Properties[$c.paquet]) { $n[$c.id] = $true } } }
  }
  if (Test-Path (VenvPy)) {
    $vieux = @((& (VenvPy) -m pip list --outdated --format=json 2>$null) -join '' | ConvertFrom-Json | ForEach-Object { $_.name })
    foreach ($c in $Liste | Where-Object type -eq 'pip') { if ($vieux -contains $c.paquet) { $n[$c.id] = $true } }
  }
  $n
}

Refresh-Path
if ($Etat) {
  $neuf = if ($Maj) { Nouveautes } else { @{} }
  $etats = @($Liste | ForEach-Object {
    $ok = try { [bool](Installe $_) } catch { $false }
    [pscustomobject]@{ id = $_.id; nom = $_.nom; niveau = $_.niveau; installe = $ok; maj = [bool]$neuf[$_.id] }
  })
  ConvertTo-Json -InputObject $etats -Compress
  exit 0
}

$demandes = @($Composants -split ',' | Where-Object { $_ })
$plus = @($Optionnels -split ',' | Where-Object { $_ })
$inconnus = @($demandes + $plus | Where-Object { $Liste.id -notcontains $_ })
if ($inconnus) { Write-Host "Composant inconnu : $($inconnus -join ', ')"; exit 2 }

if (-not $Oui) {
  Write-Host "Studio TikTok : installation dans $Repo"
  Write-Host "Ce qui manque sera installé (Git, Node.js, Python, FFmpeg, Blender, Claude Code...) : plusieurs Go, 10 à 30 min."
  if ((Read-Host "Continuer ? (o/n)") -notmatch '^[oOyY]') { exit 1 }
  $plus = @($Liste | Where-Object niveau -eq 'leger' | ForEach-Object id)
  $Raccourci = $true
}
$choix = if ($demandes) { $Liste | Where-Object { $demandes -contains $_.id } }
  else { $Liste | Where-Object { $_.niveau -eq 'obligatoire' -or $plus -contains $_.id } }

$journaux = Join-Path (Dossiers).DATA 'journaux'
New-Item -ItemType Directory -Force $journaux | Out-Null
$journal = Join-Path $journaux 'installation.log'
try { Start-Transcript -Path $journal -Append | Out-Null } catch { }

$bilan = @(); $echecs = 0; $i = 0
foreach ($c in $choix) {
  $i++
  Write-Host "`n== [$i/$(@($choix).Count)] $($c.nom)" -ForegroundColor Cyan
  try {
    $deja = [bool](Installe $c)
    if ($deja -and -not $Forcer) { $bilan += "Déjà là     $($c.nom)"; Write-Host 'Déjà là.'; continue }
    Installer1 $c $deja
    if (-not (Installe $c)) { throw "installé mais introuvable : ferme cette fenêtre puis relance." }
    $bilan += "Installé    $($c.nom)"
  } catch {
    $echecs++
    $bilan += "ÉCHEC       $($c.nom) : $($_.Exception.Message)"
    Write-Host "Échec : $($_.Exception.Message)" -ForegroundColor Red
  }
}

if ($Raccourci) {
  $lnk = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Studio TikTok.lnk'
  $s = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
  $s.TargetPath = Join-Path $env:SystemRoot 'System32\wscript.exe'
  $s.Arguments = '"' + (Join-Path $Repo 'studio\app\lancer.vbs') + '"'
  $s.IconLocation = Join-Path $Repo 'studio\app\public\icon.ico'
  $s.WorkingDirectory = $Repo
  $s.Save()
}

if (-not $demandes -and (Has node)) { Write-Host "`n== Vérification (pnpm doctor)" -ForegroundColor Cyan; node studio/setup/doctor.mjs }

$fin = if ($echecs) { "$echecs composant(s) en échec. Relance l'installation : ce qui est déjà là est gardé." }
  else { "C'est installé. Lance « Studio TikTok », puis va dans Connexions pour connecter Claude." }
$resume = @($bilan) + '' + $fin + "Journal : $journal"
Set-Content (Join-Path $journaux 'resume.txt') $resume -Encoding UTF8
Write-Host "`n== Bilan" -ForegroundColor Cyan
$resume | ForEach-Object { Write-Host $_ }
try { Stop-Transcript | Out-Null } catch { }
if ($Pause) { Read-Host "`nEntrée pour fermer" | Out-Null }
exit $(if ($echecs) { 1 } else { 0 })
