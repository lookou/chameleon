"""审计脱敏工具（离线）。用法见 README.md"""
import argparse
import csv
import datetime
import getpass
import hashlib
import json
import os
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from chameleon import engine as E
from chameleon import lexicon as L
from chameleon import methods as M
from chameleon import sheets as S
from chameleon import words as WD
from chameleon.i18n import tr


class Stop(Exception):
    def __init__(self, msg, code=2):
        super().__init__(msg)
        self.code = code


def die(msg, code=2):
    raise Stop(msg, code)


def password(confirm=False):
    if not sys.stdin.isatty():
        pw = sys.stdin.readline().rstrip("\r\n")
    else:
        pw = getpass.getpass("项目密码：")
        if confirm and pw != getpass.getpass("再输一次："):
            die(tr("两次密码不一致"))
    if len(pw) < 10:
        die(tr("密码至少 10 位"))
    return pw


def base():
    """所有项目、词库、设置、项目列表所在的文件夹（位置可在设置里改，见 storage.py）。"""
    from chameleon import storage
    return storage.base()


def read_terms(path):
    try:
        return L.read_csv(path)
    except L.Error as e:
        die(str(e))


write_terms = L.write_csv
merge_term = L.merge


def common_terms():
    """启用的自建分组（不含内置词库）。"""
    try:
        return L.user_rows()
    except L.Error as e:
        die(str(e))


def add_common(kind, full, aliases=(), group=L.DEFAULT):
    try:
        L.add(kind, full, aliases, group)
    except L.Error as e:
        die(str(e))


def wanted(f):
    """~$ 是 Excel 打开时的临时锁文件。"""
    f = Path(f)
    return f.suffix.lower() in S.EXT | WD.EXT | {".pdf"} and not f.name.startswith("~$")


