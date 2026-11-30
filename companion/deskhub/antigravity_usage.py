"""Google Antigravity token usage across App, IDE, and CLI transcripts.

Antigravity writes conversation transcripts under ~/.gemini/ across up to three
surface folders:
  - ~/.gemini/antigravity/brain/**/.system_generated/logs/transcript.jsonl (App)
  - ~/.gemini/antigravity-ide/brain/**/.system_generated/logs/transcript.jsonl (IDE)
  - ~/.gemini/antigravity-cli/brain/**/.system_generated/logs/transcript.jsonl (CLI)

Only token counts, model names and timestamps are read; message text is never
looked at or sent. Files are tracked by (mtime_ns, size) and re-parsed cleanly
on change so in-place status updates and atomic rewrites are never missed.
"""
import datetime as dt
import json
import logging
import os
import pathlib
import time

from .antigravity_live import STATUS_FILE, read_status_file

log = logging.getLogger(__name__)

BLOCK = dt.timedelta(hours=5)
HISTORY_DAYS = 7
SURFACE_DIRS = ("antigravity", "antigravity-ide", "antigravity-cli")

_MODEL_SUFFIXES = {"low", "medium", "high", "thinking", "preview", "latest"}


def gemini_root(configured: str = "") -> pathlib.Path:
    """Base directory containing Antigravity's surface folders (or a single surface folder)."""
    if configured and configured.strip():
        return pathlib.Path(configured.strip()).expanduser()
    env = os.environ.get("ANTIGRAVITY_HOME")
    if env and env.strip():
        return pathlib.Path(env.strip()).expanduser()
    return pathlib.Path.home() / ".gemini"


def antigravity_roots(configured: str = "") -> list[pathlib.Path]:
    """Return existing Antigravity surface directories to scan for brain/ transcripts."""
    base = gemini_root(configured)
    if (base / "brain").is_dir():
        return [base]
    found = [base / sub for sub in SURFACE_DIRS if (base / sub).is_dir()]
    return found if found else ([base] if base.is_dir() else [])


def antigravity_installed(configured: str = "") -> bool:
    base = gemini_root(configured)
    if (base / "brain").is_dir():
        return True
    return any((base / sub).is_dir() for sub in SURFACE_DIRS)


def _model_name(model: str) -> str:
    """Short display name, e.g. "gemini-4-neon-medium" -> "Gemini 4 Neon" (15 characters at most)."""
    raw = (model or "").strip()
    if not raw:
        return "Other"
    low = raw.lower()
    for fam in ("fable", "opus", "sonnet", "haiku"):
        if fam in low:
            return f"Claude {fam.title()}"[:15]
    parts = [p for p in raw.split("-") if p]
    while len(parts) > 2 and parts[-1].lower() in _MODEL_SUFFIXES:
        parts.pop()
    if parts[0].lower() == "gpt" and len(parts) > 1:
        name = "GPT-" + parts[1]
        rest = parts[2:]
    elif parts[0].lower() == "gemini":
        name = "Gemini"
        rest = parts[1:]
    else:
        name = parts[0].upper() if len(parts[0]) <= 3 else parts[0].title()
        rest = parts[1:]
    if rest:
        name += " " + " ".join(p.title() for p in rest)
    return name[:15].rstrip()


def _parse_transcript(path: pathlib.Path) -> list[tuple[dt.datetime, str, int, int]]:
    """Parse one transcript.jsonl file cleanly from the start, deduplicated by step_index."""
    try:
        raw = path.read_bytes()
    except OSError:
        return []
    by_key: dict[object, tuple[dt.datetime, str, int, int]] = {}
    for line in raw.splitlines():
        if b'"PLANNER_RESPONSE"' not in line:
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if d.get("type") != "PLANNER_RESPONSE" or d.get("source") != "MODEL":
            continue
        if d.get("status") == "RUNNING":
            continue
        inp = d.get("input_tokens")
        out = d.get("output_tokens")
        cr = d.get("cache_read_tokens")
        cc = d.get("cache_creation_tokens")
        if not any(isinstance(v, (int, float)) for v in (inp, out, cr, cc)):
            continue
        stamp = d.get("created_at")
        try:
            ts = dt.datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        except (AttributeError, ValueError):
            continue
        step = d.get("step_index")
        key = step if step is not None else stamp
        out_i = int(out or 0)
        total = int(inp or 0) + out_i + int(cr or 0) + int(cc or 0)
        by_key[key] = (ts, _model_name(d.get("model") or ""), total, out_i)
    return list(by_key.values())


