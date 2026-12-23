"""把 AI 返回的文字或文件换回原文。只在本机，不联网。"""
import datetime
import json
import re
import zipfile
from pathlib import Path

from chameleon import calc as C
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
    n, unknown, formula, formulas, calc_bad = 0, set(), 0, 0, 0
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                if not isinstance(c.value, str):
                    continue
                if c.data_type == "f":           # Excel 公式：金额占位符换成数字，文字占位符只换引号里的
                    formulas += 1
                    if E.TOKEN_LOOSE.search(c.value):
                        c.value, k, left, bad = formula_restore(c.value, v)
                        n, formula, unknown = n + k, formula + left, unknown | bad
                    continue
                if not E.TOKEN_LOOSE.search(c.value) and not C.MARK.search(c.value):
                    continue
                whole = E.TOKEN_LOOSE.fullmatch(c.value.strip())
                one = C.MARK.fullmatch(c.value.strip())
                out, _, s = check(c.value, v)
                n, unknown = n + s["n"], unknown | set(s["unknown"])
                calc_bad += sum(bool(x["error"]) for x in s["calcs"] if not x["hint"])
                num = out.replace(",", "").strip()
                if ((whole and whole.group(1) == "金额") or (one and s["calcs"] and not s["calcs"][0]["error"])) \
                        and re.fullmatch(r"-?\d+(\.\d+)?", num):
                    c.value = float(num) if "." in num else int(num)
                else:
                    c.value = out
                    c.data_type = "s"            # 原文以 = 开头也只当文字
    if formulas:                                 # 打开时让 Excel 用真实金额重算
        wb.calculation.fullCalcOnLoad = True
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
    if calc_bad:
        notes.append(tr("%d 个算式算不出，已标“无法计算”，请核对") % calc_bad)
    if lost:
        notes.append(tr("图片或图表可能没有保留，请对照 AI 原文件"))
    return n, sorted(unknown), notes


def formula_restore(f, v):
    """Excel 公式里的占位符：引号里的换成原文（引号加倍）；引号外的金额换成数字，公式照常计算。
    返回 (新公式, 还原处数, 没还原的个数, 本项目没有的占位符)。"""
    out, pos, n, left, unknown = [], 0, 0, 0, set()
    for m in E.TOKEN_LOOSE.finditer(f):
        out.append(f[pos:m.start()])
        pos = m.end()
        t = "【%s%s】" % (m.group(1), m.group(2))
        val = v.by_token.get(t)
        quoted = f[:m.start()].count('"') % 2 == 1
        if val is None:
            unknown.add(t)
            left += 1
            out.append(m.group())
        elif v.held(t):
            left += 1
            out.append(m.group())
        elif quoted:
            out.append(val.replace('"', '""'))
            n += 1
        else:
            try:
                d, _ = C.amount(val) if m.group(1) == "金额" else (None, 0)
            except C.CalcError:
                d = None
            if d is None:
                left += 1
                out.append(m.group())
            else:
                out.append(("(%s)" % d) if d < 0 else str(d))
                n += 1
    out.append(f[pos:])
    return "".join(out), n, left, unknown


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
        _, _, s = check(joined, v)
        n, unknown = n + s["n"], unknown | set(s["unknown"])
        if not s["spans"]:
            continue
        starts, acc = [], 0
        for t in texts:
            starts.append(acc)
            acc += len(t)

        def at(i):                      # 第 i 个字落在哪段格式里（空段跳过）
            k = bisect.bisect_right(starts, i) - 1
            return k, i - starts[k]
        for start, end, new in reversed(s["spans"]):
            (i, a), (j, b) = at(start), at(end - 1)
            b += 1
            if i == j:
                texts[i] = texts[i][:a] + new + texts[i][b:]
            else:
                texts[i] = texts[i][:a] + new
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
        out, n, unknown = apply(text, v)
        notes = []
        # csv 用带 BOM 的 UTF-8，Excel 打开不乱码
        dst.write_bytes(out.encode("utf-8-sig" if src.suffix.lower() == ".csv" else "utf-8"))
    log(project, len(unknown), **trail(source_text(src), v, sent, n, by, "文件"))
    return dst, n, unknown, notes


def trail(text, v, sent, n, by, source):
    """还原记录里留的追溯信息：用到哪些占位符（编号，不是原文）、几个没发过。"""
    import hashlib
    _, marks, s = check(text, v, sent)
    used = {m[3] for m in marks if m[4] not in ("unknown", "held")} | {t for t, st in s["inner"] if st != "unknown"}
    rec = dict(n=n, unsent=len(s["unsent"]), tokens=sorted(used),
               source=source, by=by, sha256=hashlib.sha256(text.encode("utf-8")).hexdigest())
    if s["held"]:
        rec["held"] = len(s["held"])
    done = [c for c in s["calcs"] if not c["hint"]]
    if done:                            # 只记个数，不记金额
        rec.update(calcs=len(done), calc_errors=sum(bool(c["error"]) for c in done))
    return rec


