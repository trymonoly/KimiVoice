from __future__ import annotations

from pathlib import Path

import numpy as np


class SileroVad:
    def __init__(
        self,
        model_path: str | Path,
        threshold: float = 0.5,
        min_silence_ms: int = 500,
        min_speech_ms: int = 250,
        max_speech_seconds: int = 30,
        sample_rate: int = 16000,
    ) -> None:
        import sherpa_onnx

        path = Path(model_path)
        if not path.exists():
            raise FileNotFoundError(path)
        config = sherpa_onnx.VadModelConfig()
        config.silero_vad.model = str(path)
        config.silero_vad.threshold = threshold
        config.silero_vad.min_silence_duration = min_silence_ms / 1000.0
        config.silero_vad.min_speech_duration = min_speech_ms / 1000.0
        config.silero_vad.max_speech_duration = max_speech_seconds
        config.silero_vad.window_size = 512
        config.sample_rate = sample_rate
        config.num_threads = 1
        self._vad = sherpa_onnx.VoiceActivityDetector(config, buffer_size_in_seconds=35)
        self._processed = 0

    def reset(self) -> None:
        self._vad.reset()
        self._processed = 0

    def feed(self, samples: np.ndarray) -> bool:
        if samples.size <= self._processed:
            return False
        new_samples = samples[self._processed :].astype(np.float32, copy=False)
        self._processed = samples.size
        for start in range(0, new_samples.size, 512):
            self._vad.accept_waveform(new_samples[start : start + 512])
        ended = False
        while not self._vad.empty():
            self._vad.pop()
            ended = True
        return ended
