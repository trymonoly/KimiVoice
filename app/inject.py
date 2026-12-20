from __future__ import annotations

import threading
import time

from . import win32


class InjectError(RuntimeError):
    pass


class InputInjector:
    def __init__(self, hwnd: int) -> None:
        self.hwnd = hwnd

    def send(self, text: str, click_point: tuple[int, int] | None = None, press_enter: bool = False) -> None:
        text = text.strip()
        if not text:
            raise InjectError("没有可发送的文字")
        try:
            import pyperclip
        except ImportError as exc:
            raise InjectError("未安装 pyperclip") from exc

        previous = ""
        try:
            value = pyperclip.paste()
            previous = value if isinstance(value, str) else ""
        except Exception:
            previous = ""

        try:
            pyperclip.copy(text)
        except Exception as exc:
            raise InjectError(f"无法写入剪贴板：{exc}") from exc

        try:
            if not win32.focus_window(self.hwnd):
                raise InjectError("无法把 Kimi Code 切到前台，请先点一下窗口再试")
            if click_point is not None:
                win32.click_at(*click_point)
                time.sleep(0.06)
            win32.send_ctrl_end()
            time.sleep(0.04)
            win32.send_ctrl_v()
            time.sleep(0.35)
            if press_enter:
                win32.send_enter()
                time.sleep(0.15)
        finally:
            if previous:
                threading.Thread(target=self._restore, args=(previous,), daemon=True).start()

    @staticmethod
    def _restore(text: str) -> None:
        time.sleep(0.8)
        try:
            import pyperclip

            pyperclip.copy(text)
        except Exception:
            pass
