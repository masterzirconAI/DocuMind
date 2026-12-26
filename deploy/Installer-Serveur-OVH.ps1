# Doctasens AI - installe ou met a jour le serveur OVH depuis ce PC.
# Copie deploy\.env.prod sur le serveur (jamais affiche), puis lance deploy/install-ovh.sh.
# Le mot de passe du serveur (e-mail OVH) est demande par SSH dans cette fenetre : il n'est enregistre nulle part.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$envFile = Join-Path $root "deploy\.env.prod"
if (-not (Test-Path $envFile)) { Write-Host "deploy\.env.prod introuvable." -ForegroundColor Red; Read-Host "Entree pour quitter"; exit 1 }
if (-not (Get-Command ssh -ErrorAction SilentlyContinue)) {
  Write-Host "Le client SSH de Windows manque : Parametres > Applications > Fonctionnalites facultatives > Client OpenSSH." -ForegroundColor Red
  Read-Host "Entree pour quitter"; exit 1
}
$ip = Read-Host "Adresse IP du VPS OVH (ex. 51.77.12.34)"
$user = Read-Host "Utilisateur SSH [ubuntu]"
if (-not $user) { $user = "ubuntu" }
$target = "$user@$ip"
Write-Host "`n1/2 Copie de la configuration (.env.prod) sur le serveur..." -ForegroundColor Cyan
scp -o StrictHostKeyChecking=accept-new "$envFile" "${target}:/tmp/documind.env.prod"
Write-Host "`n2/2 Installation (10 a 20 minutes la premiere fois)..." -ForegroundColor Cyan
ssh -t -o StrictHostKeyChecking=accept-new $target "curl -fsSL https://raw.githubusercontent.com/masterzirconAI/DocuMind/main/deploy/install-ovh.sh -o /tmp/install-ovh.sh && sudo bash /tmp/install-ovh.sh /tmp/documind.env.prod"
Write-Host "`nTermine. Si ce n'est pas deja fait : chez OVH, enregistrement A 'doctasensai' vers $ip (a la place du CNAME Vercel)." -ForegroundColor Green
Read-Host "Entree pour fermer"
