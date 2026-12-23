"""勾选树：第 ① 步“会遮住的内容”和第 ③ 步“还原哪些”共用。

一行一个勾：勾上 = 遮住（第 ① 步）/ 还原成原文（第 ③ 步）。类型一行的勾是全选 / 部分 / 全不选。
按住 Shift 点勾，连着改一段。点名称跳到它在文中的位置；右键换方式。"""
from PySide6.QtCore import QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import (QApplication, QButtonGroup, QFrame, QHBoxLayout, QHeaderView, QLineEdit, QMenu,
                               QPushButton, QStyle, QStyledItemDelegate, QStyleOptionViewItem, QToolButton,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from chameleon import engine as E
from chameleon import methods as M
from chameleon.i18n import kind as kind_name, tr

from . import theme
from .choices import SAMPLE
from .widgets import SearchField, button, label

TOKEN, SUB, TONE, NEW, COUNT = Qt.UserRole, Qt.UserRole + 1, Qt.UserRole + 2, Qt.UserRole + 3, Qt.UserRole + 4
TONES = {"ok": "primary_text", "off": "danger_text", "keep": "text3", "warn": "warning_text"}


def example(method, k):
    """方式菜单里的示例（虚构数据）。"""
    if method == M.TOKEN:
        return "【%s0001】" % k
    return M.show(method, k, SAMPLE.get(k, SAMPLE["项目"]))


class Row:
    """树里的一项。sub：名称下面一行小字；tone：它的颜色（ok / off / keep / warn）。"""
    __slots__ = ("token", "name", "sub", "tone", "on", "new", "n")

    def __init__(self, token, name, sub="", tone="ok", on=True, new=False, n=0):
        self.token, self.name, self.sub, self.tone, self.on, self.new, self.n = token, name, sub, tone, on, new, n


class Delegate(QStyledItemDelegate):
    """类型行：粗体类型名 + 数量；内容行：名称，下面一行小字说明结果。勾选框照系统样式画，点击位置不变。"""

    def sizeHint(self, opt, index):
        fm = opt.fontMetrics
        two = index.parent().isValid() and index.data(SUB)
        return QSize(120, fm.height() * 2 + 10 if two else fm.height() + 14)

    def paint(self, p, opt, index):
        o = QStyleOptionViewItem(opt)
        self.initStyleOption(o, index)
        name, o.text = o.text, ""
        w = o.widget
        st = w.style() if w else QApplication.style()
        st.drawControl(QStyle.CE_ItemViewItem, o, p, w)
        r = st.subElementRect(QStyle.SE_ItemViewItemText, o, w).adjusted(4, 0, -4, 0)
        p.save()
        f = QFont(o.font)
        fm = o.fontMetrics
        if not index.parent().isValid():                 # 类型行
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor(theme.c("text")))
            p.drawText(r, Qt.AlignVCenter | Qt.AlignLeft, name)
            n = index.data(COUNT)
            if n is not None:
                x = r.left() + p.fontMetrics().horizontalAdvance(name) + 8
                small = QFont(o.font)
                small.setPixelSize(max(10, round(o.font.pixelSize() * 0.8)) if o.font.pixelSize() > 0 else 11)
                p.setFont(small)
                t = str(n)
                bw = p.fontMetrics().horizontalAdvance(t) + 12
                box = QRect(x, r.center().y() - 9, bw, 18)
                p.setRenderHint(QPainter.Antialiasing)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(theme.c("hover")))
                p.drawRoundedRect(box, 9, 9)
                p.setPen(QColor(theme.c("text2")))
                p.drawText(box, Qt.AlignCenter, t)
        else:
            sub = index.data(SUB) or ""
            top = QRect(r.left(), r.top() + 4, r.width(), fm.height())
            if index.data(NEW):                          # 右侧“新加”标签
                small = QFont(o.font)
                small.setPixelSize(max(10, round(o.font.pixelSize() * 0.8)) if o.font.pixelSize() > 0 else 11)
                p.setFont(small)
                t = tr("新加")
                bw = p.fontMetrics().horizontalAdvance(t) + 12
                box = QRect(r.right() - bw, top.center().y() - 9, bw, 18)
                p.setRenderHint(QPainter.Antialiasing)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(theme.c("primary_soft")))
                p.drawRoundedRect(box, 9, 9)
                p.setPen(QColor(theme.c("primary_text")))
                p.drawText(box, Qt.AlignCenter, t)
                top.setRight(box.left() - 6)
            p.setFont(f)
            p.setPen(QColor(theme.c("text")))
            p.drawText(top, Qt.AlignVCenter | Qt.AlignLeft, fm.elidedText(name, Qt.ElideRight, top.width()))
            if sub:
                small = QFont(o.font)
                small.setPixelSize(max(10, round(o.font.pixelSize() * 0.85)) if o.font.pixelSize() > 0 else 12)
                p.setFont(small)
                p.setPen(QColor(theme.c(TONES.get(index.data(TONE), "text2"))))
                low = QRect(r.left(), top.bottom() + 2, r.width(), fm.height())
                p.drawText(low, Qt.AlignVCenter | Qt.AlignLeft, p.fontMetrics().elidedText(sub, Qt.ElideRight, low.width()))
        p.restore()


