"""数据放在哪里：“审计脱敏”文件夹的位置，以及把它整体搬到别处（例如加密磁盘）。

位置的优先顺序：环境变量 TUOMIN_HOME（测试用）> 用户在设置里选的位置 > 用户文件夹下的“审计脱敏”。
用户选的位置记在系统的应用配置目录里（只有一行路径，不含任何内容）。
"""
import os
import shutil
import sys
from pathlib import Path
from chameleon.i18n import tr

APP_DIR = "审计脱敏与还原"      # 设置文件夹名：是数据，软件改名后保持不变，否则找不到原来的设置
CLOUD = ("Mobile Documents", "iCloud", "OneDrive", "Dropbox", "Google Drive", "GoogleDrive", "百度网盘", "BaiduNetdisk",
         "坚果云", "Nutstore", "WPS网盘", "WPS Cloud", "阿里云盘", "aDrive", "Box Sync", "腾讯微云", "Seafile", "Synology Drive")


class Error(Exception):
    pass


def config_dir():
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_DIR
    if os.name == "nt":
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / APP_DIR
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / APP_DIR


def pointer():
    return config_dir() / "数据位置.txt"


def default():
    return Path.home() / "审计脱敏"


def chosen():
    try:
        s = pointer().read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return Path(s) if s else None


def base():
    env = os.environ.get("TUOMIN_HOME")
    if env:
        return Path(env)
    return chosen() or default()


def set_base(p):
    f = pointer()
    f.parent.mkdir(parents=True, exist_ok=True)
    if p is None or Path(p) == default():
        f.unlink(missing_ok=True)
        return
    f.write_text(str(Path(p)), encoding="utf-8")


def cloud_hint(p):
    """路径像网盘同步目录时返回网盘名，否则 None。"""
    parts = [x.lower() for x in Path(p).parts]
    for c in CLOUD:
        if any(c.lower() in x for x in parts):
            return c
    return None


def inside(a, b):
    """a 在 b 里面（或相同）。"""
    try:
        Path(a).resolve().relative_to(Path(b).resolve())
        return True
    except ValueError:
        return False


def target_for(folder):
    """用户选了一个文件夹：空文件夹或本来就叫“审计脱敏”的直接用，否则在里面建“审计脱敏”。"""
    folder = Path(folder)
    if folder.name == "审计脱敏" or (folder.is_dir() and not any(folder.iterdir())):
        return folder
    return folder / "审计脱敏"


def has_data(p):
    p = Path(p)
    return p.is_dir() and any((p / x).exists() for x in ("设置.ini", "词库", "项目列表.json"))


def inventory(root):
    """{相对路径: 大小}，用来核对复制是否完整。"""
    root = Path(root)
    out = {}
    for d, _, files in os.walk(root):
        for f in files:
            full = Path(d) / f
            out[str(full.relative_to(root))] = full.stat().st_size
    return out


def copy_all(old, new, progress=None):
    """把整个文件夹复制到新位置并逐个核对大小。成功返回文件数；失败时删掉复制了一半的新文件夹并抛 Error。
    旧文件夹不动。"""
    old, new = Path(old), Path(new)
    if not old.is_dir():
        new.mkdir(parents=True, exist_ok=True)
        return 0
    if inside(new, old):
        raise Error(tr("新位置不能在现在的文件夹里面"))
    if inside(old, new):
        raise Error(tr("新位置不能是现在文件夹的上级"))
    if new.exists() and any(new.iterdir()):
        raise Error(tr("新位置已经有文件，请选一个空文件夹"))
    want = inventory(old)
    created = not new.exists()
    try:
        done = [0]

        def cp(src, dst):
            shutil.copy2(src, dst)
            done[0] += 1
            if progress:
                progress(done[0], len(want))
        shutil.copytree(old, new, copy_function=cp, dirs_exist_ok=True)
        got = inventory(new)
        bad = [k for k, v in want.items() if got.get(k) != v]
        if bad:
            raise Error(tr("有 %d 个文件复制后大小不一致") % len(bad))
    except Error:
        _undo(new, created)
        raise
    except OSError as e:
        _undo(new, created)
        raise Error(tr("复制失败：%s") % (e.strerror or type(e).__name__))
    return len(want)


def _undo(new, created):
    if created:
        shutil.rmtree(new, ignore_errors=True)
    else:
        for x in Path(new).iterdir():
            shutil.rmtree(x, ignore_errors=True) if x.is_dir() else x.unlink()


def outside_sources(old, projects):
    """原件就放在旧文件夹里（不是项目自己的“原件”子文件夹）的项目。有的话不能删旧文件夹。"""
    out = []
    for p in projects:
        s = p.source()
        if s and inside(s, old) and not inside(s, p.root):
            out.append(p)
    return out
