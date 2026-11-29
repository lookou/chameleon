"""把 AI 返回的文字或文件换回原文。只在本机，不联网。"""
import datetime
import json
import re
import zipfile
from pathlib import Path

from chameleon import engine as E
from chameleon.i18n import tr

EXT = {".txt", ".md", ".csv", ".xlsx", ".docx"}
KEY_FILE = "还原密码_勿外传.txt"


def base():
    from chameleon import storage
    return storage.base()


def projects(root):
    """有映射表的项目文件夹。"""
    if not Path(root).is_dir():
        return []
    return sorted(p for p in Path(root).iterdir() if (p / "保险库" / "map.enc").is_file())


def saved_password(project):
    f = Path(project) / KEY_FILE
    return f.read_text(encoding="utf-8-sig").strip() if f.is_file() else ""


def load(project, pw):
    return E.Vault.load(Path(project) / "保险库" / "map.enc", pw)


def decode(raw):
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("gb18030")


def count(text):
    return len(E.TOKEN_LOOSE.findall(text))


def _xlsx(src, dst, v):
    import openpyxl
    with zipfile.ZipFile(src) as z:
        if sum(i.file_size for i in z.infolist()) > 1 << 30:
            raise ValueError(tr("文件解压后过大"))
        lost = any(i.filename.lower().startswith(("xl/media/", "xl/charts/", "xl/drawings/")) for i in z.infolist())
    wb = openpyxl.load_workbook(src)
    n, unknown, formula = 0, set(), 0
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                if not isinstance(c.value, str) or not E.TOKEN_LOOSE.search(c.value):
                    continue
                if c.data_type == "f":           # 公式里的占位符不动，避免改坏公式
                    formula += 1
                    continue
                n += count(c.value)
                whole = E.TOKEN_LOOSE.fullmatch(c.value.strip())
                out, bad = E.restore(c.value, v)
                unknown |= set(bad)
                n -= len(E.TOKEN_LOOSE.findall(out))
                num = out.replace(",", "").strip()
                if whole and whole.group(1) == "金额" and re.fullmatch(r"-?\d+(\.\d+)?", num):
                    c.value = float(num) if "." in num else int(num)
                else:
                    c.value = out
                    c.data_type = "s"            # 原文以 = 开头也只当文字
    renamed = []
    if not formula and not any(c.data_type == "f" for ws in wb.worksheets for r in ws.iter_rows() for c in r):
        for ws in wb.worksheets:
            out, bad = E.restore(ws.title, v)
            unknown |= set(bad)
            if out != ws.title:
                ws.title = re.sub(r"[\[\]:*?/\\']", "_", out)[:31]
                renamed.append(1)
    n += len(renamed)
    wb.save(dst)
    notes = []
    if formula:
        notes.append(tr("%d 个公式里的占位符没有还原") % formula)
    if lost:
        notes.append(tr("图片或图表可能没有保留，请对照 AI 原文件"))
    return n, sorted(unknown), notes


# ---------- Word：只改 <w:t> 里的文字，格式、表格、图片原样保留 ----------
_WT = re.compile(r"<w:t(?:\s[^>]*)?>([^<]*)</w:t>")
_WP = re.compile(r"<w:p[\s>/]|</w:p>")
_WPARTS = re.compile(r"word/(?:document|header\d*|footer\d*|footnotes|endnotes|comments)\.xml$")


def _unescape(s):
    import html
    return html.unescape(s)


