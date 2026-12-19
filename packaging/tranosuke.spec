# とらのすけのデスクトップアプリを PyInstaller で固める。
#   macOS:   pyinstaller packaging/tranosuke.spec   -> dist/tranosuke.app
#   Windows: pyinstaller packaging/tranosuke.spec   -> dist/tranosuke/tranosuke.exe
# 固める環境には pip install ".[desktop]" pyinstaller と、GitHub の pydomino を入れておく
#   pip install "pydomino @ git+https://github.com/DwangoMediaVillage/pydomino"
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files

import tranosuke
from tranosuke.alignment import pydomino_problem

# pydomino がないと、アラインメントの使えないアプリができてしまうので、固める前に止める
if pydomino_problem():
    raise SystemExit(pydomino_problem())

here = Path(SPECPATH)
datas, binaries, hiddenimports = [], [], []

# native な部分やデータを丸ごと要るもの
# pyannote.audio はチェックポイントに書かれた名前からモデルのクラスを import するので、下のモジュールも全部
for package in ("torchcodec", "pydomino", "faster_whisper", "nagisa", "pyannote.audio"):
    package_datas, package_binaries, package_hidden = collect_all(package)
    datas += package_datas
    binaries += package_binaries
    hiddenimports += package_hidden

datas += collect_data_files("tranosuke")        # 新しい画面（web/static/）
datas += collect_data_files("librosa")
# 読み込み時に設定ファイルや version.info を開くもの
for package in ("lightning", "lightning_fabric", "pytorch_lightning"):
    datas += collect_data_files(package)
# nagisa（Qwen ASR が使う）は自分のフォルダを sys.path に足して `import prepro` するので、そこも探させる
from importlib.util import find_spec
nagisa_dir = str(Path(find_spec("nagisa").origin).parent)   # import すると辞書を読み込むので、場所だけ調べる
hiddenimports += ["prepro", "nagisa_utils"]
hiddenimports += ["MeCab", "soundfile", "tranosuke.web.server", "tranosuke.web.desktop", "tranosuke.job", "tranosuke.alignment_worker",
                  "tranosuke.third_party.maai_bleed", "tranosuke.third_party.mossformer_gan_se"]

a = Analysis(
    [str(here / "tranosuke_app.py")],
    pathex=[str(here.parent), nagisa_dir],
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
            "NSHumanReadableCopyright": "tranosuke · AGPL-3.0-or-later",
        },
    )
