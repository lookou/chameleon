"""词库页：分组（自建 + 内置）、启用开关、编辑、导入、导出。"""
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QFileDialog, QFormLayout, QHeaderView,
                               QInputDialog, QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox, QSplitter,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget, QCheckBox)

from chameleon import engine as E
from chameleon import lexicon as L
from chameleon.i18n import kind as tr_kind, tr

from . import theme
from .widgets import Banner, SearchField, button, card, chip, hbox, label, page_header, toast


def kind_box():
    """类型下拉框：显示当前语言的名称，存的是类型本身（公司、人员…，是数据）。"""
    box = QComboBox()
    for k in L.KIND_LIST:
        box.addItem(tr_kind(k), k)
    return box


def split_alias(s):
    import re
    return [x for x in re.split(r"[,，、;；\s]+", s) if x]


def ask(parent, title, text):
    return QMessageBox.question(parent, title, text) == QMessageBox.Yes


class TermTable(QTableWidget):
    def __init__(self):
        super().__init__(0, 3)
        self.setHorizontalHeaderLabels([tr("类型"), tr("全称"), tr("简称（逗号隔开）")])
        self.horizontalHeader().setStretchLastSection(True)
        self.horizontalHeader().setSectionResizeMode(1, QHeaderView.Interactive)
        self.setColumnWidth(0, 104)
        self.setColumnWidth(1, 330)
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(38)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setShowGrid(False)
        self.setAlternatingRowColors(True)

    def add(self, kind="公司", full="", alias="", editable=True):
        i = self.rowCount()
        self.insertRow(i)
        if editable:
            box = kind_box()
            box.setCurrentIndex(max(0, box.findData(kind)))
            self.setCellWidget(i, 0, box)
        else:
            it = QTableWidgetItem(tr_kind(kind))
            it.setData(Qt.UserRole, kind)
            self.setItem(i, 0, it)
        for c, t in ((1, full), (2, alias)):
            it = QTableWidgetItem(t)
            if not editable:
                it.setFlags(it.flags() & ~Qt.ItemIsEditable)
            self.setItem(i, c, it)
        return i

    def text(self, i, c):
        return (self.item(i, c) or QTableWidgetItem()).text()

    def kind(self, i):
        w = self.cellWidget(i, 0)
        return w.currentData() if w else (self.item(i, 0) or QTableWidgetItem()).data(Qt.UserRole)

    def rows(self):
        out = []
        for i in range(self.rowCount()):
            full = E.squash(self.text(i, 1))
            alias = [E.squash(x) for x in split_alias(self.text(i, 2))]
            if not full and not alias:
                continue
            if len(full) < 2 or any(len(x) < 2 for x in alias) or E.TOKEN.search(full + "".join(alias)):
                raise ValueError(tr("第 %d 行：全称和简称都至少 2 个字，且不能含占位符") % (i + 1))
            out = L.merge(out, self.kind(i), full, alias)
        return out