class MaskTree(QWidget):
    toggled = Signal(dict)              # {占位符: 是否勾上}，连着改的合成一次
    kind_method = Signal(str, str)      # 类型，方式（只有第 ① 步）
    picked = Signal(str)                # 点了名称
    context = Signal(str, QPoint)       # 右键某一项
    add = Signal(str, str)              # 类型，名称
    import_file = Signal()
    export = Signal(str)                # terms：词库（含原文）；table：对照表（不含原文）

    def __init__(self, mode="mask", parent=None):
        super().__init__(parent)
        self.mode = mode
        self.rows, self.kinds, self.items, self.tops = [], [], {}, {}
        self.pending, self.last, self.ranging, self.just = {}, None, False, None
        self.filter = "all"
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        self.search = SearchField(tr("搜索名称或编号"))
        self.search.setMinimumWidth(110)
        self.search.textChanged.connect(lambda *_: self.apply_filter())
        bar = QHBoxLayout()
        bar.setSpacing(6)
        bar.addWidget(self.search, 1)
        if mode == "mask":
            self.add_btn = QToolButton(objectName="treeTool", text=tr("＋ 添加"))
            self.add_btn.clicked.connect(self.toggle_form)
            self.add_btn.setToolTip(tr("输入一个名称，所有文件里都遮住"))
            self.import_btn = QToolButton(objectName="treeTool", text=tr("导入"))
            self.import_btn.setPopupMode(QToolButton.InstantPopup)
            mi = QMenu(self.import_btn)
            mi.addAction(tr("从文件导入…（CSV 或 Excel：类型,名称,简称…）"), self.import_file.emit)
            self.import_btn.setMenu(mi)
            self.export_btn = QToolButton(objectName="treeTool", text=tr("导出"))
            self.export_btn.setPopupMode(QToolButton.InstantPopup)
            me = QMenu(self.export_btn)
            me.addAction(tr("词库（含原文，只留在本机）…"), lambda: self.export.emit("terms"))
            me.addAction(tr("对照表（不含原文，可以给别人看）…"), lambda: self.export.emit("table"))
            self.export_btn.setMenu(me)
            for x in (self.add_btn, self.import_btn, self.export_btn):
                bar.addWidget(x)
        lay.addLayout(bar)

        # 添加：一行输入，不弹窗
        self.form = QFrame(objectName="treeForm")
        fl = QHBoxLayout(self.form)
        fl.setContentsMargins(8, 6, 8, 6)
        fl.setSpacing(6)
        self.new_text = QLineEdit()
        self.new_text.setPlaceholderText(tr("要遮住的名称，至少 2 个字"))
        self.new_text.returnPressed.connect(self.do_add)
        from .choices import Choice
        self.new_kind = Choice()
        from chameleon.lexicon import KIND_LIST
        for k in KIND_LIST:
            self.new_kind.addItem(kind_name(k), k)
        self.form_err = label("", "error")
        fl.addWidget(self.new_text, 1)
        fl.addWidget(self.new_kind)
        fl.addWidget(button(tr("添加"), self.do_add, "primary"))
        fl.addWidget(button(tr("取消"), self.toggle_form, "ghost"))
        self.form.hide()
        lay.addWidget(self.form)
        self.form_err.hide()
        lay.addWidget(self.form_err)

        # 筛选
        seg = QFrame(objectName="segment")
        sl = QHBoxLayout(seg)
        sl.setContentsMargins(2, 2, 2, 2)
        sl.setSpacing(0)
        self.fbtns, group = {}, QButtonGroup(self)
        keys = ("all", "on", "off", "new") if mode == "mask" else ("all", "on", "off")
        for k in keys:
            b = QPushButton(objectName="seg")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda *_, k=k: self.set_filter(k))
            group.addButton(b)
            sl.addWidget(b, 1)
            self.fbtns[k] = b
        self.fbtns["all"].setChecked(True)
        lay.addWidget(seg)

        self.tree = QTreeWidget(objectName="maskTree")
        self.tree.setColumnCount(2)
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(16)
        self.tree.setRootIsDecorated(True)
        self.tree.setAnimated(False)
        self.tree.setItemDelegateForColumn(0, Delegate(self.tree))
        self.tree.setSelectionMode(QTreeWidget.SingleSelection)
        h = self.tree.header()
        h.setStretchLastSection(False)
        h.setSectionResizeMode(0, QHeaderView.Stretch)
        h.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.tree.itemChanged.connect(self._changed)
        self.tree.itemClicked.connect(self._clicked)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        lay.addWidget(self.tree, 1)
        self.empty = label("", "faint")
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setWordWrap(True)
        lay.addWidget(self.empty, 1)

        foot = QHBoxLayout()
        self.hint = label(tr("勾选 = 遮住 · Shift 点勾连选 · 右键换方式") if mode == "mask"
                          else tr("勾选 = 还原成原文"), "faint")
        self.fold_btn = button(tr("全部展开"), self.toggle_all, "ghost")
        self.all_btn = button(tr("全部还原"), lambda: self.set_all(True), "ghost") if mode == "restore" else None
        foot.addWidget(self.hint, 1)
        if self.all_btn:
            foot.addWidget(self.all_btn)
        foot.addWidget(self.fold_btn)
        lay.addLayout(foot)
        self.flush_timer = QTimer(self)
        self.flush_timer.setSingleShot(True)
        self.flush_timer.setInterval(0)
        self.flush_timer.timeout.connect(self.flush)
        self.show_counts()
        self.set_empty("")

    # ---- 数据 ----
    def set_rows(self, groups, methods=None):
        """groups：[(类型, [Row])]；methods：{类型: 方式}（第 ① 步类型行右侧的方式）。展开状态和滚动位置不变。"""
        y = self.tree.verticalScrollBar().value()
        was = {k: it.isExpanded() for k, it in self.tops.items()}
        cur = self.tree.currentItem()
        cur_t = cur.data(0, TOKEN) if cur else None
        self.tree.blockSignals(True)
        self.tree.clear()
        self.items, self.tops, self.last = {}, {}, None
        self.rows = [r for _, rs in groups for r in rs]
        for k, rows in groups:
            top = QTreeWidgetItem([kind_name(k), ""])
            top.setData(0, COUNT, len(rows))
            top.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable | Qt.ItemIsAutoTristate)
            self.tree.addTopLevelItem(top)
            self.tops[k] = top
            for r in rows:
                it = QTreeWidgetItem([r.name.replace("\n", " "), ""])
                it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable)
                it.setData(0, TOKEN, r.token)
                it.setData(0, SUB, r.sub)
                it.setData(0, TONE, r.tone)
                it.setData(0, NEW, r.new)
                it.setCheckState(0, Qt.Checked if r.on else Qt.Unchecked)
                it.setToolTip(0, "%s\n%s" % (r.name, r.token))
                top.addChild(it)
                self.items[r.token] = it
            if not rows:
                top.setCheckState(0, Qt.Unchecked)
            if methods is not None and k in methods:
                self.tree.setItemWidget(top, 1, self.method_chip(k, methods[k]))
            top.setExpanded(was.get(k, len(rows) <= 12))
        self.tree.blockSignals(False)
        if cur_t in self.items:
            self.tree.setCurrentItem(self.items[cur_t])
        self.apply_filter()
        self.tree.verticalScrollBar().setValue(y)
        self.show_counts()

    def method_chip(self, k, now):
        b = QToolButton(objectName="methodChip")
        b.setText(M.names()[now] + " ▾")
        b.setCursor(Qt.PointingHandCursor)
        b.setPopupMode(QToolButton.InstantPopup)
        b.setToolTip(tr("这一类都换成什么"))
        m = QMenu(b)
        for x in M.choices(k):
            a = m.addAction("%s　%s" % (M.names()[x], example(x, k) if x != M.PLAIN else tr("AI 看到原文")))
            a.setCheckable(True)
            a.setChecked(x == now)
            a.triggered.connect(lambda *_, x=x: self.kind_method.emit(k, x))
        m.addSeparator()
        m.addAction(tr("只有“编号”能在第 ③ 步还原")).setEnabled(False)
        b.setMenu(m)
        return b

    def set_empty(self, text):
        self.empty.setText(text)
        has = bool(self.items)
        self.tree.setVisible(has)
        self.empty.setVisible(not has)
        self.fold_btn.setVisible(has)

    def show_counts(self):
        on = sum(1 for it in self.items.values() if it.checkState(0) == Qt.Checked)
        new = sum(1 for it in self.items.values() if it.data(0, NEW))
        names = ({"all": tr("全部"), "on": tr("已遮"), "off": tr("不遮"), "new": tr("新加")} if self.mode == "mask"
                 else {"all": tr("全部"), "on": tr("还原"), "off": tr("保持编号")})
        n = {"all": len(self.items), "on": on, "off": len(self.items) - on, "new": new}
        for k, b in self.fbtns.items():
            b.setText("%s %d" % (names[k], n[k]))
        self.set_empty(self.empty.text())

    # ---- 筛选、展开 ----
    def set_filter(self, k):
        self.filter = k
        self.fbtns[k].setChecked(True)
        self.apply_filter()

    def apply_filter(self):
        q = E.squash(self.search.text()).lower()
        for top in self.tops.values():
            shown = 0
            for i in range(top.childCount()):
                it = top.child(i)
                on = it.checkState(0) == Qt.Checked
                ok = (self.filter == "all" or self.filter == "on" and on or self.filter == "off" and not on
                      or self.filter == "new" and it.data(0, NEW))
                if ok and q:
                    ok = q in E.squash(it.text(0)).lower() or q in it.data(0, TOKEN).lower() or q in (it.data(0, SUB) or "").lower()
                it.setHidden(not ok)
                shown += ok
            top.setHidden(not shown and (bool(q) or self.filter != "all"))
            if q and shown:
                top.setExpanded(True)

    def toggle_all(self):
        expand = any(not t.isExpanded() for t in self.tops.values())
        for t in self.tops.values():
            t.setExpanded(expand)
        self.fold_btn.setText(tr("全部收起") if expand else tr("全部展开"))

    def set_all(self, on):
        self.tree.blockSignals(True)
        for it in self.items.values():
            if (it.checkState(0) == Qt.Checked) != on:
                it.setCheckState(0, Qt.Checked if on else Qt.Unchecked)
                self.pending[it.data(0, TOKEN)] = on
        self.tree.blockSignals(False)
        self.flush()

    def select(self, token):
        it = self.items.get(token)
        if it:
            self.tree.blockSignals(True)
            it.parent().setExpanded(True)
            self.tree.setCurrentItem(it)
            self.tree.scrollToItem(it)
            self.tree.blockSignals(False)

    # ---- 勾选 ----
    def visible_items(self):
        out = []
        for top in self.tops.values():
            if top.isHidden() or not top.isExpanded():
                continue
            out += [top.child(i) for i in range(top.childCount()) if not top.child(i).isHidden()]
        return out

    def _changed(self, it, col):
        t = it.data(0, TOKEN)
        if col or not t:
            return
        on = it.checkState(0) == Qt.Checked
        self.pending[t] = on
        self.just = it
        if not self.ranging and self.last is not None and QApplication.keyboardModifiers() & Qt.ShiftModifier:
            xs = self.visible_items()
            if self.last in xs and it in xs:
                a, b = sorted((xs.index(self.last), xs.index(it)))
                self.ranging = True
                for x in xs[a:b + 1]:
                    if (x.checkState(0) == Qt.Checked) != on:
                        x.setCheckState(0, Qt.Checked if on else Qt.Unchecked)
                self.ranging = False
        if not self.ranging:
            self.last = it
        self.flush_timer.start()

    def flush(self):
        todo, self.pending, self.just = self.pending, {}, None
        self.show_counts()
        if todo:
            self.toggled.emit(todo)

    def _clicked(self, it, col):
        if it is self.just:                     # 点的是勾选框
            self.just = None
            return
        self.just = None
        t = it.data(0, TOKEN)
        if t:
            self.picked.emit(t)
        else:
            it.setExpanded(not it.isExpanded())

    def _menu(self, pos):
        it = self.tree.itemAt(pos)
        t = it.data(0, TOKEN) if it else None
        if t:
            self.context.emit(t, self.tree.viewport().mapToGlobal(pos))

    # ---- 添加 ----
    def toggle_form(self):
        on = self.form.isHidden()
        self.form.setVisible(on)
        self.form_err.hide()
        if on:
            self.new_text.setFocus()

    def do_add(self):
        t = E.squash(self.new_text.text())
        if len(t) < 2 or E.TOKEN.search(t):
            self.form_err.setText(tr("至少 2 个字，且不能包含占位符"))
            self.form_err.show()
            return
        self.form_err.hide()
        self.new_text.clear()
        self.form.hide()
        self.add.emit(self.new_kind.currentData(), t)
