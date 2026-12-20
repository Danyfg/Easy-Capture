<#
.SYNOPSIS
    Compila Easy Capture en un único ejecutable para Windows: dist\EasyCapture.exe

.DESCRIPTION
    Requiere las dependencias de requirements-dev.txt (incluye PyInstaller):
        python -m pip install -r requirements-dev.txt

.EXAMPLE
    .\build.ps1
#>
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

# 1) Recursos (icono y sonido): se regeneran solo si faltan
$assets = @("assets\icon.ico", "assets\icon.png", "assets\shutter.wav")
if ($assets | Where-Object { -not (Test-Path -LiteralPath $_) }) {
    Write-Host "Generando recursos que faltan (tools\make_assets.py)..." -ForegroundColor Cyan
    python tools\make_assets.py
    if ($LASTEXITCODE -ne 0) { throw "No se pudieron generar los recursos." }
}

# 2) Comprobar PyInstaller (sin dejar que los mensajes por stderr de Python paren el script)
cmd /c "python -m PyInstaller --version >nul 2>&1"
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller no está instalado. Ejecuta: python -m pip install -r requirements-dev.txt"
}

# 3) Compilar (ejecutable único, sin consola, con icono y metadatos de versión)
Write-Host "Compilando EasyCapture.exe con PyInstaller..." -ForegroundColor Cyan
$ErrorActionPreference = "Continue"
python -m PyInstaller --noconfirm --clean easy_capture.spec
$buildExit = $LASTEXITCODE
$ErrorActionPreference = "Stop"
if ($buildExit -ne 0) { throw "La compilación con PyInstaller falló (código $buildExit)." }

$exe = Join-Path $PSScriptRoot "dist\EasyCapture.exe"
if (-not (Test-Path -LiteralPath $exe)) { throw "No se encontró el ejecutable en $exe" }
$sizeMb = [math]::Round((Get-Item -LiteralPath $exe).Length / 1MB, 1)
Write-Host ""
Write-Host "Listo: $exe ($sizeMb MB)" -ForegroundColor Green
