"""第 ① 步复核用的部件：文件行、检测到的内容（检查器）、选中文字后加入词库的浮层。
原文只在内存里显示，这里的部件都不提供复制。"""
from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QActionGroup, QColor, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (QCheckBox, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QTextEdit, QVBoxLayout, QWidget)

from chameleon import engine as E
from chameleon import methods as M
from chameleon import sheets as S
from chameleon.i18n import kind, tr

from . import icons, theme
from .choices import Choice
from .widgets import Pane, button, chip, hbox, label

KIND_ORDER = ["公司", "单位", "人员", "地址", "项目", "账号", "证件", "电话", "邮箱", "编号", "金额", "其他"]
NUMERIC = {"金额", "账号", "证件", "电话", "编号"}
STATE_CHIP = {"wait": (tr("待复核"), "warning"), "done": (tr("已放行"), "success"), "blocked": (tr("无法处理"), "danger"),
              "residual": (tr("有残留"), "danger"), "new": (tr("处理中"), "neutral"),
              "todo": (tr("等待开始"), "neutral"), "stopped": (tr("已停止"), "danger")}


def kind_of(token):
    return token[1:3]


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


def mask_spans(r):
    """脱敏结果里每一处替换的 (起, 止, 占位符)，包括没有写成编号的。"""
    if r.get("shown"):
        return r["shown"]["spots"]
    text = r["masked"]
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
        lay.setContentsMargins(6, 4, 4, 4)
        lay.setSpacing(8)
        ic = QLabel()
        ic.setPixmap(icons.pixmap("table" if table else "file", theme.c("text3"), 16))
        ic.setFixedSize(18, 18)
        lay.addWidget(ic, 0, Qt.AlignVCenter)
        self.name = label("", "rowName", wrap=False)
        self.name.setText(f.name)
        self.name.setMinimumWidth(40)
        lay.addWidget(self.name, 1)
        self.flags = flags(r, state)
        text, tone = self.flags[0] if self.flags else STATE_CHIP[state]
        c = chip(text, tone)
        lay.addWidget(c, 0, Qt.AlignVCenter)
        self.setToolTip("、".join([STATE_CHIP[state][0]] + [t for t, _ in self.flags]))
        self.ensurePolished()
        for x in self.findChildren(QLabel):
            x.ensurePolished()
        self.setMinimumHeight(max(34, self.sizeHint().height()))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        full = self.name.toolTip() or self.name.text()
        self.name.setToolTip(full)
        self.name.setText(self.name.fontMetrics().elidedText(full, Qt.ElideMiddle, max(40, self.name.width())))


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
    if state in ("blocked", "residual", "stopped"):
        return {"issue"}
    if state == "wait":
        return {"wait", "issue"} if r and r.get("suspects") else {"wait"}
    return {state}