class Project:
    def __init__(self, root, quick=False):
        self.root, self.quick, self.mem_terms = Path(root), quick, []
        self.src, self.review = self.root / "原件", self.root / "待复核"
        self.out, self.restored = self.root / "可给AI", self.root / "已还原"
        self.vault, self.terms_csv = self.root / "保险库" / "map.enc", self.root / "词库.csv"
        self.meta = self.root / "项目.json"

    def info(self):
        """项目.json：原件位置、是否用本机密钥（不设密码）。"""
        try:
            x = json.loads(self.meta.read_text(encoding="utf-8"))
            return x if isinstance(x, dict) else {}
        except (OSError, ValueError):
            return {}

    def set_info(self, **kw):
        x = self.info()
        x.update(kw)
        self.meta.write_text(json.dumps(x, ensure_ascii=False), encoding="utf-8")

    def source(self):
        """项目对应的原件位置：一个文件夹或一个文件。"""
        x = self.info().get("source")
        return Path(x) if x else None

    def set_source(self, src):
        self.set_info(source=str(src) if src else "")

    @property
    def draft(self):
        """还没第一次放行：映射表还没落盘（还没设密码或选“不设密码”）。"""
        return not self.quick and not self.vault.exists()

    @property
    def device_key(self):
        """不设密码：映射表用本机钥匙串里的随机密钥加密，只能在这台电脑上还原。"""
        return self.info().get("key") == "device"

    def source_files(self):
        s = self.source()
        if not s:
            return []
        if s.is_file():
            return [s.resolve()] if wanted(s) else []
        if s.is_dir():
            return [f.resolve() for f in sorted(s.rglob("*")) if f.is_file() and wanted(f)]
        return []

    def log(self, action, **kw):      # 日志只记数量，不记敏感原文
        kw.update(time=datetime.datetime.now().isoformat(timespec="seconds"), action=action)
        with open(self.root / "操作日志.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(kw, ensure_ascii=False) + "\n")

    def pdfs(self):
        return sorted(p for p in self.src.rglob("*") if p.is_file() and wanted(p))

    def key(self, f):
        try:
            return str(Path(f).relative_to(self.src))
        except ValueError:
            return str(f)

    def save_vault(self, v, pw):
        # 快速处理：映射表只在内存；还没设密码（第一次放行前）也先只在内存
        if not self.quick and pw is not None:
            v.save(self.vault, pw)

    def own_terms(self):
        if self.quick:
            return [(k, f, list(al)) for k, f, al in self.mem_terms]
        return read_terms(self.terms_csv)

    def library(self):
        """项目词库 + 启用的词库分组。返回 ([(类型, 全称, 简称, 来源)], 保留名单)。同一全称以先出现的为准，简称合并。"""
        try:
            groups, keep = L.active()
        except L.Error as e:
            die(str(e))
        rows, src = [], {}
        for k, f, al, s in [(k, f, al, "项目词库") for k, f, al in self.own_terms()] + groups:
            rows = merge_term(rows, k, f, al)
            src.setdefault(E.squash(f), s)
        return [(k, f, al, src[E.squash(f)]) for k, f, al in rows], keep

    def terms(self):
        return [(k, f, al) for k, f, al, _ in self.library()[0]]

    def add_term(self, kind, full, aliases=(), common=False):
        if common:
            add_common(kind, full, aliases)
            return
        rows = merge_term(self.own_terms(), kind, full, aliases)
        if self.quick:
            self.mem_terms = rows
            return
        write_terms(self.terms_csv, rows)


def projects():
    """默认位置下的项目，加上登记过的其他位置。"""
    seen = []
    roots = [p for p in sorted(base().iterdir()) if p.is_dir()] if base().is_dir() else []
    try:
        roots += [Path(x) for x in json.loads((base() / "项目列表.json").read_text(encoding="utf-8"))]
    except (OSError, ValueError):
        pass
    for r in roots:
        ok = (r / "保险库" / "map.enc").is_file() or (r / "项目.json").is_file() and (r / "保险库").is_dir()
        if ok and r.resolve() not in seen:
            seen.append(r.resolve())
    return [Project(r) for r in seen]


SYNC = ("onedrive", "dropbox", "icloud", "mobile documents", "google drive", "googledrive", "坚果云", "nutstore",
        "百度网盘", "baidunetdisk", "wpsdrive", "wps云盘")


def name_for(src):
    """像 VS Code 一样：文件夹名或文件名（不含扩展名）就是项目名。"""
    src = Path(src)
    return re.sub(r'[/\\:*?"<>|]', "_", src.name if src.is_dir() else src.stem).strip(" .") or tr("项目")


def project_for(src):
    """打开一个文件夹或文件：已有对应项目就返回它，否则新建一个（还没设密码的草稿）。不合适时抛 Stop。"""
    src = Path(src).expanduser()
    if not src.exists():
        die(tr("找不到“%s”") % src)
    src = src.resolve()
    if E.secret_name(str(src)):
        die(tr("名称或路径含涉密字样，涉密项目不能使用本工具"))
    if any(k in str(base()).lower() for k in SYNC):
        die(tr("项目位置像是网盘同步目录，原文可能被上传。请在“设置 → 存储位置”换一个位置"))
    if src.is_file() and not wanted(src):
        die(tr("只支持 PDF、Word（docx）、Excel（xlsx、xlsm、xls）、CSV"))
    b = base().resolve()
    if src.is_dir() and (src == b or src in b.parents or b in src.parents):
        die(tr("这个文件夹是软件保存项目的地方，不能当原件。请打开放原件的文件夹"))
    for p in projects():
        s = p.source()
        if s and s.resolve() == src:
            return p
    name = name_for(src)
    cands = [name, "%s（%s）" % (name, name_for(src.parent))] + ["%s（%d）" % (name, i) for i in range(2, 100)]
    for n in cands:
        if not (b / n).exists():
            break
    else:
        die(tr("同名项目太多，请先整理项目列表"))
    p = create(b / n)
    p.set_source(src)
    return p


def remember(root):
    root = Path(root).resolve()
    if root.parent == base().resolve():
        return
    f = base() / "项目列表.json"
    try:
        old = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old = []
    if str(root) not in old:
        base().mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(old + [str(root)], ensure_ascii=False, indent=1), encoding="utf-8")


