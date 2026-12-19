# DocuMind - lancement local (Windows + Docker Desktop)
# Double-cliquer sur Lancer-DocuMind.bat. Premiere fois : 5 a 15 min (construction des images).
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot
$PilotEmail = "yassine.elhif@zirconai.fr"
$PilotPassword = "password"   # LOCAL uniquement - changement impose a la premiere connexion

function Step($m) { Write-Host ""; Write-Host "==> $m" -ForegroundColor Cyan }
function Fail($m) { Write-Host ""; Write-Host "ERREUR : $m" -ForegroundColor Red; Read-Host "Appuyez sur Entree pour fermer"; exit 1 }

Step "Verification de Docker"
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
  Start-Process "https://www.docker.com/products/docker-desktop/"
  Fail "Docker Desktop n'est pas installe. Installez-le (page ouverte), redemarrez, puis relancez ce script."
}
docker info *> $null
if ($LASTEXITCODE -ne 0) {
  $dd = "$Env:ProgramFiles\Docker\Docker\Docker Desktop.exe"
  if (Test-Path $dd) { Write-Host "Demarrage de Docker Desktop..."; Start-Process $dd }
  for ($i = 0; $i -lt 60; $i++) { Start-Sleep 5; docker info *> $null; if ($LASTEXITCODE -eq 0) { break } }
  if ($LASTEXITCODE -ne 0) { Fail "Docker Desktop ne repond pas. Ouvrez-le, attendez 'Engine running', puis relancez." }
}

Step "Configuration (.env)"
if (-not (Test-Path ".env")) {
  $b = New-Object byte[] 32; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b)
  $secret = -join ($b | ForEach-Object { $_.ToString("x2") })
  $k = New-Object byte[] 32; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($k)
  $fernet = [Convert]::ToBase64String($k).Replace("+", "-").Replace("/", "_")
  @"
DOCUMIND_ENVIRONMENT=dev
DOCUMIND_SECRET_KEY=$secret
DOCUMIND_ENCRYPTION_KEY=$fernet
DOCUMIND_SECURE_COOKIES=false
DOCUMIND_STORAGE_PROVIDER=local
DOCUMIND_OCR_PROVIDER=tesseract
DOCUMIND_OCR_LANGUAGES=fra+eng
DOCUMIND_PUBLIC_APP_URL=http://localhost:8080
"@ | Set-Content -Path ".env" -Encoding ASCII
  Write-Host ".env cree avec des cles aleatoires."
} else { Write-Host ".env existant conserve." }

Step "Construction et demarrage (base, Redis, API, worker, interface)"
docker compose up -d --build
if ($LASTEXITCODE -ne 0) { Fail "docker compose a echoue (voir les messages ci-dessus)." }

Step "Attente de l'API"
$ok = $false
for ($i = 0; $i -lt 90; $i++) {
  try { $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 "http://localhost:8000/api/v1/health/live"; if ($r.StatusCode -eq 200) { $ok = $true; break } } catch {}
  Start-Sleep 2
}
if (-not $ok) { docker compose logs --tail 60 api; Fail "L'API ne demarre pas (journal ci-dessus)." }

Step "Compte Pilote $PilotEmail"
Get-Content -Raw "scripts\create_pilot.py" | docker compose exec -T -e PILOT_EMAIL=$PilotEmail -e PILOT_PASSWORD=$PilotPassword api python -
if ($LASTEXITCODE -ne 0) { Fail "Creation du compte Pilote impossible." }

Write-Host ""
Write-Host "DocuMind est lance : http://localhost:8080" -ForegroundColor Green
Write-Host "Connexion : $PilotEmail / $PilotPassword (nouveau mot de passe demande a la 1re connexion)"
Write-Host "Arreter : Arreter-DocuMind.bat   |   API : http://localhost:8000/docs"
Start-Process "http://localhost:8080"
Read-Host "Appuyez sur Entree pour fermer cette fenetre (DocuMind continue de tourner)"
