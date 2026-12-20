$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$dest = Join-Path $root "models\sense-voice"
New-Item -ItemType Directory -Force $dest | Out-Null

$base = "https://huggingface.co/csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17/resolve/main"
curl.exe -L --fail --retry 3 -o (Join-Path $dest "model.int8.onnx") "$base/model.int8.onnx"
curl.exe -L --fail --retry 3 -o (Join-Path $dest "tokens.txt") "$base/tokens.txt"

Write-Host "Downloaded SenseVoice int8 to $dest"
