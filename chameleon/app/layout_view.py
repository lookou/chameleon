"""版面对照：左边原件的样子，右边脱敏后的样子，同一位置，同色标出每一处替换。

PDF：两边都是页面图像。左边在原文写法上盖半透明色块；右边用不透明色块盖住原文，写上占位符，
看上去就是“脱敏后的页面”。位置来自 PDF 的文字层，扫描页来自文字识别的位置。
Word：两边按段落和表格排版（不是 Word 的分页排版）。
实际交给 AI 的是文字（“文字”视图里看到的那份）；这里只是帮助对照，页面里的图片、水印不会给 AI。
页面只在显示时渲染，内容只在内存里。
"""
import ctypes
import html
import re

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen
from PySide6.QtWidgets import (QGraphicsItem, QGraphicsScene, QGraphicsView, QHBoxLayout, QSplitter, QStackedWidget,
                               QTextBrowser, QToolButton, QVBoxLayout, QWidget)

from chameleon import engine as E
from chameleon.i18n import tr

from . import theme
from .widgets import label

GAP = 16                     # 页与页之间的间距（点）
NUMERIC = {"金额", "账号", "证件", "电话", "编号"}


def kind_of(token):
    return token[1:3]


# ---------- 每个字在页面上的位置 ----------
_NORM = {}


def norm(ch):
    """逐字规范化，结果按字缓存（一页几千字，不同的字只有几百个）。"""
    x = _NORM.get(ch)
    if x is None:
        x = _NORM[ch] = E.normalize(ch)
    return x


def pdf_chars(page):
    """PDF 文字层：[(字, (x0, y0, x1, y1))]，坐标是页面点、左上角为原点（已按页面旋转换算）。"""
    import pypdfium2.raw as raw
    tp = page.get_textpage()
    w, h = page.get_size()
    W, H = max(1, int(w * 100)), max(1, int(h * 100))
    dx, dy = ctypes.c_int(), ctypes.c_int()

    def dev(x, y):
        raw.FPDF_PageToDevice(page.raw, 0, 0, W, H, 0, x, y, dx, dy)
        return dx.value / 100, dy.value / 100
    # 页面坐标 → 显示坐标是仿射变换（含旋转、裁剪框）：取三个点算出来，逐字只做乘加
    o, ex, ey = dev(0, 0), dev(1000, 0), dev(0, 1000)
    a, b = (ex[0] - o[0]) / 1000, (ex[1] - o[1]) / 1000
    c, d = (ey[0] - o[0]) / 1000, (ey[1] - o[1]) / 1000
    out = []
    try:
        n = tp.count_chars()
        text = tp.get_text_range(0, n) if n else ""
        same = len(text) == n                           # 有代理对等情况时逐字取
        L, B, R, T = (ctypes.c_double() for _ in range(4))
        for i in range(n):
            ch = text[i] if same else chr(raw.FPDFText_GetUnicode(tp.raw, i) or 32)
            if ch.isspace() or ch == "\x00":
                out.append(("\n", None))
                continue
            raw.FPDFText_GetCharBox(tp.raw, i, L, R, B, T)
            xs = (o[0] + a * L.value + c * T.value, o[0] + a * R.value + c * B.value)
            ys = (o[1] + b * L.value + d * T.value, o[1] + b * R.value + d * B.value)
            box = (min(xs), min(ys), max(xs), max(ys))
            for cc in norm(ch):
                out.append((cc, box))
    finally:
        tp.close()
    return out


