# Installe le Studio TikTok sur ce PC Windows (lancé par Installer.cmd). Sûr à relancer : ce qui est déjà là est gardé.
# Installe avec winget ce qui manque (Git, Node, Python, puis FFmpeg et Blender par le moteur), les dépendances,
# le moteur 3D et ses correctifs, les banques gratuites, crée keys.env (vide) et un raccourci « Studio TikTok » sur le bureau.
$ErrorActionPreference = 'Stop'
$Repo = Resolve-Path (Join-Path $PSScriptRoot '..\..')
Set-Location $Repo

function Step($t) { Write-Host "`n== $t" -ForegroundColor Cyan }
function Has($cmd) { [bool](Get-Command $cmd -ErrorAction SilentlyContinue) }
function Refresh-Path { $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User') }
function Winget($id, $what) {
  if (-not (Has winget)) { throw "winget est absent : installe « App Installer » depuis le Microsoft Store, puis relance." }
  Write-Host "Installation de $what ($id)..."
  winget install -e --id $id --accept-source-agreements --accept-package-agreements --silent
  Refresh-Path
}

Write-Host "Studio TikTok : installation dans $Repo"
Write-Host "Ce qui manque sera installé (Git, Node.js, Python, pnpm, Claude Code, FFmpeg, Blender) : plusieurs Go, 10 à 30 min."
$go = Read-Host "Continuer ? (o/n)"
if ($go -notmatch '^[oOyY]') { exit 1 }

Step 'Outils de base'
if (-not (Has git)) { Winget 'Git.Git' 'Git' } else { Write-Host 'Git : OK' }
$nodeOk = (Has node) -and ([int]((node --version).TrimStart('v').Split('.')[0]) -ge 22)
if (-not $nodeOk) { Winget 'OpenJS.NodeJS.LTS' 'Node.js' } else { Write-Host 'Node : OK' }
if (-not (Has python)) { Winget 'Python.Python.3.12' 'Python' } else { Write-Host 'Python : OK' }
if (-not (Has pnpm)) { npm install -g pnpm; Refresh-Path } else { Write-Host 'pnpm : OK' }
if (-not (Has claude)) { npm install -g @anthropic-ai/claude-code; Refresh-Path } else { Write-Host 'Claude Code : OK' }

Step 'Studio, moteur 3D, banques gratuites'
pnpm setup
if ($LASTEXITCODE -ne 0) { throw "pnpm setup a échoué (code $LASTEXITCODE)." }

Step 'Raccourci sur le bureau'
$lnk = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Studio TikTok.lnk'
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
$s.TargetPath = Join-Path $Repo 'Studio TikTok.cmd'
$s.WorkingDirectory = "$Repo"
$s.Save()
Write-Host "Raccourci : $lnk"

Write-Host "`nC'est installé. Double-clique « Studio TikTok » sur le bureau, puis va dans Connexions pour connecter Claude." -ForegroundColor Green
