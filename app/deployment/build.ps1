Write-Host "===== BUILD START =====" -ForegroundColor Cyan

# Set working directory to project root
$ProjectRoot = Resolve-Path "$PSScriptRoot\..\.."
Set-Location $ProjectRoot

# Prevent OpenBLAS/NumPy memory allocation failure during PyInstaller hook discovery
$env:OPENBLAS_NUM_THREADS = "1"
$env:OMP_NUM_THREADS = "1"
$env:MKL_NUM_THREADS = "1"

Write-Host "Project Root: $ProjectRoot" -ForegroundColor Gray
Write-Host "Cleaning old build..." -ForegroundColor Yellow

if (Test-Path dist) { Remove-Item dist -Recurse -Force }
if (Test-Path build) { Remove-Item build -Recurse -Force }
if (Test-Path app\dist) { Remove-Item app\dist -Recurse -Force }
if (Test-Path app\build) { Remove-Item app\build -Recurse -Force }
if (Test-Path app\dist_encrypted) { Remove-Item app\dist_encrypted -Recurse -Force }

Write-Host "Using Python 3.12..." -ForegroundColor Yellow

Write-Host "Building executable with PyInstaller..." -ForegroundColor Yellow

py -3.12 -m PyInstaller `
  --name OpsPulseB1 `
  --onedir `
  --clean `
  --noconfirm `
  --add-data "app/static;static" `
  --add-data "app/static;app/static" `
  --add-data "app/.env;." `
  --add-data "app/upi_test;upi_test" `
  --add-data "app/upi_test;app/upi_test" `
  --hidden-import "uvicorn.logging" `
  --hidden-import "uvicorn.loops" `
  --hidden-import "uvicorn.loops.auto" `
  --hidden-import "uvicorn.loops.asyncio" `
  --hidden-import "uvicorn.protocols" `
  --hidden-import "uvicorn.protocols.http" `
  --hidden-import "uvicorn.protocols.http.auto" `
  --hidden-import "uvicorn.protocols.http.h11_impl" `
  --hidden-import "uvicorn.protocols.http.httptools_impl" `
  --hidden-import "uvicorn.protocols.websockets" `
  --hidden-import "uvicorn.protocols.websockets.auto" `
  --hidden-import "uvicorn.lifespan" `
  --hidden-import "uvicorn.lifespan.on" `
  --hidden-import "uvicorn.lifespan.off" `
  --hidden-import "asyncpg" `
  --hidden-import "apscheduler" `
  --hidden-import "apscheduler.schedulers.asyncio" `
  --hidden-import "apscheduler.triggers.cron" `
  --hidden-import "apscheduler.triggers.interval" `
  --hidden-import "email_validator" `
  --hidden-import "cryptography" `
  app\main.py

if ($LASTEXITCODE -ne 0) {
    Write-Host "❌ PyInstaller build failed!" -ForegroundColor Red
    exit $LASTEXITCODE
}

# Ensure .env is placed alongside OpsPulseB1.exe in dist\OpsPulseB1
if (Test-Path "app\.env") {
    Copy-Item "app\.env" -Destination "dist\OpsPulseB1\.env" -Force
    Write-Host "✅ Copied .env to dist\OpsPulseB1\.env" -ForegroundColor Green
}

# Ensure upi_test certificates are placed alongside OpsPulseB1.exe in dist\OpsPulseB1
if (Test-Path "app\upi_test") {
    Copy-Item "app\upi_test" -Destination "dist\OpsPulseB1\upi_test" -Recurse -Force
    Write-Host "✅ Copied upi_test to dist\OpsPulseB1\upi_test" -ForegroundColor Green
}

Write-Host "===== BUILD DONE: Output in 'dist\OpsPulseB1\' =====" -ForegroundColor Green