"""Word（.docx / .docm）读取。只读，不改原件。

输出和 PDF 一样是逐页文字，后面的替换、残留复查、复核、放行都走同一条路。
页按 Word 上次保存时的分页（lastRenderedPageBreak）和手动分页符划分，和在 Word 里看到的大致一致。

给 AI 的：正文、表格（每行一行，| 单元格 | 单元格 |）、文本框、脚注尾注。
不给 AI、但列出来请人看的：页眉页脚、批注、隐藏文字、删除的修订、图表、SmartArt、嵌入对象。
以上全部都查涉密字样。页眉页脚里的图片按图片水印处理，需要人工看原件确认。
"""
import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

from chameleon import engine as E
from chameleon.i18n import tr

EXT = {".docx", ".docm", ".doc"}
MAX_UNZIPPED = 1 << 30
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MAIN = "word/document.xml"


def _local(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _on(el, name):
    """<w:vanish/>、<w:vanish w:val="true"/> 为开；w:val="0/false/off" 为关。"""
    x = el.find(W + name) if el is not None else None
    return x is not None and x.get(W + "val", "true").lower() not in ("0", "false", "off")


def _children(el, name):
    """直接子元素，穿过内容控件（w:sdt/w:sdtContent）和自定义 XML 包装。嵌套表格不算。"""
    for c in el:
        k = _local(c.tag)
        if k == name:
            yield c
        elif k in ("sdt", "sdtContent", "customXml"):
            yield from _children(c, name)


class _Reader:
    """把一个 XML 部件读成逐页文字，同时统计图片、隐藏文字、修订。"""

    def __init__(self, hidden_styles):
        self.hidden_styles = hidden_styles
        self.pages, self.lines, self.buf = [], [], []
        self.images, self.page_images = 0, set()
        self.hidden, self.revised, self.marks = [], False, []

    # ---- 分页 ----
    def _flush_line(self):
        s = "".join(self.buf)
        self.buf = []
        if s.strip():
            self.lines.append(s.rstrip())

    def page_break(self):
        self._flush_line()
        if self.lines:                 # 连续分页符（手动分页 + Word 记的分页）只算一次
            self.pages.append("\n".join(self.lines))
            self.lines = []

    def done(self):
        self.page_break()
        return self.pages

    # ---- 遍历 ----
    def walk(self, el, hidden=False):
        name = _local(el.tag)
        if name in ("Fallback", "instrText", "delInstrText", "fldData"):
            return                      # Fallback 是同一内容的旧格式副本
        if name in ("del", "moveFrom"):
            self.revised = True
            for t in el.iter(W + "delText"):
                self.hidden.append(t.text or "")
            for t in el.iter(W + "t"):
                self.hidden.append(t.text or "")
            return
        if name in ("ins", "moveTo"):
            self.revised = True
        if name == "p":
            ppr = el.find(W + "pPr")
            if ppr is not None and _on(ppr, "pageBreakBefore"):
                self.page_break()
            outer = self.buf
            self.buf = []
            for c in el:
                self.walk(c, hidden)
            self._flush_line()
            self.buf = outer
            sect = ppr.find(W + "sectPr") if ppr is not None else None
            if sect is not None:
                kind = sect.find(W + "type")
                if kind is None or kind.get(W + "val") in ("nextPage", "oddPage", "evenPage"):
                    self.page_break()
            return
        if name == "tbl":
            self._flush_line()
            for row in _children(el, "tr"):
                cells = []
                for tc in _children(row, "tc"):
                    sub = _Reader(self.hidden_styles)
                    for c in tc:
                        if _local(c.tag) != "tcPr":
                            sub.walk(c, hidden)
                    txt = " ".join(x.strip() for x in sub.done() if x.strip()).replace("\n", " ")
                    cells.append(txt)
                    self.images += sub.images
                    if sub.images:
                        self.page_images.add(len(self.pages))
                    self.hidden += sub.hidden
                    self.revised |= sub.revised
                    self.marks += sub.marks
                if any(cells):          # 两头也加 |：行尾不是汉字，换行拼接时不会把上一行的末格并进下一行的名称
                    self.lines.append("| " + " | ".join(cells) + " |")
            return
        if name == "r":
            rpr = el.find(W + "rPr")
            style = rpr.find(W + "rStyle") if rpr is not None else None
            off = hidden or _on(rpr, "vanish") or (style is not None and style.get(W + "val") in self.hidden_styles)
            for c in el:
                k = _local(c.tag)
                if k == "t":
                    (self.hidden.append if off else self.buf.append)(c.text or "")
                elif off:
                    if k in ("drawing", "pict", "object"):
                        self.walk(c, True)
                elif k == "tab":
                    self.buf.append("\t")
                elif k == "br":
                    if c.get(W + "type") == "page":
                        self.page_break()
                    else:
                        self.buf.append("\n")
                elif k == "cr":
                    self.buf.append("\n")
                elif k == "noBreakHyphen":
                    self.buf.append("-")
                elif k == "lastRenderedPageBreak":
                    self.page_break()
                elif k in ("drawing", "pict", "object", "AlternateContent"):
                    self.walk(c, off)
            return
        if name in ("blip", "imagedata"):
            self.images += 1
            self.page_images.add(len(self.pages))
            return
        if name == "textpath":           # 艺术字水印：<v:textpath string="……"/>
            self.marks.append(el.get("string", ""))
            return
        if name == "txbxContent":
            self._flush_line()
        for c in el:
            self.walk(c, hidden)


def _parse(z, name):
    x = z.read(name)
    head = x[:4096].decode("utf-8", "replace")
    if "<!DOCTYPE" in head or "<!ENTITY" in x.decode("utf-8", "replace"):
        raise ValueError(tr("文件结构异常"))
    return ET.fromstring(x)


def _hidden_styles(z, names):
    if "word/styles.xml" not in names:
        return set()
    root = _parse(z, "word/styles.xml")
    return {s.get(W + "styleId") for s in root.iter(W + "style") if _on(s.find(W + "rPr"), "vanish")}


def _text_of(root):
    """部件里的全部文字（批注、图表等），段间换行。"""
    out = []
    for el in root.iter():
        k = _local(el.tag)
        if k in ("t", "delText", "v") and el.text:
            out.append(el.text)
        elif k in ("p", "pt"):
            out.append("\n")
    return E.normalize("".join(out))


def _clean(s):
    return re.sub(r"\s+", " ", E.normalize(s)).strip()


def _doc(path, r, block, secret):
    raw = Path(path).read_bytes()
    if any((w + "★").encode(enc) in raw for w in ("绝密", "机密", "秘密") for enc in ("utf-16-le", "gb18030")):
        r["raw_secret"] = True
    block(tr("旧版 Word（.doc）读不了，请用 Word 或 WPS 另存为 .docx 后再处理"))


def extract(path):
    path = Path(path)
    r = {"path": str(path), "n": 0, "scan": 0, "status": "ok", "reason": "", "pages": [], "pictures": 0, "wm": [],
         "wm_maybe": [], "wm_image": 0, "raw_secret": False, "dropped": []}

    def block(why):
        if r["status"] == "ok":
            r.update(status="blocked", reason=why)

    def secret(t, strict):
        if E.secret_marked(t) or (strict and E.secret_name(t)):
            r["raw_secret"] = True
    if path.suffix.lower() == ".doc":
        _doc(path, r, block, secret)
        return r
    try:
        if not zipfile.is_zipfile(path):
            block(tr("无法打开（加密或损坏）"))
            return r
        with zipfile.ZipFile(path) as z:
            names = {i.filename for i in z.infolist()}
            if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED:
                block(tr("文件解压后过大"))
                return r
            if MAIN not in names:
                block(tr("不是 Word 文档或已损坏"))
                return r
            styles = _hidden_styles(z, names)
            main = _Reader(styles)
            main.walk(_parse(z, MAIN))
            pages = main.done()
            notes = []
            for part, label in (("word/footnotes.xml", "脚注"), ("word/endnotes.xml", "尾注")):
                if part not in names:
                    continue
                for i, fn in enumerate(x for x in _parse(z, part) if x.get(W + "type") in (None, "normal")):
                    sub = _Reader(styles)
                    sub.walk(fn)
                    t = " ".join(sub.done()).strip()
                    main.hidden += sub.hidden
                    if t:
                        notes.append("%s%d：%s" % (label, len(notes) + 1, t))
            if notes:
                if not pages:
                    pages = [""]
                pages[-1] = (pages[-1] + "\n\n" + "\n".join(notes)).strip()
            marks, wm_img = list(main.marks), 0
            for name in sorted(names):
                low = name.lower()
                if re.match(r"word/(header|footer)\d*\.xml$", low):
                    hf = _Reader(styles)
                    hf.walk(_parse(z, name))
                    wm_img += hf.images
                    marks += hf.marks
                    for t in hf.done() + hf.hidden:
                        for line in t.split("\n"):
                            if _clean(line):
                                r["dropped"].append(tr("页眉页脚：") + _clean(line))
                                secret(line, True)
                elif low in ("word/comments.xml", "word/commentsextended.xml") or low.startswith(
                        ("word/charts/", "word/diagrams/data", "docprops/")) and low.endswith(".xml"):
                    t = _text_of(_parse(z, name))
                    secret(t, False)
                    if low == "word/comments.xml" and t.strip():
                        n = sum(1 for _ in _parse(z, name).iter(W + "comment"))
                        r["dropped"].append(tr("批注 %d 条") % n)
                    elif low.startswith("word/charts/chart"):
                        r["dropped"].append(tr("图表：图里的文字和数字"))
                    elif low.startswith("word/diagrams/data") and t.strip():
                        r["dropped"].append(tr("SmartArt 图形里的文字"))
                elif low.startswith("word/embeddings/"):
                    r["dropped"].append(tr("嵌入对象（%s）：内容没有检查，请看原件") % Path(name).name)
                elif low.startswith("word/afchunk") or low.endswith(".mht"):
                    r["dropped"].append(tr("嵌入的网页或 RTF 片段：没有读取，请看原件"))
            for t in main.hidden:
                secret(t, False)
            hidden = _clean("".join(main.hidden))
            if hidden:
                r["dropped"].append(tr("隐藏文字或删除的修订：") + (hidden[:40] + "……" if len(hidden) > 40 else hidden))
            if main.revised:
                r["dropped"].append(tr("有修订痕迹：按“接受全部修订”后的文字处理"))
            marks = [_clean(m) for m in marks if _clean(m)]
            for m in marks:
                secret(m, True)
            r["wm"] = sorted((m, max(1, len(pages))) for m in set(marks))
            r["wm_image"] = wm_img
    except (ValueError, ET.ParseError, zipfile.BadZipFile, KeyError) as e:
        block(str(e) if isinstance(e, ValueError) and str(e) else tr("无法读取（损坏或格式不支持，%s）") % type(e).__name__)
        return r
    except Exception as e:
        block(tr("解析失败 ") + type(e).__name__)
        return r
    pages = [E.normalize(p) for p in pages] or [""]
    for p in pages:
        secret(p, False)
    r["pages"], r["n"] = pages, len(pages)
    r["pictures"] = len(main.page_images)
    r["dropped"] = sorted(set(r["dropped"]))
    if len(E.squash("".join(pages))) < 20:
        if main.images:
            r["scan"] = r["n"]
            block(tr("内容基本是图片（扫描件），需 OCR"))
        else:
            block(tr("没有文字"))
    return r


# ---------- 生成（示例项目、自检、测试用） ----------
NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:v="urn:schemas-microsoft-com:vml" xmlns:o="urn:schemas-microsoft-com:office:office" '
      'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
      'xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape" '
      'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
      'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"')


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def para(text, bold=False):
    rpr = "<w:rPr><w:b/></w:rPr>" if bold else ""
    return '<w:p><w:r>%s<w:t xml:space="preserve">%s</w:t></w:r></w:p>' % (rpr, esc(text))