class Inspector(QFrame):
    """右侧：会遮住的内容（整个项目，按类型分组的勾选树）；这份文件可能漏掉的词；其他提示。"""
    jump = Signal(str)
    trace = Signal(str)
    add_suspect = Signal(str)
    ignore_suspect = Signal(str)
    find_suspect = Signal(str)         # 点了可能漏掉的词：跳到原文里它出现的地方（再点跳到下一处）
    ignore_all = Signal()              # 这份文件里可能漏掉的词全部确认“不是”

    def __init__(self):
        super().__init__(objectName="card")
        self.setMinimumWidth(300)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 12)
        lay.setSpacing(10)
        lay.addWidget(label(tr("会遮住的内容"), "h2"))
        self.sub = label("", "muted")
        lay.addWidget(self.sub)

        self.sus = QFrame(objectName="banner_warning")
        sl = QVBoxLayout(self.sus)
        sl.setContentsMargins(12, 10, 12, 10)
        sl.setSpacing(6)
        self.sus_title = label("", "h3")
        sl.addWidget(self.sus_title)
        sl.addWidget(label(tr("像公司简称，但没有被替换。逐个确认后才能放行。") + "\n"
                           + tr("1. 点词语，跳到原文里它出现的地方看上下文（再点跳到下一处）\n"
                                "2. 是公司简称：点“加为简称”；不是：点“不是”；都不是：点下面的“全部不是”")))
        self.sus_rows = QVBoxLayout()
        self.sus_rows.setSpacing(4)
        sl.addLayout(self.sus_rows)
        self.sus_all = button(tr("全部不是"), lambda: self.ignore_all.emit(), "ghost")
        self.sus_all.setToolTip(tr("这些词都不是公司简称（例如科目名称、普通词语）：一次全部确认，可以撤销"))
        sl.addLayout(hbox(self.sus_all, stretch_at=1))
        lay.addWidget(self.sus)

        from .masktree import MaskTree
        self.tree = MaskTree("mask")
        self.tree.picked.connect(self.jump)
        lay.addWidget(self.tree, 1)

        self.notes_title = label(tr("这份文件的其他提示"), "h3")
        self.info = label("", "muted")
        self.info.setTextInteractionFlags(Qt.NoTextInteraction)
        lay.addWidget(self.notes_title)
        lay.addWidget(self.info)

    @property
    def items(self):
        return self.tree.items

    def select(self, token):
        self.tree.select(token)

    def show_file(self, r, info, state):
        """这份文件：可能漏掉的词和其他提示。勾选树是整个项目的，另外填。"""
        while self.sus_rows.count():
            w = self.sus_rows.takeAt(0)
            if w.widget():
                w.widget().deleteLater()
            elif w.layout():
                while w.layout().count():
                    x = w.layout().takeAt(0).widget()
                    if x:
                        x.deleteLater()
        sus = ((r or {}).get("suspects") or []) if state == "wait" else []
        self.sus.setVisible(bool(sus))
        self.sus_title.setText(tr("这份文件可能漏掉 %d 处") % len(sus))
        self.sus_all.setVisible(len(sus) > 1)
        self.sus_all.setText(tr("全部不是（%d 个）") % len(sus))
        for s in sus:
            row = QHBoxLayout()
            row.setSpacing(6)
            w = button(s + "  ↗", lambda s=s: self.find_suspect.emit(s), "link")
            w.setToolTip(tr("跳到原文里“%s”出现的地方；再点一次跳到下一处") % s)
            row.addWidget(w, 1, Qt.AlignLeft)
            a = button(tr("加为简称"), lambda s=s: self.add_suspect.emit(s))
            b = button(tr("不是"), lambda s=s: self.ignore_suspect.emit(s), "ghost")
            b.setToolTip(tr("确认这里不是简称，不替换（会记在操作日志里）"))
            row.addWidget(a)
            row.addWidget(b)
            self.sus_rows.addLayout(row)
        self.info.setText(info)
        self.notes_title.setVisible(bool(info))
        self.info.setVisible(bool(info))


class SelPane(Pane):
    """在 Pane 基础上：松开鼠标时如果选中了文字，发出 selected 信号；只是点了一下，发出 tapped（位置）。"""
    selected = Signal()
    tapped = Signal(QPoint)

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        if len(E.squash(self.textCursor().selectedText())) >= 2:
            self.selected.emit()
        elif e.button() == Qt.LeftButton and not self.textCursor().hasSelection():
            self.tapped.emit(e.position().toPoint())


def method_actions(menu, v, t, fn):
    """右键菜单：把这一项改成哪种方式。"""
    original, now = v.by_token.get(t, ""), M.of_item(v, t)
    if menu.actions():
        menu.addSeparator()
    menu.addAction(original.replace("\n", " ").replace("&", "&&")[:24]).setEnabled(False)      # 标题：说的是哪一项
    group = QActionGroup(menu)
    for m in M.choices(t[1:3]):
        name = M.names()[m]
        a = menu.addAction(name if m in (M.TOKEN, M.PLAIN) else "%s　%s" % (name, M.show(m, t[1:3], original)))
        a.setCheckable(True)
        a.setChecked(m == now)
        a.triggered.connect(lambda *_, m=m: fn(t, m))
        group.addAction(a)


class TermPopover(QFrame):
    """选中文字后弹出的小浮层：类型、是谁的简称、是否同时加入词库“我的常用”。不打断复核。"""
    done = Signal(str, str, object, bool, str)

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
        self.kind = Choice()
        for k in ["公司", "人员", "单位", "地址", "项目", "其他"]:
            self.kind.addItem(kind(k), k)      # 显示译名，存的是类型本身
        self.same = Choice()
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
        self.how = Choice()
        self.kind.currentIndexChanged.connect(self.fill_how)
        self.same.currentIndexChanged.connect(self.fill_how)
        self.fill_how()
        lay.addWidget(self.how)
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

    def fill_how(self, *_):
        """方式：默认跟随类型。简称跟着全称走，不能单独选。"""
        self.how.clear()
        self.how.addItem(tr("脱敏方式：跟随类型"), "")
        for m in M.choices(self.kind.currentData()):
            if m != M.PLAIN:
                self.how.addItem(tr("脱敏方式：%s") % M.names()[m], m)
        self.how.setEnabled(self.same.currentData() is None)

    def go(self):
        t = E.squash(self.text.text())
        if len(t) < 2 or E.TOKEN.search(t):
            self.err.setText(tr("至少 2 个字，且不能包含占位符"))
            self.err.show()
            return
        self.done.emit(self.kind.currentData(), t, self.same.currentData(), self.common.isChecked(),
                       (self.how.currentData() or "") if self.how.isEnabled() else "")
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
