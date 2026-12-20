$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    py -3.11 -m venv .venv
}

& ".venv\Scripts\python.exe" -m pip install --upgrade pip
& ".venv\Scripts\python.exe" -m pip install -r requirements-dev.txt

& ".venv\Scripts\pyinstaller.exe" `
    --noconfirm --clean --windowed `
    --name KimiVoice --onedir `
    --collect-all sherpa_onnx `
    --collect-data _sounddevice_data `
    --hidden-import pyperclip `
    run.py

New-Item -ItemType Directory -Force "dist\KimiVoice\config" | Out-Null
Copy-Item "config\config.toml" "dist\KimiVoice\config\config.toml" -Force
Copy-Item "config\lexicon.toml" "dist\KimiVoice\config\lexicon.toml" -Force
New-Item -ItemType Directory -Force "dist\KimiVoice\models" | Out-Null
New-Item -ItemType Directory -Force "dist\KimiVoice\tools" | Out-Null
Copy-Item "tools\download_model.ps1" "dist\KimiVoice\tools\download_model.ps1" -Force
Copy-Item -Recurse "plugin" "dist\KimiVoice\plugin" -Force
Copy-Item "README.md" "dist\KimiVoice\README.md" -Force
Copy-Item "LICENSE" "dist\KimiVoice\LICENSE" -Force

Compress-Archive -Path "dist\KimiVoice\*" -DestinationPath "dist\KimiVoice-win64.zip" -Force
Write-Host "Built dist\KimiVoice\KimiVoice.exe and dist\KimiVoice-win64.zip"
Write-Host "Model is not bundled; run tools\download_model.ps1 and copy models\sense-voice next to KimiVoice.exe."
