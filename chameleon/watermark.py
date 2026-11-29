"""水印识别与去除。只在内存中操作，不修改、不生成 PDF。"""
import ctypes
import hashlib
import math
import re
from collections import Counter

import pypdfium2.raw as raw

BIG = 24          # 磅
FAINT_ALPHA = 160
FAINT_GRAY = 170


def _addr(p):
    return ctypes.cast(p, ctypes.c_void_p).value


def _marked(obj):
    """名字含 Watermark，或带 Subtype 的 Artifact。

    pdfium 读不出 Subtype 的取值，Artifact 也可能是页眉页脚，所以这只是线索，classify 里还要看位置和样式。
    """
    for i in range(max(0, raw.FPDFPageObj_CountMarks(obj))):
        mark = raw.FPDFPageObj_GetMark(obj, i)
        buf, n = ctypes.create_string_buffer(512), ctypes.c_ulong()
        if not raw.FPDFPageObjMark_GetName(mark, ctypes.cast(buf, ctypes.POINTER(raw.FPDF_WCHAR)), 512, n):
            continue
        name = buf.raw[:n.value].decode("utf-16-le", "ignore").rstrip("\0").lower()
        if "watermark" in name or (name == "artifact" and raw.FPDFPageObjMark_GetParamValueType(mark, b"Subtype") > 0):
            return True
    return False


def objects(page):
    """[(对象, 所属表单或 None, 是否带水印标记)]，包含嵌套表单。"""
    out = []

    def walk(obj, form, inherited, depth):
        mk = inherited or _marked(obj)
        out.append((obj, form, mk))
        if raw.FPDFPageObj_GetType(obj) == raw.FPDF_PAGEOBJ_FORM and depth < 10:
            for i in range(raw.FPDFFormObj_CountObjects(obj)):
                walk(raw.FPDFFormObj_GetObject(obj, i), obj, mk, depth + 1)
    for i in range(raw.FPDFPage_CountObjects(page)):
        walk(raw.FPDFPage_GetObject(page, i), None, False, 0)
    return out


def text_runs(page, marked):
    """按文字对象聚合：{地址: dict(text, skew, big, faint, marked, visible)}"""
    tp = raw.FPDFText_LoadPage(page)
    runs = {}
    height = raw.FPDF_GetPageHeightF(page)
    try:
        for i in range(max(0, raw.FPDFText_CountChars(tp))):
            if raw.FPDFText_IsGenerated(tp, i) == 1:
                continue
            o = raw.FPDFText_GetTextObject(tp, i)
            if not o:
                continue
            k = _addr(o)
            if k not in runs:
                m = raw.FS_MATRIX()
                raw.FPDFText_GetMatrix(tp, i, m)
                deg = math.degrees(math.atan2(m.b, m.a)) % 90
                size = raw.FPDFText_GetFontSize(tp, i) * math.hypot(m.a, m.b)
                r, g, b, a = (ctypes.c_uint() for _ in range(4))
                got = raw.FPDFText_GetFillColor(tp, i, r, g, b, a)
                faint = bool(got) and (a.value < FAINT_ALPHA or min(r.value, g.value, b.value) >= FAINT_GRAY)
                x, y = ctypes.c_double(), ctypes.c_double()
                raw.FPDFText_GetCharOrigin(tp, i, x, y)
                runs[k] = dict(text="", skew=3 < deg < 87, big=size >= BIG, faint=faint, marked=k in marked, middle=0.12 < y.value / height < 0.88,
                               visible=raw.FPDFTextObj_GetTextRenderMode(o) != 3)
            runs[k]["text"] += chr(raw.FPDFText_GetUnicode(tp, i))
    finally:
        raw.FPDFText_ClosePage(tp)
    return runs


def _clean(s):
    return re.sub(r"[\s\x00]+", "", s)


def classify(pages_runs):
    """返回每页 (确定水印地址集合, 疑似水印文本集合)。"""
    seen = Counter()
    for runs in pages_runs:
        seen.update({_clean(r["text"]) for r in runs.values() if r["skew"] or r["faint"]})
    need = max(2, math.ceil(len(pages_runs) / 2))
    out = []
    for runs in pages_runs:
        sure, maybe = set(), set()
        for k, r in runs.items():
            t = _clean(r["text"])
            if not t:
                continue
            if ((r["marked"] and (r["middle"] or r["skew"] or r["faint"] or r["big"])) or (r["skew"] and (r["big"] or r["faint"] or seen[t] >= 2))
                    or (r["faint"] and r["big"] and seen[t] >= need)):
                sure.add(k)
            elif r["skew"] or (r["faint"] and r["big"]):
                maybe.add(t)
        out.append((sure, maybe))
    return out


def remove(page, objs, addrs):
    ok = True
    for obj, form, _ in objs:
        if _addr(obj) not in addrs:
            continue
        done = raw.FPDFFormObj_RemoveObject(form, obj) if form else raw.FPDFPage_RemoveObject(page, obj)
        if done:
            raw.FPDFPageObj_Destroy(obj)
        ok = ok and bool(done)
    return ok


def image_key(obj):
    n = raw.FPDFImageObj_GetImageDataRaw(obj, None, 0)
    if not n:
        return None
    buf = ctypes.create_string_buffer(n)
    raw.FPDFImageObj_GetImageDataRaw(obj, buf, n)
    return hashlib.sha256(buf.raw).hexdigest()


def annotations(page):
    """水印批注的文字；取不到文字时返回空串。"""
    out = []
    for i in range(max(0, raw.FPDFPage_GetAnnotCount(page))):
        an = raw.FPDFPage_GetAnnot(page, i)
        if not an:
            continue
        if raw.FPDFAnnot_GetSubtype(an) == raw.FPDF_ANNOT_WATERMARK:
            buf = ctypes.create_string_buffer(2048)
            n = raw.FPDFAnnot_GetStringValue(an, b"Contents", ctypes.cast(buf, ctypes.POINTER(raw.FPDF_WCHAR)), 2048)
            out.append(_clean(buf.raw[:min(n, 2048)].decode("utf-16-le", "ignore")))
        raw.FPDFPage_CloseAnnot(an)
    return out
