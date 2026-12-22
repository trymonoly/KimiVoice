from __future__ import annotations

import ctypes
import json
import logging
import os
import threading
import time
from ctypes import wintypes
from pathlib import Path

from PySide6.QtCore import (
    QEasingCurve,
    QObject,
    QPoint,
    QPropertyAnimation,
    QRectF,
    Qt,
    QThread,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QIcon,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPen,
    QPixmap,
    QRadialGradient,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from . import win32
from .asr import SenseVoiceAsr
from .audio import Recorder
from .config import CONFIG_PATH, OFFSET_PATH, PROJECT_ROOT, Config
from .cues import Cues
from .inject import InjectError, InputInjector
from .lexicon import Lexicon
from .postprocess import apply_spoken, format_spoken
from .vad import SileroVad

log = logging.getLogger(__name__)

STATE_IDLE = "idle"
STATE_LISTENING = "listening"
STATE_PROCESSING = "processing"
STATE_PREVIEW = "preview"
STATE_SENDING = "sending"


def mic_pixmap(size: int = 64, color: str = "#ffffff") -> QPixmap:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    scale = size / 64.0
    pen = QPen(
        QColor(color),
        4.5 * scale,
        Qt.PenStyle.SolidLine,
        Qt.PenCapStyle.RoundCap,
        Qt.PenJoinStyle.RoundJoin,
    )
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(QRectF(24 * scale, 10 * scale, 16 * scale, 28 * scale), 8 * scale, 8 * scale)
    painter.drawArc(QRectF(17 * scale, 22 * scale, 30 * scale, 24 * scale), 180 * 16, -180 * 16)
    painter.drawLine(QPoint(int(32 * scale), int(47 * scale)), QPoint(int(32 * scale), int(55 * scale)))
    painter.drawLine(QPoint(int(23 * scale), int(55 * scale)), QPoint(int(41 * scale), int(55 * scale)))
    painter.end()
    return pixmap


class NoActivateMixin:
    def nativeEvent(self, event_type, message):
        try:
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == win32.WM_MOUSEACTIVATE:
                return True, win32.MA_NOACTIVATE
        except Exception:
            pass
        return super().nativeEvent(event_type, message)


class VoiceButton(NoActivateMixin, QWidget):
    clicked = Signal()
    hotkey = Signal()
    moved = Signal()
    drag_done = Signal()
    context_menu = Signal(QPoint)

    def __init__(self, size: int = 38) -> None:
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("点击说话")

        self._state = STATE_IDLE
        self._phase = 0.0
        self._level = 0.0
        self._hover = False
        self._pressed = False
        self._dragging = False
        self._press_cursor = (0, 0)
        self._drag_hwnd = 0
        self._drag_rect = win32.Rect(0, 0, 0, 0)

        self._pulse = QTimer(self)
        self._pulse.setInterval(40)
        self._pulse.timeout.connect(self._advance)
        self._pulse.start()

        self._icon = mic_pixmap(max(18, int(size * 0.6)), "#f3f6fb")

    def _advance(self) -> None:
        self._phase = (self._phase + 0.08) % (2 * 3.141592653589793)
        if self._state in (STATE_LISTENING, STATE_PROCESSING):
            self.update()

    def set_state(self, state: str) -> None:
        self._state = state
        self.setToolTip(
            {
                STATE_IDLE: "点击说话",
                STATE_LISTENING: "正在聆听，点击结束",
                STATE_PROCESSING: "正在识别…",
                STATE_PREVIEW: "等待发送",
                STATE_SENDING: "正在填进输入框…",
            }.get(state, "Kimi Voice")
        )
        self.update()

    def set_level(self, level: float) -> None:
        self._level = max(0.0, min(1.0, level))
        if self._state == STATE_LISTENING:
            self.update()

    def is_dragging(self) -> bool:
        return self._dragging

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        size = min(self.width(), self.height())
        center = size / 2.0
        radius = center - 6.0
        listening = self._state == STATE_LISTENING

        glow = QRadialGradient(center, center, radius + 5.0)
        if listening:
            glow.setColorAt(0.72, QColor(255, 93, 108, 0))
            glow.setColorAt(1.0, QColor(255, 93, 108, 58))
        else:
            glow.setColorAt(0.72, QColor(91, 140, 255, 0))
            glow.setColorAt(1.0, QColor(91, 140, 255, 58 if self._hover else 32))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(
            QRectF(center - radius - 5, center - radius - 5, 2 * (radius + 5), 2 * (radius + 5))
        )

        if listening:
            pulse = 1.2 + min(3.0, self._level * 4.0) + 1.0 * abs(__import__("math").sin(self._phase))
            painter.setPen(QPen(QColor(255, 93, 108, 60), 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(
                QRectF(
                    center - radius - pulse,
                    center - radius - pulse,
                    2 * (radius + pulse),
                    2 * (radius + pulse),
                )
            )
            gradient = QLinearGradient(0, center - radius, 0, center + radius)
            gradient.setColorAt(0.0, QColor("#FF7582"))
            gradient.setColorAt(1.0, QColor("#D9364A"))
            border = QColor(255, 255, 255, 65)
        elif self._state == STATE_PROCESSING:
            gradient = QLinearGradient(0, center - radius, 0, center + radius)
            gradient.setColorAt(0.0, QColor("#252D3A"))
            gradient.setColorAt(1.0, QColor("#151A22"))
            border = QColor(91, 140, 255, 110)
        elif self._state == STATE_PREVIEW:
            gradient = QLinearGradient(0, center - radius, 0, center + radius)
            gradient.setColorAt(0.0, QColor("#2A3341"))
            gradient.setColorAt(1.0, QColor("#171D26"))
            border = QColor(91, 140, 255, 145)
        elif self._state == STATE_SENDING:
            gradient = QLinearGradient(0, center - radius, 0, center + radius)
            gradient.setColorAt(0.0, QColor("#232D38"))
            gradient.setColorAt(1.0, QColor("#151C24"))
            border = QColor(74, 222, 128, 130)
        else:
            gradient = QLinearGradient(0, center - radius, 0, center + radius)
            gradient.setColorAt(0.0, QColor("#2A3341"))
            gradient.setColorAt(1.0, QColor("#151A22"))
            border = QColor(255, 255, 255, 70 if self._hover else 32)

        painter.setPen(QPen(border, 1.2))
        painter.setBrush(gradient)
        painter.drawEllipse(QRectF(center - radius, center - radius, radius * 2, radius * 2))

        if not listening and self._state not in (STATE_PROCESSING, STATE_SENDING):
            ring_alpha = 95 if self._state == STATE_PREVIEW else (58 if self._hover else 38)
            painter.setPen(QPen(QColor(91, 140, 255, ring_alpha), 1.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(
                QRectF(center - radius + 2.6, center - radius + 2.6, (radius - 2.6) * 2, (radius - 2.6) * 2)
            )

        if self._state == STATE_PROCESSING:
            painter.setPen(QPen(QColor(122, 168, 255), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            rect = QRectF(4, 4, size - 8, size - 8)
            start = int((self._phase * 180 / 3.141592653589793) * 16)
            painter.drawArc(rect, start, 100 * 16)

        icon_size = self._icon.width()
        painter.drawPixmap(
            int(center - icon_size / 2),
            int(center - icon_size / 2),
            self._icon,
        )
        painter.end()

    def enterEvent(self, event) -> None:
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def nativeEvent(self, event_type, message):
        try:
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == win32.WM_HOTKEY:
                self.hotkey.emit()
                return True, 0
        except Exception:
            pass
        return super().nativeEvent(event_type, message)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed = True
            self._dragging = False
            self._press_cursor = win32.cursor_pos()
            self._drag_hwnd = int(self.winId())
            self._drag_rect = win32._rect(self._drag_hwnd)
            event.accept()
            return
        if event.button() == Qt.MouseButton.RightButton:
            self.context_menu.emit(event.globalPosition().toPoint())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._pressed and event.buttons() & Qt.MouseButton.LeftButton:
            cursor = win32.cursor_pos()
            dx = cursor[0] - self._press_cursor[0]
            dy = cursor[1] - self._press_cursor[1]
            if not self._dragging and (abs(dx) + abs(dy)) > 6:
                self._dragging = True
            if self._dragging:
                win32.move_window(
                    self._drag_hwnd,
                    self._drag_rect.left + dx,
                    self._drag_rect.top + dy,
                )
                self.moved.emit()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._pressed:
            self._pressed = False
            if self._dragging:
                self._dragging = False
                self.drag_done.emit()
            else:
                self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class VoicePanel(NoActivateMixin, QWidget):
    send_requested = Signal()
    cancel_requested = Signal()
    edit_requested = Signal()

    def __init__(self, width: int = 440) -> None:
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFixedWidth(width)
        self._hotkey_label = "Ctrl+Space"

        self._title = QLabel("Kimi Voice")
        self._title.setObjectName("title")
        self._dot = QLabel()
        self._dot.setObjectName("dot")
        self._dot.setFixedSize(8, 8)

        self._close = QPushButton("✕")
        self._close.setObjectName("close")
        self._close.setCursor(Qt.CursorShape.PointingHandCursor)
        self._close.setFixedSize(24, 24)
        self._close.setToolTip("取消")
        self._close.clicked.connect(self.cancel_requested)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)
        header.addWidget(self._dot)
        header.addWidget(self._title)
        header.addStretch(1)
        header.addWidget(self._close)

        self._body = QLabel("")
        self._body.setObjectName("body")
        self._body.setWordWrap(True)
        self._body.setMinimumWidth(width - 36)

        self._live_title = QLabel("实时转写")
        self._live_title.setObjectName("section")
        self._live_title.hide()

        self._live = QPlainTextEdit()
        self._live.setReadOnly(True)
        self._live.setFixedHeight(96)
        self._live.setStyleSheet(
            """
            QPlainTextEdit {
                background: #0E1117; color: #E9EFF9;
                border: 1px solid rgba(255,255,255,16);
                border-radius: 10px; padding: 10px; font-size: 14px;
                selection-background-color: #5B8CFF;
                selection-color: #FFFFFF;
            }
            QScrollBar:vertical { background: transparent; width: 6px; margin: 2px; }
            QScrollBar::handle:vertical {
                background: rgba(255,255,255,40); border-radius: 3px; min-height: 20px;
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
            """
        )
        self._live.hide()

        self._meta = QLabel("")
        self._meta.setObjectName("meta")
        self._meta.setWordWrap(True)
        self._hint = QLabel("")
        self._hint.setObjectName("hint")

        self._send = QPushButton("填入")
        self._send.setObjectName("send")
        self._send.setCursor(Qt.CursorShape.PointingHandCursor)
        self._send.clicked.connect(self.send_requested)
        self._edit = QPushButton("修改")
        self._edit.setObjectName("edit")
        self._edit.setCursor(Qt.CursorShape.PointingHandCursor)
        self._edit.clicked.connect(self.edit_requested)
        self._edit.hide()
        self._cancel = QPushButton("取消")
        self._cancel.setObjectName("cancel")
        self._cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cancel.clicked.connect(self.cancel_requested)

        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(8)
        buttons.addWidget(self._edit)
        buttons.addStretch(1)
        buttons.addWidget(self._cancel)
        buttons.addWidget(self._send)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(9)
        layout.addLayout(header)
        layout.addWidget(self._body)
        layout.addWidget(self._live_title)
        layout.addWidget(self._live)
        layout.addWidget(self._meta)
        layout.addLayout(buttons)
        layout.addWidget(self._hint)

        self.setStyleSheet(
            """
            QWidget { font-family: "Microsoft YaHei UI", "Segoe UI"; }
            QLabel#title { color: #F3F6FC; font-size: 15px; font-weight: 600; }
            QLabel#body { color: #C6D0E0; font-size: 13px; }
            QLabel#meta { color: #7F8DA3; font-size: 11px; }
            QLabel#section {
                color: #7F8DA3; font-size: 10px; font-weight: 600;
                letter-spacing: 1px;
            }
            QLabel#hint { color: #6C788B; font-size: 10px; }
            QLabel#dot { background: #5B8CFF; border-radius: 4px; }
            QPushButton {
                color: #DCE5F2; border: 1px solid rgba(255,255,255,28);
                border-radius: 9px; padding: 7px 14px; font-size: 12px;
                font-weight: 600; background: rgba(255,255,255,10);
            }
            QPushButton:hover { background: rgba(255,255,255,18); }
            QPushButton#send {
                color: #FFFFFF; border: 1px solid rgba(255,255,255,40);
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 #6C9BFF, stop:1 #4B7BFF);
            }
            QPushButton#send:hover {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 #7DA8FF, stop:1 #5A88FF);
            }
            QPushButton#send:disabled {
                background: rgba(255,255,255,12);
                border-color: transparent; color: #5E6A7C;
            }
            QPushButton#edit {
                background: transparent; color: #B8C3D4;
                border: 1px solid rgba(255,255,255,28);
                padding: 7px 12px;
            }
            QPushButton#edit:hover { background: rgba(255,255,255,12); }
            QPushButton#cancel {
                background: transparent; border: none; padding: 7px 10px;
                color: #94A0B3;
            }
            QPushButton#cancel:hover { color: #F3F6FC; }
            QPushButton#close {
                background: transparent; border: none; color: #7F8DA3;
                font-size: 12px; padding: 0; border-radius: 12px;
            }
            QPushButton#close:hover { background: rgba(255,255,255,20); color: #F3F6FC; }
            """
        )
        self._set_dot("#5B8CFF")

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        gradient = QLinearGradient(0, 0, 0, self.height())
        gradient.setColorAt(0.0, QColor(29, 34, 44, 250))
        gradient.setColorAt(1.0, QColor(17, 21, 28, 250))
        painter.setPen(QPen(QColor(255, 255, 255, 28), 1))
        painter.setBrush(gradient)
        painter.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 16, 16)
        painter.setPen(QPen(QColor(255, 255, 255, 18), 1))
        painter.drawLine(18, 1, max(18, self.width() - 18), 1)
        painter.end()

    def _set_dot(self, color: str) -> None:
        self._dot.setStyleSheet(f"background: {color}; border-radius: 4px;")

    def _set_buttons(self, visible: bool, send_enabled: bool = True) -> None:
        self._send.setVisible(visible)
        self._cancel.setVisible(visible)
        self._send.setEnabled(send_enabled)

    def _fit(self) -> None:
        self.layout().activate()
        self.adjustSize()

    def show_recording(self, auto_stop: bool = True) -> None:
        self._set_dot("#FF5D6C")
        self._title.setText("正在聆听")
        if auto_stop:
            self._body.setText("说话时这里会实时出字，停顿一下会自动结束。")
            self._hint.setText("停顿自动结束 · 也可点“取消”放弃")
        else:
            self._body.setText(f"说话时这里会实时出字，再按 {self._hotkey_label} 或点击结束。")
            self._hint.setText("点击“取消”放弃这次录音")
        self._live_title.show()
        self._live.clear()
        self._live.show()
        self._meta.setText("")
        self._edit.hide()
        self._set_buttons(True, send_enabled=False)
        self._send.setVisible(False)
        self._fit()

    def set_hotkey_label(self, label: str) -> None:
        self._hotkey_label = label or "Ctrl+Space"

    def show_processing(self) -> None:
        self._set_dot("#5B8CFF")
        self._title.setText("正在识别")
        self._body.setText("正在整理最终文字…")
        self._meta.setText("")
        self._hint.setText("")
        self._edit.hide()
        self._set_buttons(False)
        self._fit()

    def set_live_text(self, text: str) -> None:
        self._live.setPlainText(text)
        scrollbar = self._live.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def show_preview(self, text: str, auto_send: bool = False) -> None:
        self._set_dot("#5B8CFF")
        self._title.setText("确认后发送" if auto_send else "确认后填入")
        self._body.setText(text if len(text) <= 600 else text[:600] + "…")
        self._live_title.hide()
        self._live.hide()
        self._meta.setText("当前对话  ·  填入并发送" if auto_send else "当前对话  ·  填入输入框")
        self._hint.setText(
            "识别有误可点“修改”；点击“发送”后自动回车"
            if auto_send
            else "识别有误可点“修改”；点击“填入”后按 Enter 发送"
        )
        self._send.setText("发送" if auto_send else "填入")
        self._edit.show()
        self._set_buttons(True, send_enabled=True)
        self._fit()

    def update_preview_text(self, text: str) -> None:
        self._body.setText(text if len(text) <= 600 else text[:600] + "…")
        self._fit()

    def show_sending(self) -> None:
        self._set_dot("#4ADE80")
        self._title.setText("正在填入")
        self._body.setText("把文字放进当前对话的输入框…")
        self._live_title.hide()
        self._live.hide()
        self._meta.setText("")
        self._edit.hide()
        self._set_buttons(False)
        self._fit()

    def show_sent(self) -> None:
        self._set_dot("#4ADE80")
        self._title.setText("已发送")
        self._body.setText("语音任务已进入当前对话。")
        self._live_title.hide()
        self._live.hide()
        self._meta.setText("当前对话")
        self._hint.setText("")
        self._edit.hide()
        self._set_buttons(False)
        self._fit()

    def show_filled(self) -> None:
        self._set_dot("#4ADE80")
        self._title.setText("已填入输入框")
        self._body.setText("文字已放进当前对话的输入框。")
        self._live_title.hide()
        self._live.hide()
        self._meta.setText("当前对话")
        self._hint.setText("回到输入框按 Enter 发送")
        self._edit.hide()
        self._set_buttons(False)
        self._fit()

    def show_error(self, message: str) -> None:
        self._set_dot("#F5A524")
        self._title.setText("出错了")
        self._body.setText(message)
        self._live_title.hide()
        self._live.hide()
        self._meta.setText("")
        self._hint.setText("请先点一下输入框，再点“发送”重试")
        self._edit.hide()
        self._set_buttons(True, send_enabled=False)
        self._send.setVisible(False)
        self._cancel.setText("关闭")
        self._fit()

    def reset_buttons(self) -> None:
        self._set_dot("#5B8CFF")
        self._cancel.setText("取消")
        self._send.setText("发送")
        self._send.setEnabled(True)
        self._send.setVisible(True)
        self._edit.hide()
        self._live_title.hide()
        self._live.hide()

    def set_time(self, seconds: float, auto_stop: bool = True) -> None:
        if auto_stop:
            self._hint.setText(f"已录 {seconds:0.1f} 秒 · 停顿自动结束")
        else:
            self._hint.setText(f"已录 {seconds:0.1f} 秒 · 再按 {self._hotkey_label} 或点击结束")


class DragBar(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._press = None
        self._origin = None

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._press = event.globalPosition().toPoint()
            self._origin = self.window().pos()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._press is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.window().move(self._origin + event.globalPosition().toPoint() - self._press)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._press = None
        super().mouseReleaseEvent(event)


class EditDialog(QDialog):
    def __init__(self, text: str) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setModal(True)
        self.resize(520, 286)

        self._bar = DragBar(self)
        self._bar.setFixedHeight(36)
        dot = QLabel()
        dot.setFixedSize(7, 7)
        dot.setStyleSheet("background: #5B8CFF; border-radius: 3px;")
        title = QLabel("修改识别文字")
        title.setObjectName("dialogTitle")
        close = QPushButton("✕")
        close.setObjectName("dialogClose")
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.setFixedSize(24, 24)
        close.clicked.connect(self.reject)
        bar_layout = QHBoxLayout(self._bar)
        bar_layout.setContentsMargins(16, 0, 12, 0)
        bar_layout.setSpacing(8)
        bar_layout.addWidget(dot)
        bar_layout.addWidget(title)
        bar_layout.addStretch(1)
        bar_layout.addWidget(close)

        self._edit = QPlainTextEdit(text)
        self._edit.setReadOnly(False)
        self._edit.selectAll()
        self._edit.setFocus()
        self._edit.setStyleSheet(
            """
            QPlainTextEdit {
                background: #0E1117; color: #E9EFF9;
                border: 1px solid rgba(255,255,255,20);
                border-radius: 10px; padding: 10px; font-size: 14px;
                selection-background-color: #5B8CFF;
                selection-color: #FFFFFF;
            }
            QScrollBar:vertical { background: transparent; width: 6px; margin: 2px; }
            QScrollBar::handle:vertical {
                background: rgba(255,255,255,40); border-radius: 3px; min-height: 20px;
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
            """
        )

        hint = QLabel("Ctrl+Enter 确定")
        hint.setObjectName("dialogHint")
        cancel = QPushButton("取消")
        cancel.setObjectName("dialogCancel")
        cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel.clicked.connect(self.reject)
        ok = QPushButton("确定")
        ok.setObjectName("dialogOk")
        ok.setCursor(Qt.CursorShape.PointingHandCursor)
        ok.setDefault(True)
        ok.clicked.connect(self.accept)

        footer = QHBoxLayout()
        footer.setContentsMargins(0, 0, 0, 0)
        footer.setSpacing(8)
        footer.addWidget(hint)
        footer.addStretch(1)
        footer.addWidget(cancel)
        footer.addWidget(ok)

        content = QVBoxLayout()
        content.setContentsMargins(16, 4, 16, 14)
        content.setSpacing(10)
        content.addWidget(self._edit)
        content.addLayout(footer)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._bar)
        layout.addLayout(content)

        self.setStyleSheet(
            """
            QWidget { font-family: "Microsoft YaHei UI", "Segoe UI"; }
            QLabel#dialogTitle { color: #F3F6FC; font-size: 14px; font-weight: 600; }
            QLabel#dialogHint { color: #6C788B; font-size: 10px; }
            QPushButton#dialogOk {
                color: #FFFFFF; border: 1px solid rgba(255,255,255,40);
                border-radius: 9px; padding: 7px 22px; font-size: 12px;
                font-weight: 600;
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 #6C9BFF, stop:1 #4B7BFF);
            }
            QPushButton#dialogOk:hover {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 #7DA8FF, stop:1 #5A88FF);
            }
            QPushButton#dialogCancel {
                background: transparent; border: none; padding: 7px 12px;
                color: #94A0B3; font-size: 12px;
            }
            QPushButton#dialogCancel:hover { color: #F3F6FC; }
            QPushButton#dialogClose {
                background: transparent; border: none; color: #7F8DA3;
                font-size: 12px; padding: 0; border-radius: 12px;
            }
            QPushButton#dialogClose:hover { background: rgba(255,255,255,20); color: #F3F6FC; }
            """
        )

        shortcut = QShortcut(QKeySequence("Ctrl+Return"), self)
        shortcut.activated.connect(self.accept)
        self._raise_timer = QTimer(self)
        self._raise_timer.setInterval(200)
        self._raise_timer.timeout.connect(self._keep_front)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        gradient = QLinearGradient(0, 0, 0, self.height())
        gradient.setColorAt(0.0, QColor(30, 35, 45, 252))
        gradient.setColorAt(1.0, QColor(17, 21, 28, 252))
        painter.setPen(QPen(QColor(255, 255, 255, 30), 1))
        painter.setBrush(gradient)
        painter.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 16, 16)
        painter.setPen(QPen(QColor(255, 255, 255, 18), 1))
        painter.drawLine(18, 1, max(18, self.width() - 18), 1)
        painter.end()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        win32.bring_to_front(int(self.winId()))
        self._raise_timer.start()

    def hideEvent(self, event) -> None:
        self._raise_timer.stop()
        super().hideEvent(event)

    def _keep_front(self) -> None:
        win32.keep_topmost(int(self.winId()))
        self.raise_()

    def text(self) -> str:
        return self._edit.toPlainText().strip()


class AsrWorker(QThread):
    done = Signal(str)
    failed = Signal(str)

    def __init__(self, asr: SenseVoiceAsr, samples) -> None:
        super().__init__()
        self._asr = asr
        self._samples = samples

    def run(self) -> None:
        try:
            self.done.emit(self._asr.transcribe(self._samples))
        except Exception as exc:
            log.exception("ASR failed")
            self.failed.emit(str(exc))


class PartialWorker(QThread):
    done = Signal(int, str)
    failed = Signal(int, str)

    def __init__(self, asr: SenseVoiceAsr, samples, generation: int) -> None:
        super().__init__()
        self._asr = asr
        self._samples = samples
        self._generation = generation

    def run(self) -> None:
        try:
            self.done.emit(self._generation, self._asr.transcribe(self._samples))
        except Exception as exc:
            log.exception("partial ASR failed")
            self.failed.emit(self._generation, str(exc))


class InjectWorker(QThread):
    done = Signal()
    failed = Signal(str)

    def __init__(self, hwnd: int, text: str, click_point: tuple[int, int], press_enter: bool) -> None:
        super().__init__()
        self._hwnd = hwnd
        self._text = text
        self._click_point = click_point
        self._press_enter = press_enter

    def run(self) -> None:
        try:
            InputInjector(self._hwnd).send(self._text, self._click_point, self._press_enter)
            self.done.emit()
        except InjectError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            log.exception("inject failed")
            self.failed.emit(str(exc))


class OverlayController(QObject):
    def __init__(self, app: QApplication, config: Config) -> None:
        super().__init__()
        self.app = app
        self.config = config
        self.asr = SenseVoiceAsr(
            model_dir=config.model_dir,
            num_threads=config.num_threads,
            language=config.language,
            use_itn=config.use_itn,
            sample_rate=config.sample_rate,
        )
        self.recorder = Recorder(config.sample_rate, config.input_device)
        self.lexicon = Lexicon(config.lexicon_path)
        log.info("lexicon loaded: %s entries", self.lexicon.count)
        self.cues = Cues(config.cues, config.cue_volume)
        self._vad = None
        vad_path = Path(config.vad_model)
        if not vad_path.is_absolute():
            vad_path = PROJECT_ROOT / vad_path
        try:
            self._vad = SileroVad(
                vad_path,
                threshold=config.vad_threshold,
                min_silence_ms=config.vad_min_silence_ms,
                min_speech_ms=config.vad_min_speech_ms,
                max_speech_seconds=config.max_seconds,
                sample_rate=config.sample_rate,
            )
            log.info("Silero VAD ready")
        except Exception as exc:
            log.warning("Silero VAD unavailable, using energy VAD: %s", exc)

        self.button = VoiceButton(config.button_size)
        self.panel = VoicePanel(config.panel_width)
        self.button.clicked.connect(self._on_button)
        self.button.hotkey.connect(self._on_hotkey)
        self.button.moved.connect(self._position_panel)
        self.button.drag_done.connect(self._on_drag_done)
        self.button.context_menu.connect(self._show_menu)
        self.panel.send_requested.connect(self._send)
        self.panel.cancel_requested.connect(self._cancel)
        self.panel.edit_requested.connect(self._edit_text)

        self.window: win32.WindowInfo | None = None
        self._last_find = 0.0
        self._last_window_seen = time.monotonic()
        self._visible = False
        self._shown_once = False
        self._fade: QPropertyAnimation | None = None
        self._panel_fade: QPropertyAnimation | None = None
        self._quitting = False
        self._state = STATE_IDLE
        self._offset_right, self._offset_bottom = self._load_offset()
        self._asr_worker: AsrWorker | None = None
        self._partial_worker: PartialWorker | None = None
        self._partial_generation = 0
        self._inject_worker: InjectWorker | None = None
        self._preview_auto_send = self.config.auto_send
        self._press_enter = False
        self._speech_started = False
        self._speech_started_at = 0.0
        self._silence_started_at = 0.0
        self._hotkey_id = 1
        self._hotkey_label = ""
        self._hotkey_registered = False
        self._text = ""

        self.tick_timer = QTimer(self)
        self.tick_timer.setInterval(150)
        self.tick_timer.timeout.connect(self._tick)
        self.tick_timer.start()

        self.level_timer = QTimer(self)
        self.level_timer.setInterval(60)
        self.level_timer.timeout.connect(self._update_level)

        self.max_timer = QTimer(self)
        self.max_timer.setSingleShot(True)
        self.max_timer.timeout.connect(self._stop_recording)

        self.hide_timer = QTimer(self)
        self.hide_timer.setSingleShot(True)
        self.hide_timer.timeout.connect(self._reset_idle)

        self._partial_timer = QTimer(self)
        self._partial_timer.setInterval(900)
        self._partial_timer.timeout.connect(self._partial_tick)

        self._hotkey_registered = self._register_hotkey()
        self.panel.set_hotkey_label(self._hotkey_label or "Ctrl+Space")

        self._tray = self._create_tray()
        self._tick(force=True)

    def _create_tray(self) -> QSystemTrayIcon:
        tray = QSystemTrayIcon(QIcon(mic_pixmap(64, "#e8edf5")))
        tray.setToolTip("Kimi Voice · 点击麦克风说话")
        menu = QMenu()
        self._style_menu(menu)
        show_action = menu.addAction("显示悬浮按钮")
        show_action.triggered.connect(self._show_override)
        config_action = menu.addAction("打开配置")
        config_action.triggered.connect(self._open_config)
        lexicon_action = menu.addAction("打开术语库")
        lexicon_action.triggered.connect(self._open_lexicon)
        reload_lexicon_action = menu.addAction("重新加载术语库")
        reload_lexicon_action.triggered.connect(self._reload_lexicon)
        reset_action = menu.addAction("重置按钮位置")
        reset_action.triggered.connect(self._reset_position)
        menu.addSeparator()
        quit_action = menu.addAction("退出")
        quit_action.triggered.connect(self._quit)
        tray.setContextMenu(menu)
        tray.activated.connect(self._on_tray_activated)
        if self.config.show_tray:
            tray.show()
        self._tray_menu = menu
        return tray

    def _load_offset(self) -> tuple[int, int]:
        try:
            data = json.loads(OFFSET_PATH.read_text("utf-8"))
            return int(data.get("right", self.config.margin_right)), int(
                data.get("bottom", self.config.margin_bottom)
            )
        except (OSError, ValueError, TypeError):
            return self.config.margin_right, self.config.margin_bottom

    def _save_offset(self) -> None:
        try:
            OFFSET_PATH.write_text(
                json.dumps(
                    {"right": self._offset_right, "bottom": self._offset_bottom},
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
        except OSError:
            log.exception("cannot save overlay offset")

    def _refresh_window(self, force: bool = False) -> None:
        now = time.monotonic()
        if not force and self.window and win32.is_window(self.window.hwnd) and now - self._last_find < 1.0:
            return
        found = win32.find_window(self.config.process_name, self.config.window_title, None)
        if found is None:
            found = win32.find_window(self.config.process_name, None, None)
        if found is not None and (self.window is None or self.window.hwnd != found.hwnd):
            log.info("attached to %s pid=%s rect=%s", found.title, found.pid, found.visible_rect)
        self.window = found
        self._last_find = now

    def _busy(self) -> bool:
        return self._state != STATE_IDLE

    def _tick(self, force: bool = False) -> None:
        self._refresh_window(force)
        if self.window is None:
            if self.config.quit_when_kimi_closes and time.monotonic() - self._last_window_seen > 30:
                log.info("Kimi Code not found for 30s; exiting")
                self._quit()
                return
            self._hide()
            return
        self._last_window_seen = time.monotonic()
        if self.window.minimized:
            self._hide()
            return
        if not self.button.is_dragging():
            self._position_button()
        if not self.config.always_visible and not self._busy():
            center_x, center_y = self._physical_point(
                self.button.x() + self.button.width() // 2,
                self.button.y() + self.button.height() // 2,
            )
            below = win32.window_below(int(self.button.winId()), center_x, center_y, os.getpid())
            root = win32.root_window(below)
            if root != self.window.hwnd and win32.pid_for_window(root) != self.window.pid:
                self._hide()
                return
        if not self._visible:
            self._show()
        if self.panel.isVisible():
            self._position_panel()
        if self.button.isVisible():
            win32.keep_topmost(int(self.button.winId()))
        if self.panel.isVisible():
            win32.keep_topmost(int(self.panel.winId()))

    def _show(self) -> None:
        self.button.setWindowOpacity(1.0)
        self.button.show()
        win32.apply_overlay_styles(int(self.button.winId()))
        win32.show_no_activate(int(self.button.winId()))
        self.button.raise_()
        self._visible = True

    def _hide(self) -> None:
        self.panel.hide()
        self.button.hide()
        self._visible = False

    def _position_button(self) -> None:
        if self.window is None:
            return
        rect = self._logical_rect()
        width, height = self.button.width(), self.button.height()
        x = rect.right - self._offset_right - width
        y = rect.bottom - self._offset_bottom - height
        x = max(rect.left + 8, min(x, rect.right - width - 8))
        y = max(rect.top + 8, min(y, rect.bottom - height - 8))
        if self.button.pos().x() != x or self.button.pos().y() != y:
            self.button.move(x, y)

    def _logical_rect(self) -> win32.Rect:
        if self.window is None:
            return win32.Rect(0, 0, 0, 0)
        scale = max(1.0, self.button.devicePixelRatioF())
        rect = self.window.visible_rect
        left = int(rect.left / scale)
        top = int(rect.top / scale)
        right = int(rect.right / scale)
        bottom = int(rect.bottom / scale)
        screen = self.app.primaryScreen()
        if screen is not None:
            area = screen.availableGeometry()
            left = max(left, area.left())
            top = max(top, area.top())
            right = min(right, area.right() + 1)
            bottom = min(bottom, area.bottom() + 1)
        if right <= left or bottom <= top:
            return win32.Rect(0, 0, 1707, 1067)
        return win32.Rect(left, top, right, bottom)

    def _physical_point(self, x: int, y: int) -> tuple[int, int]:
        if self.window is None:
            return x, y
        scale = max(1.0, self.button.devicePixelRatioF())
        return int(x * scale), int(y * scale)

    def _position_panel(self) -> None:
        if self.window is None or not self.panel.isVisible():
            return
        rect = self._logical_rect()
        self.panel.adjustSize()
        width, height = self.panel.width(), self.panel.height()
        x = self.button.x() + self.button.width() - width
        y = self.button.y() - height - 8
        if y < rect.top + 8:
            y = self.button.y() + self.button.height() + 8
        x = max(rect.left + 8, min(x, rect.right - width - 8))
        y = max(rect.top + 8, min(y, rect.bottom - height - 8))
        self.panel.move(x, y)

    def _show_panel(self) -> None:
        self.panel.setWindowOpacity(1.0)
        self.panel.show()
        win32.apply_overlay_styles(int(self.panel.winId()))
        win32.show_no_activate(int(self.panel.winId()))
        self.panel.raise_()
        self._position_panel()

    def _on_button(self) -> None:
        if self._state == STATE_IDLE:
            self._start_recording()
        elif self._state == STATE_LISTENING:
            self._stop_recording()
        elif self._state == STATE_PREVIEW:
            self._cancel()
            self._start_recording()

    def _register_hotkey(self) -> bool:
        hwnd = int(self.button.winId())
        candidates = [
            ("Ctrl+Space", win32.MOD_CONTROL | win32.MOD_NOREPEAT),
            ("Ctrl+Shift+Space", win32.MOD_CONTROL | win32.MOD_SHIFT | win32.MOD_NOREPEAT),
            ("Ctrl+Alt+Space", win32.MOD_CONTROL | win32.MOD_ALT | win32.MOD_NOREPEAT),
        ]
        for label, modifiers in candidates:
            if win32.register_hotkey(hwnd, self._hotkey_id, modifiers, win32.VK_SPACE):
                self._hotkey_label = label
                log.info("global hotkey registered: %s", label)
                return True
            log.warning("global hotkey unavailable: %s", label)
        log.error("no global hotkey could be registered")
        return False

    def _on_hotkey(self) -> None:
        if self.window is not None and self.window.minimized:
            win32.restore_window(self.window.hwnd)
        if self._state == STATE_IDLE:
            self._start_recording()
        elif self._state == STATE_LISTENING:
            self._stop_recording()

    def _partial_tick(self) -> None:
        if self._state != STATE_LISTENING or self._partial_worker is not None:
            return
        try:
            samples = self.recorder.snapshot()
        except Exception:
            log.exception("cannot snapshot recording")
            return
        if samples.size < int(self.config.sample_rate * 0.7):
            return
        worker = PartialWorker(self.asr, samples, self._partial_generation)
        self._partial_worker = worker
        worker.done.connect(self._on_partial_done)
        worker.failed.connect(self._on_partial_failed)
        worker.finished.connect(self._on_partial_finished)
        worker.finished.connect(worker.deleteLater)
        worker.start()

    def _on_partial_done(self, generation: int, text: str) -> None:
        if generation != self._partial_generation or self._state != STATE_LISTENING:
            return
        text = format_spoken(text or "")
        text = self.lexicon.apply(text)
        if text:
            self.panel.set_live_text(text)

    def _on_partial_failed(self, generation: int, message: str) -> None:
        log.warning("partial ASR failed: %s", message)

    def _on_partial_finished(self) -> None:
        self._partial_worker = None

    def _start_recording(self) -> None:
        self.hide_timer.stop()
        self._text = ""
        self._preview_auto_send = self.config.auto_send
        self._press_enter = False
        self._speech_started = False
        self._speech_started_at = 0.0
        self._silence_started_at = 0.0
        self.panel.reset_buttons()
        self.panel.show_recording(self.config.auto_stop)
        self._show_panel()
        self._state = STATE_LISTENING
        self.button.set_state(STATE_LISTENING)
        self.cues.start()
        QTimer.singleShot(180, self._begin_capture)

    def _begin_capture(self) -> None:
        if self._state != STATE_LISTENING or self.recorder.recording:
            return
        if self._vad is not None:
            self._vad.reset()
        try:
            self.recorder.start()
        except Exception as exc:
            log.exception("cannot start recording")
            self._state = STATE_IDLE
            self.button.set_state(STATE_IDLE)
            self.panel.show_error(str(exc))
            return
        self.level_timer.start()
        self.max_timer.start(int(self.config.max_seconds * 1000))
        self._partial_generation += 1
        self._partial_timer.start()

    def _update_level(self) -> None:
        level = self.recorder.level
        self.button.set_level(level)
        if self._state != STATE_LISTENING:
            return
        seconds = self.recorder.seconds
        self.panel.set_time(seconds, self.config.auto_stop)
        if not self.config.auto_stop:
            return
        if self._vad is not None:
            try:
                ended = self._vad.feed(self.recorder.snapshot())
            except Exception:
                log.exception("VAD failed; falling back to energy VAD")
                self._vad = None
            else:
                if ended:
                    self._stop_recording()
                return
        now = time.monotonic()
        if level >= self.config.level_threshold:
            self._silence_started_at = 0.0
            if not self._speech_started:
                self._speech_started = True
                self._speech_started_at = now
            return
        if not self._speech_started:
            return
        if (now - self._speech_started_at) * 1000 < self.config.min_speech_ms:
            return
        if self._silence_started_at == 0.0:
            self._silence_started_at = now
        elif (now - self._silence_started_at) * 1000 >= self.config.silence_ms:
            self._stop_recording()

    def _stop_recording(self) -> None:
        if self._state != STATE_LISTENING:
            return
        self.level_timer.stop()
        self.max_timer.stop()
        self._partial_timer.stop()
        self._partial_generation += 1
        self._speech_started = False
        self._speech_started_at = 0.0
        self._silence_started_at = 0.0
        samples = self.recorder.stop()
        self.cues.stop()
        self.button.set_level(0.0)
        if samples.size < int(self.config.sample_rate * 0.25):
            self._state = STATE_IDLE
            self.button.set_state(STATE_IDLE)
            self.panel.show_error("录音太短，请点击按钮后再说。")
            return
        self._state = STATE_PROCESSING
        self.button.set_state(STATE_PROCESSING)
        self.panel.show_processing()
        self._position_panel()
        self._asr_worker = AsrWorker(self.asr, samples)
        self._asr_worker.done.connect(self._on_asr_done)
        self._asr_worker.failed.connect(self._on_asr_failed)
        self._asr_worker.finished.connect(self._asr_worker.deleteLater)
        self._asr_worker.start()

    def _on_asr_done(self, text: str) -> None:
        if self._state != STATE_PROCESSING:
            return
        raw = (text or "").strip()
        if not raw:
            self._on_asr_failed("没有识别到文字，请靠近麦克风重试。")
            return
        text, action = apply_spoken(self.lexicon.apply(raw))
        if action == "cancel":
            self._cancel()
            return
        if not text:
            self._on_asr_failed("没有可发送或填入的内容。")
            return
        self._text = text
        self._state = STATE_PREVIEW
        self.button.set_state(STATE_PREVIEW)
        if self.config.direct_insert:
            if self.window is None:
                self._on_asr_failed("未找到 Kimi Code 窗口。")
                return
            if action == "fill":
                self._preview_auto_send = False
                self._send(force_enter=False)
            elif action == "send" or self.config.auto_send:
                self._preview_auto_send = True
                self._send(force_enter=True)
            else:
                self._preview_auto_send = False
                self._send(force_enter=False)
            return
        if action == "fill":
            self._preview_auto_send = False
            self.panel.show_preview(text, False)
            self._position_panel()
        elif action == "send":
            self._preview_auto_send = True
            self._send(force_enter=True)
        else:
            self._preview_auto_send = self.config.auto_send
            self.panel.show_preview(text, self._preview_auto_send)
            self._position_panel()

    def _on_asr_failed(self, message: str) -> None:
        if self._state != STATE_PROCESSING:
            return
        self._preview_auto_send = self.config.auto_send
        self._press_enter = False
        self._state = STATE_IDLE
        self.button.set_state(STATE_IDLE)
        self.panel.show_error(message)
        self._position_panel()

    def _send(self, force_enter: bool | None = None) -> None:
        if self._state != STATE_PREVIEW or not self._text or self.window is None:
            return
        press_enter = self._preview_auto_send if force_enter is None else force_enter
        self._press_enter = press_enter
        self._state = STATE_SENDING
        self.button.set_state(STATE_SENDING)
        self.panel.show_sending()
        self._position_panel()
        logical = self._logical_rect()
        scale = max(1.0, self.button.devicePixelRatioF())
        width = max(1, logical.right - logical.left)
        height = max(1, logical.bottom - logical.top)
        click_x = logical.left + int(width * self.config.anchor_x_ratio)
        click_y = logical.bottom - self.config.anchor_bottom
        click_x = max(logical.left + 20, min(click_x, logical.right - 20))
        click_y = max(logical.top + 20, min(click_y, logical.bottom - 20))
        button_left = self.button.x()
        button_top = self.button.y()
        button_right = button_left + self.button.width()
        button_bottom = button_top + self.button.height()
        if button_left - 8 <= click_x <= button_right + 8 and button_top - 8 <= click_y <= button_bottom + 8:
            click_x = max(logical.left + 20, button_left - self.button.width() - 24)
        click_point = (
            int(click_x * scale),
            int(click_y * scale),
        )
        log.info(
            "inject click=%s logical_rect=%s ratio=%.2f bottom=%s",
            click_point,
            (logical.left, logical.top, logical.right, logical.bottom),
            self.config.anchor_x_ratio,
            self.config.anchor_bottom,
        )
        self._inject_worker = InjectWorker(
            self.window.hwnd,
            self._text,
            click_point,
            press_enter,
        )
        self._inject_worker.done.connect(self._on_sent)
        self._inject_worker.failed.connect(self._on_send_failed)
        self._inject_worker.finished.connect(self._inject_worker.deleteLater)
        self._inject_worker.start()

    def _on_sent(self) -> None:
        self._state = STATE_IDLE
        self.button.set_state(STATE_IDLE)
        if self._press_enter:
            self.panel.show_sent()
            self.hide_timer.start(2500)
        else:
            self.panel.show_filled()
            self.hide_timer.start(4500)
        self._position_panel()

    def _edit_text(self) -> None:
        if self._state != STATE_PREVIEW or not self._text:
            return
        self.panel.hide()
        dialog = EditDialog(self._text)
        dialog.move(self.panel.x() + 24, self.panel.y() + 24)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        edited = dialog.text() if accepted else ""
        self.panel.show_preview(self._text, self._preview_auto_send)
        if accepted and edited:
            self._text = edited
            self.panel.update_preview_text(edited)
        self._show_panel()
        self._position_panel()

    def _on_send_failed(self, message: str) -> None:
        self._state = STATE_PREVIEW
        self.button.set_state(STATE_PREVIEW)
        self.panel.show_error(message)
        self._position_panel()

    def _reset_idle(self) -> None:
        self._partial_timer.stop()
        self._partial_generation += 1
        self._speech_started = False
        self._speech_started_at = 0.0
        self._silence_started_at = 0.0
        self._preview_auto_send = self.config.auto_send
        self._press_enter = False
        self._state = STATE_IDLE
        self._text = ""
        self.button.set_state(STATE_IDLE)
        self.panel.reset_buttons()
        self.panel.hide()

    def _cancel(self) -> None:
        if self._state == STATE_LISTENING:
            self.level_timer.stop()
            self.max_timer.stop()
            self.recorder.cancel()
        self._partial_timer.stop()
        self._partial_generation += 1
        self.hide_timer.stop()
        self._reset_idle()
        self._tick()

    def _on_drag_done(self) -> None:
        if self.window is not None:
            logical = self._logical_rect()
            native = win32._rect(int(self.button.winId()))
            self._offset_right = max(0, int(round(logical.right - native.right)))
            self._offset_bottom = max(0, int(round(logical.bottom - native.bottom)))
            self._save_offset()
        self._position_panel()

    def _show_menu(self, pos: QPoint) -> None:
        menu = QMenu()
        self._style_menu(menu)
        show_action = menu.addAction("显示悬浮按钮")
        show_action.triggered.connect(self._show_override)
        config_action = menu.addAction("打开配置")
        config_action.triggered.connect(self._open_config)
        lexicon_action = menu.addAction("打开术语库")
        lexicon_action.triggered.connect(self._open_lexicon)
        reload_lexicon_action = menu.addAction("重新加载术语库")
        reload_lexicon_action.triggered.connect(self._reload_lexicon)
        reset_action = menu.addAction("重置按钮位置")
        reset_action.triggered.connect(self._reset_position)
        menu.addSeparator()
        quit_action = menu.addAction("退出")
        quit_action.triggered.connect(self._quit)
        menu.exec(pos)

    def _style_menu(self, menu: QMenu) -> None:
        menu.setStyleSheet(
            """
            QMenu {
                background: #1A1F28; color: #E7EDF7;
                border: 1px solid rgba(255,255,255,24);
                border-radius: 8px; padding: 6px;
            }
            QMenu::item { padding: 6px 18px; border-radius: 5px; }
            QMenu::item:selected { background: #2A3342; }
            QMenu::separator {
                height: 1px; background: rgba(255,255,255,16);
                margin: 4px 8px;
            }
            """
        )

    def _show_override(self) -> None:
        self._tick(force=True)
        if self.window is not None:
            self._show()
            self._position_button()

    def _reset_position(self) -> None:
        self._offset_right = self.config.margin_right
        self._offset_bottom = self.config.margin_bottom
        self._save_offset()
        self._position_button()
        self._position_panel()

    def _open_config(self) -> None:
        try:
            os.startfile(str(CONFIG_PATH))
        except OSError:
            log.exception("cannot open config")

    def _open_lexicon(self) -> None:
        path = self.lexicon.path
        try:
            if path is not None and path.exists():
                os.startfile(str(path))
            else:
                os.startfile(str(CONFIG_PATH.parent))
        except OSError:
            log.exception("cannot open lexicon")

    def _reload_lexicon(self) -> None:
        self.lexicon.reload()
        log.info("lexicon reloaded: %s entries", self.lexicon.count)

    def _on_tray_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.DoubleClick, QSystemTrayIcon.ActivationReason.Trigger):
            self._show_override()

    def _quit(self) -> None:
        if self._quitting:
            return
        self._quitting = True
        self.level_timer.stop()
        self.max_timer.stop()
        self._partial_timer.stop()
        self.tick_timer.stop()
        if self._hotkey_registered:
            try:
                win32.unregister_hotkey(int(self.button.winId()), self._hotkey_id)
            except Exception:
                log.exception("cannot unregister hotkey")
        try:
            self.recorder.cancel()
        except Exception:
            pass
        for worker in (self._partial_worker, self._asr_worker):
            if worker is not None:
                worker.wait(1500)
        self._tray.hide()
        self.button.hide()
        self.panel.hide()
        self.app.quit()

    def _preload(self) -> None:
        try:
            self.asr.preload()
            log.info("ASR model ready")
        except Exception:
            log.exception("ASR preload failed")

    def start(self) -> None:
        threading.Thread(target=self._preload, daemon=True).start()
        self._tick(force=True)
