from __future__ import annotations

import numpy as np


class Cues:
    def __init__(self, enabled: bool = True, volume: float = 0.08) -> None:
        self.enabled = enabled
        self._volume = max(0.0, min(0.5, volume))
        self._start = self._tone([660.0, 990.0], 0.055)
        self._stop = self._tone([990.0, 660.0], 0.07)

    def _tone(self, frequencies: list[float], duration: float) -> np.ndarray:
        sample_rate = 24000
        count = max(1, int(sample_rate * duration))
        samples = np.zeros(count, dtype=np.float32)
        per = max(1, count // len(frequencies))
        for index, frequency in enumerate(frequencies):
            begin = index * per
            end = count if index == len(frequencies) - 1 else begin + per
            length = end - begin
            if length <= 0:
                continue
            time = np.arange(length, dtype=np.float32) / sample_rate
            segment = np.sin(2.0 * np.pi * frequency * time).astype(np.float32)
            fade = min(1.0, length / max(1, int(sample_rate * 0.008)))
            envelope = np.minimum(1.0, np.minimum(np.arange(length) / fade, (length - np.arange(length)) / fade))
            samples[begin:end] = segment * envelope
        return samples * self._volume

    def _play(self, samples: np.ndarray) -> None:
        if not self.enabled:
            return
        try:
            import sounddevice as sd

            sd.play(samples, 24000, blocking=False)
        except Exception:
            pass

    def start(self) -> None:
        self._play(self._start)

    def stop(self) -> None:
        self._play(self._stop)
