# PyInstaller spec for the release build. Run through build.ps1, not by hand.
# One folder, two programs sharing it: deskhub.exe (no console) and deskhub-cli.exe.
import pathlib

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

HERE = pathlib.Path(SPECPATH)
COMPANION = HERE.parent
REPO = COMPANION.parent
ICON = HERE / "build" / "deskhub.ico"

datas = [
    (str(COMPANION / "deskhub" / "configurator" / "static"), "deskhub/configurator/static"),
    (str(COMPANION / "config.example.toml"), "."),
    (str(COMPANION / "install_claude.py"), "."),
    # install_claude.py copies these two to ~/.deskhub for Claude Code to run.
    (str(COMPANION / "deskhub" / "hook_bridge.py"), "deskhub"),
    (str(COMPANION / "deskhub" / "statusline_bridge.py"), "deskhub"),
    (str(REPO / "firmware" / "main" / "fonts"), "fonts"),
    (str(REPO / "LICENSE"), "."),
]
datas += collect_data_files("tzdata")
datas += collect_data_files("certifi")

hiddenimports = (collect_submodules("deskhub") + collect_submodules("winrt")
                 + collect_submodules("keyring.backends") + collect_submodules("recurring_ical_events")
                 # caldav loads its submodules by name on first use, which the analysis can't see.
                 + collect_submodules("caldav", filter=lambda name: not name.startswith("caldav.testing")))

a = Analysis(
    [str(HERE / "launcher.py")],
    pathex=[str(COMPANION)],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "radicale"],
    noarchive=False,
)
pyz = PYZ(a.pure)


def exe(name, console):
    return EXE(pyz, a.scripts, [], exclude_binaries=True, name=name, console=console,
               icon=str(ICON) if ICON.is_file() else None, upx=False,
               version=str(HERE / "build" / "version.txt"))


gui = exe("deskhub", console=False)
cli = exe("deskhub-cli", console=True)

COLLECT(gui, cli, a.binaries, a.datas, name="DeskHub", upx=False)
