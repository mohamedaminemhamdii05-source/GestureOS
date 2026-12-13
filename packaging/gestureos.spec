# PyInstaller: one folder with GestureOS.exe (no console) and GestureOS-cli.exe (for --check...).
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

root = Path(SPECPATH).parent
package = root / "gestureos"

analysis = Analysis(
    [str(root / "packaging" / "launcher.py")],
    pathex=[str(root)],
    datas=[(str(package / "default_config.toml"), "gestureos"),
           (str(package / "models"), "gestureos/models"),
           (str(root / "README.md"), ".")],
    hiddenimports=["mediapipe.tasks.python.vision", "wmi", "pycaw.pycaw",
                   *collect_submodules("comtypes"),
                   *collect_submodules("screen_brightness_control")],
    # Pulled in by unrelated parts of MediaPipe.
    excludes=["jax", "jaxlib", "tensorflow", "torch", "scipy", "sentencepiece", "tkinter",
              "PyQt5", "PySide6", "IPython", "pytest", "mypy"],
)
pyz = PYZ(analysis.pure)
gui = EXE(pyz, analysis.scripts, exclude_binaries=True, name="GestureOS", console=False)
cli = EXE(pyz, analysis.scripts, exclude_binaries=True, name="GestureOS-cli", console=True)
COLLECT(gui, cli, analysis.binaries, analysis.datas, name="GestureOS")
