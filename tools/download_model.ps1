$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$dest = Join-Path $root "models\sense-voice"
$vadDest = Join-Path $root "models\silero-vad"
New-Item -ItemType Directory -Force $dest | Out-Null
New-Item -ItemType Directory -Force $vadDest | Out-Null

$base = "https://huggingface.co/csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17/resolve/main"
curl.exe -L --fail --retry 3 -o (Join-Path $dest "model.int8.onnx") "$base/model.int8.onnx"
curl.exe -L --fail --retry 3 -o (Join-Path $dest "tokens.txt") "$base/tokens.txt"
curl.exe -L --fail --retry 3 -o (Join-Path $vadDest "silero_vad.onnx") "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/silero_vad.onnx"

Write-Host "Downloaded SenseVoice int8 and Silero VAD to $dest and $vadDest"
