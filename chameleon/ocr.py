"""文字识别（OCR）。正式安装包里自带识别组件（程序里的 ocr 文件夹，PP-OCRv4 中英文模型），扫描件在复核页点“识别”才开始。
也可以从签名的组件包安装或更新（“设置 → 文字识别”）；装了组件包时优先用它。

组件是单独的程序（ocr_helper），在自己的进程里跑，不进主程序。主程序把 PDF 路径和页码交给它，
它从管道返回每行文字和位置；不写临时文件，不联网。

识别结果的安全处理：
- 识别出的文字同样先查涉密字样，再按词库和规则替换，再做残留复查；
- 置信度低的行列出来，并在版面对照里框出，请人对着原图看；
- 和词库名称只差一个字的写法（多半是识别错字）列为“可能漏掉”，必须人工确认，不自动替换
  （自动替换可能把另一家公司还原成这家）。
"""
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import threading
import zipfile
from pathlib import Path

from chameleon import engine as E
from chameleon.i18n import tr

HERE = Path(__file__).resolve().parent          # chameleon/（打包后在程序目录里）
SRC = HERE.parent                               # 源码运行时的项目根目录
DPI = 150
LOW = 0.9                     # 低于这个置信度的行请人核对
PER_PAGE = 4.0                # 估算用：每页秒数（一个组件进程、两个线程，普通笔记本）
PUBKEY = "ocr_pubkey.txt"      # 发布方公钥：只装用对应私钥签名的组件包
PROTOCOL = 1                  # 主程序和组件之间的接口版本；改了 ocr_helper 的输入输出就加一
ADDON_MIN = "0.0.1"           # 接受的最低组件版本（旧组件有问题时调高）
MAX_UNZIPPED = 2 << 30


class Error(Exception):
    pass


def addon_dir():
    from chameleon import storage
    return storage.config_dir() / "OCR组件"


