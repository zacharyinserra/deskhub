"""Antigravity 4-pool live quota parser, multi-surface transcript reader, and provider pick.

    uv run python tests/test_antigravity.py
"""
import datetime as dt
import json
import os
import pathlib
import shutil
import tempfile
import time
import tomllib

problems = []


def check(cond, msg):
    if not cond:
        problems.append(msg)


root = pathlib.Path(tempfile.mkdtemp())
os.environ["ANTIGRAVITY_HOME"] = str(root)

from deskhub.__main__ import pick_ai
from deskhub.antigravity_live import AntigravityLive, parse_usage_json, plain_env, read_status_file
from deskhub.antigravity_usage import AntigravityUsage, _model_name, antigravity_installed, antigravity_roots
from deskhub.configurator import actions, model

check(_model_name("gemini-4-neon-medium") == "Gemini 4 Neon", _model_name("gemini-4-neon-medium"))
check(_model_name("gemini-3-pro-high") == "Gemini 3 Pro", _model_name("gemini-3-pro-high"))
check(_model_name("claude-sonnet-4-5") == "Claude Sonnet", _model_name("claude-sonnet-4-5"))
check(_model_name("gpt-oss-120b-medium") == "GPT-oss 120B", _model_name("gpt-oss-120b-medium"))
check(_model_name("") == "Other", _model_name(""))
check(len(_model_name("gemini-2.5-flash-extra-long-name")) <= 15, "name length")
check("ANTIGRAVITY_CSRF_TOKEN" not in plain_env({"ANTIGRAVITY_CSRF_TOKEN": "secret", "PATH": "x"}), "plain_env strips AGY vars")

now = dt.datetime.now(dt.timezone.utc)


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def resp(step, t, m, inp, out, cr=0, status="DONE"):
    return json.dumps({
        "step_index": step,
        "source": "MODEL",
        "type": "PLANNER_RESPONSE",
        "status": status,
        "created_at": iso(t),
        "model": m,
        "input_tokens": inp,
        "cache_read_tokens": cr,
        "output_tokens": out,
    })


# 1. Parse `agy --print /usage --output-format json` with all 4 pools.
usage_payload = {
    "command": {
        "data": {
            "groups": [
                {
                    "id": "gemini",
                    "name": "Gemini Models",
                    "buckets": [
                        {"id": "gemini-5h", "window": "5h", "remaining_fraction": 0.784, "reset_time": iso(now + dt.timedelta(hours=2))},
                        {"id": "gemini-weekly", "window": "weekly", "remaining_fraction": 0.912, "reset_time": iso(now + dt.timedelta(days=4))},
                    ],
                },
                {
                    "id": "3p",
                    "name": "Claude & GPT Models",
                    "buckets": [
                        {"id": "3p-5h", "window": "5h", "remaining_fraction": 0.62, "reset_time": iso(now + dt.timedelta(hours=2))},
                        {"id": "3p-weekly", "window": "weekly", "remaining_fraction": 0.85, "reset_time": iso(now + dt.timedelta(days=4))},
                        {"id": "expired", "window": "5h", "remaining_fraction": 0.1, "reset_time": iso(now - dt.timedelta(minutes=5))},
                    ],
                },
            ]
        }
    }
}
lim = parse_usage_json(usage_payload)
check(lim["remaining"] is True, f"remaining flag: {lim}")
check(lim["five_hour"]["pct"] == 62.0, f"tightest 5h: {lim['five_hour']}")
check(lim["seven_day"]["pct"] == 85.0, f"tightest 7d: {lim['seven_day']}")
check([p["name"] for p in lim["pools_5h"]] == ["Gemini", "Claude/GPT"], f"pools_5h order: {lim['pools_5h']}")
check([p["pct"] for p in lim["pools_5h"]] == [78.4, 62.0], f"pools_5h pcts: {lim['pools_5h']}")
check([p["pct"] for p in lim["pools_7d"]] == [91.2, 85.0], f"pools_7d pcts: {lim['pools_7d']}")

# 2. Multi-surface transcripts across antigravity/, antigravity-ide/, and antigravity-cli/.
app_logs = root / "antigravity" / "brain" / "conv-app" / ".system_generated" / "logs"
ide_logs = root / "antigravity-ide" / "brain" / "conv-ide" / ".system_generated" / "logs"
cli_logs = root / "antigravity-cli" / "brain" / "conv-cli" / ".system_generated" / "logs"
for d in (app_logs, ide_logs, cli_logs):
    d.mkdir(parents=True)

check(antigravity_installed() and len(antigravity_roots()) == 3, f"3 surfaces found: {antigravity_roots()}")