def _escape(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _paragraphs(xml):
    """同一段里的 <w:t> 分成一组。Word 常把一个占位符拆在几段格式里，要整段一起找。"""
    import bisect
    cuts = [m.start() for m in _WP.finditer(xml)]
    groups, last = [], None
    for m in _WT.finditer(xml):
        k = bisect.bisect(cuts, m.start())
        if k != last:
            groups.append([])
            last = k
        groups[-1].append(m)
    return groups


def _docx_part(xml, v):
    import bisect
    out, pos, n, unknown = [], 0, 0, set()
    for g in _paragraphs(xml):
        texts = [_unescape(m.group(1)) for m in g]
        joined = "".join(texts)
        found = list(E.TOKEN_LOOSE.finditer(joined))
        if not found:
            continue
        starts, acc = [], 0
        for t in texts:
            starts.append(acc)
            acc += len(t)

        def at(i):                      # 第 i 个字落在哪段格式里（空段跳过）
            k = bisect.bisect_right(starts, i) - 1
            return k, i - starts[k]
        for m in reversed(found):
            t = "【%s%s】" % (m.group(1), m.group(2))
            if t not in v.by_token:
                unknown.add(t)
                continue
            n += 1
            (i, a), (j, b) = at(m.start()), at(m.end() - 1)
            b += 1
            if i == j:
                texts[i] = texts[i][:a] + v.by_token[t] + texts[i][b:]
            else:
                texts[i] = texts[i][:a] + v.by_token[t]
                for k in range(i + 1, j):
                    texts[k] = ""
                texts[j] = texts[j][b:]
        for m, t in zip(g, texts):
            out.append(xml[pos:m.start()])
            out.append('<w:t xml:space="preserve">%s</w:t>' % _escape(t))
            pos = m.end()
    out.append(xml[pos:])
    return "".join(out), n, unknown


def _docx(src, dst, v):
    n, unknown, other = 0, set(), 0
    with zipfile.ZipFile(src) as z:
        if sum(i.file_size for i in z.infolist()) > 1 << 30:
            raise ValueError(tr("文件解压后过大"))
        if "word/document.xml" not in z.namelist():
            raise ValueError(tr("不是 Word 文档或已损坏"))
        tmp = dst.with_name(dst.name + ".part")
        try:
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as out:
                for i in z.infolist():
                    data = z.read(i)
                    if _WPARTS.match(i.filename):
                        xml, k, bad = _docx_part(data.decode("utf-8"), v)
                        n, unknown = n + k, unknown | bad
                        data = xml.encode("utf-8")
                    elif i.filename.lower().endswith(".xml"):
                        other += len(E.TOKEN_LOOSE.findall(data.decode("utf-8", "replace")))
                    out.writestr(i, data)
            tmp.replace(dst)
        finally:
            tmp.unlink(missing_ok=True)
    notes = [tr("图表、SmartArt 里还有 %d 个占位符没有还原，请在 Word 里手动改") % other] if other else []
    return n, sorted(unknown), notes


def _docx_text(src):
    parts = []
    with zipfile.ZipFile(src) as z:
        for name in sorted(z.namelist(), key=lambda x: x != "word/document.xml"):
            if _WPARTS.match(name):
                xml = z.read(name).decode("utf-8")
                parts += ["".join(_unescape(m.group(1)) for m in g) for g in _paragraphs(xml)]
    return "\n".join(parts)


def unused(d, stem, ext):
    """不覆盖已有文件。"""
    i = 0
    while True:
        f = d / ("%s_已还原%s%s" % (stem, "(%d)" % i if i else "", ext))
        if not f.exists():
            return f
        i += 1


def restore_file(src, project, v, sent=None, by=""):
    """返回 (输出路径, 还原处数, 不存在的占位符, 提示)"""
    src, d = Path(src), Path(project) / "已还原"
    if src.suffix.lower() not in EXT:
        raise ValueError(tr("只支持 txt、md、csv、xlsx、docx；PDF 请复制文字粘贴进来"))
    d.mkdir(exist_ok=True)
    dst = unused(d, src.stem, src.suffix.lower())
    if src.suffix.lower() == ".xlsx":
        n, unknown, notes = _xlsx(src, dst, v)
    elif src.suffix.lower() == ".docx":
        n, unknown, notes = _docx(src, dst, v)
    else:
        text = decode(src.read_bytes())
        out, unknown = E.restore(text, v)
        n, notes = count(text) - len(E.TOKEN_LOOSE.findall(out)), []
        # csv 用带 BOM 的 UTF-8，Excel 打开不乱码
        dst.write_bytes(out.encode("utf-8-sig" if src.suffix.lower() == ".csv" else "utf-8"))
    log(project, len(unknown), **trail(source_text(src), v, sent, n, by, "文件"))
    return dst, n, unknown, notes


def trail(text, v, sent, n, by, source):
    """还原记录里留的追溯信息：用到哪些占位符（编号，不是原文）、几个没发过。"""
    import hashlib
    _, marks, s = check(text, v, sent)
    return dict(n=n, unsent=len(s["unsent"]), tokens=sorted({m[3] for m in marks if m[4] != "unknown"}),
                source=source, by=by, sha256=hashlib.sha256(text.encode("utf-8")).hexdigest())


def check(text, v, sent=None):
    """核对 AI 回答里的占位符。返回 (还原后的文字, 标记列表, 汇总)。
    标记：(起, 止, 类型, 占位符, 状态)，状态 ok / unknown（映射表里没有）/ unsent（没发给过 AI，可能是 AI 编的）。
    sent 为 None 表示没有外发记录，不做“没发过”的核对。"""
    out, marks, pos, size = [], [], 0, 0
    loose, unknown, unsent, n = 0, [], [], 0
    for m in E.TOKEN_LOOSE.finditer(text):
        out.append(text[pos:m.start()])
        size += m.start() - pos
        pos = m.end()
        t = "【%s%s】" % (m.group(1), m.group(2))
        start = size
        if t in v.by_token:
            val, state = v.by_token[t], "ok"
            n += 1
            if m.group() != t:
                loose += 1
            if sent is not None and t not in sent:
                state = "unsent"
                if t not in unsent:
                    unsent.append(t)
        else:
            val, state = m.group(), "unknown"
            if t not in unknown:
                unknown.append(t)
        out.append(val)
        size += len(val)
        marks.append((start, start + len(val), m.group(1), t, state))
    out.append(text[pos:])
    return "".join(out), marks, dict(n=n, loose=loose, unknown=unknown, unsent=unsent)


def source_text(src):
    """文件里的全部文字，用来核对占位符。"""
    src = Path(src)
    if src.suffix.lower() == ".docx":
        return _docx_text(src)
    if src.suffix.lower() == ".xlsx":
        import openpyxl
        wb = openpyxl.load_workbook(src, read_only=True)
        parts = [ws.title for ws in wb.worksheets]
        for ws in wb.worksheets:
            for row in ws.iter_rows(values_only=True):
                parts += [c for c in row if isinstance(c, str)]
        wb.close()
        return "\n".join(parts)
    return decode(src.read_bytes())


def restore_text(text, project, v):
    out, unknown = E.restore(text, v)
    return out, count(text) - len(E.TOKEN_LOOSE.findall(out)), unknown


def save_text(out, project, v=None, src_text=None, sent=None, by=""):
    d = Path(project) / "已还原"
    d.mkdir(exist_ok=True)
    dst = unused(d, "AI回答", ".txt")
    dst.write_text(out, encoding="utf-8")
    if v is not None and src_text is not None:
        kw = trail(src_text, v, sent, check(src_text, v)[2]["n"], by, "粘贴")
        log(project, len(check(src_text, v)[2]["unknown"]), **kw)
    else:
        log(project, 0)
    return dst


def log(project, unknown, **kw):
    rec = {"time": datetime.datetime.now().isoformat(timespec="seconds"), "action": "restore", "unknown": unknown}
    rec.update(kw)
    with open(Path(project) / "操作日志.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