def manifest(d=None):
    try:
        return json.loads(((d or addon_dir()) / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def command():
    """组件的启动命令；没装返回 None。
    环境变量 TUOMIN_OCR：off 关闭；dev 用源码环境里的 rapidocr（开发、测试用）。"""
    env = os.environ.get("TUOMIN_OCR", "")
    if env == "off":
        return None
    if env == "dev":
        return [sys.executable, str(HERE / "ocr_helper.py")]
    m = manifest()
    if m:
        exe = addon_dir() / m.get("entry", "")
        if exe.is_file():
            return [str(exe)]
    exe = bundled()
    return [str(exe)] if exe else None


def bundled(exe_dir=None):
    """安装包自带的识别组件：Windows 在程序旁边的 ocr 文件夹，Mac 在 .app/Contents/Resources/ocr。源码运行时没有。"""
    if exe_dir is None:
        if not getattr(sys, "frozen", False):
            return None
        exe_dir = Path(sys.executable).resolve().parent
    name = "ocr_helper.exe" if os.name == "nt" else "ocr_helper"
    for d in (Path(exe_dir) / "ocr", Path(exe_dir).parent / "Resources" / "ocr"):
        if (d / name).is_file():
            return d / name
    return None


def selftest_bundled():
    """跑自带组件的自检（识别一张内置的示例图）。返回识别出的字数。"""
    exe = bundled()
    if not exe:
        raise Error(tr("程序里没有文字识别组件"))
    r = subprocess.run([str(exe), "--selftest"], capture_output=True, timeout=300,
                       creationflags=0x08000000 if os.name == "nt" else 0)
    try:
        x = json.loads(r.stdout.decode("utf-8", "replace").strip().splitlines()[-1])
    except (ValueError, IndexError):
        x = {}
    if r.returncode or not x.get("ok"):
        raise Error(tr("文字识别组件自检失败"))
    return x.get("chars", 0)


def available():
    return command() is not None


def status():
    if os.environ.get("TUOMIN_OCR") == "dev":
        return tr("开发环境（源码里的识别库）")
    m = manifest()
    if m and available():
        return tr("已安装　组件 %s　%s") % (m.get("version", "?"), m.get("model", ""))
    if bundled():
        return tr("已内置（PP-OCRv4 中英文）")
    return tr("未安装")


def workers():
    """组件进程数和每个进程的线程数：大约用一半 CPU，电脑还能正常用。"""
    n = os.cpu_count() or 2
    return max(1, n // 4), 2


def estimate(pages):
    k, _ = workers()
    return pages * PER_PAGE / k


def describe_time(sec):
    if sec < 60:
        return tr("不到 1 分钟")
    return tr("约 %d 分钟") % round(sec / 60 + 0.49)


def _popen(cmd):
    kw = {}
    if os.name == "nt":
        kw["creationflags"] = 0x08000000          # CREATE_NO_WINDOW：不弹黑框
    return subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **kw)


def run(tasks, progress=None, cancelled=lambda: False):
    """tasks：[(pdf 路径, 页码)]。返回 ({(pdf, 页码): lines}, 失败页数)。取消时抛 Error。"""
    cmd = command()
    if not cmd:
        raise Error(tr("没有安装文字识别组件"))
    tasks = list(dict.fromkeys((str(a), int(b)) for a, b in tasks))
    if not tasks:
        return {}, 0
    k, threads = workers()
    k = min(k, len(tasks))
    # 同一个文件的页尽量给同一个进程（只打开一次），各进程页数大致相同
    chunks = [[] for _ in range(k)]
    for i, t in enumerate(tasks):
        chunks[i * k // len(tasks)].append(t)
    out, failed, lock = {}, [0], threading.Lock()
    procs = []

    def read(p):
        for raw in p.stdout:
            try:
                x = json.loads(raw.decode("utf-8"))
            except ValueError:
                continue
            if x.get("done"):
                break
            with lock:
                if "lines" in x:
                    out[(x["pdf"], x["page"])] = x["lines"]
                else:
                    failed[0] += 1
                if progress:
                    progress(len(out) + failed[0], len(tasks))
    readers = []
    try:
        for c in chunks:
            p = _popen(cmd)
            procs.append(p)
            p.stdin.write(json.dumps({"tasks": c, "threads": threads, "dpi": DPI}).encode("utf-8"))
            p.stdin.close()
            t = threading.Thread(target=read, args=(p,), daemon=True)
            t.start()
            readers.append(t)
        while any(t.is_alive() for t in readers):
            if cancelled():
                raise Error(tr("已取消识别"))
            for t in readers:
                t.join(0.1)
    finally:
        for p in procs:
            if p.poll() is None:
                p.kill()
            p.wait()
    missing = len(tasks) - len(out) - failed[0]
    return out, failed[0] + max(0, missing)


# ---------- 识别结果 → 页面文字 ----------
def rows(lines):
    """按位置排成行：纵向重叠一半以上的算同一行，行内从左到右。返回 [[line, …], …]。"""
    order = sorted(lines, key=lambda x: (x[1][1] + x[1][3]) / 2)
    out = []
    for ln in order:
        y0, y1 = ln[1][1], ln[1][3]
        if out:
            last = out[-1]
            a0 = min(x[1][1] for x in last)
            a1 = max(x[1][3] for x in last)
            if min(y1, a1) - max(y0, a0) > 0.5 * min(y1 - y0, a1 - a0):
                last.append(ln)
                continue
        out.append([ln])
    return [sorted(r, key=lambda x: x[1][0]) for r in out]


def page_text(lines):
    return "\n".join("　".join(x[0] for x in r) for r in rows(lines))


def char_boxes(lines):
    """每个字的大致位置：按字数平分行框。版面对照用。返回 [(字, (x0, y0, x1, y1))]，行与行之间插入换行。"""
    out = []
    for r in rows(lines):
        for j, (text, (x0, y0, x1, y1), _) in enumerate(r):
            if j:
                out.append(("　", (x0, y0, x0, y1)))
            # 按字宽分：汉字、全角符号算 1，数字、字母、半角符号算 0.55
            ws = [1.0 if ord(ch) >= 0x2E80 else 0.3 if ch in ",.:;'|!" else 0.55 for ch in text] or [1.0]
            unit, x = (x1 - x0) / sum(ws), x0
            for ch, w in zip(text, ws):
                out.append((ch, (x, y0, x + w * unit, y1)))
                x += w * unit
        out.append(("\n", None))
    return out


def apply(r, got):
    """把识别结果填进 extract_pdf 的结果。got：{页码: lines}。缺页时保持拦截。返回新的结果字典。"""
    if not r.get("need_ocr"):
        return r
    r = dict(r)
    missing = [i for i in r["scan_pages"] if i not in got]
    if missing:
        r["reason"] = tr("含 %d 页扫描页，还有 %d 页没有识别") % (len(r["scan_pages"]), len(missing))
        return r
    pages = list(r["pages"])
    r["ocr"] = {i: got[i] for i in r["scan_pages"]}
    for i in r["scan_pages"]:
        pages[i] = E.normalize(page_text(got[i]))
    r["pages"] = pages
    r["ocr_low"] = [E.normalize(x[0]) for i in r["scan_pages"] for x in got[i] if x[2] < LOW]
    if any(E.secret_marked(pages[i]) or any(E.secret_name(x[0]) and len(E.squash(x[0])) <= 12 for x in got[i])
           for i in r["scan_pages"]):
        r["raw_secret"] = True        # 识别出的密级标志（短行单独出现“机密”等也算）
    if len(E.squash("".join(pages[i] for i in r["scan_pages"]))) < 5 * len(r["scan_pages"]):
        r["reason"] = tr("扫描页几乎没有识别出文字（可能是照片或手写），请看原件")
        return r
    r.update(status="ok", reason="", need_ocr=False)
    return r


# ---------- 识别结果缓存：加密存在项目里，下次打开不用重新识别 ----------
def cache_path(p):
    return p.root / "保险库" / "识别结果.enc"


def load_cache(p, pw):
    f = cache_path(p)
    if p.quick or pw is None or not f.is_file():
        return {}
    try:
        blob = f.read_bytes()
        data = E.unseal(blob, pw)
        if E.sealed_old(blob):              # 旧格式：换成新的密钥算法
            try:
                save_cache(p, pw, data)
            except OSError:
                pass
        return data
    except ValueError:
        return {}


def save_cache(p, pw, cache):
    if p.quick or pw is None:
        return
    data = {k: {str(i): v for i, v in pages.items()} for k, pages in cache.items()}
    tmp = cache_path(p).with_suffix(".tmp")
    tmp.write_bytes(E.seal(data, pw))
    os.replace(tmp, cache_path(p))


def pages_of(cache, key):
    """缓存里一个文件版本的 {页码: lines}（JSON 里页码是字符串）。"""
    return {int(i): v for i, v in (cache.get(key) or {}).items()}


# ---------- 安装 / 卸载组件 ----------
# 组件包是 zip：manifest.json 列出每个文件的 sha256 和每个链接的指向，manifest.sig 是发布方用私钥
# （Ed25519）对 manifest.json 的签名。主程序只带公钥（ocr_pubkey.txt）。安装时先验签名，再核对 zip 里
# 的文件和清单一个不多、一个不少，解压时逐个核对 sha256，最后跑组件自检。
# 这样组件包不必和主程序同一次打包：同一平台、协议相同的签名组件包都能装。
def platform_tag():
    import platform
    return ("win-" if os.name == "nt" else "mac-" if sys.platform == "darwin" else "linux-") + platform.machine().lower()


def _ver(v):
    try:
        return tuple(int(x) for x in str(v).split("."))
    except ValueError:
        return (0,)


def pubkeys():
    """发布方公钥（每行一个 base64；# 开头是注释）。打包后在程序目录；源码运行时在 packaging/。"""
    import base64
    for f in (HERE / PUBKEY, SRC / "packaging" / PUBKEY):
        try:
            lines = f.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        out = []
        for x in lines:
            x = x.split("#")[0].strip()
            if x:
                try:
                    out.append(base64.b64decode(x, validate=True))
                except ValueError:
                    pass
        return [k for k in out if len(k) == 32]
    return []


def _signed_by_us(data, sig):
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    for k in pubkeys():
        try:
            Ed25519PublicKey.from_public_bytes(k).verify(sig, data)
            return True
        except (InvalidSignature, ValueError):
            continue
    return False


def check_zip(z):
    """验签名并检查清单；通过返回清单，否则抛 Error。只读 zip 里的两个小文件，不解压。"""
    import base64
    if not pubkeys():
        raise Error(tr("本版本软件没有组件签名公钥，不能安装组件"))
    try:
        data = z.read("manifest.json")
        sig = base64.b64decode(z.read("manifest.sig"))
    except (KeyError, ValueError):
        raise Error(tr("组件包没有签名，没有安装。请使用正式发布的 OCR 组件包。"))
    if not _signed_by_us(data, sig):
        raise Error(tr("组件包签名不对（不是正式发布的，或已被改动），没有安装"))
    try:
        m = json.loads(data.decode("utf-8"))
        files, links = dict(m["files"]), dict(m.get("links") or {})
    except (ValueError, KeyError, TypeError):
        raise Error(tr("组件包的清单无法读取，没有安装"))
    if m.get("protocol") != PROTOCOL:
        raise Error(tr("组件包和本版本软件不兼容（接口版本 %s，需要 %s），请换用新一些的组件包或升级软件")
                    % (m.get("protocol"), PROTOCOL))
    if m.get("platform") != platform_tag():
        raise Error(tr("这是 %s 用的组件包，这台电脑需要 %s 的") % (m.get("platform"), platform_tag()))
    if _ver(m.get("version")) < _ver(ADDON_MIN):
        raise Error(tr("组件包版本 %s 太旧，请使用 %s 或更新的") % (m.get("version"), ADDON_MIN))
    names = {i.filename for i in z.infolist() if not i.filename.endswith("/")} - {"manifest.json", "manifest.sig"}
    if names != set(files) | set(links) or m.get("entry") not in files:
        raise Error(tr("组件包里的文件和签名清单不一致，没有安装"))
    return m


def build_zip(out, src_dir, info, key, prefix="ocr/"):
    """打组件包（发布方用，主程序不调用）：src_dir 下的文件放进 prefix/，写清单并用私钥 key 签名。"""
    import base64
    src_dir, files, links, items = Path(src_dir), {}, {}, []
    for f in sorted(src_dir.rglob("*")):
        name = prefix + f.relative_to(src_dir).as_posix()
        if f.is_symlink():                           # macOS 框架里的符号链接原样保留
            links[name] = os.readlink(f)
            items.append((name, None, f))
        elif f.is_file():
            files[name] = sha256(f)
            items.append((name, files[name], f))
    m = dict(info, protocol=PROTOCOL, files=files, links=links)
    data = json.dumps(m, ensure_ascii=False, indent=1, sort_keys=True).encode("utf-8")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", data)
        z.writestr("manifest.sig", base64.b64encode(key.sign(data)).decode("ascii"))
        for name, h, f in items:
            if h is None:
                zi = zipfile.ZipInfo(name)
                zi.external_attr = (stat.S_IFLNK | 0o755) << 16
                z.writestr(zi, links[name])
            else:
                zi = zipfile.ZipInfo.from_file(f, name)
                zi.compress_type = zipfile.ZIP_DEFLATED
                with open(f, "rb") as s:
                    z.writestr(zi, s.read())
    return m


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _extract(z, dst, m):
    for i in z.infolist():                           # 先查路径，有一个不安全就整包不装
        name = i.filename
        if name.startswith(("/", "\\")) or ".." in Path(name).parts or ":" in name or "\\" in name:
            raise Error(tr("组件包里有不安全的路径，没有安装"))
    if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED:
        raise Error(tr("组件包解压后过大，没有安装"))
    files, links = m["files"], m.get("links") or {}
    for i in z.infolist():
        name = i.filename
        mode = i.external_attr >> 16
        target = dst / name
        if name.endswith("/"):
            target.mkdir(parents=True, exist_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        if name in links:                            # macOS 组件里的符号链接
            link = z.read(i).decode("utf-8")
            root = str(dst.resolve()) + os.sep
            if link != links[name] or not stat.S_ISLNK(mode):
                raise Error(tr("组件包里的文件和签名清单不一致，没有安装"))
            if os.path.isabs(link) or not os.path.normpath(str(target.parent.resolve() / link)).startswith(root):
                raise Error(tr("组件包里有不安全的链接，没有安装"))
            os.symlink(link, target)
            continue
        h = hashlib.sha256()
        with z.open(i) as s, open(target, "wb") as d:
            for b in iter(lambda: s.read(1 << 20), b""):
                h.update(b)
                d.write(b)
        if name in files and h.hexdigest() != files[name]:
            raise Error(tr("组件包里的文件和签名不符（可能已被改动），没有安装"))
        if mode & 0o111:
            target.chmod(0o755)


def install(src):
    """从组件包（zip）安装：验签名、核对每个文件，装完跑一次组件自检。返回状态文字。"""
    src = Path(src)
    try:
        with zipfile.ZipFile(src) as z:
            m = check_zip(z)
    except (zipfile.BadZipFile, OSError):
        raise Error(tr("不是有效的组件包"))
    d = addon_dir()
    new = d.with_name(d.name + ".new")
    shutil.rmtree(new, ignore_errors=True)
    new.mkdir(parents=True)
    try:
        try:
            with zipfile.ZipFile(src) as z:
                if check_zip(z) != m:                # 两次打开之间文件被换掉
                    raise Error(tr("组件包在安装过程中被改动，没有安装"))
                _extract(z, new, m)
        except zipfile.BadZipFile:
            raise Error(tr("不是有效的组件包"))
        try:
            res = subprocess.run([str(new / m["entry"]), "--selftest"], capture_output=True, timeout=300,
                                 creationflags=0x08000000 if os.name == "nt" else 0)
            ok = res.returncode == 0 and json.loads(res.stdout.decode("utf-8").strip().splitlines()[-1]).get("ok")
        except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
            ok = False
        if not ok:
            raise Error(tr("组件自检没有通过（这台电脑可能缺少运行库或 CPU 不支持），没有安装"))
        shutil.rmtree(d, ignore_errors=True)
        os.replace(new, d)
    finally:
        shutil.rmtree(new, ignore_errors=True)
    return status()


def find_package(dirs=None):
    """在“下载”“桌面”和软件旁边找这台电脑用的组件包，返回最新的一个；没有返回 None。"""
    if dirs is None:
        home = Path.home()
        dirs = [home / "Downloads", home / "Desktop", home / "下载", home / "桌面"]
        exe = Path(sys.executable).resolve()
        app = next((p for p in exe.parents if p.suffix == ".app"), None)   # macOS：.app 所在的文件夹
        dirs += [exe.parent, app.parent] if app else [exe.parent]
    found = []
    for d in dirs:
        try:
            found += [f for f in Path(d).glob("*OCR*-%s.zip" % platform_tag()) if f.is_file()]
        except OSError:
            continue
    return max(found, key=lambda f: f.stat().st_mtime) if found else None


def uninstall():
    shutil.rmtree(addon_dir(), ignore_errors=True)
