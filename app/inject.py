from __future__ import annotations

import threading
import time

from . import win32


class InjectError(RuntimeError):
    pass


def _composer(hwnd: int):
    try:
        import uiautomation as auto
    except ImportError:
        return None
    try:
        focused = auto.GetFocusedControl()
        if focused is not None and "ProseMirror" in (focused.ClassName or ""):
            return focused
        window = auto.ControlFromHandle(hwnd)
        if window is None:
            return None
        first = None
        for child, _depth in auto.WalkControl(window, maxDepth=80):
            if "ProseMirror" not in (child.ClassName or ""):
                continue
            try:
                rect = child.BoundingRectangle
                if rect.right - rect.left < 20 or rect.bottom - rect.top < 10:
                    continue
            except Exception:
                continue
            if child.Name == "消息输入框":
                return child
            if first is None:
                first = child
        return first
    except Exception:
        return None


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
            focused = False
            for attempt in range(3):
                if win32.focus_window(self.hwnd):
                    focused = True
                    break
                time.sleep(0.12 * (attempt + 1))
            if not focused:
                raise InjectError("无法把 Kimi Code 切到前台，请先点一下窗口再试")
            time.sleep(0.15)
            self._ensure_composer(click_point)
            win32.send_ctrl_end()
            time.sleep(0.06)
            win32.send_ctrl_v()
            time.sleep(0.4)
            if press_enter:
                time.sleep(0.12)
                win32.send_enter()
                time.sleep(0.15)
        finally:
            if previous:
                threading.Thread(target=self._restore, args=(previous,), daemon=True).start()

    def _ensure_composer(self, click_point: tuple[int, int] | None) -> None:
        target = _composer(self.hwnd)
        if target is None:
            if click_point is not None:
                win32.click_at(*click_point)
                time.sleep(0.15)
            return
        try:
            if target.HasKeyboardFocus:
                return
            target.SetFocus()
            time.sleep(0.08)
            if target.HasKeyboardFocus:
                return
            rect = target.BoundingRectangle
            center = ((int(rect.left) + int(rect.right)) // 2, (int(rect.top) + int(rect.bottom)) // 2)
            win32.click_at(*center)
            time.sleep(0.12)
        except Exception:
            if click_point is not None:
                win32.click_at(*click_point)
                time.sleep(0.15)

    @staticmethod
    def _restore(text: str) -> None:
        time.sleep(0.8)
        try:
            import pyperclip

            pyperclip.copy(text)
        except Exception:
            pass
