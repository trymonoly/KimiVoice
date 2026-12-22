from __future__ import annotations

import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

if getattr(sys, "frozen", False):
    PROJECT_ROOT = Path(sys.executable).resolve().parent
else:
    PROJECT_ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = PROJECT_ROOT / "config" / "config.toml"
RUNTIME_DIR = PROJECT_ROOT / "runtime"
LOG_DIR = RUNTIME_DIR / "logs"
OFFSET_PATH = RUNTIME_DIR / "overlay.json"

for _path in (RUNTIME_DIR, LOG_DIR, PROJECT_ROOT / "models"):
    _path.mkdir(parents=True, exist_ok=True)


@dataclass(frozen=True)
class Config:
    process_name: str
    window_title: str
    margin_right: int
    margin_bottom: int
    always_visible: bool
    button_size: int
    panel_width: int
    show_tray: bool
    quit_when_kimi_closes: bool
    sample_rate: int
    input_device: str
    auto_stop: bool
    silence_ms: int
    min_speech_ms: int
    level_threshold: float
    max_seconds: int
    vad_model: str
    vad_threshold: float
    vad_min_silence_ms: int
    vad_min_speech_ms: int
    cues: bool
    cue_volume: float
    model_dir: Path
    num_threads: int
    language: str
    use_itn: bool
    lexicon_path: Path
    auto_send: bool
    direct_insert: bool
    anchor_x_ratio: float
    anchor_bottom: int


def load_config(path: Path = CONFIG_PATH) -> Config:
    raw: dict = {}
    if path.exists():
        with path.open("rb") as fh:
            raw = tomllib.load(fh)

    window = raw.get("window", {})
    ui = raw.get("ui", {})
    audio = raw.get("audio", {})
    asr = raw.get("asr", {})
    inject = raw.get("inject", {})

    model_dir = Path(asr.get("model_dir", "models/sense-voice"))
    if not model_dir.is_absolute():
        model_dir = PROJECT_ROOT / model_dir
    lexicon_path = Path(asr.get("lexicon", "config/lexicon.toml"))
    if not lexicon_path.is_absolute():
        lexicon_path = PROJECT_ROOT / lexicon_path

    return Config(
        process_name=str(window.get("process_name", "Kimi Code")),
        window_title=str(window.get("window_title", "Kimi Code")),
        margin_right=int(window.get("margin_right", 24)),
        margin_bottom=int(window.get("margin_bottom", 150)),
        always_visible=bool(window.get("always_visible", False)),
        button_size=int(ui.get("button_size", 34)),
        panel_width=int(ui.get("panel_width", 380)),
        show_tray=bool(ui.get("show_tray", False)),
        quit_when_kimi_closes=bool(window.get("quit_when_kimi_closes", True)),
        sample_rate=int(audio.get("sample_rate", 16000)),
        input_device=str(audio.get("device", "")),
        auto_stop=bool(audio.get("auto_stop", True)),
        silence_ms=int(audio.get("silence_ms", 850)),
        min_speech_ms=int(audio.get("min_speech_ms", 350)),
        level_threshold=float(audio.get("level_threshold", 0.012)),
        max_seconds=int(audio.get("max_seconds", 30)),
        vad_model=str(audio.get("vad_model", "models/silero-vad/silero_vad.onnx")),
        vad_threshold=float(audio.get("vad_threshold", 0.5)),
        vad_min_silence_ms=int(audio.get("vad_min_silence_ms", 500)),
        vad_min_speech_ms=int(audio.get("vad_min_speech_ms", 250)),
        cues=bool(audio.get("cues", True)),
        cue_volume=float(audio.get("cue_volume", 0.08)),
        model_dir=model_dir,
        num_threads=int(asr.get("num_threads", 4)),
        language=str(asr.get("language", "auto")),
        use_itn=bool(asr.get("use_itn", True)),
        lexicon_path=lexicon_path,
        auto_send=bool(inject.get("auto_send", False)),
        direct_insert=bool(inject.get("direct_insert", True)),
        anchor_x_ratio=float(inject.get("anchor_x_ratio", 0.45)),
        anchor_bottom=int(inject.get("anchor_bottom", 62)),
    )
