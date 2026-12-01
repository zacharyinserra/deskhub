"""Google Antigravity token usage across App, IDE, and CLI transcripts.

Antigravity writes conversation transcripts under ~/.gemini/ across up to three
surface folders:
  - ~/.gemini/antigravity/brain/<conversation>/.system_generated/logs/transcript.jsonl (App)
  - ~/.gemini/antigravity-ide/brain/<conversation>/.system_generated/logs/transcript.jsonl (IDE)
  - ~/.gemini/antigravity-cli/brain/<conversation>/.system_generated/logs/transcript.jsonl (CLI)

Only token counts, model names and timestamps are used; message text is never
sent anywhere. Each file is read from where the last poll stopped, so a busy
conversation costs only its new lines. A file that shrank, was replaced, or was
rewritten before that point is parsed again from the start.
"""
import datetime as dt
import json
import logging
import os
import pathlib
import threading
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


Entry = tuple[dt.datetime, str, int, int]  # (time, model, total tokens, output tokens)

# Bytes just before the read offset, re-checked each poll to spot a file rewritten in place.
_TAIL_CHECK = 64


def _tokens(v) -> int:
    """A token count, or ValueError when the field holds something else."""
    if v is None:
        return 0
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError(v)
    return int(v)


def _parse_line(line: bytes):
    """(key, Entry) for a finished model response line, else None. Never raises."""
    if b'"PLANNER_RESPONSE"' not in line:
        return None
    try:
        d = json.loads(line)
    except ValueError:
        return None
    if not isinstance(d, dict):
        return None
    if d.get("type") != "PLANNER_RESPONSE" or d.get("source") != "MODEL":
        return None
    if d.get("status") == "RUNNING":
        return None
    fields = (d.get("input_tokens"), d.get("output_tokens"),
              d.get("cache_read_tokens"), d.get("cache_creation_tokens"))
    if not any(isinstance(v, (int, float)) and not isinstance(v, bool) for v in fields):
        return None
    try:
        inp, out, cr, cc = (_tokens(v) for v in fields)
    except (ValueError, OverflowError):
        return None
    stamp = d.get("created_at")
    try:
        ts = dt.datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError):
        return None
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=dt.timezone.utc)
    step = d.get("step_index")
    key = step if isinstance(step, (int, str)) and not isinstance(step, bool) else stamp
    model = d.get("model")
    return key, (ts, _model_name(model if isinstance(model, str) else ""), inp + out + cr + cc, out)


class _Transcript:
    """One transcript.jsonl, read incrementally. Entries are deduplicated by step_index."""

    def __init__(self):
        self.ino = None
        self.offset = 0
        self.tail = b""
        self.by_key: dict[object, Entry] = {}

    def _reset(self, ino):
        self.ino = ino
        self.offset = 0
        self.tail = b""
        self.by_key = {}

    def update(self, path: pathlib.Path, st: os.stat_result):
        if st.st_ino != self.ino or st.st_size < self.offset:
            self._reset(st.st_ino)
        try:
            with path.open("rb") as f:
                if self.offset:
                    start = max(0, self.offset - _TAIL_CHECK)
                    f.seek(start)
                    if f.read(self.offset - start) != self.tail:
                        # Rewritten in place before our offset: start over.
                        self._reset(st.st_ino)
                        f.seek(0)
                chunk = f.read()
        except OSError:
            return
        end = chunk.rfind(b"\n")
        if end < 0:
            return  # no complete line yet
        done = chunk[:end + 1]
        for line in done.splitlines():
            parsed = _parse_line(line)
            if parsed:
                self.by_key[parsed[0]] = parsed[1]
        self.offset += len(done)
        self.tail = (self.tail + done)[-_TAIL_CHECK:]

    def entries(self) -> list[Entry]:
        return list(self.by_key.values())



class AntigravityUsage:
    def __init__(self, home: str | pathlib.Path = "", live=None, status_file: pathlib.Path = STATUS_FILE):
        self.configured_home = str(home or "")
        self.live = live  # optional AntigravityLive
        self.status_file = status_file
        self._file_sig: dict[pathlib.Path, tuple[int, int]] = {}
        self._files: dict[pathlib.Path, _Transcript] = {}
        self._entries: list[Entry] = []
        # snapshot() is called from the poll thread and, on a settings reload, from another one.
        self._lock = threading.Lock()

    def transcript_files(self):
        for root in antigravity_roots(self.configured_home):
            brain = root / "brain"
            if brain.is_dir():
                # Fixed depth: one folder per conversation. A recursive glob would walk every
                # artifact and screenshot in brain/ on every 5-second poll.
                yield from brain.glob("*/.system_generated/logs/transcript.jsonl")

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
            self._files.setdefault(path, _Transcript()).update(path, st)
        for stale in list(self._file_sig):
            if stale not in seen_paths:
                del self._file_sig[stale]
                self._files.pop(stale, None)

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
        with self._lock:
            return self._snapshot()

    def _snapshot(self) -> dict:
        self._scan()
        now = dt.datetime.now(dt.timezone.utc)
        horizon = now - dt.timedelta(days=HISTORY_DAYS)
        all_entries = [e for t in self._files.values() for e in t.by_key.values() if e[0] >= horizon]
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