def table(rows):
    body = "".join("<w:tr>%s</w:tr>" % "".join("<w:tc>%s</w:tc>" % para(c) for c in row) for row in rows)
    return "<w:tbl>%s</w:tbl>" % body


def write_docx(path, blocks, header=None, parts=None, body_xml=""):
    """blocks：字符串是一段，列表是表格（行的列表）。header：页眉文字。parts：额外部件 {名称: XML}。"""
    body = "".join(table(b) if isinstance(b, list) else para(b) for b in blocks) + body_xml
    rels = ['<Relationship Id="rIdS" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
            'Target="styles.xml"/>']
    sect = "<w:sectPr/>"
    if header is not None:
        rels.append('<Relationship Id="rIdH" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/header" '
                    'Target="header1.xml"/>')
        sect = '<w:sectPr><w:headerReference w:type="default" r:id="rIdH"/></w:sectPr>'
    files = {
        "[Content_Types].xml":
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Default Extension="png" ContentType="image/png"/>'
            '<Override PartName="/word/document.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            '<Override PartName="/word/styles.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
            '<Override PartName="/word/header1.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"/>'
            '</Types>',
        "_rels/.rels":
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="word/document.xml"/></Relationships>',
        "word/_rels/document.xml.rels":
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">%s</Relationships>'
            % "".join(rels),
        "word/styles.xml":
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:styles %s>'
            '<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:eastAsia="宋体"/></w:rPr></w:rPrDefault></w:docDefaults>'
            '</w:styles>' % NS,
        MAIN: '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document %s><w:body>%s%s</w:body></w:document>'
              % (NS, body, sect),
    }
    if header is not None:
        files["word/header1.xml"] = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:hdr %s>%s</w:hdr>'
                                     % (NS, para(header) if isinstance(header, str) else header[0]))
    files.update(parts or {})
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for k, x in files.items():
            z.writestr(k, x)
