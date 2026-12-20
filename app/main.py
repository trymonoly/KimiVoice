from __future__ import annotations

import ctypes
import logging
import sys
from ctypes import wintypes
from logging.handlers import RotatingFileHandler

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from .config import LOG_DIR, load_config
from .overlay import OverlayController

_MUTEX = None


def acquire_single_instance() -> bool:
    global _MUTEX
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    handle = kernel32.CreateMutexW(None, False, "Local\\KimiVoiceOverlay")
    if not handle:
        return True
    if ctypes.get_last_error() == 183:
        return False
    _MUTEX = handle
    return True


def setup_logging() -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    file_handler = RotatingFileHandler(
        LOG_DIR / "app.log",
        maxBytes=1_000_000,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    logging.basicConfig(level=logging.INFO, handlers=[file_handler, stream_handler])


def main() -> int:
    setup_logging()
    if not acquire_single_instance():
        logging.getLogger(__name__).info("another instance is already running")
        return 0
    app = QApplication(sys.argv)
    app.setApplicationName("Kimi Voice")
    app.setFont(QFont("Microsoft YaHei UI", 9))
    app.setQuitOnLastWindowClosed(False)
    config = load_config()
    controller = OverlayController(app, config)
    controller.start()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