def _pieces(text):
    """要替换的位置，按顺序：("calc", 算式标记) 或 ("tok", 占位符)。算式里的占位符归算式。"""
    calcs = list(C.MARK.finditer(text))
    out, k = [], 0
    for m in E.TOKEN_LOOSE.finditer(text):
        while k < len(calcs) and calcs[k].end() <= m.start():
            out.append(("calc", calcs[k]))
            k += 1
        if k < len(calcs) and calcs[k].start() <= m.start():
            continue
        out.append(("tok", m))
    out += [("calc", c) for c in calcs[k:]]
    return out


def check(text, v, sent=None):
    """核对 AI 回答里的占位符，并算出 {{= 算式 }}。返回 (还原后的文字, 标记列表, 汇总)。
    标记：(起, 止, 类型, 占位符, 状态)，状态 ok / unknown（映射表里没有）/ held（用户选择不还原）/ unsent（没发给过 AI，可能是 AI 编的）。
    汇总里 spans 是原文上的替换 [(起, 止, 新文字)]；calcs 是每个算式：
    expr 原样、shown 代入真实金额后、result 结果文字、error 算不出的原因、at 结果在还原文字里的位置、
    hint 为真表示 AI 没加标记、只是看得出是算式，结果仅供核对、没有写进还原文字。
    sent 为 None 表示没有外发记录，不做“没发过”的核对。"""
    out, marks, spans, calcs, inner, pos, size = [], [], [], [], [], 0, 0
    s = dict(n=0, loose=0, unknown=[], unsent=[], held=[])

    def keep(t):
        if t in v.by_token and v.held(t):
            if t not in s["held"]:
                s["held"].append(t)
            return True
        return False

    def keeps(expr):                    # 算式里有不还原的金额：整个算式原样留着，免得结果透露出来
        return any([keep("【%s%s】" % x.groups()) for x in E.TOKEN_LOOSE.finditer(expr)])

    def look(m):
        t = "【%s%s】" % (m.group(1), m.group(2))
        if t not in v.by_token:
            if t not in s["unknown"]:
                s["unknown"].append(t)
            return t, None, "unknown"
        if keep(t):
            return t, None, "held"
        s["n"] += 1
        if m.group() != t:
            s["loose"] += 1
        if sent is not None and t not in sent:
            if t not in s["unsent"]:
                s["unsent"].append(t)
            return t, v.by_token[t], "unsent"
        return t, v.by_token[t], "ok"

    def resolve(m):
        t, val, state = look(m)
        inner.append((t, state))
        if val is None:
            raise C.CalcError(tr("%s 本项目里没有") % t)
        if m.group(1) != "金额":
            raise C.CalcError(tr("%s 不是金额") % t)
        return val

    def quiet(m):                       # 只算、不计数（没加标记的算式，正文里已经计过）
        t = "【%s%s】" % (m.group(1), m.group(2))
        if t not in v.by_token:
            raise C.CalcError(tr("%s 本项目里没有") % t)
        if m.group(1) != "金额":
            raise C.CalcError(tr("%s 不是金额") % t)
        return v.by_token[t]

    def shown(expr):
        return C.substitute(expr, lambda m: v.by_token.get("【%s%s】" % (m.group(1), m.group(2)), m.group()))

    segs = []
    for what, m in _pieces(text):
        out.append(text[pos:m.start()])
        size += m.start() - pos
        pos = m.end()
        if what == "tok":
            t, val, state = look(m)
            val = m.group() if val is None else val
            marks.append((size, size + len(val), m.group(1), t, state))
        elif keeps(m.group(1)):
            val = m.group()
        else:
            c = dict(expr=m.group(1).strip(), shown=shown(m.group(1)), hint=False, error="", result="")
            try:
                c["value"], c["result"] = C.evaluate(m.group(1), resolve)
                val = c["result"]
            except C.CalcError as e:
                c["error"] = str(e)
                val = tr("〔无法计算：%s〕") % c["shown"]
            c["at"] = (size, size + len(val))
            calcs.append(c)
        if val != m.group():
            spans.append((m.start(), m.end(), val))
        segs.append((m.start(), m.end(), size, size + len(val)))
        out.append(val)
        size += len(val)
    out.append(text[pos:])

    def omap(p):
        off = 0
        for ia, ib, oa, ob in segs:
            if p >= ib:
                off = ob - ib
            elif p >= ia:
                return oa
            else:
                break
        return p + off
    marked = [(m.start(), m.end()) for m in C.MARK.finditer(text)]
    for a, b in C.bare(text):
        if any(x < b and a < y for x, y in marked):
            continue
        expr = text[a:b]
        if keeps(expr):
            continue
        c = dict(expr=expr, shown=shown(expr), hint=True, error="", result="", at=(omap(a), omap(b)))
        try:
            c["value"], c["result"] = C.evaluate(expr, quiet)
        except C.CalcError as e:
            c["error"] = str(e)
        calcs.append(c)
    calcs.sort(key=lambda c: c["at"])
    s.update(spans=spans, calcs=calcs, inner=inner)
    return "".join(out), marks, s


def apply(text, v):
    """还原一段文字（含算式）。返回 (还原后, 还原处数, 不存在的占位符)。"""
    out, _, s = check(text, v)
    return out, s["n"], s["unknown"]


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
    return apply(text, v)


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
