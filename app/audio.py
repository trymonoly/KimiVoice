from __future__ import annotations

import threading

import numpy as np


def input_devices() -> list[tuple[int, str]]:
    try:
        import sounddevice as sd
    except Exception:
        return []
    devices = []
    for index, info in enumerate(sd.query_devices()):
        if int(info.get("max_input_channels", 0)) > 0:
            devices.append((index, str(info.get("name", f"设备 {index}"))))
    return devices


def _resample(samples: np.ndarray, source_rate: int, target_rate: int) -> np.ndarray:
    if source_rate == target_rate or samples.size == 0:
        return samples.astype(np.float32, copy=False)
    duration = samples.size / float(source_rate)
    target_count = max(1, int(round(duration * target_rate)))
    source_x = np.linspace(0.0, duration, samples.size, endpoint=False)
    target_x = np.linspace(0.0, duration, target_count, endpoint=False)
    return np.interp(target_x, source_x, samples).astype(np.float32)


class Recorder:
    def __init__(self, sample_rate: int = 16000, device: str = "") -> None:
        self.sample_rate = sample_rate
        self.device = device.strip() or None
        self._stream = None
        self._chunks: list[np.ndarray] = []
        self._actual_rate = sample_rate
        self._lock = threading.Lock()
        self.level = 0.0

    @property
    def recording(self) -> bool:
        return self._stream is not None

    def start(self) -> None:
        if self._stream is not None:
            return
        try:
            import sounddevice as sd
        except ImportError as exc:
            raise RuntimeError("未安装 sounddevice") from exc

        with self._lock:
            self._chunks = []
        self.level = 0.0
        last_error: Exception | None = None
        for rate in (self.sample_rate, 48000):
            try:
                stream = sd.InputStream(
                    samplerate=rate,
                    channels=1,
                    dtype="float32",
                    callback=self._callback,
                    device=self.device,
                    latency="low",
                )
                stream.start()
                self._stream = stream
                self._actual_rate = rate
                return
            except Exception as exc:
                last_error = exc
        raise RuntimeError(f"无法打开麦克风：{last_error}")

    def _callback(self, indata, _frames, _time_info, _status) -> None:
        data = np.asarray(indata[:, 0], dtype=np.float32).copy()
        with self._lock:
            self._chunks.append(data)
        if data.size:
            self.level = float(np.sqrt(np.mean(np.square(data))))

    def stop(self) -> np.ndarray:
        stream = self._stream
        self._stream = None
        if stream is not None:
            try:
                stream.stop()
            finally:
                stream.close()
        with self._lock:
            chunks = self._chunks
            self._chunks = []
        if not chunks:
            return np.zeros(0, dtype=np.float32)
        samples = np.concatenate(chunks).astype(np.float32, copy=False)
        return _resample(samples, self._actual_rate, self.sample_rate)

    def snapshot(self) -> np.ndarray:
        with self._lock:
            if not self._chunks:
                return np.zeros(0, dtype=np.float32)
            samples = np.concatenate(self._chunks).astype(np.float32, copy=False)
        return _resample(samples, self._actual_rate, self.sample_rate)

    def cancel(self) -> None:
        self.stop()
        self.level = 0.0

    @property
    def seconds(self) -> float:
        with self._lock:
            total = sum(chunk.size for chunk in self._chunks)
        return total / float(self._actual_rate or self.sample_rate)
