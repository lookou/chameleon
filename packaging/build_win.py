"""Windows 打包：PyInstaller 生成程序文件夹 → 自检 → Inno Setup 安装程序（没装 Inno Setup 时只出免安装 zip）。

用法（在 Windows 上，项目根目录）：  packaging\\build_win.bat
结果：dist\\脱敏与还原-版本-win-x64-setup.exe 和 dist\\脱敏与还原-版本-win-x64-免安装.zip
可选代码签名：设置环境变量 WIN_SIGN_PFX（.pfx 路径）和 WIN_SIGN_PASSWORD，且 signtool 在 PATH 里。
"""
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from chameleon.version import APP_NAME, VERSION  # noqa: E402

DIST = ROOT / "dist"
APPDIR = DIST / APP_NAME
EXE = APPDIR / (APP_NAME + ".exe")
STEM = "%s-%s-win-x64" % (APP_NAME, VERSION)


def say(s):
    print("== " + s, flush=True)


def sign(f):
    pfx, pw = os.environ.get("WIN_SIGN_PFX"), os.environ.get("WIN_SIGN_PASSWORD", "")
    if not pfx or not shutil.which("signtool"):
        return False
    subprocess.run(["signtool", "sign", "/f", pfx, "/p", pw, "/fd", "sha256", "/tr", "http://timestamp.digicert.com",
                    "/td", "sha256", str(f)], check=True)
    return True


def iscc():
    for p in [shutil.which("ISCC"), os.path.expandvars(r"%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"),
              os.path.expandvars(r"%ProgramFiles%\Inno Setup 6\ISCC.exe"),
              os.path.expandvars(r"%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe")]:
        if p and Path(p).exists():
            return p
    return None


def sha(f):
    h = hashlib.sha256(Path(f).read_bytes()).hexdigest()
    Path(str(f) + ".sha256").write_text("%s  %s\n" % (h, Path(f).name), encoding="utf-8")
    return h


def main():
    say("0/5 文字识别组件（装进程序里；OCR_ADDON=1 另打签名组件包，需要私钥；REUSE_OCR=1 用已有的 dist/ocr）")
    # 主程序自带识别组件，用户不用另外安装。签名组件包只用于以后单独更新，可不打
    if not (ROOT / "packaging" / "ocr_pubkey.txt").is_file():
        sys.exit("没有 packaging/ocr_pubkey.txt：先运行 python packaging/make_signing_key.py")
    helper = DIST / "ocr" / "ocr_helper.exe"
    if os.environ.get("REUSE_OCR") == "1" and helper.is_file():
        print("用已有的 dist/ocr")
    else:
        extra = [] if os.environ.get("OCR_ADDON") == "1" else ["--no-pack"]
        subprocess.run([sys.executable, str(ROOT / "packaging" / "make_ocr_addon.py")] + extra, check=True)
    if not helper.is_file():
        sys.exit("没有 dist/ocr/ocr_helper.exe，文字识别组件没打出来")

    say("1/5 图标")
    if not (ROOT / "packaging" / "icon" / "app.ico").exists():
        subprocess.run([sys.executable, str(ROOT / "packaging" / "make_icon.py")], check=True)

    say("2/5 PyInstaller")
    shutil.rmtree(APPDIR, ignore_errors=True)
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN",
                    "--distpath", str(DIST), "--workpath", str(ROOT / "build"), str(ROOT / "packaging" / "tuomin.spec")],
                   check=True, cwd=ROOT)
    shutil.copytree(DIST / "ocr", APPDIR / "ocr", symlinks=True)     # 文字识别组件装进程序

    say("3/5 签名")
    print("已签名" if sign(EXE) else "未签名（没有设置 WIN_SIGN_PFX）：首次运行 Windows 可能提示“未知发布者”")

    say("4/5 自检（虚构数据，临时文件夹）")
    report = Path(tempfile.mkdtemp()) / "selftest.txt"
    code = subprocess.run([str(EXE), "--selftest", str(report)], timeout=300).returncode
    print(report.read_text(encoding="utf-8") if report.exists() else "没有自检结果")
    if code != 0:
        sys.exit("自检失败，不生成安装包")

    say("5/5 安装包")
    z = DIST / (STEM + "-免安装")
    shutil.make_archive(str(z), "zip", DIST, APP_NAME)
    print("免安装版：%s.zip  sha256 %s" % (z, sha(str(z) + ".zip")))
    tool = iscc()
    if not tool:
        print("没找到 Inno Setup 6（https://jrsoftware.org/isinfo.php），只生成了免安装 zip")
        return
    subprocess.run([tool, "/Q", "/DMyVersion=" + VERSION, "/DMyOutput=" + STEM + "-setup",
                    "/DMySource=" + str(APPDIR), "/O" + str(DIST), str(ROOT / "packaging" / "installer.iss")], check=True)
    setup = DIST / (STEM + "-setup.exe")
    sign(setup)
    print("安装程序：%s  sha256 %s" % (setup, sha(setup)))


if __name__ == "__main__":
    main()
