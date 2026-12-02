# DBMover — instalação rápida no Windows a partir de uma Release do GitHub.
#
# Uso (numa janela PowerShell):
#   powershell -ExecutionPolicy Bypass -File instalar_rapido.ps1
#   powershell -ExecutionPolicy Bypass -File instalar_rapido.ps1 -Repo "utilizador/repo"
#   powershell -ExecutionPolicy Bypass -File instalar_rapido.ps1 -Versao "v1.1.0"
#
# Descarrega o DBMover_Setup_<versão>.exe da Release indicada e instala em silêncio.
# Se a Release não tiver instalador, usa o pacote portátil (ZIP) e extrai para
# %LOCALAPPDATA%\Programs\DBMover.

param(
    [string]$Repo   = "SEU_USUARIO/DBMover",   # <-- mude para o seu repositório
    [string]$Versao = "latest",                # "latest" ou "v1.1.0"
    [switch]$Portatil
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

if ($Repo -like "SEU_USUARIO/*") {
    Write-Host "Antes de usar, abra este ficheiro e troque SEU_USUARIO/DBMover pelo seu repositório." -ForegroundColor Yellow
    exit 1
}

$api = if ($Versao -eq "latest") {
    "https://api.github.com/repos/$Repo/releases/latest"
} else {
    "https://api.github.com/repos/$Repo/releases/tags/$Versao"
}

Write-Host "A procurar a versão em $Repo ..." -ForegroundColor Cyan
$release = Invoke-RestMethod -Uri $api -Headers @{ "User-Agent" = "DBMover-installer" }
$tag = $release.tag_name
Write-Host "Versão encontrada: $tag" -ForegroundColor Green

$pasta = Join-Path $env:TEMP "dbmover_instalador"
New-Item -ItemType Directory -Force $pasta | Out-Null

if (-not $Portatil) {
    $setup = $release.assets | Where-Object { $_.name -like "DBMover_Setup_*.exe" } |
        Select-Object -First 1
    if ($setup) {
        $ficheiro = Join-Path $pasta $setup.name
        Write-Host "A descarregar $($setup.name) ..." -ForegroundColor Cyan
        Invoke-WebRequest -Uri $setup.browser_download_url -OutFile $ficheiro
        Write-Host "A instalar em silêncio ..." -ForegroundColor Cyan
        $p = Start-Process -FilePath $ficheiro `
            -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-" -Wait -PassThru
        if ($p.ExitCode -ne 0) {
            throw "O instalador terminou com código $($p.ExitCode)."
        }
        Write-Host "Instalado. Abra 'DBMover' no Menu Iniciar." -ForegroundColor Green
        exit 0
    }
    Write-Host "Esta Release não tem instalador; a usar o pacote portátil." -ForegroundColor Yellow
}

$zip = $release.assets | Where-Object { $_.name -like "DBMover_*portatil_windows.zip" } |
    Select-Object -First 1
if (-not $zip) { throw "A Release $tag não tem pacote portátil do Windows." }

$zipPath = Join-Path $pasta $zip.name
Write-Host "A descarregar $($zip.name) ..." -ForegroundColor Cyan
Invoke-WebRequest -Uri $zip.browser_download_url -OutFile $zipPath

$destino = Join-Path $env:LOCALAPPDATA "Programs\DBMover"
if (Test-Path $destino) { Remove-Item $destino -Recurse -Force }
Expand-Archive -Path $zipPath -DestinationPath $destino -Force

$exe = Join-Path $destino "DBMover\DBMover.exe"
if (-not (Test-Path $exe)) { throw "O pacote não contém DBMover\DBMover.exe." }

$atalho = Join-Path ([Environment]::GetFolderPath("Desktop")) "DBMover.lnk"
$ws = New-Object -ComObject WScript.Shell
$lnk = $ws.CreateShortcut($atalho)
$lnk.TargetPath = $exe
$lnk.WorkingDirectory = Split-Path $exe
$lnk.IconLocation = $exe
$lnk.Save()

Write-Host "Portátil instalado em $destino (atalho no Ambiente de Trabalho)." -ForegroundColor Green
