"""第 ① 步复核用的部件：文件行、检测到的内容（检查器）、选中文字后加入词库的浮层。
原文只在内存里显示，这里的部件都不提供复制。"""
from PySide6.QtCore import QPoint, QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QIcon, QPainter, QPixmap, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QTextEdit, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from chameleon import engine as E
from chameleon import sheets as S
from chameleon.i18n import kind, tr

from . import icons, theme
from .widgets import Pane, button, chip, label

KIND_ORDER = ["公司", "单位", "人员", "地址", "项目", "账号", "证件", "电话", "邮箱", "编号", "金额", "其他"]
NUMERIC = {"金额", "账号", "证件", "电话", "编号"}
STATE_CHIP = {"wait": (tr("待复核"), "warning"), "done": (tr("已放行"), "success"), "blocked": (tr("无法处理"), "danger"),
              "residual": (tr("有残留"), "danger"), "new": (tr("处理中"), "neutral"),
              "todo": (tr("等待开始"), "neutral")}


def kind_of(token):
    return token[1:3]


def dot(color, size=10):
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(color))
    p.setPen(QColor(theme.c("border2")))
    p.drawEllipse(1, 1, size - 2, size - 2)
    p.end()
    return QIcon(pm)


def find_spans(text, r):
    """在原文里找出每个占位符对应的写法位置。返回 {占位符: [(起, 止)]}，按位置排序，互不重叠。"""
    surf = r.get("surf") or {}
    items = sorted(((s, t) for t, ss in surf.items() for s in ss if s), key=lambda x: -len(x[0]))
    used = bytearray(len(text))
    out = {}
    for s, t in items:
        num = kind_of(t) in NUMERIC
        i = text.find(s)
        while i >= 0:
            j = i + len(s)
            ok = not any(used[i:j])
            if ok and num:                 # 数字前后不能还是数字：1,000 不应命中 21,000
                ok = not (i > 0 and text[i - 1].isdigit()) and not (j < len(text) and text[j].isdigit())
            if ok:
                used[i:j] = b"\x01" * (j - i)
                out.setdefault(t, []).append((i, j))
            i = text.find(s, j if ok else i + 1)
    for t in out:
        out[t].sort()
    return out


def mask_spans(text):
    return [(m.start(), m.end(), m.group()) for m in E.TOKEN.finditer(text)]


def word_spans(text, words):
    """可能漏掉的词在文中的位置。"""
    out = []
    for w in words:
        i = text.find(w)
        while i >= 0:
            out.append((i, i + len(w)))
            i = text.find(w, i + len(w))
    return out


def warn_selections(doc, spans):
    f = QTextCharFormat()
    f.setBackground(QColor(theme.c("warning_soft")))
    f.setUnderlineStyle(QTextCharFormat.WaveUnderline)
    f.setUnderlineColor(QColor(theme.c("warning")))
    out = []
    for a, b in spans:
        s = QTextEdit.ExtraSelection()
        s.cursor = QTextCursor(doc)
        s.cursor.setPosition(a)
        s.cursor.setPosition(b, QTextCursor.KeepAnchor)
        s.format = f
        out.append(s)
    return out


def mark_pane(pane, spans, current=None, warn=()):
    """原文一侧：用和占位符相同的颜色标出被替换的写法；warn 为可能漏掉的词；current 为当前查看的位置。"""
    doc, sels = pane.document(), []
    for t, xs in spans.items():
        f = QTextCharFormat()
        f.setBackground(QColor(theme.entity(kind_of(t))))
        for a, b in xs:
            s = QTextEdit.ExtraSelection()
            s.cursor = QTextCursor(doc)
            s.cursor.setPosition(a)
            s.cursor.setPosition(b, QTextCursor.KeepAnchor)
            s.format = f
            sels.append(s)
    sels += warn_selections(doc, warn)
    if current:
        sels.append(focus_selection(doc, *current))
    pane.setExtraSelections(sels)


