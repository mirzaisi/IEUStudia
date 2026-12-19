# -*- mode: python ; coding: utf-8 -*-
# PyInstaller build of IEUStudia for a Mac with Apple silicon (M1 or newer, macOS 14 or newer): dist/IEUStudia.app.
#   uv run --group build pyinstaller packaging/IEUStudia-mac.spec --noconfirm
# Run on a Mac (GitHub's macos-latest in .github/workflows/mac.yml). The Windows build is packaging/IEUStudia.spec.
# As there, the speech model and the optional offline AI model are not bundled: the app downloads them on first start.
# Not signed by Apple (no Developer ID): only the ad-hoc signature PyInstaller gives every file, which Apple silicon
# needs to run anything; the first open needs System Settings -> Privacy & Security -> Open Anyway.

import re
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules, copy_metadata

ROOT = Path(SPECPATH).parent
SRC = ROOT / "src"
version = re.search(r'__version__ = "([^"]+)"', (SRC / "studia" / "__init__.py").read_text(encoding="utf-8")).group(1)
short = ".".join(re.findall(r"\d+", version)[:3])

datas = []
for pkg in ("studia", "faster_whisper", "pypdfium2_raw", "pypdfium2", "onnxruntime"):
    datas += collect_data_files(pkg)
binaries = []
for pkg in ("ctranslate2", "pypdfium2_raw", "onnxruntime", "av", "mlx"):
    binaries += collect_dynamic_libs(pkg)
# Apple's MLX runs the speech model on the Mac's GPU (engine/mlx_decoder.py): its library (libmlx.dylib, above) loads
# its GPU programs from mlx.metallib in the same folder, so that file comes along as it is in the package (mlx/lib)
datas += collect_data_files("mlx", includes=["**/*.metallib"])
# the licences of what the app carries from MLX and mlx-whisper (engine/mlx_model.py): the notices file, in
# Contents/Resources, and MLX's own package metadata with its licence (mlx-metal holds its GPU library)
datas += [(str(ROOT / "THIRD-PARTY-NOTICES.txt"), ".")]
datas += copy_metadata("mlx")
try:
    datas += copy_metadata("mlx-metal")
except Exception:  # noqa: BLE001 - an MLX without a separate mlx-metal package
    pass
# the window is WebKit through Cocoa (pyobjc); the rest as in the Windows build
hiddenimports = collect_submodules("studia") + collect_submodules("mlx") + [
    "webview.platforms.cocoa", "objc", "Foundation", "AppKit", "WebKit", "Quartz", "Security",
    "UniformTypeIdentifiers", "threadpoolctl"]

a = Analysis(
    [str(Path(SPECPATH) / "launcher.py")],
    pathex=[str(SRC)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "matplotlib", "IPython", "pytest", "PyQt5", "PyQt6", "PySide2", "PySide6", "gi", "cefpython3",
              "clr", "pythonnet", "webview.platforms.winforms", "webview.platforms.edgechromium",
              "webview.platforms.qt", "webview.platforms.gtk"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="IEUStudia",
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch="arm64",
    codesign_identity=None,          # ad-hoc: PyInstaller signs each file with "-"; mac.yml signs the whole app again
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="IEUStudia")
app = BUNDLE(
    coll,
    name="IEUStudia.app",
    icon=str(Path(SPECPATH) / "IEUStudia.icns"),
    bundle_identifier="io.github.mirzaisi.ieustudia",
    version=short,
    info_plist={
        "CFBundleName": "IEUStudia",
        "CFBundleDisplayName": "IEUStudia",
        "CFBundleShortVersionString": short,
        "CFBundleVersion": short,
        "LSMinimumSystemVersion": "14.0",
        "LSApplicationCategoryType": "public.app-category.education",
        "NSHighResolutionCapable": True,
        "NSRequiresAquaSystemAppearance": False,          # follows the Mac's dark mode
        "NSMicrophoneUsageDescription": "IEUStudia turns what you say into text for the chat, on this Mac.",
        "NSHumanReadableCopyright": "MIT License, IEUStudia contributors",
    },
)
