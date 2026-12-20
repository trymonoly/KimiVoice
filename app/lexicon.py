from __future__ import annotations

import re
import tomllib
from pathlib import Path

_FALLBACK = {
    "kimi": "Kimi",
    "透肯": "token",
    "艾真特": "agent",
    "萨布agent": "subagent",
}


class Lexicon:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path
        self._mtime = 0.0
        self._mapping: dict[str, str] = {}
        self._lookup: dict[str, str] = {}
        self._pattern: re.Pattern[str] | None = None
        self.reload()

    @property
    def count(self) -> int:
        return len(self._mapping)

    def reload(self) -> None:
        mapping = dict(_FALLBACK)
        if self.path is not None and self.path.exists():
            try:
                data = tomllib.loads(self.path.read_text(encoding="utf-8"))
                replace = data.get("replace", {})
                if isinstance(replace, dict):
                    for source, target in replace.items():
                        if isinstance(source, str) and isinstance(target, str):
                            source = source.strip()
                            target = target.strip()
                            if source and target:
                                mapping[source] = target
                self._mtime = self.path.stat().st_mtime
            except Exception:
                pass
        self._mapping = mapping
        self._lookup = {key.casefold(): value for key, value in mapping.items()}
        self._pattern = self._compile(mapping)

    def _compile(self, mapping: dict[str, str]) -> re.Pattern[str] | None:
        variants = sorted(mapping, key=len, reverse=True)
        parts: list[str] = []
        for variant in variants:
            escaped = re.escape(variant)
            if all(ord(char) < 128 for char in variant):
                parts.append(f"(?<![A-Za-z0-9]){escaped}(?![A-Za-z0-9])")
            else:
                parts.append(escaped)
        if not parts:
            return None
        return re.compile("|".join(parts), re.IGNORECASE)

    def _maybe_reload(self) -> None:
        if self.path is None:
            return
        try:
            mtime = self.path.stat().st_mtime
        except OSError:
            return
        if mtime != self._mtime:
            self.reload()

    def apply(self, text: str) -> str:
        self._maybe_reload()
        if self._pattern is None:
            return text

        def replace(match: re.Match[str]) -> str:
            return self._lookup.get(match.group(0).casefold(), match.group(0))

        return self._pattern.sub(replace, text)
