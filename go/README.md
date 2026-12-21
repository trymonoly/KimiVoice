# Go port (in progress)

This directory is the Go rewrite of Kimi Voice. The Python version still exists as a fallback until the Go version reaches feature parity.

## M0 status

- Go 1.25 on Windows amd64
- `github.com/k2-fsa/sherpa-onnx-go/v2` v2.0.4 with CGo
- Portable MinGW-w64 at `tools/mingw64` (not committed)
- `cmd/asrprobe` transcribes a WAV with SenseVoice and prints text

Verified output for a SAPI-generated WAV:

```text
请帮我创建一个测试文件，然后检查token和supergent。
```

`supergent` is a misrecognition of `subagent`; the shared lexicon (`config/lexicon.toml`) already maps it.

## Build

```powershell
$env:CGO_ENABLED = "1"
$env:CC = "D:\Kimi-Voice\tools\mingw64\bin\gcc.exe"
$env:CXX = "D:\Kimi-Voice\tools\mingw64\bin\g++.exe"
$env:GOPATH = "D:\Kimi-Voice\tools\gopath"
$env:GOMODCACHE = "D:\Kimi-Voice\tools\gomodcache"
$env:GOCACHE = "D:\Kimi-Voice\tools\gocache"
$env:GOPROXY = "direct"
$env:GOSUMDB = "off"

cd D:\Kimi-Voice\go
go build -o asrprobe.exe .\cmd\asrprobe
```

Copy `onnxruntime.dll`, `sherpa-onnx-c-api.dll`, and `sherpa-onnx-cxx-api.dll` from the `sherpa-onnx-go-windows/v2` module lib directory next to `asrprobe.exe`.

## Next milestones

1. `malgo` microphone capture + Silero VAD in Go
2. Native Win32 overlay window (button, panel, hotkey, input injection) with correct DPI handling
3. Shared config/lexicon/cues/state machine; replace the Python launcher with the Go exe
4. Build and release; Python becomes reference only

The GUI will use a native Win32 library (Windigo/Walk), not a browser or webview.
