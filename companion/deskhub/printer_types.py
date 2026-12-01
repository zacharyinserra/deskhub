"""Printer backends that are polled over the network, by config.toml `type`.

Bambu Lab ("bambu_lan", "bambu_cloud"; legacy "local", "cloud") lives in printer.py
and isn't listed here. Modules are imported on first use so a broken or slow import
for one brand can't stop the others.
"""
import importlib

BACKENDS = {
    "moonraker": "moonraker",
    "prusalink": "prusalink",
    "octoprint": "octoprint",
    "flashforge": "flashforge",
    "elegoo": "elegoo",
    "snapmaker": "snapmaker",
    "snapmaker_sacp": "snapmaker_sacp",
    "anycubic": "anycubic",
    "creality": "creality",
}
TYPE_ALIASES = {
    "local": "bambu_lan",
    "cloud": "bambu_cloud",
    "snapmaker-sacp": "snapmaker_sacp",
}
BAMBU_TYPES = ("bambu_lan", "bambu_cloud")


def normalize_type(kind: str | None) -> str:
    if kind is None:
        return "bambu_lan"
    k = str(kind).strip().lower()
    return TYPE_ALIASES.get(k, k)


def module(kind: str):
    return importlib.import_module(f".{BACKENDS[normalize_type(kind)]}", __package__)


def available() -> list[str]:
    """Backend types whose module exists (in the order above)."""
    out = []
    for kind in BACKENDS:
        try:
            module(kind)
        except ModuleNotFoundError:
            continue
        out.append(kind)
    return out
