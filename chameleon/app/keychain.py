"""在系统钥匙串里记住项目密码（macOS 钥匙串 / Windows 凭据管理器）。可选，默认不记。

钥匙串没法列出“记了哪些”，所以另在设置里记一份项目路径清单（不含密码）。
"""
from pathlib import Path

SERVICE = "审计脱敏与还原"      # 钥匙串里的条目名：是数据，不随界面语言和软件名变（改了会丢掉已记住的密码）


def _kr():
    try:
        import keyring
        from keyring.backends import fail
        if isinstance(keyring.get_keyring(), fail.Keyring):
            return None
        return keyring
    except Exception:
        return None


def available():
    return _kr() is not None


def key(root):
    return str(Path(root).resolve())


def _list():
    from .dialogs import settings
    v = settings().value("keychain", []) or []
    return [v] if isinstance(v, str) else list(v)


def _set_list(xs):
    from .dialogs import settings
    settings().setValue("keychain", sorted(set(xs)))


def get(root):
    kr = _kr()
    if kr is None or key(root) not in _list():
        return ""
    try:
        return kr.get_password(SERVICE, key(root)) or ""
    except Exception:
        return ""


def put(root, pw):
    kr = _kr()
    if kr is None:
        return False
    try:
        kr.set_password(SERVICE, key(root), pw)
    except Exception:
        return False
    _set_list(_list() + [key(root)])
    return True


def forget(root):
    kr = _kr()
    if kr is not None:
        try:
            kr.delete_password(SERVICE, key(root))
        except Exception:
            pass
    _set_list([x for x in _list() if x != key(root)])


def remembered():
    return _list()


def rekey(old_base, new_base):
    """数据文件夹搬家后，把记住的密码从旧路径挪到新路径。返回挪了几个。"""
    kr = _kr()
    if kr is None:
        return 0
    old_base, new_base, n, keep = Path(old_base).resolve(), Path(new_base).resolve(), 0, []
    for k in _list():
        try:
            rel = Path(k).relative_to(old_base)
        except ValueError:
            keep.append(k)
            continue
        nk = str(new_base / rel)
        try:
            pw = kr.get_password(SERVICE, k)
            if pw:
                kr.set_password(SERVICE, nk, pw)
                keep.append(nk)
                n += 1
            kr.delete_password(SERVICE, k)
        except Exception:
            keep.append(k)
    _set_list(keep)
    return n


def forget_all(keep=()):
    """keep：不删的条目（不设密码的项目的本机密钥：删了就再也打不开）。"""
    keep = set(keep)
    for r in _list():
        if r not in keep:
            forget(r)