class AntigravityUsage:
    def __init__(self, home: str | pathlib.Path = "", live=None, status_file: pathlib.Path = STATUS_FILE):
        self.configured_home = str(home or "")
        self.live = live  # optional AntigravityLive
        self.status_file = status_file
        self._file_sig: dict[pathlib.Path, tuple[int, int]] = {}
        self._file_entries: dict[pathlib.Path, list[tuple[dt.datetime, str, int, int]]] = {}
        self._entries: list[tuple[dt.datetime, str, int, int]] = []

    def transcript_files(self):
        for root in antigravity_roots(self.configured_home):
            brain = root / "brain"
            if brain.is_dir():
                yield from brain.glob("**/.system_generated/logs/transcript.jsonl")

    def _scan(self):
        cutoff = time.time() - (HISTORY_DAYS + 1) * 86400
        seen_paths: set[pathlib.Path] = set()
        for path in self.transcript_files():
            try:
                st = path.stat()
            except OSError:
                continue
            if st.st_mtime < cutoff:
                continue
            seen_paths.add(path)
            sig = (st.st_mtime_ns, st.st_size)
            if self._file_sig.get(path) == sig:
                continue
            self._file_sig[path] = sig
            self._file_entries[path] = _parse_transcript(path)
        for stale in list(self._file_sig):
            if stale not in seen_paths:
                del self._file_sig[stale]
                self._file_entries.pop(stale, None)

    def _current_block(self, now: dt.datetime):
        start = None
        for e in self._entries:
            if start is None or e[0] >= start + BLOCK:
                start = e[0].replace(minute=0, second=0, microsecond=0)
        if start is None or now >= start + BLOCK:
            return None
        return start

    def _limits(self, last_active) -> dict:
        if self.live is not None:
            recent = (last_active is not None and
                      dt.datetime.now(dt.timezone.utc) - last_active < dt.timedelta(minutes=15))
            got = self.live.get(active=recent)
            if got:
                return got
        return read_status_file(self.status_file)

    def snapshot(self) -> dict:
        self._scan()
        now = dt.datetime.now(dt.timezone.utc)
        horizon = now - dt.timedelta(days=HISTORY_DAYS)
        all_entries = [e for entries in self._file_entries.values() for e in entries if e[0] >= horizon]
        all_entries.sort(key=lambda e: e[0])
        self._entries = all_entries

        local_today = dt.datetime.now().astimezone().date()
        days = [local_today - dt.timedelta(days=i) for i in range(HISTORY_DAYS - 1, -1, -1)]
        per_day = {d: 0 for d in days}
        today = {"tokens": 0, "output": 0, "messages": 0}
        models: dict[str, int] = {}
        last_hour = 0
        for ts, name, total, out in self._entries:
            day = ts.astimezone().date()
            if day in per_day:
                per_day[day] += total
            if day == local_today:
                today["tokens"] += total
                today["output"] += out
                today["messages"] += 1
                models[name] = models.get(name, 0) + total
            if now - ts <= dt.timedelta(hours=1):
                last_hour += total

        block = {"active": False}
        start = self._current_block(now)
        if start is not None:
            tokens = msgs = 0
            for ts, _, total, _ in self._entries:
                if ts >= start:
                    tokens += total
                    msgs += 1
            block = {
                "active": True,
                "start": int(start.timestamp()),
                "reset": int((start + BLOCK).timestamp()),
                "tokens": tokens,
                "messages": msgs,
            }

        last = self._entries[-1][0] if self._entries else None
        return {
            "limits": self._limits(last),
            "type": "antigravity",
            "today": today,
            "block": block,
            "last_hour": last_hour,
            "days": [per_day[d] for d in days],
            "models": [{"name": k, "tokens": v}
                       for k, v in sorted(models.items(), key=lambda kv: -kv[1]) if v > 0][:4],
            "last_active": int(last.timestamp()) if last else 0,
        }