def focus_selection(doc, a, b):
    f = QTextCharFormat()
    f.setBackground(QColor(theme.c("primary")))
    f.setForeground(QColor(theme.c("on_primary")))
    s = QTextEdit.ExtraSelection()
    s.cursor = QTextCursor(doc)
    s.cursor.setPosition(a)
    s.cursor.setPosition(b, QTextCursor.KeepAnchor)
    s.format = f
    return s


class FileRow(QWidget):
    """文件列表的一行：图标、文件名、状态和提醒。"""

    def __init__(self, f, state, r):
        super().__init__()
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        table = f.suffix.lower() in S.EXT
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 7, 8, 7)
        lay.setSpacing(10)
        ic = QLabel()
        ic.setPixmap(icons.pixmap("table" if table else "file", theme.c("text3"), 18))
        ic.setFixedSize(20, 20)
        lay.addWidget(ic, 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(4)
        self.name = label("", "h3", wrap=False)
        self.name.setText(self.name.fontMetrics().elidedText(f.name, Qt.ElideMiddle, 200))
        col.addWidget(self.name)
        chips = QHBoxLayout()
        chips.setSpacing(4)
        text, tone = STATE_CHIP[state]
        chips.addWidget(chip(text, tone))
        self.flags = flags(r, state)
        for t, tn in self.flags:
            chips.addWidget(chip(t, tn))
        chips.addStretch()
        col.addLayout(chips)
        lay.addLayout(col, 1)
        self.ensurePolished()
        for x in self.findChildren(QLabel):
            x.ensurePolished()
        self.setMinimumHeight(max(56, self.sizeHint().height()))


def flags(r, state):
    if not r:
        return []
    out = []
    if r.get("suspects") and state == "wait":
        out.append((tr("可能漏掉 %d") % len(r["suspects"]), "warning"))
    if r.get("need_ocr"):
        out.append((tr("扫描件，待识别"), "warning"))
    elif r.get("ocr"):
        out.append((tr("扫描件，已识别"), "neutral"))
    if r.get("need_check"):
        out.append((tr("图片水印"), "warning"))
    elif r.get("wm"):
        out.append((tr("已去水印"), "neutral"))
    if r.get("pictures"):
        out.append((tr("含图片"), "neutral"))
    return out[:2]


def category(state, r):
    """筛选用：done / wait / issue。待复核但有可能漏掉的也算“有问题”。"""
    if state in ("blocked", "residual"):
        return {"issue"}
    if state == "wait":
        return {"wait", "issue"} if r and r.get("suspects") else {"wait"}
    return {state}


class Inspector(QFrame):
    """右侧：这份文件里检测到并替换的内容，按类型分组；可能漏掉的词；其他提示。"""
    jump = Signal(str)
    trace = Signal(str)
    add_suspect = Signal(str)
    ignore_suspect = Signal(str)

    def __init__(self):
        super().__init__(objectName="card")
        self.setMinimumWidth(280)
        self.setMaximumWidth(380)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 12)
        lay.setSpacing(10)
        lay.addWidget(label(tr("检测到的内容"), "h2"))
        self.sub = label("", "muted")
        lay.addWidget(self.sub)

        self.sus = QFrame(objectName="banner_warning")
        sl = QVBoxLayout(self.sus)
        sl.setContentsMargins(12, 10, 12, 10)
        sl.setSpacing(6)
        self.sus_title = label("", "h3")
        sl.addWidget(self.sus_title)
        sl.addWidget(label(tr("像公司简称，但没有被替换。逐个确认后才能放行。")))
        self.sus_rows = QVBoxLayout()
        self.sus_rows.setSpacing(4)
        sl.addLayout(self.sus_rows)
        lay.addWidget(self.sus)

        self.tree = QTreeWidget(objectName="inspector")
        self.tree.setColumnCount(3)
        self.tree.setHeaderHidden(True)
        self.tree.setRootIsDecorated(True)
        self.tree.setIndentation(14)
        self.tree.setUniformRowHeights(True)
        self.tree.setIconSize(QSize(10, 10))
        h = self.tree.header()
        h.setStretchLastSection(False)
        h.setSectionResizeMode(0, QHeaderView.Stretch)
        h.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.tree.itemClicked.connect(self._clicked)
        self.tree.itemActivated.connect(self._clicked)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        lay.addWidget(self.tree, 1)
        self.empty = label("", "faint")
        self.empty.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.empty, 1)

        self.notes_title = label(tr("其他提示"), "h3")
        self.info = label("", "muted")
        self.info.setTextInteractionFlags(Qt.NoTextInteraction)
        lay.addWidget(self.notes_title)
        lay.addWidget(self.info)
        lay.addWidget(label(tr("点一项跳到原文和结果中的位置；右键可追溯\nJ / K 逐处查看　·　选中文字可加入词库"), "faint", wrap=False))
        self.items = {}

    def _clicked(self, it, col=0):
        t = it.data(0, Qt.UserRole)
        if t:
            self.jump.emit(t)
        else:
            it.setExpanded(not it.isExpanded())

    def _menu(self, pos):
        it = self.tree.itemAt(pos)
        t = it.data(0, Qt.UserRole) if it else None
        if t:
            from PySide6.QtWidgets import QMenu
            m = QMenu(self)
            m.addAction(tr("追溯 %s：来源、所在文件、外发记录") % t, lambda: self.trace.emit(t))
            m.exec(self.tree.viewport().mapToGlobal(pos))

    def select(self, token):
        it = self.items.get(token)
        if it:
            self.tree.blockSignals(True)
            it.parent().setExpanded(True)
            self.tree.setCurrentItem(it)
            self.tree.scrollToItem(it)
            self.tree.blockSignals(False)

    def show_result(self, r, vault, info, state):
        self.tree.clear()
        self.items = {}
        while self.sus_rows.count():
            w = self.sus_rows.takeAt(0)
            if w.widget():
                w.widget().deleteLater()
            elif w.layout():
                while w.layout().count():
                    x = w.layout().takeAt(0).widget()
                    if x:
                        x.deleteLater()
        hits = (r or {}).get("hits") or {}
        sus = ((r or {}).get("suspects") or []) if state == "wait" else []
        self.sus.setVisible(bool(sus))
        self.sus_title.setText(tr("可能漏掉 %d 处") % len(sus))
        for s in sus:
            row = QHBoxLayout()
            row.setSpacing(6)
            row.addWidget(label(s, "h3", wrap=False), 1)
            a = button(tr("加为简称"), lambda s=s: self.add_suspect.emit(s))
            b = button(tr("不是"), lambda s=s: self.ignore_suspect.emit(s), "ghost")
            b.setToolTip(tr("确认这里不是简称，不替换（会记在操作日志里）"))
            row.addWidget(a)
            row.addWidget(b)
            self.sus_rows.addLayout(row)
        groups = {}
        for t, n in hits.items():
            groups.setdefault(kind_of(t), []).append((t, n))
        kinds = sorted(groups, key=lambda k: KIND_ORDER.index(k) if k in KIND_ORDER else 99)
        for k in kinds:
            xs = sorted(groups[k], key=lambda x: (-x[1], x[0]))
            top = QTreeWidgetItem([tr("%s　%d 项") % (kind(k), len(xs)), "", tr("%d 处") % sum(n for _, n in xs)])
            top.setIcon(0, dot(theme.entity(k)))
            f = top.font(0)
            f.setBold(True)
            top.setFont(0, f)
            top.setForeground(2, QBrush(QColor(theme.c("text3"))))
            self.tree.addTopLevelItem(top)
            for t, n in xs:
                orig = vault.by_token.get(t, "")
                c = QTreeWidgetItem([orig.replace("\n", " "), t, "×%d" % n])
                c.setData(0, Qt.UserRole, t)
                c.setBackground(1, QBrush(QColor(theme.entity(k))))
                c.setForeground(2, QBrush(QColor(theme.c("text3"))))
                ss = [s for s in (r.get("surf") or {}).get(t, []) if s != orig]
                src = (getattr(vault, "origin", {}) or {}).get(t, "")
                c.setToolTip(0, orig + (tr("\n原文中的写法：") + "、".join(ss[:6]) if ss else "")
                             + (tr("\n来源：") + src if src else "") + tr("\n右键：追溯这个占位符"))
                top.addChild(c)
                self.items[t] = c
            top.setExpanded(len(xs) <= 8 or k != "金额")
        total = sum(hits.values())
        if r and r.get("status") == "ok":
            self.sub.setText(tr("已替换 %d 处，共 %d 项不同内容") % (total, len(hits)) if hits else tr("这份文件里没有需要替换的内容"))
        else:
            self.sub.setText("")
        self.tree.setVisible(bool(hits))
        self.empty.setVisible(not hits)
        self.empty.setText("" if hits else (tr("处理完成后这里会列出替换的内容") if not r else
                                           tr("没有输出，原因见中间的提示") if r.get("status") != "ok" else tr("没有需要替换的内容")))
        self.info.setText(info)
        self.notes_title.setVisible(bool(info))
        self.info.setVisible(bool(info))


