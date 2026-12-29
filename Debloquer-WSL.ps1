# Filewit AI - debloque WSL : arrete la machine virtuelle WSL restee accrochee au disque, puis redemarre le service.
Write-Host "Arret des processus WSL..."
foreach ($p in 'wsl','wslhost','wslrelay','wslservice') { Get-Process -Name $p -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue }
Write-Host "Recherche de la machine virtuelle WSL..."
$lines = @(hcsdiag list 2>$null)
for ($i = 1; $i -lt $lines.Count; $i++) {
  if ($lines[$i] -match 'WSL') {
    $id = $lines[$i-1].Trim()
    if ($id -match '^[0-9A-Fa-f-]{36}$') { Write-Host "Arret de la VM WSL $id"; hcsdiag kill $id }
  }
}
Start-Sleep -Seconds 3
Write-Host "Redemarrage du service WSL..."
Restart-Service -Name WSLService -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 3
Get-Service WSLService | Format-Table -AutoSize Name, Status
Write-Host "WSL debloque. Fermeture dans 8 s."
Start-Sleep -Seconds 8
