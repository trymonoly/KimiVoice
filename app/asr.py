from __future__ import annotations

import re
import threading
from pathlib import Path

import numpy as np

_SENSE_TAGS = re.compile(r"<\|.*?\|>")
_KIMI = re.compile(r"k+i+m+i+", re.IGNORECASE)
_KIMI_CODE = re.compile(r"kimi\s*code", re.IGNORECASE)
_LATIN_THEN_CJK = re.compile(r"(?<=[A-Za-z0-9])(?=[\u4e00-\u9fff])")
_CJK_THEN_LATIN = re.compile(r"(?<=[\u4e00-\u9fff])(?=[A-Za-z0-9])")


def _postprocess(text: str) -> str:
    text = _SENSE_TAGS.sub("", text)
    text = _KIMI_CODE.sub("Kimi Code", text)
    text = _KIMI.sub("Kimi", text)
    text = _LATIN_THEN_CJK.sub(" ", text)
    text = _CJK_THEN_LATIN.sub(" ", text)
    return " ".join(text.split())


class AsrError(RuntimeError):
    pass


class SenseVoiceAsr:
    def __init__(
        self,
        model_dir: Path,
        num_threads: int = 4,
        language: str = "auto",
        use_itn: bool = True,
        sample_rate: int = 16000,
    ) -> None:
        self.model_dir = model_dir
        self.num_threads = num_threads
        self.language = language
        self.use_itn = use_itn
        self.sample_rate = sample_rate
        self._recognizer = None
        self._lock = threading.Lock()

    def _model_file(self) -> Path:
        for name in ("model.int8.onnx", "model.onnx"):
            path = self.model_dir / name
            if path.exists():
                return path
        raise AsrError(f"模型不存在：{self.model_dir / 'model.int8.onnx'}")

    def _load(self):
        if self._recognizer is not None:
            return self._recognizer
        tokens = self.model_dir / "tokens.txt"
        if not tokens.exists():
            raise AsrError(f"词表不存在：{tokens}")
        try:
            import sherpa_onnx
        except ImportError as exc:
            raise AsrError("未安装 sherpa-onnx") from exc

        self._recognizer = sherpa_onnx.OfflineRecognizer.from_sense_voice(
            model=str(self._model_file()),
            tokens=str(tokens),
            num_threads=self.num_threads,
            sample_rate=self.sample_rate,
            language=self.language,
            use_itn=self.use_itn,
            debug=False,
            provider="cpu",
        )
        return self._recognizer

    def preload(self) -> None:
        with self._lock:
            self._load()

    def transcribe(self, samples: np.ndarray) -> str:
        if samples.size == 0:
            return ""
        with self._lock:
            recognizer = self._load()
            stream = recognizer.create_stream()
            stream.accept_waveform(self.sample_rate, samples.astype(np.float32, copy=False))
            recognizer.decode_stream(stream)
            text = stream.result.text or ""
        return _postprocess(text)