def clear(d):
    for ext in ("txt", "xlsx"):
        for f in d.glob("文件*." + ext):
            f.unlink()


def open_vault(p, pw):
    try:
        return E.Vault.load(p.vault, pw)
    except FileNotFoundError:
        die("没有映射表，请先 run")
    except ValueError as e:
        die(str(e))


def create(root):
    p = Project(root)
    for d in (p.src, p.review, p.out, p.restored, p.vault.parent):
        d.mkdir(parents=True, exist_ok=True)
    if not p.terms_csv.exists():
        p.terms_csv.write_text("类型,全称,简称1,简称2\n", encoding="utf-8-sig")
    return p


def create_quick(base):
    """快速处理：原文、词库、映射表都不落盘，只写脱敏结果和不含原文的日志。"""
    p = Project(Path(base) / datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f"), quick=True)
    for d in (p.review, p.out):
        d.mkdir(parents=True)
    return p


def cmd_new(a):
    create(a.project)
    print("已建立。PDF 放入“原件”，并在“词库.csv”填写被审计单位、子公司、人员、简称。")


def extract_all(files, progress=None, cache=None):
    """cache 只在内存里，按路径、修改时间、大小判断文件是否变过。"""
    cache = {} if cache is None else cache
    keys = []
    for f in files:
        st = os.stat(f)
        keys.append((str(f), st.st_mtime_ns, st.st_size))
    todo = [k for k in dict.fromkeys(keys) if k not in cache]
    if todo:
        n = max(1, min(60, (os.cpu_count() or 2) - 1, len(todo)))
        with ProcessPoolExecutor(max_workers=n) as ex:
            for i, (k, r) in enumerate(zip(todo, ex.map(E.extract, [k[0] for k in todo])), 1):
                cache[k] = r
                if progress:
                    progress(i, len(todo))
    return [dict(cache[k]) for k in keys]


def cmd_survey(a):
    files = sorted(x for x in Path(a.dir).rglob("*") if x.is_file() and x.suffix.lower() == ".pdf")
    rs = extract_all(files)
    pages, scan = sum(r["n"] for r in rs), sum(r["scan"] for r in rs)
    print("PDF %d 个，共 %d 页，平均 %.1f 页" % (len(rs), pages, pages / max(1, len(rs))))
    print("扫描/图片页 %d（%.1f%%），含扫描页的文件 %d 个"
          % (scan, 100 * scan / max(1, pages), sum(r["scan"] > 0 for r in rs)))
    print("打不开的文件 %d 个" % sum(r["n"] == 0 for r in rs))


def stamp(key, f):
    """人工确认只对当时那一版文件有效。"""
    st = os.stat(f)
    return "%s|%d|%d" % (key, st.st_size, st.st_mtime_ns)


def run_project(p, pw, files, v=None, checked=(), by="", progress=None, cache=None, ocr=None):
    """checked: 已人工确认图片水印的文件版本（stamp）集合，或 True（全部）。
    ocr: 扫描页识别结果 {文件版本 stamp: {页码: 行}}，没有就是扫描件照旧拦截。返回 (结果列表, 映射表)。"""
    try:
        return _run(p, pw, files, v, checked, by, progress, cache, ocr)
    except BaseException:
        clear(p.review)          # 出错或涉密：旧结果一律作废
        clear(p.out)
        raise


def _run(p, pw, files, v, checked, by, progress, cache, ocr=None):
    if not files:
        die(tr("没有可处理的文件（PDF、Word、Excel、CSV）"))
    for d in (p.review, p.out):          # 早期版本建的项目没有这些文件夹
        d.mkdir(parents=True, exist_ok=True)
    lib, keep = p.library()
    terms = [(k, f, al) for k, f, al, _ in lib]
    origin = {E.squash(E.normalize(f)): s for _, f, _, s in lib}
    old = {f.stem: f.read_bytes() for f in p.review.glob("文件*.txt")} if p.review.exists() else {}
    clear(p.review)
    if E.secret_name(p.root.resolve().name) or any(E.secret_name(p.key(f)) for f in files):
        p.log("secret_stop", where="name")
        die(tr("文件名、文件夹名或项目名出现涉密字样，整个项目已停止。请按保密规定处理"), 3)
    if v is None:
        v = open_vault(p, pw) if p.vault.exists() else E.Vault()
    before = set(v.by_token)
    rs = extract_all(files, progress, cache)
    if ocr:
        from chameleon import ocr as O
        rs = [O.apply(r, O.pages_of(ocr, stamp(p.key(f), f))) if r.get("need_ocr") else r for f, r in zip(files, rs)]
    if any(r["raw_secret"] for r in rs):
        p.log("secret_stop", where="content")
        die(tr("正文或水印检测到涉密字样，整个项目已停止，未输出任何文件。请按保密规定处理"), 3)

    known = {E.squash(E.normalize(x)).lower() for _, f, al in terms for x in [f] + al}
    auto = set()
    for r in rs:
        auto |= r["terms"] if "sheets" in r else E.collect("\n".join(r["pages"]))
    fulls = [E.squash(E.normalize(f)).lower() for _, f, _ in terms]
    # 锚点：词库全称（6 字以上）和 4 字以上的简称
    long_fulls = sorted({f for f in fulls if len(f) >= 6} | {E.squash(E.normalize(a)).lower() for _, _, al in terms
                                                             for a in al if len(E.squash(a)) >= 4}, key=len, reverse=True)
    fixed = set()
    for kind, name in auto:
        lead = E.trim_lead(name.lower(), long_fulls) if kind == "公司" else None
        if lead is None:
            fixed.add((kind, name))
        else:                       # 前面那段如果本身还是名称，留下；是普通正文就丢掉，由词库替换后面的名称
            fixed |= {x for x in E.collect(name[:len(lead)]) if x[0] == "公司"}
    auto = sorted(x for x in fixed if x[1].lower() not in known and not E.kept(x[1], keep)
                  and not any(x[1].lower() in k for k in keep))          # 保留名称的片段（“保险监督管理委员会”）不算
    for kind, name in auto:
        # 是词库全称的一部分（如“某某集团有限公司”里的“某某集团”）时不再猜字号简称，免得误伤“石油化工行业”这类普通词
        part = any(name.lower() in f for f in fulls)
        core = E.core_names(name) if kind == "公司" and not part else ""
        terms.append((kind, name, [core] if len(core) >= 4 else []))
        origin.setdefault(E.squash(E.normalize(name)), "自动识别")
    m = E.Masker(terms, v, origin, keep)
    ids = {rel: fid for fid, rel in v.files.items()}
    texts = {}
    for f, r in zip(files, rs):
        rel = r["key"] = p.key(f)
        if rel not in ids:
            last = max([v.count.get("文件", 0)] + [int(x[2:]) for x in v.files])
            v.count["文件"] = last + 1
            ids[rel] = "文件%04d" % (last + 1)
            v.files[ids[rel]] = rel
        r["fid"], r["masked"], r["need_check"], r["stamp"] = ids[rel], "", False, stamp(rel, f)
        if r["status"] == "ok" and r["wm_image"] and checked is not True and r["stamp"] not in checked:
            r.update(status="blocked", need_check=True, reason=tr("有图片水印，文字读不出，需人工看原件确认不涉密"))
        if r["status"] != "ok":
            continue
        # 整份一起替换，能处理跨页名称（\x1e 属于空白字符）；页标记最后加
        table = "sheets" in r
        if table:
            txt = S.dump([(m.mask(s["name"]), [[m.mask_cell(t, k) for t, k in row] for row in s["rows"]])
                          for s in r["sheets"]])
        else:
            body = m.mask("\n\x1e\n".join(r["pages"]))
            txt = "".join("--- 第%d页 ---\n%s\n" % (n, s.strip()) for n, s in enumerate(body.split("\x1e"), 1))
        found = []          # 残留的原文写法：只留在内存结果里，供界面在原文里标出来；不写盘
        left = m.residual(txt if table else body, table, found)
        if left:
            r.update(status="residual", reason=tr("有残留：") + "、".join(left), left=list(dict.fromkeys(found)))
            continue
        if r["pictures"] and not table:
            txt += tr("\n（注：有 %d 页含图片，图片内容未输出）\n") % r["pictures"]
        r["suspects"] = [x for x in m.suspects(txt) if x not in v.ignored]
        if r.get("ocr"):            # 扫描件：和词库名称差一个字的，多半是识别错字，请人确认
            names = {E.squash(E.normalize(x)) for _, f, al in terms for x in [f] + al}
            r["suspects"] += [x for x in E.near(txt, names) if x not in v.ignored and x not in r["suspects"]]
        if M.active(v):
            known_ok = M.shown_names(v, r["suspects"])
            r["suspects"] = [x for x in r["suspects"] if x not in known_ok]
        txt, r["shown"] = M.render(txt, v)   # 先全部换成编号、查完残留，最后才按所选方式改写
        v.shown.pop(r["fid"], None)
        if r["shown"]:
            found = []
            left = m.residual(M.cover(txt, v), table, found)
            if left:
                r.update(status="residual", reason=tr("按所选脱敏方式改写后，复查有残留：") + "、".join(left),
                         left=list(dict.fromkeys(found)), by_method=True)
                continue
            v.shown[r["fid"]] = hashlib.sha256(txt.encode("utf-8")).hexdigest()
        r["masked"] = texts[r["fid"]] = txt
        hits = {}
        for t in E.TOKEN.findall((r["shown"] or {}).get("coded", txt)):      # 换成别的写法的也算一处替换
            hits[t] = hits.get(t, 0) + 1
        # 原文写法只放在内存结果里，供界面高亮；不写盘
        r["hits"] = hits
        r["surf"] = {t: sorted(m.surf.get(t) or {v.by_token.get(t, "")}, key=len, reverse=True) for t in hits}
        (p.review / (r["fid"] + ".txt")).write_bytes(txt.encode("utf-8"))
    withdrawn = []
    for f in p.out.glob("文件*.txt"):          # 内容变了的旧放行结果作废
        if f.read_bytes() != texts.get(f.stem, "").encode("utf-8"):
            f.unlink()
            f.with_suffix(".xlsx").unlink(missing_ok=True)
            withdrawn.append(f.stem)
    p.save_vault(v, pw)
    # 快速处理时不写含原文的清单
    with open(os.devnull if p.quick else p.root / "复核清单_含原文勿外传.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["类别", "内容", "说明"])
        w.writerows(["自动识别", n, k + "；请核对，简称请补进词库"] for k, n in auto)
        for r in rs:
            if r["status"] != "ok":
                w.writerow(["未处理" if r["status"] == "blocked" else "有残留已拦截", r["key"], r["reason"]])
            w.writerows(["已去水印", r["key"], "%s（%d 页）" % x] for x in r["wm"])
            w.writerows(["疑似简称，未替换", r["key"], x] for x in r.get("suspects", []))
            w.writerows(["没有输出", r["key"], x] for x in r.get("dropped", []))
            w.writerows(["疑似水印，未去除", r["key"], x] for x in r["wm_maybe"])
            if r["wm_image"]:
                w.writerow(["图片水印，未输出", r["key"], "%d 处，请看原件" % r["wm_image"]])
    n = [r["status"] for r in rs]
    p.log("run", by=by, keep_amounts=v.keep_amounts, methods=M.changed(v), items=len(v.items), quick=p.quick, files=len(rs), ok=n.count("ok"), blocked=n.count("blocked"), residual=n.count("residual"),
          watermark_files=sum(bool(r["wm"] or r["wm_image"]) for r in rs),
          image_watermark_checked=[r["fid"] for r in rs if r["wm_image"] and r["status"] == "ok"], auto=len(auto),
          ocr_files=[r["fid"] for r in rs if r.get("ocr") and r.get("fid")],
          new_tokens=sorted(set(v.by_token) - before),
          changed=sorted(fid for fid, t in texts.items() if fid in old and old[fid] != t.encode("utf-8")),
          added=sorted(fid for fid in texts if fid not in old), withdrawn=sorted(withdrawn),
          held={r["fid"]: r["status"] for r in rs if r["status"] != "ok" and r.get("fid")})
    for r in rs:
        r["auto"] = len(auto)
    return rs, v


def cmd_run(a):
    p = Project(a.project)
    pw = password(confirm=not p.vault.exists())
    v = open_vault(p, pw) if p.vault.exists() else E.Vault()
    v.keep_amounts = a.keep_amounts
    for x in a.method or ():
        k, _, how = x.partition("=")
        if not any(k in g for g in M.GROUPS) or how not in M.choices(k):
            die(tr("看不懂的脱敏方式：%s") % x)
        M.put(v, k, how)
    rs, _ = run_project(p, pw, p.pdfs(), v=v, checked=True if a.image_watermark_checked else (),
                        by=a.image_watermark_checked or "")
    n = [r["status"] for r in rs]
    print("共 %d：待复核 %d，未处理 %d，残留拦截 %d" % (len(rs), n.count("ok"), n.count("blocked"), n.count("residual")))
    print("识别出水印的文件 %d 个" % sum(bool(r["wm"] or r["wm_image"]) for r in rs))
    print("自动识别 %d 个名称，请看复核清单并补全词库。" % rs[0]["auto"])


def release(p, v, reviewer, fids, shown=None):
    """放行指定文件。shown: {fid: 复核人实际看到的文本}，与磁盘不一致则不放行。返回 {fid: 拦下原因或 ''}。"""
    p.out.mkdir(parents=True, exist_ok=True)
    lib, keep = p.library()
    terms = [(k, f, al) for k, f, al, _ in lib]
    # 用映射表里的全部名称再核一遍，包括自动识别的（后来列入“保留”的除外）
    terms += [(t[1:3], o, []) for t, o in v.by_token.items() if t[1:3] in E.KINDS and not E.kept(o, keep)]
    m = E.Masker(terms, v, keep=keep)
    res, hashes = {}, {}
    for fid in fids:
        for ext in (".txt", ".xlsx"):
            (p.out / (fid + ext)).unlink(missing_ok=True)
        body = (p.review / (fid + ".txt")).read_bytes().decode("utf-8-sig")
        left = m.residual(M.cover(body, v), S.is_table(body))
        # 有内容不是编号时，规则分不清哪些是按所选方式写的、哪些是后来改的，必须和处理结果一字不差
        moved = M.active(v) and fid in v.shown and v.shown[fid] != hashlib.sha256(body.encode("utf-8")).hexdigest()
        if moved or (shown is not None and shown.get(fid) != body):
            left = [tr("待复核文件被改动过，请重新处理")]
        res[fid] = "、".join(left)
        if not left:
            data = body.encode("utf-8")
            if S.is_table(body):
                S.write_xlsx(body, p.out / (fid + ".xlsx"), M.of(v, "金额") == M.PLAIN)
            (p.out / (fid + ".txt")).write_bytes(data)
            hashes[fid] = hashlib.sha256(data).hexdigest()
    p.log("release", reviewer=reviewer, released=len(hashes), held=len(res) - len(hashes), sha256=hashes,
          held_files={fid: why for fid, why in res.items() if why})
    return res


# ---------- 外发记录：什么时候、谁、把哪几份（按内容哈希）交给了 AI ----------
SEND_LOG = "外发记录.jsonl"


def batches(p):
    f = p.root / SEND_LOG
    if not f.is_file():
        return []
    out = []
    for line in f.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out


def released_text(p, fid):
    return (p.out / (fid + ".txt")).read_bytes().decode("utf-8")


def send_batch(p, fids, by, method):
    """记一次外发。只记文件编号、内容哈希和占位符编号，不记原文、不记原文件名。返回批次号。"""
    files, tokens = {}, set()
    for fid in fids:
        body = released_text(p, fid)
        files[fid] = hashlib.sha256(body.encode("utf-8")).hexdigest()
        tokens |= set(E.TOKEN.findall(body))
    n = len(batches(p)) + 1
    rec = dict(batch=n, time=datetime.datetime.now().isoformat(timespec="seconds"), by=by, method=method,
               files=files, tokens=sorted(tokens))
    with open(p.root / SEND_LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    p.log("send", by=by, batch=n, method=method, files=len(files))
    return n


def sent_tokens(p):
    out = set()
    for b in batches(p):
        out |= set(b.get("tokens", []))
    return out


def sent_status(p):
    """{fid: (最后一次外发的批次号, 当时的哈希)}"""
    out = {}
    for b in batches(p):
        for fid, h in b.get("files", {}).items():
            out[fid] = (b["batch"], h)
    return out


def export_zip(p, fids, dst, prompt):
    """外发包：只含已放行的脱敏文件和给 AI 的说明。文件名只用编号，不带原文件名。"""
    import zipfile
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("请先读我_给AI的说明.txt", prompt)
        for fid in fids:
            for ext in (".txt", ".xlsx"):
                f = p.out / (fid + ext)
                if f.is_file():
                    z.write(f, fid + ext)
    os.replace(tmp, dst)
    return dst


def cmd_release(a):
    p = Project(a.project)
    files = sorted(p.review.glob("文件*.txt"))
    if not files:
        die(tr("没有待复核文件"))
    if not a.confirm:
        die(tr("请先人工看过“待复核”全部文件，再加 --confirm"))
    v = open_vault(p, password())
    clear(p.out)
    res = release(p, v, a.reviewer, [f.stem for f in files])
    for fid, why in res.items():
        if why:
            print(tr("%s 未放行：%s") % (fid, why))
    n = sum(not x for x in res.values())
    print("放行 %d，拦下 %d。只可把“可给AI”文件夹里的文件交给 AI。" % (n, len(res) - n))


def cmd_restore(a):
    from chameleon import restore as R
    p = Project(a.project)
    v = open_vault(p, password())
    if a.hold is not None:
        v.hold = [x for x in re.split("[,，]", a.hold) if x]
        if any(not any(k in g for g in M.GROUPS) for k in v.hold):
            die(tr("没有这种类型：%s") % a.hold)
    src = Path(a.file)
    out, _, unknown = R.restore_text(src.read_text(encoding="utf-8-sig"), p.root, v)
    p.restored.mkdir(exist_ok=True)
    dst = p.restored / src.name
    if dst.resolve() == src.resolve():
        die(tr("请不要对“已还原”里的文件再次还原"))
    dst.write_text(out, encoding="utf-8")
    p.log("restore", unknown=len(unknown))
    print("已还原到", dst)
    if unknown:
        print("警告：AI 写出了不存在的占位符，请核对：", " ".join(unknown))


def main():
    for s in (sys.stdin, sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="c", required=True)
    for name, fn in (("new", cmd_new), ("run", cmd_run), ("release", cmd_release), ("restore", cmd_restore)):
        x = sp.add_parser(name)
        x.add_argument("project")
        x.set_defaults(f=fn)
        if name == "release":
            x.add_argument("--reviewer", required=True)
            x.add_argument("--confirm", action="store_true")
        if name == "run":
            x.add_argument("--keep-amounts", action="store_true", help="不脱敏金额")
            x.add_argument("--method", action="append", metavar="类型=方式",
                           help="如 人员=partial、金额=approx；方式：token、partial、approx（仅金额）、hide、plain")
            x.add_argument("--image-watermark-checked", metavar="姓名", help="已人工确认图片水印不涉密")
        if name == "restore":
            x.add_argument("file")
            x.add_argument("--hold", metavar="类型", help="不还原的类型，用逗号分开，如 人员,金额")
    x = sp.add_parser("survey")
    x.add_argument("dir")
    x.set_defaults(f=cmd_survey)
    a = ap.parse_args()
    try:
        a.f(a)
    except Stop as e:
        print(tr("停止：") + str(e))
        sys.exit(e.code)
