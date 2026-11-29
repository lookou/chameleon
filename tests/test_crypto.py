"""映射表和识别缓存的加密格式：新格式 Argon2id，旧格式（scrypt N=2^15）能读并自动升级。全部为虚构数据。"""
import json
import os

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from chameleon import engine as E

PW = "fictional-pass-123"


def old_blob(obj, pw, tag):
    """按 0.9.0 及以前的格式加密（TMv1 / TMc1：scrypt N=2^15）。"""
    salt, nonce = os.urandom(16), os.urandom(12)
    data = json.dumps(obj, ensure_ascii=False).encode()
    return tag + salt + nonce + AESGCM(E.Vault._key(pw, salt)).encrypt(nonce, data, tag)


def sample_vault():
    v = E.Vault()
    t = v.token("公司", "示例甲科技有限公司", "示例甲科技有限公司")
    return v, t


def test_new_vault_uses_argon2id_and_round_trips(tmp_path):
    v, t = sample_vault()
    f = tmp_path / "map.enc"
    v.save(f, PW)
    b = f.read_bytes()
    assert b[:4] == b"TMv2" and b[4] == E.KDF_ARGON2ID
    assert "示例甲".encode() not in b
    assert E.Vault.load(f, PW).by_token[t] == "示例甲科技有限公司"
    with pytest.raises(ValueError, match="密码错误"):
        E.Vault.load(f, "wrong-password-1")


def test_header_is_authenticated(tmp_path):
    v, _ = sample_vault()
    f = tmp_path / "map.enc"
    v.save(f, PW)
    b = bytearray(f.read_bytes())
    b[4] = E.KDF_SCRYPT17                      # 把算法字节改成较弱的：认证失败，而不是用别的算法解
    f.write_bytes(bytes(b))
    with pytest.raises(ValueError):
        E.Vault.load(f, PW)
    b[4] = 99
    f.write_bytes(bytes(b))
    with pytest.raises(ValueError):
        E.Vault.load(f, PW)


def test_old_vault_is_read_and_upgraded(tmp_path):
    v, t = sample_vault()
    f = tmp_path / "map.enc"
    f.write_bytes(old_blob(v.__dict__, PW, b"TMv1"))
    with pytest.raises(ValueError):            # 密码错：不升级、不改文件
        E.Vault.load(f, "wrong-password-1")
    assert f.read_bytes()[:4] == b"TMv1"
    assert E.Vault.load(f, PW).by_token[t] == "示例甲科技有限公司"
    assert f.read_bytes()[:5] == b"TMv2" + bytes([E.KDF_ARGON2ID])
    assert E.Vault.load(f, PW).by_token[t] == "示例甲科技有限公司"


def test_scrypt_fallback_still_readable(tmp_path, monkeypatch):
    monkeypatch.setitem(E._state, "kdf", E.KDF_SCRYPT17)      # 没有 Argon2id 的环境
    blob = E.seal({"a": 1}, PW)
    assert blob[:5] == b"TMc2" + bytes([E.KDF_SCRYPT17])
    monkeypatch.setitem(E._state, "kdf", E.KDF_ARGON2ID)
    assert E.unseal(blob, PW) == {"a": 1}


def test_seal_old_and_new():
    assert E.unseal(old_blob({"x": "虚构"}, PW, b"TMc1"), PW) == {"x": "虚构"}
    assert E.sealed_old(old_blob({}, PW, b"TMc1")) and not E.sealed_old(E.seal({}, PW))
    with pytest.raises(ValueError):
        E.unseal(E.seal({}, PW), "wrong-password-1")
    with pytest.raises(ValueError):
        E.unseal(b"junk", PW)


def test_ocr_cache_upgraded(tmp_path):
    from chameleon import ocr as O
    from chameleon import tuomin as T
    p = T.create(tmp_path / "项目")
    O.cache_path(p).parent.mkdir(parents=True, exist_ok=True)
    O.cache_path(p).write_bytes(old_blob({"k": {"0": [["虚构", [0, 0, 1, 1], 0.99]]}}, PW, b"TMc1"))
    assert O.load_cache(p, PW)["k"]["0"][0][0] == "虚构"
    assert O.cache_path(p).read_bytes()[:4] == b"TMc2"
