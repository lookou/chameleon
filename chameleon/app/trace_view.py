"""项目里的“记录与追溯”：替换清单（每个占位符的来龙去脉）和操作记录（谁、什么时候、对哪份文件做了什么）。"""
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout,
                               QMenu, QPushButton, QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout,
                               QWidget)

from chameleon import records as RC
from chameleon.i18n import kind, tr

from . import theme
from .widgets import SearchField, button, card, hbox, label, toast


def table(headers, widths):
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().setVisible(False)
    t.verticalHeader().setDefaultSectionSize(34)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setSelectionMode(QAbstractItemView.SingleSelection)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setShowGrid(False)
    t.setAlternatingRowColors(True)
    t.setWordWrap(False)
    h = t.horizontalHeader()
    h.setStretchLastSection(True)
    for i, w in enumerate(widths):
        if w:
            t.setColumnWidth(i, w)
    return t


class TracePage(QWidget):
    """w：项目窗口。goto(fid, token) 跳回第 ① 步对应文件。"""
    goto = Signal(str, str)

    def __init__(self, w):
        super().__init__()
        self.w = w
        self.reg, self.log = [], []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        seg = QFrame(objectName="segment")
        sl = QHBoxLayout(seg)
        sl.setContentsMargins(2, 2, 2, 2)
        sl.setSpacing(0)
        self.views = QButtonGroup(self)
        self.view_btns = []
        for i, t in enumerate((tr("替换清单"), tr("操作记录"))):
            b = QPushButton(t, objectName="seg")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            self.views.addButton(b, i)
            self.view_btns.append(b)
            sl.addWidget(b)
        self.view_btns[0].setChecked(True)
        self.views.idClicked.connect(self.show_view)
        self.export_btn = button(tr("导出"), self.export_menu, "", "download")
        self.hint = label("", "muted", wrap=False)
        lay.addLayout(hbox(label(tr("记录与追溯"), "h2", wrap=False), seg, self.hint, self.export_btn, stretch_at=2))

        # ---- 替换清单 ----
        self.search = SearchField(tr("搜索原文或占位符，例如“华澄”或“公司0003”"))
        self.search.textChanged.connect(self.fill_reg)
        self.kind = QComboBox()
        self.origin = QComboBox()
        self.state = QComboBox()
        self.state.addItems([tr("全部"), tr("已外发"), tr("未外发"), tr("当前文件里没有")])
        for c in (self.kind, self.origin, self.state):
            c.currentIndexChanged.connect(self.fill_reg)
        self.hide_orig = QCheckBox(tr("隐藏原文"))
        self.hide_orig.setToolTip(tr("共享屏幕或旁边有人时勾选"))
        self.hide_orig.toggled.connect(self.fill_reg)
        self.rt = table([tr("占位符"), tr("原文"), tr("类型"), tr("来源"), tr("所在文件"), tr("外发"), tr("还原次数")], (120, 300, 56, 190, 260, 110))
        self.rt.itemSelectionChanged.connect(self.reg_detail)
        self.rt.itemDoubleClicked.connect(lambda *_: self.open_token())
        self.r_detail = label("", "muted")
        self.r_go = button(tr("在复核里查看"), self.open_token, "ghost", "eye")
        self.r_go.setEnabled(False)
        self.r_count = label("", "count", wrap=False)
        self.r_detail.setWordWrap(False)
        top = hbox(self.search, self.kind, self.origin, self.state, self.hide_orig)
        top.setStretch(0, 1)
        bottom = hbox(self.r_count, self.r_detail, self.r_go)
        bottom.setStretch(1, 1)
        reg, rl = card(top, self.rt, bottom, margins=14)
        rl.setStretchFactor(self.rt, 1)

        # ---- 操作记录 ----
        self.fsel = QComboBox()
        self.cat = QComboBox()
        for c in ["全部操作", "处理", "复核", "放行", "外发", "还原", "词库", "打开", "导出", "涉密停止"]:
            self.cat.addItem(tr(c), c)                 # 存的是记录里的类别（数据），显示译名
        for c in (self.fsel, self.cat):
            c.currentIndexChanged.connect(self.fill_log)
        self.lt = table([tr("时间"), tr("操作人"), tr("操作"), tr("涉及文件"), tr("说明")], (150, 80, 150, 190))
        self.lt.itemSelectionChanged.connect(self.log_detail)
        self.lt.itemDoubleClicked.connect(lambda *_: self.open_logfile())
        self.l_detail = label("", "muted")
        self.l_detail.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.l_go = button(tr("查看这份文件"), self.open_logfile, "ghost", "eye")
        self.l_go.setEnabled(False)
        self.l_count = label("", "count", wrap=False)
        self.fsel.setMinimumWidth(260)
        bottom = hbox(self.l_count, self.l_detail, self.l_go)
        bottom.setStretch(1, 1)
        logc, ll = card(hbox(label(tr("文件"), wrap=False), self.fsel, label(tr("操作"), wrap=False), self.cat, stretch_at=4),
                        self.lt, bottom, margins=14)
        ll.setStretchFactor(self.lt, 1)

        self.stack = QStackedWidget()
        self.stack.addWidget(reg)
        self.stack.addWidget(logc)
        lay.addWidget(self.stack, 1)
        lay.addWidget(label(tr("操作记录只有编号、数量和内容指纹，没有原文，可以直接放进底稿。替换清单含原文，导出的文件名带“含原文勿外传”。"),
                            "faint"))
        self.show_view(0)

    # ---- 数据 ----
    def names(self):
        """{文件编号: 原文件名}，只在本机界面显示。"""
        return {fid: Path(rel).name for fid, rel in self.w.v.files.items()}

    def refresh(self):
        self.reg = RC.register(self.w.p, self.w.v)
        self.log = RC.timeline(self.w.p)
        for box, values, first, show in (
                (self.kind, sorted({r["kind"] for r in self.reg}, key=lambda k: RC.token_sort("【%s0】" % k)), tr("全部类型"), kind),
                (self.origin, sorted({r["origin"] for r in self.reg}, key=RC.origin_text), tr("全部来源"), RC.origin_text)):
            cur = box.currentData()
            box.blockSignals(True)
            box.clear()
            box.addItem(first, None)
            for v in values:
                box.addItem(show(v), v)                # 显示译名，存原值
            box.setCurrentIndex(max(0, box.findData(cur)) if cur in values else 0)
            box.blockSignals(False)
        cur = self.fsel.currentData()
        self.fsel.blockSignals(True)
        self.fsel.clear()
        self.fsel.addItem(tr("全部文件"), "")
        for fid, name in sorted(self.names().items()):
            self.fsel.addItem("%s　%s" % (fid, name), fid)
        i = self.fsel.findData(cur)
        self.fsel.setCurrentIndex(max(0, i))
        self.fsel.blockSignals(False)
        self.view_btns[0].setText(tr("替换清单 %d") % len(self.reg))
        self.view_btns[1].setText(tr("操作记录 %d") % len(self.log))
        self.fill_reg()
        self.fill_log()

    def show_view(self, i):
        self.view_btns[i].setChecked(True)
        self.stack.setCurrentIndex(i)
        self.hint.setText(tr("每个占位符：从哪来、在哪些文件、哪次发给了 AI、还原过几次") if i == 0
                          else tr("谁、什么时候、对哪份文件做了什么；新的在上面"))

    def find(self, token):
        """从别处跳过来：只看这个占位符。"""
        self.show_view(0)
        for c in (self.kind, self.origin, self.state):
            c.setCurrentIndex(0)
        self.search.setText(token)
        if self.rt.rowCount():
            self.rt.selectRow(0)

    # ---- 替换清单 ----
    def visible_reg(self):
        q = self.search.text().strip().lower().strip("【】[]")
        k, o, s = self.kind.currentData(), self.origin.currentData(), self.state.currentIndex()
        out = []
        for r in self.reg:
            if q and q not in r["token"].lower() and q not in r["original"].lower():
                continue
            if self.kind.currentIndex() > 0 and r["kind"] != k:
                continue
            if self.origin.currentIndex() > 0 and r["origin"] != o:
                continue
            if (s == 1 and not r["batches"]) or (s == 2 and r["batches"]) or (s == 3 and r["files"]):
                continue
            out.append(r)
        return out

    def fill_reg(self, *_):
        rows = self.visible_reg()
        hide = self.hide_orig.isChecked()
        self.rt.setRowCount(0)
        self.rt.setRowCount(len(rows))
        for i, r in enumerate(rows):
            vals = (r["token"], "•" * min(8, len(r["original"])) if hide else r["original"].replace("\n", " "), kind(r["kind"]),
                    RC.origin_text(r["origin"]), RC.files_text(r["files"]), RC.batches_text(r["batches"]),
                    str(r["restored"]) if r["restored"] else "")
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if c == 0:
                    it.setData(Qt.UserRole, r["token"])
                    it.setBackground(QBrush(QColor(theme.entity(r["kind"]))))
                if c == 3 and not r["origin"]:
                    it.setForeground(QBrush(QColor(theme.c("text3"))))
                if c == 4 and not r["files"]:
                    it.setForeground(QBrush(QColor(theme.c("text3"))))
                if c == 5:
                    it.setForeground(QBrush(QColor(theme.c("success_text" if r["batches"] else "text3"))))
                if c == 4 and r["files"]:
                    names = self.names()
                    it.setToolTip("\n".join("%s　%s　×%d" % (f, names.get(f, ""), n) for f, n in sorted(r["files"].items())))
                self.rt.setItem(i, c, it)
        self.r_count.setText(tr("%d / %d 个") % (len(rows), len(self.reg)))
        self.reg_detail()

    def current_reg(self):
        rows = self.rt.selectionModel().selectedRows() if self.rt.selectionModel() else []
        if not rows:
            return None
        t = self.rt.item(rows[0].row(), 0).data(Qt.UserRole)
        return next((r for r in self.reg if r["token"] == t), None)

    def reg_detail(self):
        r = self.current_reg()
        self.r_go.setEnabled(bool(r and r["files"]))
        if not r:
            self.r_detail.setText(tr("选中一行看详情；双击跳到复核页对应位置"))
            return
        names = self.names()
        where = "、".join("%s（%s）×%d" % (f, names.get(f, ""), n) for f, n in sorted(r["files"].items())) or tr("当前文件里没有")
        self.r_detail.setText(tr("%s　来源：%s　·　在 %s　·　%s%s") % (
            r["token"], RC.origin_text(r["origin"]), where, RC.batches_text(r["batches"]),
            tr("　·　还原过 %d 次") % r["restored"] if r["restored"] else ""))

    def open_token(self):
        r = self.current_reg()
        if r and r["files"]:
            self.goto.emit(sorted(r["files"])[0], r["token"])

    # ---- 操作记录 ----
    def visible_log(self):
        fid, cat = self.fsel.currentData(), self.cat.currentData()
        return [x for x in self.log if (not fid or fid in x[4]) and (self.cat.currentIndex() == 0 or x[2] == cat)]

    def fill_log(self, *_):
        rows = self.visible_log()
        self.lt.setRowCount(0)
        self.lt.setRowCount(len(rows))
        tone = {"放行": "success_text", "外发": "primary_text", "还原": "warning_text", "涉密停止": "danger_text"}
        for i, (t, who, cat, op, files, detail) in enumerate(rows):
            for c, v in enumerate((t, who, op, "、".join(files[:6]) + (tr(" 等 %d 份") % len(files) if len(files) > 6 else ""), detail)):
                it = QTableWidgetItem(v)
                if c == 2 and cat in tone:
                    it.setForeground(QBrush(QColor(theme.c(tone[cat]))))
                if c == 4:
                    it.setToolTip(detail)
                if c == 0:
                    it.setData(Qt.UserRole, i)
                self.lt.setItem(i, c, it)
        self.l_count.setText(tr("%d / %d 条") % (len(rows), len(self.log)))
        self.shown_log = rows
        self.log_detail()

    def current_log(self):
        rows = self.lt.selectionModel().selectedRows() if self.lt.selectionModel() else []
        return self.shown_log[rows[0].row()] if rows else None

    def log_detail(self):
        x = self.current_log()
        fid = self.fsel.currentData()
        self.l_go.setEnabled(bool(x and (x[4] or fid)))
        if not x:
            self.l_detail.setText(tr("选中一行看详情；在上面选一份文件，就只看这份文件的全部经过"))
            return
        names = self.names()
        self.l_detail.setText("%s　%s　%s\n%s%s" % (x[0], x[1], x[3], x[5],
                                                  (tr("\n涉及：") + "、".join("%s（%s）" % (f, names.get(f, "")) for f in x[4])) if x[4] else ""))

    def open_logfile(self):
        x = self.current_log()
        fid = self.fsel.currentData() or (x[4][0] if x and x[4] else "")
        if fid:
            self.goto.emit(fid, "")

    # ---- 导出 ----
    def export_menu(self):
        m = QMenu(self)
        m.addAction(tr("导出操作记录（不含原文，可放底稿）…"), self.export_log)
        a = m.addAction(tr("导出替换清单（含原文）…"), self.export_reg)
        a.setEnabled(not self.w.p.quick)
        m.exec(self.export_btn.mapToGlobal(self.export_btn.rect().bottomLeft()))

    def export_log(self, dst=None):
        if dst is None:
            dst = QFileDialog.getSaveFileName(self, tr("导出操作记录"), str(self.w.p.root / ("操作记录_%s.xlsx" % self.w.p.root.name)),
                                              "Excel (*.xlsx);;CSV (*.csv)")[0]
            if not dst:
                return
        n = RC.export_log(self.w.p, dst)
        toast(self, tr("已导出 %d 条操作记录") % n)
        return dst

    def export_reg(self, dst=None):
        if dst is None:
            dst = QFileDialog.getSaveFileName(self, tr("导出替换清单（含原文）"),
                                              str(self.w.p.root / ("替换清单_含原文勿外传_%s.xlsx" % self.w.p.root.name)),
                                              "Excel (*.xlsx);;CSV (*.csv)")[0]
            if not dst:
                return
        n = RC.export_register(self.w.p, self.w.v, dst)
        self.w.p.log("register_export", by=self.w.who, n=n)
        toast(self, tr("已导出 %d 个占位符。文件含原文，不要发给 AI") % n, ms=5000)
        return dst