def find_boxes(chars, r, tokens=None):
    """在一页的字里找出每个占位符对应的原文写法。返回 [(占位符, [矩形…])]，以及可能漏掉的词的矩形。
    tokens：这一页脱敏结果里出现的占位符；给了就只找这些（大文件快很多）。"""
    text, pos = [], []
    for c, box in chars:
        if box is None or c.isspace():
            continue
        for cc in norm(c):                  # 识别出的全角标点等，和文字层一样规范化
            text.append(cc)
            pos.append(box)
    s = "".join(text)
    used = bytearray(len(s))
    items = sorted(((E.squash(x), t) for t, xs in (r.get("surf") or {}).items() if tokens is None or t in tokens
                    for x in xs if E.squash(x)), key=lambda x: -len(x[0]))
    found = []
    for w, t in items:
        num = kind_of(t) in NUMERIC
        i = s.find(w)
        while i >= 0:
            j = i + len(w)
            ok = not any(used[i:j])
            if ok and num:
                ok = not (i > 0 and s[i - 1].isdigit()) and not (j < len(s) and s[j].isdigit())
            if ok:
                used[i:j] = b"\x01" * (j - i)
                found.append((i, t, merge(pos[i:j])))
            i = s.find(w, j if ok else i + 1)
    warn = []
    for w in r.get("suspects") or []:
        w = E.squash(w)
        i = s.find(w) if w else -1
        while i >= 0:
            warn += merge(pos[i:i + len(w)])
            i = s.find(w, i + len(w))
    found.sort(key=lambda x: x[0])
    return [(t, rects) for _, t, rects in found], warn


def merge(boxes):
    """一串字的框合并成每行一个矩形（名称跨行时有两个）。"""
    rects = []
    for x0, y0, x1, y1 in boxes:
        if rects:
            a0, b0, a1, b1 = rects[-1]
            same_line = abs((y0 + y1) / 2 - (b0 + b1) / 2) < 0.6 * max(1.0, min(y1 - y0, b1 - b0)) and x0 >= a0 - 2
            if same_line:
                rects[-1] = (min(a0, x0), min(b0, y0), max(a1, x1), max(b1, y1))
                continue
        rects.append((x0, y0, x1, y1))
    return [QRectF(x0, y0, x1 - x0, y1 - y0) for x0, y0, x1, y1 in rects]


# ---------- 页面 ----------
class PageItem(QGraphicsItem):
    """一页：显示时按当前缩放渲染。side：orig 原文一侧 / mask 脱敏一侧。"""

    def __init__(self, view, i, w, h, side):
        super().__init__()
        self.view, self.i, self.w, self.h, self.side = view, i, w, h, side
        self.marks, self.warn, self.low, self.current, self.repl = [], [], [], None, {}
        self.cache = None

    def boundingRect(self):
        return QRectF(0, 0, self.w, self.h)

    def paint(self, p, opt, widget=None):
        # 绘制里的异常绝不能抛回 Qt：PySide 在 paint 里处理 Python 异常时会让整个程序崩溃
        try:
            self._paint(p, widget)
        except Exception:
            import os
            if os.environ.get("TUOMIN_DEBUG"):
                import traceback
                traceback.print_exc()

    def _paint(self, p, widget):
        scale = p.worldTransform().m11() * (widget.devicePixelRatioF() if widget else 1)
        scale = max(0.25, min(6.0, round(scale * 4) / 4))
        if not self.cache or self.cache[0] != scale:
            img = self.view.render_page(self.i, scale)
            self.cache = (scale, img)
        img = self.cache[1]
        if img is None:
            p.fillRect(self.boundingRect(), QColor("#ffffff"))
        else:
            p.drawImage(self.boundingRect(), img)
        p.setPen(QPen(QColor(theme.c("border2")), 0))
        p.drawRect(self.boundingRect())
        p.setRenderHint(QPainter.Antialiasing)
        for t, rects in self.marks:
            color = QColor(theme.entity(kind_of(t)))
            for k, rc in enumerate(rects):
                rc = rc.adjusted(-1, -1, 1, 1)
                if self.side == "orig":
                    fill = QColor(color)
                    fill.setAlpha(110)
                    p.fillRect(rc, fill)
                else:
                    p.fillRect(rc, color)
                    if k == 0:
                        self.draw_token(p, rc, self.repl.get(t, t[1:-1]))
        pen = QPen(QColor(theme.c("warning")), 1.2, Qt.DashLine)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        for rc in self.warn:
            p.drawRect(rc.adjusted(-2, -2, 2, 2))
        pen = QPen(QColor("#e8890c"), 1.0, Qt.DotLine)
        p.setPen(pen)
        for rc in self.low:
            p.drawRect(rc.adjusted(-3, -3, 3, 3))
        if self.current:
            p.setPen(QPen(QColor(theme.c("primary")), 2.2))
            for rc in self.current:
                p.drawRoundedRect(rc.adjusted(-3, -3, 3, 3), 2, 2)

    @staticmethod
    def draw_token(p, rc, text):
        f = QFont()
        f.setPixelSize(max(4, int(rc.height() * 0.78)))
        p.setFont(f)
        p.setPen(QColor("#1f2430"))
        w = p.fontMetrics().horizontalAdvance(text)
        p.save()
        if w > rc.width() and w > 0:                     # 放不下就横向压扁，整行仍在原位置
            p.translate(rc.left(), rc.top())
            p.scale(rc.width() / w, 1)
            p.drawText(QRectF(0, 0, w, rc.height()), Qt.AlignVCenter | Qt.AlignLeft, text)
        else:
            p.drawText(rc, Qt.AlignCenter, text)
        p.restore()


