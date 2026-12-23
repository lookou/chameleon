"""通用部件。"""

from PySide6.QtCore import (QAbstractTableModel, QEasingCurve, QMimeData, QPropertyAnimation, QSize, Qt, QTimer, Signal)
from PySide6.QtGui import (QColor, QKeySequence, QSyntaxHighlighter, QTextCharFormat)
from PySide6.QtWidgets import (QButtonGroup, QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QLineEdit,
                               QPlainTextEdit, QPushButton, QSizePolicy, QTableView, QToolButton, QVBoxLayout,
                               QWidget)

from chameleon import engine as E

from . import icons, theme


class Tokens(QSyntaxHighlighter):
    def highlightBlock(self, text):
        for m in E.TOKEN.finditer(text):
            f = QTextCharFormat()
            f.setBackground(QColor(theme.entity(m.group()[1:3])))
            self.setFormat(m.start(), len(m.group()), f)


class Pane(QPlainTextEdit):
    """只能看和选中，不能复制或拖出：未放行的内容不应进剪贴板。"""

    def __init__(self):
        super().__init__()
        self.setReadOnly(True)
        self.setContextMenuPolicy(Qt.CustomContextMenu)

    def createMimeDataFromSelection(self):
        return QMimeData()

    def copy(self):
        pass

    def keyPressEvent(self, e):
        if e.matches(QKeySequence.Copy) or e.matches(QKeySequence.Cut):
            return
        super().keyPressEvent(e)


class Grid(QAbstractTableModel):
    """marks：{(行, 列): 类型}，原表一侧按脱敏结果标色；不给则按单元格里的占位符标色。"""

    def __init__(self, rows, marks=None):
        super().__init__()
        self.rows, self.width, self.marks = rows, max((len(r) for r in rows), default=0), marks

    def rowCount(self, parent=None):
        return len(self.rows)

    def columnCount(self, parent=None):
        return self.width

    def data(self, i, role=Qt.DisplayRole):
        row = self.rows[i.row()]
        t = row[i.column()] if i.column() < len(row) else ""
        if role in (Qt.DisplayRole, Qt.ToolTipRole):
            return t
        if role == Qt.BackgroundRole:
            if self.marks is not None:
                k = self.marks.get((i.row(), i.column()))
                if k == "!":                                   # 本项目里没有的编号
                    return QColor(theme.c("danger_soft"))
                return QColor(theme.entity(k)) if k else None
            m = E.TOKEN.search(t)
            return QColor(theme.entity(m.group()[1:3])) if m else None

    def headerData(self, n, o, role=Qt.DisplayRole):
        if role == Qt.DisplayRole:
            return str(n + 1)


class GridView(QTableView):
    """不支持复制和编辑。"""

    def __init__(self):
        super().__init__()
        self.setEditTriggers(QTableView.NoEditTriggers)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.horizontalHeader().setDefaultSectionSize(130)
        self.verticalHeader().setDefaultSectionSize(26)

    def keyPressEvent(self, e):
        if not e.matches(QKeySequence.Copy):
            super().keyPressEvent(e)

    def picked(self):
        i = self.currentIndex()
        return str(i.data() or "") if i.isValid() else ""


def button(text, fn, name="", icon=None):
    """name：primary / ghost / danger / step，或留空为普通按钮。"""
    b = QPushButton(text, objectName=name)
    b.clicked.connect(lambda *_: fn())
    b.setCursor(Qt.PointingHandCursor)
    if icon:
        color = {"primary": theme.c("on_primary"), "ghost": theme.c("primary_text"),
                 "danger": theme.c("danger_text")}.get(name, theme.c("text2"))
        b.setIcon(icons.icon(icon, color, 16))
        b.setIconSize(QSize(16, 16))
    return b


class ClickLabel(QLabel):
    clicked = Signal()

    def __init__(self, text="", name=""):
        super().__init__(text, objectName=name)
        self.setCursor(Qt.PointingHandCursor)
        self.setAlignment(Qt.AlignCenter)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit()


