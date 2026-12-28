"""打文字识别组件 dist/ocr（主安装包会把它装进程序里），再打成签名的 OCR 组件包（单独更新用，可选）。
只要 dist/ocr、不要组件包时加 --no-pack，不需要私钥。

主程序只带公钥（packaging/ocr_pubkey.txt），装组件包时验签名，所以组件包和主程序可以分开打、先后不限；
Mac、Windows 各在自己的电脑上打一份即可。第一次先运行 make_signing_key.py 生成密钥。

用法：  python packaging/make_ocr_addon.py
需要：  pip install -r requirements/ocr.txt（见文件里的说明）
私钥：  环境变量 TUOMIN_SIGN_KEY 指定路径，默认 ~/.tuomin-release/ocr_sign_key.pem；
        私钥有密码时设 TUOMIN_SIGN_PASS
输出：  dist/审计脱敏OCR组件-版本-平台.zip 和 .sha256
"""
import base64
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from chameleon.version import VERSION  # noqa: E402
from chameleon import ocr as O  # noqa: E402

WIN = os.name == "nt"
PLAT = O.platform_tag()
OUT = ROOT / "dist" / ("审计脱敏OCR组件-%s-%s.zip" % (VERSION, PLAT))
KEY = Path(os.environ.get("TUOMIN_SIGN_KEY") or Path.home() / ".tuomin-release" / "ocr_sign_key.pem").expanduser()


def load_key():
    """读私钥，并确认它的公钥在 ocr_pubkey.txt 里（否则打出来的组件包主程序不认）。"""
    from cryptography.hazmat.primitives import serialization
    if not KEY.is_file():
        sys.exit("没有签名私钥 %s。第一次请运行 python packaging/make_signing_key.py；"
                 "或设 TUOMIN_SIGN_KEY 指向私钥；只要 dist/ocr、不打组件包请加 --no-pack" % KEY)
    pw = os.environ.get("TUOMIN_SIGN_PASS", "").encode("utf-8") or None
    key = serialization.load_pem_private_key(KEY.read_bytes(), password=pw)
    pub = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    if pub not in O.pubkeys():
        sys.exit("这个私钥的公钥（%s）不在 packaging/ocr_pubkey.txt 里" % base64.b64encode(pub).decode())
    return key


def run(cmd, **kw):
    print("$", " ".join(str(x) for x in cmd))
    subprocess.run(cmd, check=True, **kw)


def build():
    shutil.rmtree(ROOT / "build" / "ocr", ignore_errors=True)
    shutil.rmtree(ROOT / "dist" / "ocr", ignore_errors=True)
    run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN",
         "--distpath", str(ROOT / "dist"), "--workpath", str(ROOT / "build"), str(ROOT / "packaging" / "ocr.spec")])
    d = ROOT / "dist" / "ocr"
    exe = d / ("ocr_helper.exe" if WIN else "ocr_helper")
    if sys.platform == "darwin":            # 临时签名，系统才肯加载其中的动态库
        for f in d.rglob("*"):
            if f.is_file() and not f.is_symlink() and (f.suffix in (".so", ".dylib") or os.access(f, os.X_OK)):
                subprocess.run(["codesign", "--force", "--sign", "-", str(f)], capture_output=True)
    res = subprocess.run([str(exe), "--selftest"], capture_output=True, timeout=300)
    print(res.stdout.decode("utf-8", "replace").strip())
    if res.returncode != 0:
        sys.exit("组件自检失败，不生成组件包")
    return d, exe


def pack(d, exe, key):
    OUT.parent.mkdir(exist_ok=True)
    OUT.unlink(missing_ok=True)
    O.build_zip(OUT, d, {"version": VERSION, "model": "PP-OCRv4", "platform": PLAT,
                         "entry": "ocr/" + exe.name, "app": "脱敏与还原"}, key)
    h = hashlib.sha256(OUT.read_bytes()).hexdigest()
    (OUT.parent / (OUT.name + ".sha256")).write_text("%s  %s\n" % (h, OUT.name), encoding="utf-8")
    print("组件包：%s（%.0f MB，已签名）\nsha256 %s" % (OUT, OUT.stat().st_size / 1e6, h))


if __name__ == "__main__":
    # --no-pack：只打出 dist/ocr（装进主程序用），不需要私钥、不出组件包
    if "--no-pack" in sys.argv:
        build()
    else:
        k = load_key()              # 先查私钥，免得白打半天
        pack(*build(), k)