class LibraryPage(QWidget):
    """所有项目共用的词库。左边分组，右边条目。"""
    saved = Signal()

    def __init__(self):
        super().__init__(objectName="page")
        self.cur, self.dirty = None, False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(32, 26, 32, 26)
        lay.setSpacing(14)
        self.import_btn = button(tr("导入…"), self.import_file, "", "upload")
        self.export_btn = button(tr("导出"), self.export_menu, "", "download")
        self.new_btn = button(tr("新建分组"), self.new_group, "primary", "plus")
        head, self.sub = page_header(tr("词库"), "", self.import_btn, self.export_btn, self.new_btn)
        lay.addLayout(head)
        lay.addWidget(Banner("info", "", tr("启用的分组在所有项目里都生效。“替换”分组里的名称一出现就换成占位符；"
                                         "“保留”分组里的名称（如证监会、上交所）自动识别到时不替换，方便 AI 理解。"
                                         "内置分组随软件提供、只读，可以停用，或复制成自己的分组再改。"
                                         "自建分组是明文文件，在 %s，请放在加密磁盘上。") % L.folder()))

        # 左：分组
        self.groups = QListWidget(objectName="groups")
        self.groups.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.groups.currentItemChanged.connect(self.pick)
        self.groups.itemChanged.connect(self.toggled)
        left, ll = card(label(tr("分组"), "h3"), self.groups, margins=12, spacing=8)
        left.setMinimumWidth(250)
        left.setMaximumWidth(340)

        # 右：条目
        self.title = label("", "h2", wrap=False)
        self.type_chip = chip("", "neutral")
        self.src_chip = chip("", "neutral")
        self.on_box = QCheckBox(tr("启用"))
        self.on_box.toggled.connect(self.toggle_current)
        self.more_btn = button(tr("分组操作"), self.group_menu, "ghost", "settings")
        self.desc = label("", "muted")
        self.search = SearchField(tr("搜索全称或简称"))
        self.search.textChanged.connect(self.filter)
        self.add_btn = button(tr("添加名称"), self.add_row, "", "plus")
        self.del_btn = button(tr("删除选中"), self.del_row, "danger", "trash")
        self.save_btn = button(tr("保存"), self.save, "primary", "check")
        self.copy_btn = button(tr("复制为我的分组"), self.copy_group, "", "copy")
        self.table = TermTable()
        self.table.itemChanged.connect(lambda *_: self.mark_dirty())
        self.tip = label("", "error")
        right, rl = card(hbox(self.title, self.type_chip, self.src_chip, self.on_box, self.more_btn, stretch_at=3),
                         self.desc, hbox(self.search, self.copy_btn, self.add_btn, self.del_btn, self.save_btn, stretch_at=1),
                         self.table, self.tip, margins=16, spacing=10)
        rl.setStretchFactor(self.table, 1)
        split = QSplitter()
        split.setChildrenCollapsible(False)
        split.addWidget(left)
        split.addWidget(right)
        split.setStretchFactor(1, 1)
        lay.addWidget(split, 1)
        QShortcut(QKeySequence.Delete, self.table, self.del_row)
        QShortcut(QKeySequence.Save, self, self.save)
        self.load()

    # ---- 分组列表 ----
    def load(self, select=None):
        select = select or self.cur or L.DEFAULT
        self.tip.setText("")
        self.groups.blockSignals(True)
        self.groups.clear()
        try:
            gs = L.groups()
        except L.Error as e:
            gs = []
            self.tip.setText(str(e))
        pick = None
        for head, part in ((tr("我的分组"), [g for g in gs if not g.builtin]), (tr("内置词库"), [g for g in gs if g.builtin])):
            h = QListWidgetItem(head)
            h.setFlags(Qt.NoItemFlags)
            h.setForeground(QColor(theme.c("text3")))
            self.groups.addItem(h)
            for g in part:
                try:
                    n = len(g.rows)
                except L.Error:
                    n = 0
                it = QListWidgetItem(tr("%s\n%d 条 · %s") % (g.title, n, tr(L.TYPES[g.type])))
                it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable)
                it.setCheckState(Qt.Checked if g.on else Qt.Unchecked)
                it.setData(Qt.UserRole, g.name)
                it.setToolTip(tr("勾选＝启用"))
                self.groups.addItem(it)
                if g.name == select:
                    pick = it
        self.groups.blockSignals(False)
        self.count(gs)
        self.cur = None
        self.groups.setCurrentItem(pick or self.groups.item(1))

    def count(self, gs=None):
        gs = L.groups() if gs is None else gs
        on = [g for g in gs if g.on]
        n = sum(len(g.rows) for g in on if g.type == "mask")
        self.sub.setText(tr("启用 %d 个分组，共 %d 条替换名称；%d 条保留名称") % (
            len(on), n, sum(len(g.rows) for g in on if g.type == "keep")))

    def group(self):
        return L.get(self.cur) if self.cur else None

    def pick(self, it, prev=None):
        if it is None or not it.data(Qt.UserRole):
            return
        name = it.data(Qt.UserRole)
        if self.cur and self.cur != name and self.dirty and not self.save():
            self.groups.blockSignals(True)
            self.groups.setCurrentItem(prev)
            self.groups.blockSignals(False)
            return
        self.cur = name
        self.show_group()

    def show_group(self):
        g = self.group()
        ro = g.builtin
        self.title.setText(g.title)
        self.type_chip.setText(tr("替换") if g.type == "mask" else tr("保留，不替换"))
        self.type_chip.setProperty("tone", "info" if g.type == "mask" else "success")
        self.src_chip.setText(tr("内置 · 只读") if ro else tr("自建"))
        for x in (self.type_chip, self.src_chip):
            x.style().unpolish(x)
            x.style().polish(x)
        self.on_box.blockSignals(True)
        self.on_box.setChecked(g.on)
        self.on_box.blockSignals(False)
        self.desc.setText(g.about or (tr("这个分组里的名称在所有项目里都%s。") % (tr("会被替换") if g.type == "mask" else tr("保留，不替换"))))
        for w in (self.add_btn, self.del_btn, self.save_btn):
            w.setVisible(not ro)
        self.copy_btn.setVisible(ro)
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        try:
            rows = g.rows
        except L.Error as e:
            rows = []
            self.tip.setText(str(e))
        for k, f, al in rows:
            self.table.add(k, f, "，".join(al), editable=not ro)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers if ro else QAbstractItemView.AllEditTriggers)
        self.table.blockSignals(False)
        self.dirty = False
        self.filter(self.search.text())

    def toggled(self, it):
        name = it.data(Qt.UserRole)
        if name:
            self.set_on(name, it.checkState() == Qt.Checked)

    def toggle_current(self, on):
        if self.cur:
            self.set_on(self.cur, on)
            self.load(self.cur)

    def set_on(self, name, on):
        try:
            L.set_on(name, on)
        except L.Error as e:
            return self.tip.setText(str(e))
        if name == self.cur:
            self.on_box.blockSignals(True)
            self.on_box.setChecked(on)
            self.on_box.blockSignals(False)
        self.count()
        toast(self, tr("已%s“%s”，下次处理文件时生效") % (tr("启用") if on else tr("停用"), name))
        self.saved.emit()

    # ---- 条目编辑 ----
    def mark_dirty(self):
        self.dirty = True

    def add_row(self, kind="公司", full="", alias="", focus=True):
        g = self.group()
        if g and g.builtin:
            return
        i = self.table.add(kind, full, alias)
        self.table.cellWidget(i, 0).currentIndexChanged.connect(lambda *_: self.mark_dirty())
        self.dirty = True
        if focus:
            self.search.clear()
            self.table.scrollToBottom()
            self.table.setCurrentCell(i, 1)
            self.table.editItem(self.table.item(i, 1))

    def del_row(self):
        g = self.group()
        if not g or g.builtin:
            return
        for i in sorted({x.row() for x in self.table.selectedIndexes()} | {self.table.currentRow()}, reverse=True):
            if i >= 0:
                self.table.removeRow(i)
                self.dirty = True

    def filter(self, text):
        text = text.strip().lower()
        for i in range(self.table.rowCount()):
            s = (self.table.text(i, 1) + " " + self.table.text(i, 2)).lower()
            self.table.setRowHidden(i, bool(text) and text not in s)

    def save(self):
        g = self.group()
        if not g or g.builtin:
            return True
        try:
            rows = self.table.rows()
            L.save_rows(g.name, rows)
        except (ValueError, OSError, L.Error) as e:
            self.tip.setText(str(e))
            return False
        self.tip.setText("")
        self.dirty = False
        name = g.name
        self.load(name)
        toast(self, tr("已保存“%s”：%d 条") % (name, len(rows)))
        self.saved.emit()
        return True

    # ---- 分组操作 ----
    def new_group(self):
        d = GroupDialog(self)
        if d.exec() != QDialog.Accepted:
            return
        if self.dirty and not self.save():
            return
        try:
            name = L.create(d.name.text(), d.type())
        except L.Error as e:
            return self.tip.setText(str(e))
        self.load(name)
        toast(self, tr("已新建分组“%s”") % name)
        self.saved.emit()

    def group_menu(self):
        g = self.group()
        if not g:
            return
        m = QMenu(self)
        if g.builtin:
            m.addAction(tr("复制为我的分组"), self.copy_group)
        else:
            m.addAction(tr("重命名…"), self.rename_group)
            m.addAction(tr("改为%s") % (tr("“保留，不替换”") if g.type == "mask" else tr("“替换”")), self.flip_type)
            m.addAction(tr("上移"), lambda: self.move(-1))
            m.addAction(tr("下移"), lambda: self.move(1))
            m.addSeparator()
            m.addAction(tr("删除分组…"), self.delete_group)
        m.addSeparator()
        m.addAction(tr("导出这个分组…"), lambda: self.export([g.name]))
        m.exec(self.more_btn.mapToGlobal(self.more_btn.rect().bottomLeft()))

    def copy_group(self):
        try:
            name = L.copy_group(self.cur)
        except L.Error as e:
            return self.tip.setText(str(e))
        self.load(name)
        toast(self, tr("已复制为“%s”，可以修改了。记得停用原来的内置分组，免得重复") % name, ms=6000)
        self.saved.emit()

    def rename_group(self, new=None):
        if new is None:
            new, ok = QInputDialog.getText(self, tr("重命名分组"), tr("新名称"), text=self.cur)
            if not ok:
                return
        if self.dirty and not self.save():
            return
        try:
            name = L.rename(self.cur, new)
        except L.Error as e:
            return self.tip.setText(str(e))
        self.cur = name
        self.load(name)
        self.saved.emit()

    def flip_type(self):
        g = self.group()
        t = "keep" if g.type == "mask" else "mask"
        if t == "keep" and not ask(self, tr("改为保留"), tr("改为“保留”后，这个分组里的名称不再被替换，会原样发给 AI。确定吗？")):
            return
        L.set_type(g.name, t)
        self.load(g.name)
        self.saved.emit()

    def move(self, d):
        L.move(self.cur, d)
        self.load(self.cur)

    def delete_group(self, confirm=True):
        g = self.group()
        if confirm and not ask(self, tr("删除分组"), tr("删除分组“%s”和里面的 %d 条名称？\n已经脱敏过的项目不受影响，"
                                                 "但下次处理时这些名称不再被替换。") % (g.name, len(g.rows))):
            return
        try:
            L.delete(g.name)
        except L.Error as e:
            return self.tip.setText(str(e))
        self.cur, self.dirty = None, False
        self.load(L.DEFAULT)
        toast(self, tr("已删除分组“%s”") % g.name)
        self.saved.emit()

    # ---- 导入导出 ----
    def import_file(self, path=None):
        if self.dirty and not self.save():
            return
        if path is None:
            path = QFileDialog.getOpenFileName(self, tr("导入词库"), "", tr("Excel 或文本 (*.xlsx *.csv *.txt)"))[0]
            if not path:
                return
        d = ImportDialog(path, self.cur if self.group() and not self.group().builtin else L.DEFAULT, self)
        if d.error:
            return self.tip.setText(d.error)
        if d.exec() == QDialog.Accepted:
            self.load(d.landed)
            toast(self, d.done_text, ms=5000)
            self.saved.emit()

    def export_menu(self):
        m = QMenu(self)
        g = self.group()
        if g:
            m.addAction(tr("导出“%s”…") % g.title, lambda: self.export([g.name]))
        m.addAction(tr("导出全部启用的分组…"), lambda: self.export([x.name for x in L.groups() if x.on]))
        m.addAction(tr("导出全部自建分组…"), lambda: self.export([x.name for x in L.groups() if not x.builtin]))
        m.addSeparator()
        m.addAction(tr("下载导入模板…"), self.template)
        m.exec(self.export_btn.mapToGlobal(self.export_btn.rect().bottomLeft()))

    def export(self, names, dst=None):
        if self.dirty and not self.save():
            return
        if dst is None:
            stem = names[0] if len(names) == 1 else tr("词库")
            dst = QFileDialog.getSaveFileName(self, tr("导出词库（含名称明文）"), str(Path.home() / ("%s_含名称勿外传.xlsx" % stem)),
                                              "Excel (*.xlsx);;CSV (*.csv)")[0]
            if not dst:
                return
        try:
            n = L.export(dst, names)
        except (OSError, L.Error) as e:
            return self.tip.setText(tr("导出失败：%s") % e)
        toast(self, tr("已导出 %d 条到 %s。文件里是名称明文，请妥善保管") % (n, Path(dst).name), ms=6000)
        return n

    def template(self, dst=None):
        if dst is None:
            dst = QFileDialog.getSaveFileName(self, tr("导入模板"), str(Path.home() / "词库导入模板.xlsx"),
                                              "Excel (*.xlsx);;CSV (*.csv)")[0]
            if not dst:
                return
        L.template(dst)
        toast(self, tr("已保存模板：%s") % Path(dst).name)




class GroupDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("新建分组"))
        self.setMinimumWidth(420)
        self.name = QLineEdit()
        self.name.setPlaceholderText(tr("例如：本所常用客户、某集团关联方"))
        self.kind = QComboBox()
        self.kind.addItems([tr("替换：出现就换成占位符"), tr("保留：自动识别到时不替换（公开机构）")])
        form = QFormLayout()
        form.addRow(tr("名称"), self.name)
        form.addRow(tr("用途"), self.kind)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.addLayout(form)
        self.tip = label("", "error")
        lay.addWidget(self.tip)
        ok = button(tr("新建"), self.go, "primary")
        ok.setDefault(True)
        lay.addLayout(hbox(button(tr("取消"), self.reject), ok, stretch_at=0))

    def type(self):
        return "mask" if self.kind.currentIndex() == 0 else "keep"

    def go(self):
        try:
            L.check_name(self.name.text())
        except L.Error as e:
            return self.tip.setText(str(e))
        self.accept()


class ImportDialog(QDialog):
    """先预览：识别多少条、新增几条、合并几条、跳过哪些行，再导入。"""
    NEW = "__new__"

    def __init__(self, path, current, parent=None):
        super().__init__(parent)
        self.path, self.error, self.landed, self.done_text = Path(path), "", current, ""
        self.setWindowTitle(tr("导入词库 · %s") % self.path.name)
        self.resize(760, 560)
        try:
            self.table_raw = L.read_table(self.path)
        except (OSError, L.Error, UnicodeDecodeError) as e:
            self.error = tr("读不了这个文件：%s") % e
            return
        except Exception as e:                       # 损坏的 xlsx 等
            self.error = tr("读不了这个文件（%s）") % type(e).__name__
            return
        self.kind = kind_box()
        self.kind.currentIndexChanged.connect(self.refresh)
        self.target = QComboBox()
        for g in L.groups():
            if not g.builtin:
                self.target.addItem(g.name, g.name)
        self.target.addItem(tr("新建分组：%s") % self.path.stem, self.NEW)
        i = self.target.findData(current)
        self.target.setCurrentIndex(i if i >= 0 else 0)
        self.target.currentIndexChanged.connect(self.refresh)
        self.type = QComboBox()
        self.type.addItems([tr("替换"), tr("保留，不替换")])
        form = QFormLayout()
        form.addRow(tr("没写类型的行按"), self.kind)
        self.target_label = label(tr("导入到"), wrap=False)
        form.addRow(self.target_label, self.target)
        form.addRow(tr("新分组用途"), self.type)
        self.form = form
        self.summary = label("", "")
        self.skipped = label("", "muted")
        self.preview = QTableWidget(0, 4)
        self.preview.setHorizontalHeaderLabels([tr("分组"), tr("类型"), tr("全称"), tr("简称")])
        self.preview.horizontalHeader().setStretchLastSection(True)
        self.preview.setColumnWidth(2, 280)
        self.preview.verticalHeader().setVisible(False)
        self.preview.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.ok = button(tr("导入"), self.go, "primary", "check")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(10)
        lay.addWidget(label(tr("支持：带表头的 Excel/CSV（列名：分组、类型、全称、简称1…），或者每行“类型,全称,简称…”，"
                            "或者每行一个名称。同一全称的简称会合并，不会重复。"), "muted"))
        lay.addLayout(form)
        lay.addWidget(self.summary)
        lay.addWidget(self.preview, 1)
        lay.addWidget(self.skipped)
        lay.addLayout(hbox(button(tr("取消"), self.reject), self.ok, stretch_at=0))
        self.refresh()

    def target_name(self):
        d = self.target.currentData()
        return self.path.stem if d == self.NEW else d

    def refresh(self, *_):
        self.rows, self.bad = L.parse_import(self.table_raw, self.kind.currentData())
        grouped = any(g for g, *_ in self.rows)
        self.form.setRowVisible(self.type, self.target.currentData() == self.NEW or grouped)
        target = self.target_name()
        plan, _ = L.plan_import(self.rows, target)
        self.preview.setRowCount(0)
        for g, k, f, al in self.rows[:300]:
            i = self.preview.rowCount()
            self.preview.insertRow(i)
            for c, t in enumerate((g or target, k, f, "，".join(al))):
                self.preview.setItem(i, c, QTableWidgetItem(t))
        parts = [tr("“%s”：新增 %d 条，补充简称 %d 条，已有 %d 条") % (g, *n) for g, n in plan.items()]
        self.summary.setText(tr("识别出 %d 条。%s") % (len(self.rows), "；".join(parts)) if self.rows else tr("没有识别出名称。"))
        self.skipped.setText((tr("跳过 %d 行：") % len(self.bad) + "；".join(tr("第 %d 行 %s") % x for x in self.bad[:8])
                              + ("…" if len(self.bad) > 8 else "")) if self.bad else "")
        self.ok.setEnabled(bool(self.rows))
        self.ok.setText(tr("导入 %d 条") % len(self.rows))

    def go(self):
        try:
            plan = L.do_import(self.rows, self.target_name(), "mask" if self.type.currentIndex() == 0 else "keep")
        except (OSError, L.Error) as e:
            self.summary.setText(tr("导入失败：%s") % e)
            return
        self.landed = next(iter(plan), self.target_name())
        self.done_text = tr("已导入：") + "；".join(tr("“%s” 新增 %d 条") % (g, n[0]) for g, n in plan.items())
        self.accept()