def label(text="", name="", wrap=True):
    x = QLabel(text, objectName=name)
    x.setWordWrap(wrap)
    x.setTextFormat(Qt.PlainText)
    return x


def card(*widgets, margins=14, spacing=10):
    f = QFrame(objectName="card")
    lay = QVBoxLayout(f)
    lay.setContentsMargins(margins, margins, margins, margins)
    lay.setSpacing(spacing)
    for w in widgets:
        if isinstance(w, QWidget):
            lay.addWidget(w)
        else:
            lay.addLayout(w)
    return f, lay


def hbox(*items, stretch_at=None):
    h = QHBoxLayout()
    h.setContentsMargins(0, 0, 0, 0)
    for i, w in enumerate(items):
        if i == stretch_at:
            h.addStretch()
        if isinstance(w, QWidget):
            h.addWidget(w)
        else:
            h.addLayout(w)
    if stretch_at is not None and stretch_at >= len(items):
        h.addStretch()
    return h


def titled(title, w):
    box = QWidget()
    bl = QVBoxLayout(box)
    bl.setContentsMargins(0, 0, 0, 0)
    bl.setSpacing(2)
    bl.addWidget(label(title, "paneTitle"))
    bl.addWidget(w, 1)
    return box


def chip(text, tone="neutral"):
    """小标签。tone：success / warning / danger / info / neutral"""
    x = QLabel(text)
    x.setProperty("tone", tone)
    x.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
    return x


def icon_label(name, color=None, size=18):
    x = QLabel()
    x.setPixmap(icons.pixmap(name, color, size))
    x.setFixedSize(size + 2, size + 2)
    return x


class Banner(QFrame):
    """页内提示条：图标 + 标题 + 说明 + 可选操作。"""
    ICON = {"info": "help", "warning": "alert", "danger": "alert", "success": "check"}

    def __init__(self, tone="info", title="", text="", action=None, fn=None, below=False):
        """below：按钮放在文字下面一行（窄栏里用）。"""
        super().__init__(objectName="banner_" + tone)
        self.tone = tone
        color = theme.c({"info": "primary_text", "warning": "warning_text", "danger": "danger_text",
                         "success": "success_text"}[tone])
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(10)
        lay.addWidget(icon_label(self.ICON[tone], color, 18), 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(2)
        self.title = label(title, "h3")
        self.text = label(text)
        col.addWidget(self.title)
        col.addWidget(self.text)
        self.title.setVisible(bool(title))
        self.text.setVisible(bool(text))
        lay.addLayout(col, 1)
        self.acts = QHBoxLayout()
        self.acts.setSpacing(6)
        if below:
            self.acts.addStretch()
            col.addSpacing(4)
            col.addLayout(self.acts)
        else:
            lay.addLayout(self.acts)
        self.action = None
        if action:
            self.action = button(action, fn)
            self.add_action(self.action)

    def add_action(self, b):
        self.acts.addWidget(b, 0, Qt.AlignVCenter)

    def set(self, title="", text=""):
        self.title.setText(title)
        self.text.setText(text)
        self.title.setVisible(bool(title))
        self.text.setVisible(bool(text))


class EmptyState(QWidget):
    """空状态：大图标 + 标题 + 一句说明 + 一个主操作。"""

    def __init__(self, icon, title, text="", action=None, fn=None):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setSpacing(8)
        lay.addStretch()
        ic = icon_label(icon, theme.c("text3"), 44)
        ic.setFixedSize(48, 48)
        lay.addWidget(ic, 0, Qt.AlignHCenter)
        self.title = label(title, "h2")
        self.title.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.title)
        self.text = label(text, "muted", wrap=False)      # 换行由调用方用 \n 指定
        self.text.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.text, 0, Qt.AlignHCenter)
        if action:
            self.button = button(action, fn, "primary", "plus")
            lay.addSpacing(6)
            lay.addWidget(self.button, 0, Qt.AlignHCenter)
        lay.addStretch()


