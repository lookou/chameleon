# -*- mode: python ; coding: utf-8 -*-
"""文字识别组件（可选安装）的打包配置。用 packaging/make_ocr_addon.py 调用，不要直接运行。

单独的命令行程序 ocr_helper：主程序通过管道和它通信。带 PP-OCRv4 中文模型（ONNX），不联网。
"""
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).parent

a = Analysis(
    [str(ROOT / "chameleon" / "ocr_helper.py")],
    datas=collect_data_files("rapidocr_onnxruntime") + [(str(ROOT / "packaging" / "ocr_selftest.png"), ".")],
    hiddenimports=collect_submodules("rapidocr_onnxruntime") + ["pypdfium2"],
    excludes=[
        "PySide6", "shiboken6", "tkinter", "matplotlib", "IPython", "pytest", "unittest", "pydoc",
        "openpyxl", "xlrd", "keyring", "cryptography",
        # 主程序的模块不进组件
        "chameleon",
    ],
    noarchive=False,
    optimize=1,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="ocr_helper",
    console=True,                  # 通过标准输入输出通信；主程序启动时不弹窗口（Windows 用 CREATE_NO_WINDOW）
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="ocr", upx=False)
