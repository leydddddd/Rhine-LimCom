"""Source-tagged status logger writing to status.log and optional UI callback."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from threading import Lock
from typing import Callable


class AssistLogger:
    """Thread-safe line logger formatting `[HH:MM:SS] [SOURCE] msg` entries."""

    def __init__(
        self,
        log_dir: Path | None = None,
        on_line: Callable[[str], None] | None = None,
    ) -> None:
        self._log_file: Path | None = None
        if log_dir is not None:
            resolved = Path(log_dir)
            resolved.mkdir(parents=True, exist_ok=True)
            self._log_file = resolved / "status.log"
        self._on_line = on_line
        self._lock = Lock()

    def _emit(self, source: str, msg: str, level: str | None = None) -> str:
        timestamp = datetime.now().strftime("%H:%M:%S")
        tag = source.strip() or "App"
        prefix = f"[{timestamp}] [{tag}]"
        line = f"{prefix} [{level}] {msg}" if level else f"{prefix} {msg}"
        with self._lock:
            if self._log_file is not None:
                with self._log_file.open("a", encoding="utf-8") as handle:
                    handle.write(line + "\n")
            if self._on_line is not None:
                self._on_line(line)
        return line

    def info(self, source: str, msg: str) -> str:
        """Emit an informational log entry."""
        return self._emit(source, msg)

    def warning(self, source: str, msg: str) -> str:
        """Emit a warning log entry."""
        return self._emit(source, msg, level="WARN")

    def error(self, source: str, msg: str) -> str:
        """Emit an error log entry."""
        return self._emit(source, msg, level="ERROR")