class SearchField(QLineEdit):
    def __init__(self, placeholder="搜索"):
        super().__init__(objectName="search")
        self.setPlaceholderText(placeholder)
        self.setClearButtonEnabled(True)
        self.addAction(icons.icon("search", theme.c("text3"), 16), QLineEdit.LeadingPosition)


class Toast(QFrame):
    """窗口底部的短提示，几秒后自动消失；可带一个操作（如“撤销”）。"""
    last = None

    def __init__(self, parent, text, action=None, fn=None, ms=3500):
        super().__init__(parent, objectName="toast")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 10, 10, 10)
        lay.setSpacing(12)
        self.label = label(text, wrap=False)
        lay.addWidget(self.label)
        if action:
            b = QPushButton(action)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda *_: (self.close(), fn and fn()))
            lay.addWidget(b)
        self.adjustSize()
        self.place()
        self.fx = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self.fx)
        self.anim = QPropertyAnimation(self.fx, b"opacity", self)
        self.anim.setDuration(180)
        self.anim.setStartValue(0.0)
        self.anim.setEndValue(1.0)
        self.anim.setEasingCurve(QEasingCurve.OutCubic)
        self.show()
        self.raise_()
        self.anim.start()
        QTimer.singleShot(ms, self.fade)

    def place(self):
        p = self.parentWidget()
        # 放在底部按钮行上方，不挡“放行”“导出”“保存”等主按钮
        self.move((p.width() - self.width()) // 2, p.height() - self.height() - 96)

    def fade(self):
        try:
            self.anim.setDirection(QPropertyAnimation.Backward)
            self.anim.finished.connect(self.close)
            self.anim.start()
        except RuntimeError:          # 已被关闭
            pass

    @classmethod
    def show_text(cls, parent, text, action=None, fn=None, ms=3500):
        if cls.last is not None:
            try:
                cls.last.close()
            except RuntimeError:
                pass
        cls.last = cls(parent.window(), text, action, fn, ms)
        return cls.last


def toast(parent, text, action=None, fn=None, ms=3500):
    return Toast.show_text(parent, text, action, fn, ms)


class NavRail(QFrame):
    """左侧导航：图标在上、文字在下。"""
    changed = Signal(int)

    def __init__(self, items):
        super().__init__(objectName="rail")
        self.setFixedWidth(84)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 16, 10, 16)
        lay.setSpacing(6)
        logo = icon_label("shield", theme.c("primary"), 30)
        logo.setFixedSize(34, 34)
        lay.addWidget(logo, 0, Qt.AlignHCenter)
        lay.addSpacing(14)
        self.group = QButtonGroup(self)
        self.buttons = []
        for i, (ic, text) in enumerate(items):
            if ic is None:
                lay.addStretch()
                continue
            b = QToolButton(objectName="rail")
            b.setText(text)
            b.setIcon(icons.icon(ic, theme.c("text2"), 22, on=theme.c("primary_text")))
            b.setIconSize(QSize(22, 22))
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            self.group.addButton(b, len(self.buttons))
            self.buttons.append(b)
            lay.addWidget(b)
        self.buttons[0].setChecked(True)
        self.group.idClicked.connect(self.changed.emit)

    def select(self, i):
        self.buttons[i].setChecked(True)


def page_header(title, subtitle="", *actions):
    """页面标题行：左边标题和说明，右边操作按钮。"""
    h = QHBoxLayout()
    h.setContentsMargins(0, 0, 0, 0)
    col = QVBoxLayout()
    col.setSpacing(2)
    col.addWidget(label(title, "h1"))
    sub = None
    if subtitle is not None:
        sub = label(subtitle, "muted")
        col.addWidget(sub)
    h.addLayout(col, 1)
    for a in actions:
        h.addWidget(a, 0, Qt.AlignBottom)
    return h, sub
