from __future__ import annotations

import sys
import time
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.asr import SenseVoiceAsr
from app.config import PROJECT_ROOT, load_config


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as handle:
        channels = handle.getnchannels()
        rate = handle.getframerate()
        width = handle.getsampwidth()
        frames = handle.readframes(handle.getnframes())
    if width == 2:
        data = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
    elif width == 4:
        data = np.frombuffer(frames, dtype=np.int32).astype(np.float32) / 2147483648.0
    else:
        raise SystemExit(f"unsupported sample width: {width}")
    if channels > 1:
        data = data.reshape(-1, channels).mean(axis=1)
    return data.astype(np.float32, copy=False), rate


def resample(samples: np.ndarray, source: int, target: int) -> np.ndarray:
    if source == target or samples.size == 0:
        return samples
    duration = samples.size / float(source)
    count = max(1, int(round(duration * target)))
    source_x = np.linspace(0.0, duration, samples.size, endpoint=False)
    target_x = np.linspace(0.0, duration, count, endpoint=False)
    return np.interp(target_x, source_x, samples).astype(np.float32)


def main() -> int:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else PROJECT_ROOT / "runtime" / "asr_test.wav"
    samples, rate = read_wav(path)
    samples = resample(samples, rate, 16000)
    cfg = load_config()
    asr = SenseVoiceAsr(
        model_dir=cfg.model_dir,
        num_threads=cfg.num_threads,
        language=cfg.language,
        use_itn=cfg.use_itn,
    )
    started = time.perf_counter()
    text = asr.transcribe(samples)
    elapsed = time.perf_counter() - started
    print(f"audio: {path} ({samples.size / 16000:.2f}s), elapsed: {elapsed:.2f}s")
    print(f"text: {text!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
