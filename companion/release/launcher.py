"""Entry point of the release build (deskhub.exe and deskhub-cli.exe).

Acts like python.exe for the companion's own modules and scripts, so the code that
starts helpers as `sys.executable -m deskhub.x ...` works unchanged:

    deskhub.exe [args]                 # the companion (python -m deskhub [args])
    deskhub-cli.exe setup [args]       # a named tool, e.g. setup, calendars, flash
    deskhub-cli.exe -m module [args]   # any bundled module
    deskhub-cli.exe script.py [args]   # a script (the Claude Code bridges)
"""
import importlib
import pathlib
import runpy
import sys

# The same entry points as [project.scripts] in pyproject.toml.
TOOLS = {
    "setup": "deskhub.setup_cli",
    "config": "deskhub.configurator",
    "calendars": "deskhub.calendars_cli",
    "printers": "deskhub.printers_cli",
    "games": "deskhub.games_cli",
    "shortcuts": "deskhub.shortcuts_cli",
    "flash": "deskhub.flash_cli",
    "startup": "deskhub.install_startup",
    "install": "deskhub.install_startup",
}


def main():
    args = sys.argv[1:]
    if args and args[0] in TOOLS:
        sys.argv = [f"deskhub-cli {args[0]}", *args[1:]]   # argparse shows this as the program name
        importlib.import_module(TOOLS[args[0]]).main()
        return
    if args[:1] == ["-m"] and len(args) > 1:
        module, rest = args[1], args[2:]
    elif args and args[0].endswith(".py"):
        script = pathlib.Path(args[0])
        if not script.is_file() and getattr(sys, "frozen", False):
            bundled = pathlib.Path(getattr(sys, "_MEIPASS", "")) / script.name
            if bundled.is_file():
                script = bundled
        sys.argv = [str(script), *args[1:]]
        runpy.run_path(str(script), run_name="__main__")
        return
    else:
        module, rest = "deskhub", args
    sys.argv = [sys.argv[0], *rest]
    runpy.run_module(module, run_name="__main__", alter_sys=True)


if __name__ == "__main__":
    main()
