import pytest


@pytest.fixture(autouse=True)
def isolated_home(tmp_path_factory, monkeypatch):
    """测试不碰用户真实的“审计脱敏”文件夹和公共词库。"""
    monkeypatch.setenv("TUOMIN_HOME", str(tmp_path_factory.mktemp("home")))


class _MemKeyring:
    """测试用的内存钥匙串，不碰系统钥匙串。"""
    priority = 1

    def __init__(self):
        self.d = {}

    def get_password(self, s, u):
        return self.d.get((s, u))

    def set_password(self, s, u, p):
        self.d[(s, u)] = p

    def delete_password(self, s, u):
        self.d.pop((s, u), None)


@pytest.fixture(autouse=True)
def fake_keychain(monkeypatch):
    import keyring
    from keyring.backend import KeyringBackend

    class Mem(_MemKeyring, KeyringBackend):
        pass
    kr = Mem()
    monkeypatch.setattr(keyring, "get_keyring", lambda: kr)
    monkeypatch.setattr(keyring, "get_password", kr.get_password)
    monkeypatch.setattr(keyring, "set_password", kr.set_password)
    monkeypatch.setattr(keyring, "delete_password", kr.delete_password)
    return kr
