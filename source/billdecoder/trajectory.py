"""Append-only log of every model call (the 'LLM trajectory' the guide asks for).

Each line in logs/trajectory/<date>.jsonl holds the prompts sent, the model's
response and any tool calls. Image bytes are replaced by a short hash so the
log stays small and readable.
"""
from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_lock = threading.Lock()


def _scrub(obj: Any) -> Any:
    """Replace base64 image payloads with a placeholder."""
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if k in {"data", "url"} and isinstance(v, str) and len(v) > 500:
                out[k] = f"<image base64, {len(v)} chars>"
            else:
                out[k] = _scrub(v)
        return out
    if isinstance(obj, list):
        return [_scrub(x) for x in obj]
    return obj


def log_call(log_dir: Path, record: dict) -> None:
    try:
        folder = Path(log_dir) / "trajectory"
        folder.mkdir(parents=True, exist_ok=True)
        now = datetime.now(timezone.utc)
        record = {"timestamp": now.isoformat(), **_scrub(record)}
        line = json.dumps(record, ensure_ascii=False, default=str)
        with _lock, open(folder / f"{now:%Y-%m-%d}.jsonl", "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except Exception:  # logging must never break the pipeline
        pass
