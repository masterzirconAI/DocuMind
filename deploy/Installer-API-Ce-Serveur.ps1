# Doctasens AI - installe l'API de production sur CE serveur Windows (dans WSL Ubuntu-24.04, avec Docker)
# et l'expose sur Internet en HTTPS (ports 80 et 443). A lancer en administrateur via Installer-API-Ce-Serveur.bat.
# Relancer le meme fichier pour mettre a jour. Aucun secret n'est affiche.
$ErrorActionPreference = "Stop"
$distro = "Ubuntu-24.04"
$root = Split-Path -Parent $PSScriptRoot
$envFile = Join-Path $root "deploy\.env.prod"
function Step($t) { Write-Host "`n==> $t" -ForegroundColor Cyan }

if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
  Write-Host "Lancez Installer-API-Ce-Serveur.bat (il demande les droits administrateur)." -ForegroundColor Red; Read-Host "Entree"; exit 1 }
if (-not (Test-Path $envFile)) { Write-Host "deploy\.env.prod introuvable." -ForegroundColor Red; Read-Host "Entree"; exit 1 }
$apiDomain = (Select-String -Path $envFile -Pattern '^API_DOMAIN=(.+)$').Matches.Groups[1].Value
if (-not $apiDomain) { Write-Host "API_DOMAIN manquant dans deploy\.env.prod." -ForegroundColor Red; Read-Host "Entree"; exit 1 }

Step "Ports 80 et 443 deja utilises ?"
$busy = Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Where-Object { $_.LocalPort -in 80,443 -and $_.LocalAddress -ne "127.0.0.1" -and $_.LocalAddress -ne "::1" }
foreach ($b in $busy) { $p = Get-Process -Id $b.OwningProcess -ErrorAction SilentlyContinue
  if ($p.ProcessName -ne "svchost" -or (netsh interface portproxy show v4tov4 | Select-String ":$($b.LocalPort)") -eq $null) {
    Write-Host ("Port {0} utilise par {1} ({2}) : arretez ce service (IIS ?) puis relancez." -f $b.LocalPort, $p.ProcessName, $b.LocalAddress) -ForegroundColor Yellow } }

Step "Installation dans WSL ($distro) : Docker, code, demarrage"
$wslEnv = "/mnt/" + $envFile.Substring(0,1).ToLower() + ($envFile.Substring(2) -replace '\\','/')
wsl -d $distro -u root -- bash -c "cp '$wslEnv' /tmp/documind.env.prod && curl -fsSL https://raw.githubusercontent.com/masterzirconAI/DocuMind/main/deploy/install-ovh.sh -o /tmp/install-ovh.sh && bash /tmp/install-ovh.sh /tmp/documind.env.prod"
if ($LASTEXITCODE -ne 0) { Write-Host "L'installation dans WSL a echoue (voir ci-dessus)." -ForegroundColor Red; Read-Host "Entree"; exit 1 }

Step "Pare-feu Windows : ports 80 et 443 entrants"
foreach ($port in 80,443) {
  if (-not (Get-NetFirewallRule -DisplayName "Doctasens AI $port" -ErrorAction SilentlyContinue)) {
    New-NetFirewallRule -DisplayName "Doctasens AI $port" -Direction Inbound -Protocol TCP -LocalPort $port -Action Allow | Out-Null } }

Step "Redirection des ports publics vers WSL"
# WSL relaie 127.0.0.1:80/443 vers Docker ; on publie ces ports sur les adresses reseau du serveur.
$ips = Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" -and $_.InterfaceAlias -notlike "*WSL*" -and $_.InterfaceAlias -notlike "*vEthernet*" } | Select-Object -ExpandProperty IPAddress
foreach ($ip in $ips) { foreach ($port in 80,443) {
  netsh interface portproxy delete v4tov4 listenaddress=$ip listenport=$port 2>$null | Out-Null
  netsh interface portproxy add v4tov4 listenaddress=$ip listenport=$port connectaddress=127.0.0.1 connectport=$port | Out-Null } }
Write-Host ("Adresses publiees : " + ($ips -join ", "))

Step "Maintien en marche (WSL s'arrete sinon des qu'aucune fenetre n'est ouverte)"
# Les distributions WSL appartiennent a l'utilisateur : la tache tourne sous ce compte, a l'ouverture de session
# (une session RDP deconnectee compte), et garde WSL actif avec "sleep infinity".
$me = "$env:USERDOMAIN\$env:USERNAME"
$arg = "-d $distro -u root -- bash -c `"cd /opt/documind-prod && docker compose -f docker-compose.prod.yml --env-file .env.prod up -d; exec sleep infinity`""
$action = New-ScheduledTaskAction -Execute "wsl.exe" -Argument $arg
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $me
$principal = New-ScheduledTaskPrincipal -UserId $me -LogonType Interactive -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName "Doctasens AI - API" -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
Start-ScheduledTask -TaskName "Doctasens AI - API"

Step "Verification"
Start-Sleep -Seconds 10
try { $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 15 -Uri "http://127.0.0.1/api/v1/health/live" -Headers @{ Host = $apiDomain }; Write-Host "API locale : $($r.StatusCode)" -ForegroundColor Green }
catch { Write-Host "API locale pas encore prete (normal pendant les premieres minutes)." -ForegroundColor Yellow }
Write-Host "`nTermine. Chez OVH : enregistrement A '$($apiDomain -replace '\.zirconai\.fr$','')' vers l'IP publique de ce serveur." -ForegroundColor Green
Write-Host "Si votre hebergeur a un pare-feu dans son espace client, ouvrez-y aussi les ports 80 et 443."
Read-Host "Entree pour fermer"