class SelPane(Pane):
    """在 Pane 基础上：松开鼠标时如果选中了文字，发出 selected 信号。"""
    selected = Signal()

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        if len(E.squash(self.textCursor().selectedText())) >= 2:
            self.selected.emit()


class TermPopover(QFrame):
    """选中文字后弹出的小浮层：类型、是谁的简称、是否同时加入词库“我的常用”。不打断复核。"""
    done = Signal(str, str, object, bool)

    def __init__(self, text, terms, parent=None):
        super().__init__(parent, objectName="popover")
        self.setWindowFlags(Qt.Popup | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setFixedWidth(340)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)
        lay.addWidget(label(tr("加入词库"), "h3"))
        self.text = QLineEdit(E.squash(text))
        lay.addWidget(self.text)
        self.kind = QComboBox()
        for k in ["公司", "人员", "单位", "地址", "项目", "其他"]:
            self.kind.addItem(kind(k), k)      # 显示译名，存的是类型本身
        self.same = QComboBox()
        self.same.addItem(tr("不是简称，单独编号"), None)
        best = None
        key = E.squash(text).lower()
        for k, f, al in terms:
            self.same.addItem(tr("%s 的简称") % f, (k, f))
            if best is None and len(key) >= 2 and key in E.squash(f).lower() and key != E.squash(f).lower():
                best = self.same.count() - 1
        if best is not None:
            self.same.setCurrentIndex(best)
        self.same.currentIndexChanged.connect(lambda *_: self.kind.setEnabled(self.same.currentData() is None))
        self.kind.setEnabled(self.same.currentData() is None)
        g = QHBoxLayout()
        g.setSpacing(6)
        g.addWidget(self.kind)
        g.addWidget(self.same, 1)
        lay.addLayout(g)
        self.common = QCheckBox(tr("同时加入词库“我的常用”（所有项目都替换）"))
        lay.addWidget(self.common)
        self.err = label("", "error")
        self.err.hide()
        lay.addWidget(self.err)
        ok = button(tr("加入并重新处理"), self.go, "primary", "plus")
        ok.setDefault(True)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(button(tr("取消"), self.close, "ghost"))
        row.addWidget(ok)
        lay.addLayout(row)
        self.text.returnPressed.connect(self.go)

    def go(self):
        t = E.squash(self.text.text())
        if len(t) < 2 or E.TOKEN.search(t):
            self.err.setText(tr("至少 2 个字，且不能包含占位符"))
            self.err.show()
            return
        self.done.emit(self.kind.currentData(), t, self.same.currentData(), self.common.isChecked())
        self.close()

    def popup(self, at):
        self.adjustSize()
        scr = self.screen().availableGeometry() if self.screen() else None
        x, y = at.x(), at.y()
        if scr:
            x = max(scr.left() + 8, min(x, scr.right() - self.width() - 8))
            if y + self.height() > scr.bottom() - 8:
                y = at.y() - self.height() - 30
        self.move(QPoint(x, y))
        self.show()
        self.text.setFocus()
        self.text.selectAll()
