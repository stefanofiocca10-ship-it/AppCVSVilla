param(
  [switch]$Clean = $true
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install pyinstaller

if ($Clean) {
  pyinstaller --clean --noconfirm cvs_viaggi.spec
} else {
  pyinstaller --noconfirm cvs_viaggi.spec
}

Write-Host ""
Write-Host "Build completata. Trovi l'eseguibile in .\dist\CVS_VIAGGI.exe"
