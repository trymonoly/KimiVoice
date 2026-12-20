from __future__ import annotations

import re

_SPOKEN_PUNCTUATION = {
    "逗号": "，",
    "句号": "。",
    "问号": "？",
    "感叹号": "！",
    "叹号": "！",
    "冒号": "：",
    "分号": "；",
    "换行": "\n",
    "空格": " ",
}

_LEADING_FILLER = re.compile(r"^(嗯+|呃+|那个|就是说)[，,\s]*")
_WHOLE_SEND = re.compile(r"^(发送|提交)[。.!！]?$")
_WHOLE_FILL = re.compile(r"^(填入|只填入)[。.!！]?$")
_TRAILING_COMMAND = re.compile(r"[，,。.\s]+(发送|提交|填入|只填入)[。.!！]?$")
_WHOLE_CANCEL = re.compile(r"^(取消|算了|不要了|清空)[。.!！]?$")
_SPACE_BEFORE_PUNCT = re.compile(r"\s+([，。？！：；])")
_SPACE_AFTER_PUNCT = re.compile(r"([，。？！：；])\s+")


def format_spoken(text: str) -> str:
    text = text.strip()
    for word, mark in _SPOKEN_PUNCTUATION.items():
        text = text.replace(word, mark)
    text = _SPACE_BEFORE_PUNCT.sub(r"\1", text)
    text = _SPACE_AFTER_PUNCT.sub(r"\1", text)
    while True:
        stripped = _LEADING_FILLER.sub("", text)
        if stripped == text:
            break
        text = stripped
    return text.strip()


def apply_spoken(text: str) -> tuple[str, str | None]:
    text = format_spoken(text)
    if not text:
        return "", None

    if _WHOLE_CANCEL.fullmatch(text):
        return "", "cancel"
    if _WHOLE_SEND.fullmatch(text):
        return "", "send"
    if _WHOLE_FILL.fullmatch(text):
        return "", "fill"

    action: str | None = None
    match = _TRAILING_COMMAND.search(text)
    if match:
        command = match.group(1)
        before = text[: match.start()].rstrip("，,。. \n")
        text = before
        action = "send" if command in ("发送", "提交") else "fill"

    return text.strip(), action