class PageView(QGraphicsView):
    zoomed = Signal(float)
    resized = Signal()

    def __init__(self):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setViewportUpdateMode(QGraphicsView.SmartViewportUpdate)
        self.setObjectName("pages")
        self.fit = True
        self.content = None          # 文字所在的横向范围（点），适应宽度时按它，页边空白不占地方

    def wheelEvent(self, e):
        if e.modifiers() & (Qt.ControlModifier | Qt.MetaModifier):
            k = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
            self.fit = False
            self.scale(k, k)
            self.zoomed.emit(self.transform().m11())
            return
        super().wheelEvent(e)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.fit:
            self.fit_width()
        self.resized.emit()

    def fit_width(self):
        r = self.scene().itemsBoundingRect()
        if r.width() <= 0:
            return
        x0, x1 = self.content or (r.left(), r.right())
        k = (self.viewport().width() - 24) / max(80.0, x1 - x0 + 36)
        y = self.mapToScene(self.viewport().rect().center()).y()
        self.resetTransform()
        self.scale(k, k)
        self.centerOn((x0 + x1) / 2, y)
        self.zoomed.emit(k)

    def zoom(self, k):
        self.fit = False
        self.scale(k, k)
        self.zoomed.emit(self.transform().m11())


# ---------- Word 和其他文字：按段落、表格排版 ----------
def doc_html(text, spans, current=None):
    """text 按“--- 第N页 ---”分页；“| a | b |”的连续行排成表格。spans：[(起, 止, 颜色, 写上去的字或 None)]。"""
    marks = sorted(spans)
    out, pos = [], 0

    def piece(a, b):
        seg, k = [], a
        for s0, s1, color, show, idx in marks_in(a, b):
            seg.append(html.escape(text[k:s0]))
            body = html.escape(show if show else text[s0:s1])
            border = "border:2px solid %s;" % theme.c("primary") if idx == current else ""
            seg.append('<a name="m%d"></a><span style="background:%s;%s">%s</span>' % (idx, color, border, body))
            k = s1
        seg.append(html.escape(text[k:b]))
        return "".join(seg)

    indexed = [(a, b, c, s, i) for i, (a, b, c, s) in enumerate(marks)]

    def marks_in(a, b):
        return [(max(s0, a), min(s1, b), c, s if s0 >= a else None, i) for s0, s1, c, s, i in indexed if s0 < b and s1 > a]

    table = []

    def flush():
        if table:
            rows = "".join("<tr>%s</tr>" % "".join('<td style="border:1px solid %s;padding:3px 6px">%s</td>'
                                                     % (theme.c("border2"), c) for c in r) for r in table)
            out.append('<table cellspacing="0" style="border-collapse:collapse;margin:4px 0">%s</table>' % rows)
            table.clear()
    for line in text.split("\n"):
        a, b = pos, pos + len(line)
        pos = b + 1
        st = line.strip()
        if st.startswith("|") and st.endswith("|") and len(st) > 1:
            cells, k = [], a + line.index("|") + 1
            for part in st[1:-1].split("|"):
                cells.append(piece(k, k + len(part)).strip())
                k += len(part) + 1
            table.append(cells)
            continue
        flush()
        m = re.match(r"^--- 第(\d+)页 ---$", st)
        if m:
            out.append(tr('<p style="color:%s;margin-top:14px">— 第 %s 页 —</p>') % (theme.c("text3"), m.group(1)))
        elif st:
            out.append("<p>%s</p>" % piece(a, b))
    flush()
    return "<html><body style='font-size:14px;line-height:150%%'>%s</body></html>" % "".join(out)


