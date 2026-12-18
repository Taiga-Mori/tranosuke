# とらのすけのデスクトップアプリを PyInstaller で固める。
#   macOS:   pyinstaller packaging/tranosuke.spec   -> dist/tranosuke.app
#   Windows: pyinstaller packaging/tranosuke.spec   -> dist/tranosuke/tranosuke.exe
# 固める環境には pip install ".[desktop]" pyinstaller を入れておく。
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files

import tranosuke

here = Path(SPECPATH)
datas, binaries, hiddenimports = [], [], []

# native な部分やデータを丸ごと要るもの
for package in ("torchcodec", "pydomino", "faster_whisper"):
    package_datas, package_binaries, package_hidden = collect_all(package)
    datas += package_datas
    binaries += package_binaries
    hiddenimports += package_hidden

datas += collect_data_files("tranosuke")        # 新しい画面（web/static/）
datas += collect_data_files("librosa")
datas += [(str(here.parent / "asset"), "asset")]
hiddenimports += ["MeCab", "soundfile", "tranosuke.web.server", "tranosuke.web.desktop",
                  "tranosuke.third_party.maai_bleed", "tranosuke.third_party.mossformer_gan_se"]

a = Analysis(
    [str(here / "tranosuke.py")],
    pathex=[str(here.parent)],
    datas=datas,
    binaries=binaries,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "matplotlib.tests", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)
icon = str(here / ("tranosuke.icns" if sys.platform == "darwin" else "tranosuke.ico"))
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="tranosuke",
    console=False,
    icon=icon,
)
coll = COLLECT(exe, a.binaries, a.datas, name="tranosuke")

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="tranosuke.app",
        icon=icon,
        bundle_identifier="io.github.taiga-mori.tranosuke",
        version=tranosuke.__version__,
        info_plist={
            "CFBundleName": "tranosuke",
            "CFBundleDisplayName": "とらのすけ",
            "CFBundleShortVersionString": tranosuke.__version__,
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "12.0",
            "NSMicrophoneUsageDescription": "録音した音声ファイルを読み込みます。",
            "NSHumanReadableCopyright": "tranosuke · PolyForm Noncommercial 1.0.0",
        },
    )
