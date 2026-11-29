"""生成 OCR 组件包的签名密钥（只需做一次）。

私钥用来给组件包签名，只放在打包的电脑上（默认 ~/.tuomin-release/ocr_sign_key.pem，权限 600），
不进代码仓库、不进安装包。请另外备份一份（例如加密 U 盘）：丢了就只能换新密钥，已发出去的旧版主程序
不认新密钥签的组件包。公钥追加写进 packaging/ocr_pubkey.txt，主程序打包时带上。

用法：  python packaging/make_signing_key.py [私钥路径]
可选：  环境变量 TUOMIN_SIGN_PASS 设了就给私钥加密码（打组件包时也要设同一个）
"""
import base64
import os
import sys
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parent.parent
DEFAULT = Path.home() / ".tuomin-release" / "ocr_sign_key.pem"
PUB = ROOT / "packaging" / "ocr_pubkey.txt"


def main():
    path = Path(sys.argv[1]).expanduser() if len(sys.argv) > 1 else DEFAULT
    if path.exists():
        sys.exit("已有私钥 %s，不覆盖。换密钥请先自己把旧的移走。" % path)
    if ROOT in path.resolve().parents:
        sys.exit("私钥不能放在项目文件夹里")
    key = Ed25519PrivateKey.generate()
    pw = os.environ.get("TUOMIN_SIGN_PASS", "").encode("utf-8")
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.BestAvailableEncryption(pw) if pw else serialization.NoEncryption())
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        path.parent.chmod(0o700)
    except OSError:
        pass
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(pem)
    pub = base64.b64encode(key.public_key().public_bytes(serialization.Encoding.Raw,
                                                         serialization.PublicFormat.Raw)).decode("ascii")
    old = PUB.read_text(encoding="utf-8") if PUB.exists() else "# OCR 组件包签名公钥（每行一个；主程序只装这些密钥签名的组件包）\n"
    PUB.write_text(old.rstrip("\n") + "\n" + pub + "\n", encoding="utf-8")
    print("私钥：%s（请备份，不要放进仓库）\n公钥已写入：%s\n%s" % (path, PUB, pub))


if __name__ == "__main__":
    main()
