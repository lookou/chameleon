# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置（macOS / Windows 通用）。不要直接运行，用 build_mac.sh 或 build_win.bat。

只打包运行需要的模块（chameleon 包）：测试、示例数据、用户文件一律不进安装包。
"""
import sys
from pathlib import Path

ROOT = Path(SPECPATH).parent
sys.path.insert(0, str(ROOT))
from chameleon.version import APP_ID, APP_NAME, VERSION  # noqa: E402

MAC = sys.platform == "darwin"
ICON = str(ROOT / "packaging" / "icon" / ("app.icns" if MAC else "app.ico"))

a = Analysis(
    [str(ROOT / "chameleon" / "__main__.py")],
    pathex=[str(ROOT)],
    # ocr_pubkey.txt：OCR 组件包签名公钥，只装用对应私钥签名的组件包（私钥不在仓库里）
    # locales：界面语言（locales/xx.json），加语言不用改代码
    # LICENSE / NOTICE：Apache-2.0 要求随程序附带
    datas=[(str(ROOT / "chameleon" / "app" / "assets"), "chameleon/app/assets"),
           (str(ROOT / "chameleon" / "locales"), "chameleon/locales"),
           (str(ROOT / "packaging" / "ocr_pubkey.txt"), "chameleon"),
           (str(ROOT / "LICENSE"), "."), (str(ROOT / "NOTICE"), "."),
           (str(ROOT / "docs" / "third-party-licenses.md"), ".")],
    hiddenimports=[
        "chameleon.selftest", "chameleon.storage", "chameleon.errors", "chameleon.sample", "chameleon.sheets",
        "chameleon.words", "chameleon.ocr", "chameleon.i18n", "xlrd", "openpyxl",
        "keyring.backends.macOS", "keyring.backends.Windows", "keyring.backends.fail",
    ],
    excludes=[
        # 用不到的大块头，减小体积
        "tkinter", "unittest", "pydoc", "pytest", "reportlab", "PIL", "numpy",
        # 文字识别是单独的可选组件（packaging/ocr.spec），不进主程序
        "chameleon.ocr_helper", "rapidocr_onnxruntime", "onnxruntime", "cv2", "shapely", "pyclipper", "yaml",
        "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtWebEngineCore", "PySide6.QtMultimedia",
        "PySide6.QtOpenGL", "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtDBus", "PySide6.QtPdf",
        # 测试在 tests/，不在包里，不会被打进来
        "tests", "conftest",
    ],
    noarchive=False,
    optimize=1,
)


def win_version():
    """Windows 文件属性里显示的版本信息。"""
    n = tuple(int(x) for x in VERSION.split(".")) + (0,) * (4 - len(VERSION.split(".")))
    f = Path(workpath) / "win_version.txt"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("""VSVersionInfo(
  ffi=FixedFileInfo(filevers=%(n)r, prodvers=%(n)r, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[StringFileInfo([StringTable('080404b0', [
    StringStruct('FileDescription', '%(name)s'), StringStruct('ProductName', '%(name)s'),
    StringStruct('FileVersion', '%(v)s'), StringStruct('ProductVersion', '%(v)s'),
    StringStruct('LegalCopyright', 'Apache License 2.0')])]),
    VarFileInfo([VarStruct('Translation', [2052, 1200])])])
""" % {"n": n, "v": VERSION, "name": APP_NAME}, encoding="utf-8")
    return str(f)


pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name=APP_NAME,
    console=False,               # 不弹黑色命令行窗口
    icon=ICON,
    upx=False,
    codesign_identity=None,
    entitlements_file=None,
    version=None if MAC else win_version(),
)
coll = COLLECT(exe, a.binaries, a.datas, name=APP_NAME, upx=False)

if MAC:
    app = BUNDLE(
        coll,
        name=APP_NAME + ".app",
        icon=ICON,
        bundle_identifier=APP_ID,
        version=VERSION,
        info_plist={
            "CFBundleDisplayName": APP_NAME,
            "CFBundleShortVersionString": VERSION,
            "CFBundleVersion": VERSION,
            "LSMinimumSystemVersion": "12.0",
            "NSHighResolutionCapable": True,
            "NSRequiresAquaSystemAppearance": False,
            "LSApplicationCategoryType": "public.app-category.business",
            "NSHumanReadableCopyright": "Copyright 2026 The Chameleon authors. Apache-2.0.",
        },
    )