f_app = app_logs / "transcript.jsonl"
f_app.write_text("\n".join([
    resp(1, now - dt.timedelta(days=1), "gemini-3-pro-high", 1500, 500),
    resp(2, now - dt.timedelta(minutes=40), "gemini-4-neon-medium", 2000, 300, cr=700),
    resp(3, now - dt.timedelta(minutes=30), "gemini-4-neon-medium", 900, 100, status="RUNNING"),
]) + "\n", encoding="utf-8")

(ide_logs / "transcript.jsonl").write_text(
    resp(1, now - dt.timedelta(minutes=25), "claude-sonnet-4-5", 600, 100) + "\n", encoding="utf-8")
(cli_logs / "transcript.jsonl").write_text(
    resp(1, now - dt.timedelta(minutes=15), "gpt-oss-120b-medium", 400, 100) + "\n", encoding="utf-8")

fake_bin = root / "fake_agy.exe"
fake_bin.write_text("stub", encoding="utf-8")
live = AntigravityLive(agy_path=str(fake_bin), runner=lambda _: (lim, ""), status_file=root / "no_status.json")
usage = AntigravityUsage(live=live, status_file=root / "no_status.json")
s = usage.snapshot()
check(s["last_hour"] == 3000 + 700 + 500, f"all 3 surfaces summed: {s['last_hour']}")
check(s["days"][-2] == 2000, f"yesterday: {s['days']}")
check(len(s["models"]) == 3, f"3 models: {s['models']}")
check(len(s["limits"]["pools_5h"]) == 2 and len(s["limits"]["pools_7d"]) == 2, f"live 4 pools attached: {s['limits']}")

# In-place RUNNING -> DONE update picked up cleanly.
f_app.write_text(f_app.read_text(encoding="utf-8").replace('"status": "RUNNING"', '"status": "DONE"'), encoding="utf-8")
check(usage.snapshot()["last_hour"] == 3000 + 700 + 500 + 1000, "in-place RUNNING->DONE")

# 3. Provider pick & configurator model.
claude = {"type": "claude", "last_active": 100, "limits": {}}
codex = {"type": "codex", "last_active": 200, "limits": {}}
ag = {"type": "antigravity", "last_active": 300, "limits": lim}
check(pick_ai("auto", claude, codex, ag)["provider"] == "antigravity", "auto newest antigravity")
check(pick_ai("antigravity", claude, codex, ag)["provider"] == "antigravity", "forced antigravity")

base_toml = '[hub]\nhost = "deskhub.local"\n'
st = model.read(tomllib.loads(base_toml))
st["services"]["agent"] = "antigravity"
st["services"]["antigravity_home"] = str(root)
st["services"]["antigravity_live"] = True
check(not model.problems(st), f"model problems: {model.problems(st)}")
out_toml, changed = model.apply(base_toml, st)
parsed = tomllib.loads(out_toml)
check("services" in changed and parsed["ai"]["agent"] == "antigravity" and parsed["antigravity"]["home"] == str(root),
      f"saved config: {parsed}")
res = actions.antigravity_check(root / "config.toml", {"home": str(root)})
check(res["antigravity"]["transcripts"] == 3 and len(res["antigravity"]["surfaces"]) == 3, f"probe: {res}")

# 4. Status file written by the settings-page check reads back (it holds parsed limits).
_now = time.time()
saved = {"remaining": True, "updated": int(_now),
         "five_hour": {"pct": 40, "reset": _now + 3600},
         "seven_day": {"pct": 80, "reset": _now - 10},
         "pools_5h": [{"name": "Gemini", "pct": 40, "reset": _now + 3600},
                      {"name": "Claude/GPT", "pct": 90, "reset": _now - 10}],
         "pools_7d": [{"name": "Gemini", "pct": 80, "reset": _now - 10}]}
sf = root / "antigravity_status.json"
sf.write_text(json.dumps(saved), encoding="utf-8")
back = read_status_file(sf)
check(back.get("five_hour", {}).get("pct") == 40 and [p["name"] for p in back.get("pools_5h", [])] == ["Gemini"],
      f"status file round-trip keeps live 5h pools: {back}")
check("seven_day" not in back and "pools_7d" not in back, f"expired 7d dropped: {back}")
sf.write_text(json.dumps({**saved, "five_hour": {"pct": 1, "reset": _now - 1}, "pools_5h": []}), encoding="utf-8")
check(read_status_file(sf) == {}, "all-expired status file reads as empty")

shutil.rmtree(root)
print("\nPROBLEMS:" if problems else "\nOK", problems if problems else "")