class LayoutView(QWidget):
    """两边对照。PDF 用页面，其他用排版后的文字。"""

    def __init__(self):
        super().__init__()
        self.left, self.right = PageView(), PageView()
        self.dleft, self.dright = QTextBrowser(), QTextBrowser()
        for x in (self.dleft, self.dright):
            x.setOpenLinks(False)
            x.setContextMenuPolicy(Qt.NoContextMenu)
            x.setTextInteractionFlags(Qt.NoTextInteraction)       # 版面里不提供复制
        self.syncing = False
        for a, b in ((self.left, self.right), (self.right, self.left), (self.dleft, self.dright), (self.dright, self.dleft)):
            a.verticalScrollBar().valueChanged.connect(lambda v, a=a, b=b: self.sync(a, b))
            a.horizontalScrollBar().valueChanged.connect(lambda v, b=b: b.horizontalScrollBar().setValue(v))
        self.left.zoomed.connect(lambda k: self.match_zoom(self.left, self.right))
        for v in (self.left, self.right):
            v.resized.connect(lambda: self.left.fit and self.refit())
        self.right.zoomed.connect(lambda k: self.match_zoom(self.right, self.left))
        self.right_title = label(tr("脱敏后的样子"), "paneTitle", wrap=False)
        self.right_title.setToolTip(tr("实际交给 AI 的是文字，切到“文字”查看；页面里的图片、水印不会给 AI"))
        self.msg = label("", "muted")
        self.msg.setAlignment(Qt.AlignCenter)
        self.msg.setWordWrap(True)
        self.rstack = QStackedWidget()
        self.rstack.addWidget(self.right)
        self.rstack.addWidget(self.msg)
        self.zoom_bar = QWidget()
        zl = QHBoxLayout(self.zoom_bar)
        zl.setContentsMargins(0, 0, 0, 0)
        zl.setSpacing(2)
        for text, tip, fn in (("－", tr("缩小（Ctrl/⌘ + 滚轮）"), lambda: self.zoom(1 / 1.25)),
                              ("＋", tr("放大（Ctrl/⌘ + 滚轮）"), lambda: self.zoom(1.25)),
                              (tr("适应"), tr("按文字宽度适应"), self.refit)):
            b = QToolButton(objectName="nav")
            b.setText(text)
            b.setToolTip(tip)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(fn)
            zl.addWidget(b)
        sp = QSplitter()
        sp.setHandleWidth(10)
        sp.addWidget(self.col(label(tr("原件的样子（只在本机）"), "paneTitle", wrap=False), self.left))
        sp.addWidget(self.col(self.right_title, self.rstack))
        sp.setStretchFactor(0, 1)
        sp.setStretchFactor(1, 1)
        sp.setSizes([1000, 1000])
        dp = QSplitter()
        dp.setHandleWidth(10)
        dp.addWidget(self.col(label(tr("原件（按段落和表格排版，只在本机）"), "paneTitle", wrap=False), self.dleft))
        dp.addWidget(self.col(label(tr("脱敏后"), "paneTitle", wrap=False), self.dright))
        dp.setStretchFactor(0, 1)
        dp.setStretchFactor(1, 1)
        dp.setSizes([1000, 1000])
        self.sp, self.dp = sp, dp             # 外面切“AI 版 / 原文 / 左右对照”时用
        self.stack = QStackedWidget()
        self.stack.addWidget(sp)
        self.stack.addWidget(dp)
        self.note = label(tr("实际交给 AI 的是文字（切到“文字”查看）；页面里的图片、水印不会给 AI"), "faint", wrap=False)
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.addWidget(self.note, 1)
        top.addWidget(self.zoom_bar)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        lay.addLayout(top)
        lay.addWidget(self.stack, 1)
        self.path, self.key, self.order, self.items = None, None, [], {}

    @staticmethod
    def col(title, w):
        box = QWidget()
        l = QVBoxLayout(box)
        l.setContentsMargins(0, 0, 0, 0)
        l.setSpacing(6)
        l.addWidget(title)
        l.addWidget(w, 1)
        return box

    def sync(self, a, b):
        if self.syncing:
            return
        self.syncing = True
        sa, sb = a.verticalScrollBar(), b.verticalScrollBar()
        if sa.maximum() and sb.maximum():
            sb.setValue(round(sa.value() * sb.maximum() / sa.maximum()))
        self.syncing = False

    def match_zoom(self, a, b):
        if self.syncing or a.fit:              # 适应宽度时两边各自适应；手动缩放时两边一起
            return
        self.syncing = True
        b.fit = a.fit
        b.setTransform(a.transform())
        self.syncing = False

    def zoom(self, k):
        self.left.zoom(k)
        self.match_zoom(self.left, self.right)

    def refit(self):
        """两边用同一个缩放：按较窄的一边适应文字宽度。"""
        shown = [v for v in (self.left, self.right) if v.isVisibleTo(self)]      # 只看一边时按那一边
        a, b = sorted((self.left, self.right), key=lambda v: (v not in shown, v.viewport().width()))
        a.fit = b.fit = True
        a.fit_width()
        center = a.mapToScene(a.viewport().rect().center())
        bars = (b.horizontalScrollBar(), b.verticalScrollBar())
        self.syncing = True
        for bar in bars:            # 两边滚动条互相跟随：对齐时先断开，免得 b 的旧位置又推回 a
            bar.blockSignals(True)
        b.setTransform(a.transform())
        b.centerOn(center)
        for bar in bars:
            bar.blockSignals(False)
        self.syncing = False

    # ---- PDF ----
    # pdfium 不是线程安全的。PDF 对象一个都不留：每次用时打开，用完马上在主线程关掉，
    # 免得垃圾回收在后台线程里释放它们、和主线程同时调用 pdfium 而崩溃。
    def render_page(self, i, scale):
        if self.path is None:
            return None
        import pypdfium2 as pdfium
        doc = page = bm = None
        try:
            doc = pdfium.PdfDocument(self.path)
            page = doc[i]
            bm = page.render(scale=scale, prefer_bgrx=True)
            return QImage(bytes(bm.buffer), bm.width, bm.height, bm.stride, QImage.Format_RGB32).copy()
        except Exception:
            return None
        finally:
            for x in (bm, page, doc):
                if x is not None:
                    x.close()

    def show_pdf(self, path, r, key):
        """r：脱敏结果；key：文件版本，用来判断是否需要重新计算位置。"""
        import pypdfium2 as pdfium
        from chameleon import ocr as O
        self.stack.setCurrentIndex(0)
        if key == self.key and self.path is not None:
            self.update_marks(r)
            return
        self.close_doc()
        self.key = key
        ocr = {int(k): v for k, v in (r.get("ocr") or {}).items()}
        sizes, self.chars = [], {}
        doc = None
        try:
            doc = pdfium.PdfDocument(str(path))
            for i in range(len(doc)):
                page = doc[i]
                try:
                    sizes.append(page.get_size())
                    self.chars[i] = O.char_boxes(ocr[i]) if i in ocr else pdf_chars(page)
                except Exception:
                    self.chars[i] = []
                finally:
                    page.close()
        except Exception:
            return
        finally:
            if doc is not None:
                doc.close()
        self.path = str(path)
        for view, side in ((self.left, "orig"), (self.right, "mask")):
            y = 0
            for i, (w, h) in enumerate(sizes):
                it = PageItem(self, i, w, h, side)
                it.setPos(0, y)
                view.scene().addItem(it)
                self.items.setdefault(side, []).append(it)
                y += h + GAP
            view.fit = True
        self.update_marks(r)
        xs = [b for cs in self.chars.values() for _, b in cs if b]
        content = (min(b[0] for b in xs), max(b[2] for b in xs)) if xs else None
        for v in (self.left, self.right):
            v.content = content
        self.refit()
        for v in (self.left, self.right):
            v.verticalScrollBar().setValue(0)

    def update_marks(self, r):
        from chameleon import ocr as O
        ok = r.get("status") == "ok" and r.get("masked")
        self.rstack.setCurrentIndex(0 if ok else 1)
        self.msg.setText("" if ok else (tr("这份文件没有输出：%s") % r.get("reason", "")))
        self.order = []
        ocr = {int(k): v for k, v in (r.get("ocr") or {}).items()}
        per_page, shown = {}, r.get("shown") or {}
        if ok:                  # 脱敏结果按“--- 第N页 ---”分页，每页只找这一页出现的占位符
            for m in re.finditer(r"--- 第(\d+)页 ---\n(.*?)(?=\n--- 第\d+页 ---|\Z)", shown.get("coded", r["masked"]), re.S):
                per_page[int(m.group(1)) - 1] = set(E.TOKEN.findall(m.group(2)))
        for i in range(len(self.items.get("orig", []))):
            marks, warn = find_boxes(self.chars.get(i, []), r, per_page.get(i) if per_page else None) if ok else ([], [])
            low = [QRectF(b[0], b[1], b[2] - b[0], b[3] - b[1]) for _, b, sc in ocr.get(i, []) if sc < O.LOW]
            for side in ("orig", "mask"):
                it = self.items[side][i]
                it.marks, it.warn, it.low, it.current, it.repl = marks, warn, low, None, shown.get("repl", {})
                it.update()
            self.order += [(i, rects, t) for t, rects in marks]

    def close_doc(self):
        # 逐个移出场景（交还给 Python 释放）；scene.clear() 会在 C++ 里删掉，Python 再删一次就崩溃
        for side, v in (("orig", self.left), ("mask", self.right)):
            for it in self.items.get(side, []):
                v.scene().removeItem(it)
        self.items, self.order, self.key, self.path = {}, [], None, None

    def goto(self, k):
        i, rects, _ = self.order[k]
        for side, view in (("orig", self.left), ("mask", self.right)):
            for it in self.items.get(side, []):
                if it.current:
                    it.current = None
                    it.update()
            it = self.items[side][i]
            it.current = rects
            it.update()
            box = it.mapRectToScene(rects[0])
            seen = view.mapToScene(view.viewport().rect()).boundingRect()
            self.syncing = True
            view.centerOn(seen.center().x(), box.center().y())     # 竖向居中，横向先不动
            view.ensureVisible(box, 30, 0)                          # 看不到时只横移到刚好看见，不把行首挤出去
            self.syncing = False

    # ---- Word 等 ----
    def show_doc(self, orig_text, orig_spans, mask_text, mask_spans, current=None):
        self.close_doc()
        self.stack.setCurrentIndex(1)
        self.dspans = (orig_text, orig_spans, mask_text, mask_spans)
        self.order = [(None, k, t) for k, (_, _, _, t) in enumerate(sorted(mask_spans))]
        self.render_doc(current)

    def render_doc(self, current=None):
        ot, os_, mt, ms = self.dspans
        vo, vm = self.dleft.verticalScrollBar().value(), self.dright.verticalScrollBar().value()
        self.dleft.setHtml(doc_html(ot, [(a, b, c, None) for a, b, c, _ in os_], current))
        self.dright.setHtml(doc_html(mt, [(a, b, c, None) for a, b, c, _ in ms], current))
        self.dleft.verticalScrollBar().setValue(vo)
        self.dright.verticalScrollBar().setValue(vm)

    def goto_doc(self, k):
        self.render_doc(k)
        for x in (self.dright, self.dleft):
            x.scrollToAnchor("m%d" % k)
