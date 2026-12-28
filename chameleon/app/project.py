"""项目窗口：① 复核 ② 交给 AI ③ 还原。原文只在本机内存里显示，拖入的文件不复制。"""
import datetime
import hashlib
import os
import re
import secrets
import traceback
from pathlib import Path

from PySide6.QtCore import (QPoint, QSize, Qt, QThread, QTimer, QUrl, Signal)
from PySide6.QtGui import (QColor, QDesktopServices, QFont, QKeySequence, QShortcut, QTextCharFormat, QTextCursor)
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QButtonGroup, QCheckBox, QComboBox, QFileDialog,
                               QFrame, QHBoxLayout, QListWidget, QListWidgetItem, QMainWindow,
                               QMenu, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QSplitter, QStackedWidget,
                               QTextBrowser, QTextEdit, QToolButton, QVBoxLayout,
                               QWidget)

from chameleon import engine as E
from chameleon import lexicon as L
from chameleon import methods as M
from chameleon import ocr as O
from chameleon import restore as R
from chameleon import sheets as S
from chameleon import tuomin as T
from chameleon.i18n import kind as kind_name, tr

from . import advice, icons, keychain, theme
from .masktree import MaskTree, Row
from .start import ReleaseGate, StartCard
from .widgets import (Banner, ClickLabel, Grid, GridView, Pane, Tokens, button, card, chip, hbox, label, titled,
                       toast)
from .trace_view import TracePage
from .layout_view import LayoutView, doc_html
from .review import (STATE_CHIP, FileRow, Inspector, SelPane, TermPopover, category, find_spans, focus_selection,
                     mark_pane, mask_spans, method_actions, warn_selections, word_spans)

P_TOKEN = (tr("文中【公司0001】【人员0002】【金额0003】这类带方括号和编号的内容是脱敏占位符。"
          "请在回答里原样保留它们（括号和编号都不要改），不要翻译、改写、合并，也不要自己编新的编号。"))
P_AMOUNT = (tr("【金额…】代表真实金额，你看不到数值，不要猜测或自己算出结果。需要计算时，把算式写在 {{= }} 里，"
             "例如：毛利率为 {{= (【金额0003】-【金额0007】)/【金额0003】*100 }}%；"
             "算式里只用占位符、数字、+ - * / 和括号。还原时软件会代入真实金额算出结果。"
             "如果交回 Excel，请直接写引用单元格的公式（例如 =C5-C9）。"))
PROMPT = P_TOKEN + "\n" + P_AMOUNT


def prompt_for(v):
    """给 AI 的说明，按所选脱敏方式写。"""
    amount = M.used(v, "金额")
    every = set().union(*(M.used(v, k) for g in M.GROUPS for k in g))
    out = [P_TOKEN] + ([P_AMOUNT] if M.TOKEN in amount else [])
    if M.APPROX in amount:
        out.append(tr("“约53,000”“不足10”这类金额只是大概数，只能用来判断规模，不要用来做精确计算或核对加总。"))
    if every & {M.PARTIAL, M.HIDE}:
        out.append(tr("带 * 号的内容，以及【公司】【人员】这类没有编号的内容，已经隐藏，不要猜测原文；写法相同的不一定是同一个。"))
    return "\n".join(out)


STATE = {"wait": ("●", tr("待复核"), "warning_text"), "done": ("✓", tr("已放行"), "success_text"),
         "blocked": ("!", tr("无法处理"), "danger_text"), "residual": ("!", tr("有残留，已拦截"), "danger_text"), "new": ("…", tr("处理中"), "text3"),
         "todo": ("○", tr("等待开始"), "text3"), "stopped": ("!", tr("已停止"), "danger_text")}


class Worker(QThread):
    progress = Signal(int, int)
    ok = Signal(object, object)
    failed = Signal(str, int)

    def __init__(self, **kw):
        super().__init__()
        self.kw = kw

    def run(self):
        try:
            self.ok.emit(*T.run_project(progress=self.progress.emit, **self.kw))
        except T.Stop as e:
            self.failed.emit(str(e), e.code)
        except Exception as e:
            if os.environ.get("TUOMIN_DEBUG"):
                traceback.print_exc()
            from chameleon import errors
            self.failed.emit(tr("旧结果已作废。") + errors.friendly(e), 1)


BIG_TEXT = 60000          # 超过这么多字的脱敏结果，版面视图下不预先填文字视图


class OcrWorker(QThread):
    """扫描页文字识别（组件在单独进程里跑）。"""
    progress = Signal(int, int)
    done = Signal(object, int)
    failed = Signal(str)

    def __init__(self, tasks):
        super().__init__()
        self.tasks, self.stop = tasks, False

    def run(self):
        try:
            self.done.emit(*O.run(self.tasks, self.progress.emit, lambda: self.stop))
        except O.Error as e:
            self.failed.emit(str(e))
        except Exception as e:
            from chameleon import errors
            self.failed.emit(errors.friendly(e))


class Window(QMainWindow):
    closed = Signal()

    def __init__(self, p, pw, who, v, ready=True):
        """pw 为 None：还没设密码（第一次放行时再问，可以不设）。ready 为 False：等用户确认不含涉密后才开始处理。"""
        super().__init__()
        self.p, self.pw, self.who, self.v = p, pw, who, v
        self.ready, self.no_entity, self.entity_later, self.gate_release = ready, False, False, False
        self.stopped = False                   # 上次处理出错停下了（看上方红色提示）
        self.files, self.results, self.cache, self.worker, self.pending = [], {}, {}, None, False
        self.ocr_cache, self.ocr_worker = O.load_cache(p, pw), None
        self.setWindowTitle(tr("脱敏与还原 · %s") % (tr("快速处理") if p.quick else p.root.name))
        self.resize(1320, 840)
        self.setAcceptDrops(True)
        src = p.source()

        # ---- 顶栏：返回、项目名、三个步骤 ----
        self.banner = label("", "banner")
        self.banner.hide()
        self.note = label(tr("快速处理：没有完整词库，更容易漏掉公司简称和人名，请逐行核对。映射表只在内存，关闭窗口后不能还原。"
                          "不同单位的文件请分开处理。"), "note")
        self.note.setVisible(p.quick)
        self.where = label("", "faint", wrap=False)
        self.where.setText(self.where.fontMetrics().elidedText(
            tr("原件：%s") % (src or tr("拖入的文件")), Qt.ElideMiddle, 560))
        self.where.setToolTip(str(src or ""))
        self.where.setMinimumWidth(60)         # 窗口窄或放大时可以截短，不撑宽窗口
        name = label(tr("快速处理") if p.quick else p.root.name, "h3", wrap=False)
        self.steps = QButtonGroup(self)
        self.step_btns = []
        segment = QFrame(objectName="segment")
        steps_row = QHBoxLayout(segment)
        steps_row.setContentsMargins(3, 3, 3, 3)
        steps_row.setSpacing(2)
        for i, t in enumerate((tr("① 复核脱敏结果"), tr("② 交给 AI"), tr("③ 还原 AI 回答"))):
            b = QPushButton(t, objectName="step")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            self.steps.addButton(b, i)
            self.step_btns.append(b)
            steps_row.addWidget(b)
        self.step_btns[0].setChecked(True)
        bar = QFrame(objectName="topbar")
        tl = QHBoxLayout(bar)
        tl.setContentsMargins(10, 6, 12, 6)
        tl.setSpacing(8)
        tl.addWidget(button(tr("项目"), self.close, "ghost", "back"))
        tl.addWidget(name)
        tl.addWidget(self.where, 1)
        tl.addWidget(segment)
        # 放大缩小：⌘+ / ⌘− / ⌘0
        zoom = QFrame(objectName="segment")
        zl = QHBoxLayout(zoom)
        zl.setContentsMargins(2, 2, 2, 2)
        zl.setSpacing(0)
        self.zoom_label = QPushButton(objectName="seg")
        self.zoom_label.setToolTip(tr("恢复 100%"))
        self.zoom_label.clicked.connect(lambda: self.set_zoom(1.0))
        for text, d, tip in (("−", -1, tr("缩小")), (None, 0, ""), ("＋", 1, tr("放大"))):
            if text is None:
                zl.addWidget(self.zoom_label)
                continue
            b = QPushButton(text, objectName="seg")
            b.setFixedWidth(28)
            b.setToolTip(tip)
            b.clicked.connect(lambda *_, d=d: self.zoom_step(d))
            zl.addWidget(b)
        tl.addWidget(zoom)
        for key, d in (("Ctrl+=", 1), ("Ctrl++", 1), ("Ctrl+-", -1), ("Ctrl+0", 0)):
            QShortcut(QKeySequence(key), self, lambda d=d: self.zoom_step(d) if d else self.set_zoom(1.0))
        self.zoom_label.setText("%d%%" % round(theme.zoom * 100))
        self.trace_btn = button(tr("记录与追溯"), lambda: self.tabs.setCurrentIndex(3), "ghost", "list")
        self.trace_btn.setToolTip(tr("替换清单：每个占位符从哪来、在哪些文件、哪次外发\n操作记录：谁、什么时候、对哪份文件做了什么"))
        tl.addWidget(self.trace_btn)
        for i, b in enumerate(self.step_btns + [self.trace_btn]):      # ⌘1-4 / Ctrl+1-4 切换步骤
            k = QKeySequence("Ctrl+%d" % (i + 1))
            sc = QShortcut(k, self, b.click)
            sc.setContext(Qt.WindowShortcut)
            b.setToolTip(((b.toolTip() + "\n") if b.toolTip() else "") + tr("快捷键 ") + k.toString(QKeySequence.NativeText))

        # ---- 第 1 步：左侧文件列表 ----
        self.drop = ClickLabel(tr("＋ 添加文件　拖进来或点这里"), "dropSlim")
        self.drop.setToolTip(tr("PDF、Word（docx）、Excel（xlsx、xlsm、xls）、CSV，或整个文件夹"))
        self.drop.clicked.connect(self.choose)
        self.remove_btn = button(tr("移出"), self.remove_current, "ghostSmall", "trash")
        self.scan_btn = button(tr("重新扫描"), self.scan, "ghostSmall", "refresh")
        self.scan_btn.setToolTip(tr("原件文件夹里新增或修改了文件时点这里"))
        self.scan_btn.setVisible(bool(src))
        self.okall_btn = button(tr("批量放行…"), lambda: self.release_many(), "ghostSmall", "check")
        self.okall_btn.setToolTip(tr("一次放行所有可以放行的文件（不重要的内容不用一份份点）"))
        self.filter = "all"
        self.filters = QButtonGroup(self)
        self.filter_btns = {}
        fseg = QFrame(objectName="segment")
        fl = QHBoxLayout(fseg)
        fl.setContentsMargins(2, 2, 2, 2)
        fl.setSpacing(0)
        for key in ("all", "wait", "issue", "done"):
            b = QPushButton(objectName="seg")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda *_, k=key: self.set_filter(k))
            self.filters.addButton(b)
            self.filter_btns[key] = b
            fl.addWidget(b, 1)
        self.filter_btns["all"].setChecked(True)
        self.list = QListWidget(objectName="files")
        self.list.currentItemChanged.connect(lambda *_: self.show_current())
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.done_bar = QProgressBar()
        self.done_bar.setTextVisible(False)
        self.bar = QProgressBar(objectName="busy")
        self.bar.setTextVisible(False)
        self.busy = label(tr("正在处理…"), "muted")
        self.ocr_stop = button(tr("取消识别"), self.cancel_ocr, "ghost")
        self.bar.hide()
        self.busy.hide()
        self.ocr_stop.hide()
        self.count = label("", "faint", wrap=False)
        self.files_title = label(tr("文件"), "h3")
        self.list_empty = label(tr("没有符合条件的文件"), "faint")
        self.list_empty.setAlignment(Qt.AlignCenter)
        self.list_empty.hide()
        self.decide_title = label(tr("要你决定"), "h3")
        left, ll = card(self.decide_title, hbox(self.files_title, self.count, stretch_at=1), self.done_bar, fseg,
                        hbox(self.busy, self.ocr_stop, stretch_at=1), self.bar, self.list,
                        self.list_empty, self.drop, hbox(self.scan_btn, self.remove_btn, self.okall_btn, stretch_at=2),
                        margins=10, spacing=6)
        ll.setStretch(ll.indexOf(self.list), 1)
        left.setMinimumWidth(240)
        self.left_lay = ll
        self.where_tok = {}

        # ---- 第 1 步：中间对照 ----
        self.fname = label("", "h2", wrap=False)
        self.state_chip = chip("", "neutral")
        self.meta = label("", "muted", wrap=False)
        self.meta.setMinimumWidth(10)           # 窗口窄时先让“文件0002 · 2 页”让位，右边的列表不被挤坏
        self.guide = label("", "footnote")     # 这一份文件现在该做什么（给不熟悉电脑的人看），在底栏
        self.guide.hide()
        self.gate = ReleaseGate()               # 第一次放行前缺什么问什么（不弹窗）
        self.gate.done.connect(self.gate_done)
        self.gate.cancel.connect(lambda: (self.gate.hide(), self.buttons(), self.fill_entity_banner()))
        self.b_entity = Banner("info", tr("哪家是被审计单位？"), "", tr("选择…"), self.ask_entity, below=True)
        self.b_entity.add_action(button(tr("以后再说"), self.entity_dismiss, "ghost"))
        self.b_entity.hide()
        # 每条警告都写清楚下一步：标题 + 原因 + 编号步骤（advice.py），并给“打开原件”（只用系统默认程序打开看，不改原件）
        self.b_stop = Banner("danger", tr("这份文件没有输出"), "", tr("打开这份原件"), self.open_original, below=True)
        self.b_wm = Banner("warning", *advice.watermark(), tr("打开这份原件"), self.open_original, below=True)
        self.wm_btn = button(tr("已看原件，不涉密"), self.check_wm, "primary")
        self.b_wm.add_action(self.wm_btn)
        self.b_ocr = Banner("info", tr("扫描件，需要文字识别"), "", tr("识别这份"), lambda: self.run_ocr([self.current()]))
        self.ocr_btn = self.b_ocr.action
        self.ocr_all_btn = button(tr("识别全部扫描件"), lambda: self.run_ocr(self.files), "ghost")
        self.b_ocr.layout().addWidget(self.ocr_all_btn, 0, Qt.AlignVCenter)
        self.b_stop.hide()
        self.b_wm.hide()
        self.b_ocr.hide()
        self.orig, self.mask = SelPane(), SelPane()
        self.hints = {}
        for pane in (self.orig, self.mask):
            pane.customContextMenuRequested.connect(lambda pos, w=pane: self.menu(w, pos))
            pane.selected.connect(lambda w=pane: self.show_hint(w))
            pane.tapped.connect(lambda pos, w=pane: self.tap(w, pos))
            pane.selectionChanged.connect(lambda w=pane: w.textCursor().hasSelection() or self.hints[w].hide())
            h = QPushButton(tr("＋ 遮住"), pane.viewport(), objectName="hint")
            h.setToolTip(tr("加入项目词库：所有文件里都遮住"))
            h.setCursor(Qt.PointingHandCursor)
            h.clicked.connect(lambda *_, w=pane: self.add_term(w))
            h.hide()
            self.hints[pane] = h
            pane.verticalScrollBar().valueChanged.connect(lambda *_, x=h: x.hide())
        self.hl = Tokens(self.mask.document())
        a, b = self.orig.verticalScrollBar(), self.mask.verticalScrollBar()
        self.syncing = False
        a.valueChanged.connect(lambda *_: self.sync(a, b))
        b.valueChanged.connect(lambda *_: self.sync(b, a))
        sp = QSplitter()
        sp.setHandleWidth(10)
        sp.addWidget(titled(tr("原文　只在本机，已去水印"), self.orig))
        sp.addWidget(titled(tr("脱敏结果　将交给 AI"), self.mask))
        self.gorig, self.gmask = GridView(), GridView()
        for x, y in ((self.gorig, self.gmask), (self.gmask, self.gorig)):
            x.verticalScrollBar().valueChanged.connect(y.verticalScrollBar().setValue)
            x.horizontalScrollBar().valueChanged.connect(y.horizontalScrollBar().setValue)
            x.customContextMenuRequested.connect(lambda pos, w=x: self.grid_menu(w, pos))
        self.sheet = QComboBox()
        self.sheet.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.sheet.setMinimumWidth(160)
        self.sheet.currentIndexChanged.connect(lambda *_: self.show_sheet())
        gs = QSplitter()
        gs.setHandleWidth(10)
        gs.addWidget(titled(tr("原表　只在本机"), self.gorig))
        gs.addWidget(titled(tr("脱敏结果　将交给 AI"), self.gmask))
        gp = QWidget()
        gl = QVBoxLayout(gp)
        gl.setContentsMargins(0, 0, 0, 0)
        gl.addLayout(hbox(label(tr("工作表"), "paneTitle", wrap=False), self.sheet, stretch_at=2))
        gl.addWidget(gs, 1)
        self.stack = QStackedWidget()
        self.stack.addWidget(sp)
        self.stack.addWidget(gp)
        self.startcard = StartCard()           # 还没开始处理：放原件、确认、开始
        self.startcard.start.connect(self.confirm_start)
        self.startcard.pick_dir.connect(self.choose_dir)
        self.startcard.pick_files.connect(self.choose)
        self.stack.addWidget(self.startcard)
        self.layout_view = LayoutView()
        self.stack.addWidget(self.layout_view)
        # 版面 / 文字：版面看原件的样子和替换位置；文字是实际交给 AI 的内容，可选中文字加词
        self.view_mode = "layout"
        self.view_seg = QFrame(objectName="segment")
        vl = QHBoxLayout(self.view_seg)
        vl.setContentsMargins(2, 2, 2, 2)
        vl.setSpacing(0)
        self.view_btns = {}
        vg = QButtonGroup(self)
        for key, text, tip in (("layout", tr("版面"), tr("原件的样子：哪里被替换一目了然（扫描件请在这里对照原图）")),
                               ("text", tr("文字"), tr("实际交给 AI 的文字；选中文字可加入词库"))):
            b = QPushButton(text, objectName="seg")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(tip)
            b.clicked.connect(lambda *_, k=key: self.set_view(k))
            vg.addButton(b)
            vl.addWidget(b)
            self.view_btns[key] = b
        self.view_btns["layout"].setChecked(True)
        # 看哪边：AI 版 / 原文 / 左右对照
        self.side = "both"
        self.side_seg = QFrame(objectName="segment")
        sl2 = QHBoxLayout(self.side_seg)
        sl2.setContentsMargins(2, 2, 2, 2)
        sl2.setSpacing(0)
        self.side_btns = {}
        sg = QButtonGroup(self)
        for key, text, tip in (("mask", tr("AI 版"), tr("只看交给 AI 的样子；右键一处可换方式或不遮")),
                               ("orig", tr("原文"), tr("只看原文（只在本机）；选中文字可遮住")),
                               ("both", tr("左右对照"), tr("原文和 AI 版并排，滚动同步"))):
            b = QPushButton(text, objectName="seg")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(tip)
            b.clicked.connect(lambda *_, k=key: self.set_side(k))
            sg.addButton(b)
            sl2.addWidget(b)
            self.side_btns[key] = b
        self.side_btns["both"].setChecked(True)
        self.sides = [sp, gs, self.layout_view.sp, self.layout_view.dp]
        self.term_btn = button(tr("加入词库"), self.add_term, "", "tag")
        self.term_btn.setToolTip(tr("先在左右任一侧选中文字或单元格（快捷键 A）"))
        self.ok_btn = button(tr("复核通过，放行"), self.release_current, "primary", "check")
        self.ok_btn.setToolTip(tr("快捷键 Ctrl+Enter（Mac：Cmd+Enter）"))
        self.copy_btn = button(tr("复制这份"), self.copy_current, "", "copy")
        self.prev_btn = QToolButton(objectName="nav")
        self.next_btn = QToolButton(objectName="nav")
        for x, ic, tip, d in ((self.prev_btn, "back", tr("上一处（K）"), -1), (self.next_btn, "next", tr("下一处（J）"), 1)):
            x.setIcon(icons.icon(ic, theme.c("text2"), 16))
            x.setToolTip(tip)
            x.setCursor(Qt.PointingHandCursor)
            x.clicked.connect(lambda *_, d=d: self.step(d))
        self.pos_label = label("", "faint", wrap=False)
        self.gate.shown.connect(lambda on: self.stack.setVisible(not on))
        right, rl = card(hbox(self.fname, self.state_chip, self.meta, self.view_seg, self.side_seg, stretch_at=3), self.gate,
                         self.b_stop, self.b_wm, self.b_ocr, self.stack, margins=10, spacing=6)
        rl.setStretch(rl.indexOf(self.stack), 1)
        rl.insertStretch(rl.indexOf(self.stack) + 1, 0)      # 预览收起时（第一次放行的卡片）空白放在下面
        self.inspector = Inspector()
        self.info = self.inspector.info
        at = ll.indexOf(self.decide_title) + 1
        ll.insertWidget(at, self.b_entity)
        ll.insertWidget(at + 1, self.inspector.sus)
        self.inspector.jump.connect(self.pick_token)
        self.inspector.trace.connect(self.trace_token)
        t = self.inspector.tree
        t.toggled.connect(self.tick_items)
        t.kind_method.connect(lambda k, m: self.set_methods({x: m for g in M.GROUPS if k in g for x in g}))
        t.context.connect(self.item_menu)
        t.add.connect(lambda k, x: self.save_term(k, x))
        t.import_file.connect(self.import_terms)
        t.export.connect(self.export_terms)
        self.item_todo = {}                    # 刚勾掉、还没生效的；连着勾几项只重新处理一次
        self.item_timer = QTimer(self)
        self.item_timer.setSingleShot(True)
        self.item_timer.setInterval(700)
        self.item_timer.timeout.connect(self.apply_items)
        self.inspector.add_suspect.connect(self.add_suspect)
        self.inspector.ignore_suspect.connect(self.ignore_suspect)
        self.inspector.find_suspect.connect(self.find_suspect)
        self.inspector.ignore_all.connect(self.ignore_all_suspects)
        self.sus_pos = {}
        page1 = QSplitter()
        page1.setHandleWidth(12)
        page1.addWidget(left)
        page1.addWidget(right)
        page1.addWidget(self.inspector)
        page1.setStretchFactor(1, 1)
        page1.setSizes([300, 700, 380])
        page1.setChildrenCollapsible(False)
        for key, fn in (("Ctrl+Return", self.release_current), ("J", lambda: self.step(1)),
                        ("K", lambda: self.step(-1)), ("A", self.add_term)):
            sc = QShortcut(QKeySequence(key), page1, fn)
            sc.setContext(Qt.WidgetWithChildrenShortcut)
        self.order, self.pos, self.ospans, self.after_idle, self.popover = [], -1, {}, None, None
        self.lorder = []

        self.give_sum, self.r_sum = label("", "footnote"), label("", "footnote")      # 底栏的一句话小结
        # ---- 第 2 步：交给 AI（只能交已放行的；每次外发都记批次）。左：交出哪些；中：AI 会收到的；右：怎么交 ----
        self.give_title = label("", "h2")
        self.give_warn = label("", "warnbox")
        self.give_list = QListWidget(objectName="files")
        self.give_list.itemChanged.connect(lambda *_: self.give_count())
        self.sel_label = label("", "muted", wrap=False)
        g1, gl1 = card(self.give_title, self.give_warn,
                       hbox(button(tr("全选"), lambda: self.check_all(True), "ghost"),
                            button(tr("全不选"), lambda: self.check_all(False), "ghost"), stretch_at=2),
                       self.sel_label, self.give_list, margins=12, spacing=8)
        gl1.setStretch(4, 1)
        g1.setMinimumWidth(230)
        self.give_preview = Pane()
        self.give_hl = Tokens(self.give_preview.document())
        self.give_info = label("", "faint", wrap=False)
        g2, gl2 = card(hbox(label(tr("AI 会收到的"), "h2", wrap=False), self.give_info, stretch_at=1),
                       label(tr("和复制、外发包里的一模一样：只有编号和脱敏后的内容，没有原文件名。"), "muted"),
                       self.give_preview, margins=12, spacing=8)
        gl2.setStretch(2, 1)
        self.prompt = QPlainTextEdit(PROMPT)
        self.prompt_auto = PROMPT
        self.prompt.setToolTip(tr("可以改；复制和外发包都用这里的文字"))
        self.prompt.setMinimumHeight(120)
        self.prompt.textChanged.connect(self.fill_preview)
        self.prompt_first = QCheckBox(tr("复制时放在最前面"))
        self.prompt_first.setChecked(True)
        self.prompt_first.toggled.connect(self.fill_preview)
        self.copyall_btn = button(tr("复制，去粘贴给 AI"), self.copy_all, "primary", "copy")
        self.zip_btn = button(tr("导出外发包…"), self.export_pkg, "", "download")
        self.zip_btn.setToolTip(tr("所选文件和给 AI 的说明打成一个 zip，文件名只用编号"))
        self.outdir_btn = button(tr("打开“可给AI”文件夹"), self.open_out, "ghost", "open")
        self.send_list = QListWidget(objectName="files")
        self.to_restore = button(tr("AI 回答了，去还原 →"), lambda: self.step_btns[2].click(), "ghost")
        g3, l3 = card(label(tr("交给 AI"), "h2"),
                      label(tr("发给 AI 时附上这段话：让 AI 原样保留编号，第 ③ 步才能还原。"), "muted"),
                      self.prompt, hbox(self.prompt_first, button(tr("只复制这段话"), self.copy_prompt, "ghost"), stretch_at=1),
                      hbox(self.zip_btn, stretch_at=1), hbox(self.outdir_btn, stretch_at=1),   # 分两行：英文也放得下
                      label(tr("外发记录　只记编号、指纹和时间，不记原文"), "h3"), self.send_list,
                      margins=12, spacing=8)
        l3.setStretch(l3.indexOf(self.send_list), 1)
        g3.setMinimumWidth(300)
        page2 = QSplitter()
        page2.setHandleWidth(12)
        page2.setChildrenCollapsible(False)
        for x in (g1, g2, g3):
            page2.addWidget(x)
        page2.setStretchFactor(1, 1)
        page2.setSizes([290, 740, 380])

        # ---- 第 3 步：还原（同一个映射表）。左：AI 交回的；中：对照；右：还原哪些 ----
        self.rdrop = ClickLabel(tr("拖入 AI 交回的文件\nExcel、Word 或文字文件"), "bigdrop")
        self.rdrop.setAlignment(Qt.AlignCenter)
        self.rdrop.clicked.connect(self.pick_restore)
        self.paste_btn = button(tr("粘贴回答"), self.paste_answer, "primary")
        self.paste_btn.setToolTip(tr("把剪贴板里 AI 的文字回答放进来（也可以直接在中间粘贴）"))
        self.rfile_btn = button(tr("选择文件…"), self.pick_restore, "", "upload")
        self.ai, self.back = QPlainTextEdit(), QPlainTextEdit()
        self.ai.setPlaceholderText(tr("把 AI 的回答粘贴到这里，旁边会马上显示还原结果"))
        self.back.setPlaceholderText(tr("还原结果"))
        self.back.setReadOnly(True)
        self.ai.textChanged.connect(self.restore_typed)
        s2 = QSplitter()
        s2.setHandleWidth(10)
        s2.addWidget(titled(tr("AI 的回答"), self.ai))
        s2.addWidget(titled(tr("还原后　含原文，勿外传；彩色是还原处"), self.back))
        self.rsave_btn = button(tr("保存到“已还原”"), self.save_restore, "primary", "download")
        self.rdir_btn = button(tr("打开“已还原”文件夹"), self.open_restored, "ghost", "open")
        for x in (self.rfile_btn, self.rdir_btn, self.rsave_btn):
            x.setEnabled(not p.quick)          # 快速处理：还原结果不落盘，只能粘贴
        # Word：两边按段落和表格排版；Excel：两边表格；其他：文字
        self.r_docl, self.r_docr = QTextBrowser(), QTextBrowser()
        for x in (self.r_docl, self.r_docr):
            x.setOpenLinks(False)
        self.r_docl.verticalScrollBar().valueChanged.connect(
            lambda v: self.r_docr.verticalScrollBar().setValue(
                round(v * self.r_docr.verticalScrollBar().maximum() / max(1, self.r_docl.verticalScrollBar().maximum()))))
        ds = QSplitter()
        ds.setHandleWidth(10)
        ds.addWidget(titled(tr("AI 的文件"), self.r_docl))
        ds.addWidget(titled(tr("还原后　含原文，勿外传；彩色是还原处"), self.r_docr))
        self.r_gl, self.r_gr = GridView(), GridView()
        for x, y in ((self.r_gl, self.r_gr), (self.r_gr, self.r_gl)):
            x.verticalScrollBar().valueChanged.connect(y.verticalScrollBar().setValue)
            x.horizontalScrollBar().valueChanged.connect(y.horizontalScrollBar().setValue)
        self.r_sheet = QComboBox()
        self.r_sheet.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.r_sheet.setMinimumWidth(160)
        self.r_sheet.currentIndexChanged.connect(lambda *_: self.show_rsheet())
        gs3 = QSplitter()
        gs3.setHandleWidth(10)
        gs3.addWidget(titled(tr("AI 的表格"), self.r_gl))
        gs3.addWidget(titled(tr("还原后　含原文，勿外传"), self.r_gr))
        gp3 = QWidget()
        g3l = QVBoxLayout(gp3)
        g3l.setContentsMargins(0, 0, 0, 0)
        g3l.addLayout(hbox(label(tr("工作表"), "paneTitle", wrap=False), self.r_sheet, stretch_at=2))
        g3l.addWidget(gs3, 1)
        self.rview = QStackedWidget()
        self.rview.addWidget(s2)
        self.rview.addWidget(ds)
        self.rview.addWidget(gp3)
        self.rsides = [s2, ds, gs3]
        self.rside_seg, self.rside_btns = QFrame(objectName="segment"), {}
        rl2 = QHBoxLayout(self.rside_seg)
        rl2.setContentsMargins(2, 2, 2, 2)
        rl2.setSpacing(0)
        rg = QButtonGroup(self)
        for key, text in (("mask", tr("AI 版")), ("orig", tr("还原后")), ("both", tr("左右对照"))):
            b = QPushButton(text, objectName="seg")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda *_, k=key: self.set_rside(k))
            rg.addButton(b)
            rl2.addWidget(b)
            self.rside_btns[key] = b
        self.rside_btns["both"].setChecked(True)
        self.r_title = label(tr("粘贴的回答"), "h2", wrap=False)
        self.r_text_btn = button(tr("改为粘贴文字"), self.restore_text_mode, "ghost")
        self.r_text_btn.hide()
        self.rmode, self.rgrid, self.rocc, self.rpos = "text", [], [], {}
        self.again_btn = button(tr("按新的选择重新生成文件"), self.restore_again, "", "refresh")
        self.again_btn.hide()
        self.rpaths = []
        mid3, m3l = card(hbox(self.r_title, self.r_text_btn, self.rside_seg, stretch_at=1), self.rview, margins=10, spacing=6)
        m3l.setStretch(1, 1)
        self.r_ok = chip("", "success")
        self.r_bad = Banner("danger", "", advice.restore_bad())
        self.r_unsent = Banner("warning", "", advice.restore_unsent())
        self.r_issue = QListWidget(objectName="files")
        self.r_issue.itemClicked.connect(self.goto_issue)
        self.r_issue.setMaximumHeight(140)
        self.r_calc_title = label(tr("计算结果"), "h3")
        self.r_calc = QListWidget(objectName="files")
        self.r_calc.setWordWrap(True)
        self.r_calc.setResizeMode(QListWidget.Adjust)
        self.r_calc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.r_calc.itemClicked.connect(lambda it: self.rgoto_calc(it.data(Qt.UserRole)))
        self.r_calc.setToolTip(tr("软件在本机用真实金额算出的结果。点一项跳到它在还原文字里的位置"))
        self.r_calc.setMaximumHeight(240)
        self.rcalcs = []
        self.warn = label("", "muted")
        self.r_empty = label(tr("粘贴或拖入 AI 的回答后，这里会写明还原了多少、哪些需要核对"), "faint")
        self.r_empty.setWordWrap(True)
        left3, cl = card(label(tr("AI 交回的"), "h2"), self.rdrop, hbox(self.paste_btn, self.rfile_btn, stretch_at=2),
                         label(tr("核对结果"), "h3"), self.r_empty, hbox(self.r_ok, stretch_at=1), self.r_bad, self.r_unsent,
                         self.r_issue, self.r_calc_title, self.r_calc, self.warn, margins=12, spacing=8)
        cl.addStretch(1)
        left3.setMinimumWidth(260)
        self.rtree = MaskTree("restore")
        self.rtree.toggled.connect(self.hold_items)
        self.rtree.picked.connect(self.rgoto)
        self.r_list_title = label(tr("还原哪些"), "h2")
        right3, rl3 = card(self.r_list_title, label(tr("去掉勾的保留编号，不换回原文。"), "muted"), self.rtree,
                           margins=12, spacing=8)
        rl3.setStretch(2, 1)
        right3.setMinimumWidth(280)
        page3 = QSplitter()
        page3.setHandleWidth(12)
        page3.setChildrenCollapsible(False)
        for x in (left3, mid3, right3):
            page3.addWidget(x)
        page3.setStretchFactor(1, 1)
        page3.setSizes([290, 760, 340])
        self.rmarks = []
        self.show_check(None)
        self.fill_rlist([])
        self.show_methods()

        self.tabs = QStackedWidget()
        self.trace = TracePage(self)
        self.trace.goto.connect(self.show_token)
        for x in (page1, page2, page3, self.trace):
            self.tabs.addWidget(x)
        self.steps.idClicked.connect(self.tabs.setCurrentIndex)
        self.tabs.currentChanged.connect(self.on_step)

        root = QWidget()
        r3 = QVBoxLayout(root)
        r3.setContentsMargins(0, 0, 0, 0)
        r3.setSpacing(0)
        r3.addWidget(bar)
        self.foot = QStackedWidget()
        guide_box = QWidget()                   # 一句话藏起来时，按钮也不要被拉宽
        gb = QHBoxLayout(guide_box)
        gb.setContentsMargins(0, 0, 0, 0)
        gb.addWidget(self.guide)
        for row in (hbox(guide_box, self.term_btn, self.copy_btn, self.prev_btn, self.pos_label, self.next_btn, self.ok_btn),
                    hbox(self.give_sum, self.to_restore, self.copyall_btn),
                    hbox(self.r_sum, self.again_btn, self.rdir_btn, self.rsave_btn), QHBoxLayout()):
            w = QWidget()
            row.setStretch(0, 1)                # 左边的一句话占满剩下的宽度
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(8)
            w.setLayout(row)
            self.foot.addWidget(w)
        for x in (self.guide, self.give_sum, self.r_sum):
            x.setMinimumWidth(120)
        self.tabs.currentChanged.connect(self.foot.setCurrentIndex)
        footbar = QFrame(objectName="footbar")
        fb = QHBoxLayout(footbar)
        fb.setContentsMargins(14, 7, 14, 7)
        fb.addWidget(self.foot)
        body = QVBoxLayout()
        body.setContentsMargins(10, 10, 10, 10)
        body.setSpacing(8)
        body.addWidget(self.banner)
        body.addWidget(self.note)
        body.addWidget(self.tabs, 1)
        r3.addLayout(body, 1)
        r3.addWidget(footbar)
        self.tabs.currentChanged.connect(lambda i: footbar.setVisible(i != 3))   # 记录页没有底栏按钮
        self.setCentralWidget(root)

        old = [Path(k) if Path(k).is_absolute() else p.src / k for k in v.files.values()]
        self.files = [f for f in old if f.is_file()]
        self.missing = len(old) - len(self.files)
        self.files += [f for f in p.source_files() if f not in self.files]
        self.refill()
        self.start()

    def scan(self):
        self.add(self.p.source_files())

    def zoom_step(self, d):
        zs = theme.ZOOMS
        i = min(range(len(zs)), key=lambda k: abs(zs[k] - theme.zoom))
        self.set_zoom(zs[max(0, min(len(zs) - 1, i + d))])

    def set_zoom(self, z):
        z = theme.set_zoom(QApplication.instance(), z)
        self.zoom_label.setText("%d%%" % round(z * 100))
        self.fill_tree()                       # 树的行高按字号算

    def on_step(self, i):
        if i == 3:                         # 记录与追溯不是步骤：三个步骤都不选中
            self.steps.setExclusive(False)
            for b in self.step_btns:
                b.setChecked(False)
            self.steps.setExclusive(True)
            self.trace_btn.setProperty("active", True)
            self.trace.refresh()
        else:
            self.step_btns[i].setChecked(True)
            self.trace_btn.setProperty("active", False)
        self.trace_btn.style().unpolish(self.trace_btn)
        self.trace_btn.style().polish(self.trace_btn)
        if i == 1:
            self.fill_give()

    def trace_token(self, token):
        self.tabs.setCurrentIndex(3)
        self.trace.find(token)

    def show_token(self, fid, token=""):
        """从追溯页跳回第 ① 步：选中那份文件，定位到那个占位符。"""
        f = next((f for f, r in self.results.items() if r.get("fid") == fid and f in self.files), None)
        if f is None:
            return toast(self, tr("%s 现在不在文件列表里") % fid)
        self.tabs.setCurrentIndex(0)
        if self.filter != "all":
            self.set_filter("all")
        for i in range(self.list.count()):
            if self.list.item(i).data(Qt.UserRole) == str(f):
                self.list.setCurrentRow(i)
                break
        if token:
            self.jump(token)

    def released(self):
        return [(f, self.results[f]["fid"]) for f in self.files if self.state(f) == "done"]

    def fill_give(self):
        if self.prompt.toPlainText() in (self.prompt_auto, ""):     # 用户改过的说明不覆盖
            self.prompt_auto = prompt_for(self.v)
            self.prompt.blockSignals(True)
            self.prompt.setPlainText(self.prompt_auto)
            self.prompt.blockSignals(False)
        done = self.released()
        n = dict.fromkeys(STATE, 0)
        for f in self.files:
            n[self.state(f)] += 1
        self.give_title.setText(tr("已通过复核 %d / %d 份，可以交给 AI") % (len(done), len(self.files)))
        left = len(self.files) - len(done)
        self.give_warn.setText(tr("还有 %d 份没有放行（待复核 %d，需处理 %d），回到第 ① 步处理。没放行的不会出现在这里。") % (
            left, n["wait"], n["blocked"] + n["residual"]) if left else "")
        self.give_warn.setVisible(bool(left))
        sent = T.sent_status(self.p)
        rows = []
        for f, fid in done:
            ext = "txt + xlsx" if (self.p.out / (fid + ".xlsx")).exists() else "txt"
            h = hashlib.sha256(T.released_text(self.p, fid).encode("utf-8")).hexdigest()
            if fid not in sent:
                st, fresh = tr("未外发"), True
            elif sent[fid][1] != h:
                st, fresh = tr("内容已更新，未重新外发（上次批次 %d）") % sent[fid][0], True
            else:
                st, fresh = tr("已外发 · 批次 %d") % sent[fid][0], False
            rows.append((f, fid, ext, st, fresh))
        any_fresh = any(x[4] for x in rows)
        self.give_list.blockSignals(True)
        self.give_list.clear()
        for f, fid, ext, st, fresh in rows:
            it = QListWidgetItem("%s　%s\n%s　·　%s" % (fid, f.name, st, ext))
            it.setData(Qt.UserRole, fid)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if fresh or not any_fresh else Qt.Unchecked)
            it.setToolTip(tr("交给 AI 的只有编号和脱敏内容，不含原文件名"))
            self.give_list.addItem(it)
        self.give_list.blockSignals(False)
        self.give_count()
        self.send_list.clear()
        for b in reversed(T.batches(self.p)):
            self.send_list.addItem(tr("批次 %d　·　%s　·　%s\n%d 份：%s　·　%s") % (
                b["batch"], b["time"].replace("T", " ")[5:16], b["method"], len(b["files"]),
                "、".join(sorted(b["files"]))[:60], b.get("by", "")))
        if not self.send_list.count():
            self.send_list.addItem(tr("还没有外发过"))

    def selected_fids(self):
        return [self.give_list.item(i).data(Qt.UserRole) for i in range(self.give_list.count())
                if self.give_list.item(i).checkState() == Qt.Checked]

    def give_count(self):
        n = len(self.selected_fids())
        self.sel_label.setText(tr("已选 %d / %d 份") % (n, self.give_list.count()))
        for b in (self.copyall_btn, self.zip_btn):
            b.setEnabled(bool(n) and not self.worker)
        self.fill_preview()

    def prompt_text(self):
        return self.prompt.toPlainText().strip() or prompt_for(self.v)

    def give_text(self, fids):
        parts = ["===== %s =====\n%s" % (fid, T.released_text(self.p, fid)) for fid in fids]
        head = [self.prompt_text()] if self.prompt_first.isChecked() and parts else []
        return "\n\n".join(head + parts)

    def fill_preview(self):
        """中间：AI 会收到的文字（说明 + 所选文件），和复制的一样。"""
        if not hasattr(self, "give_preview"):
            return
        fids = self.selected_fids()
        text = self.give_text(fids)
        big = len(text) > 200000
        self.give_preview.setPlainText(text[:200000] + (tr("\n……（太长，只显示前 20 万字；复制和外发包里是完整的）") if big else ""))
        self.give_info.setText(tr("%d 份 · %d 字") % (len(fids), len(text)) if fids else "")
        self.give_sum.setText(tr("将交给 AI：%d 份，%d 字。复制后粘贴到 AI 对话框，或导出外发包上传") % (len(fids), len(text))
                              if fids else tr("先在左边勾选要交给 AI 的文件"))
        if not fids:
            self.give_preview.setPlaceholderText(tr("左边勾选文件后，这里显示 AI 会收到的全部文字"))

    def check_all(self, on):
        self.give_list.blockSignals(True)
        for i in range(self.give_list.count()):
            self.give_list.item(i).setCheckState(Qt.Checked if on else Qt.Unchecked)
        self.give_list.blockSignals(False)
        self.give_count()

    def send(self, fids, method):
        try:
            n = T.send_batch(self.p, fids, self.who, method)
        except OSError as e:
            QMessageBox.warning(self, tr("外发记录"), tr("记录失败：%s") % advice.err(e))
            return 0
        if self.tabs.currentIndex() == 1:
            self.fill_give()
        return n

    def copy_all(self):
        fids = self.selected_fids()
        if not fids or self.worker:
            return toast(self, tr("先勾选要交给 AI 的文件"))
        QApplication.clipboard().setText(self.give_text(fids))
        n = self.send(fids, "复制")
        toast(self, tr("已复制 %d 份，可以粘贴给 AI 了　·　外发批次 %d") % (len(fids), n))

    def export_pkg(self, dst=None):
        fids = self.selected_fids()
        if not fids or self.worker:
            return toast(self, tr("先勾选要交给 AI 的文件"))
        n = len(T.batches(self.p)) + 1
        if dst is None:
            default = self.p.root / "外发包" / ("外发包_批次%04d_%s.zip" % (n, datetime.date.today().strftime("%Y%m%d")))
            dst = QFileDialog.getSaveFileName(self, tr("保存外发包"), str(default), tr("zip 压缩包 (*.zip)"))[0]
            if not dst:
                return
        try:
            out = T.export_zip(self.p, fids, dst, self.prompt_text())
        except OSError as e:
            return QMessageBox.warning(self, tr("外发包"), tr("导出失败：%s") % advice.err(e))
        self.send(fids, "外发包")
        toast(self, tr("已导出 %d 份到 %s") % (len(fids), out.name), tr("打开所在文件夹"),
              lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(out.parent))), ms=6000)
        return out

    def open_out(self):
        """打开文件夹后可能直接上传，无法知道传了哪几份：把还没记过的内容按“可能外发”记一批。"""
        sent = T.sent_status(self.p)
        fids = [fid for _, fid in self.released()
                if fid not in sent or sent[fid][1] != hashlib.sha256(T.released_text(self.p, fid).encode("utf-8")).hexdigest()]
        if fids:
            self.send(fids, "打开文件夹（可能外发）")
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.p.out)))

    def copy_prompt(self):
        QApplication.clipboard().setText(self.prompt_text())
        toast(self, tr("已复制提示语"))

    # ---- 拖入 ----
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            self.hot(True)
            e.acceptProposedAction()

    def dragLeaveEvent(self, e):
        self.hot(False)

    def dropEvent(self, e):
        self.hot(False)
        e.acceptProposedAction()
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if self.tabs.currentIndex() == 2:
            self.restore_files(paths)
        else:
            self.tabs.setCurrentIndex(0)
            self.add(paths)

    def hot(self, on):
        for d in (self.drop, self.rdrop):
            d.setProperty("hot", on)
            d.style().unpolish(d)
            d.style().polish(d)

    def choose_dir(self):
        d = QFileDialog.getExistingDirectory(self, tr("选择放原件的文件夹"), str(Path.home()))
        if d:
            self.add([d])

    # ---- 开始：确认不含涉密（可选填被审计单位） ----
    def confirm_start(self, full="", alias=()):
        if not self.files or self.ready:
            return
        alias = list(alias)
        try:
            if full or alias:
                self.p.add_term("公司", full or alias[0], alias)
            self.p.log("open", by=self.who, declared_not_secret=True, new=self.p.draft, quick=self.p.quick,
                       entity=bool(full or alias))
        except (T.Stop, OSError) as e:
            self.startcard.tip.setText(str(e))
            self.startcard.tip.show()
            return
        self.ready = True
        self.refill()
        self.start()

    # ---- 被审计单位、密码：到第一次放行时才问 ----
    def needs(self):
        """(还缺被审计单位, 还缺密码)"""
        ent = not (self.no_entity or self.p.info().get("no_entity")
                   or any(k == "公司" for k, _, _ in self.p.own_terms()) or T.common_terms())
        return ent, self.pw is None and not self.p.quick

    def entity_names(self):
        """文件里自动找到的公司名，按出现次数。"""
        hits = {}
        for r in self.results.values():
            for t, n in (r.get("hits") or {}).items():
                hits[t] = hits.get(t, 0) + n
        origin = getattr(self.v, "origin", {})
        toks = [t for t in self.v.by_token if t[1:3] == "公司" and origin.get(t) == "自动识别" and hits.get(t)]
        return [self.v.by_token[t] for t in sorted(toks, key=lambda t: -hits[t])]

    def fill_entity_banner(self):
        names = self.entity_names() if self.ready and not self.entity_later and not self.worker else []
        show = bool(names) and self.needs()[0] and not self.gate.isVisible()
        if show:
            self.b_entity.set(tr("哪家是被审计单位？"),
                              tr("填了以后，漏掉的简称能被发现。文件里找到：%s") % "、".join(names[:3]))
        self.b_entity.setVisible(show)
        self.decide_title.setVisible(show or not self.inspector.sus.isHidden())

    def ask_entity(self):
        self.gate_release = False
        self.b_entity.hide()
        self.gate.open(True, False, self.entity_names(), release=False)

    def entity_dismiss(self):
        self.entity_later = True
        self.b_entity.hide()

    def gate_done(self, d):
        again = False
        if "entity" in d:
            if d["entity"] is None:
                self.no_entity = True
                if not self.p.quick:
                    self.p.set_info(no_entity=True)
            else:
                full, alias = d["entity"]
                try:
                    self.p.add_term("公司", full, alias)
                except (T.Stop, OSError) as e:
                    return self.gate.fail(str(e))
                self.p.log("term_added", by=self.who, kind="公司", entity=True, alias=bool(alias))
                again = True
        if "password" in d:
            pw, device = d["password"], d["password"] is None
            if device:
                pw = secrets.token_urlsafe(32)
                if not keychain.put(self.p.root, pw):
                    return self.gate.fail(tr("这台电脑的系统钥匙串不能用，请改为设一个密码"))
                self.p.set_info(key="device")
            elif d.get("keep"):
                keychain.put(self.p.root, pw)
            try:
                self.p.save_vault(self.v, pw)
                O.save_cache(self.p, pw, self.ocr_cache)
            except OSError as e:
                return self.gate.fail(tr("保存失败：%s") % advice.err(e))
            self.pw = pw
            self.p.log("password_set", by=self.who, device_key=device)
        self.gate.hide()
        if again:
            toast(self, tr("已记下被审计单位，正在重新处理。处理完请再看一眼，然后放行"))
            self.start()
        elif self.gate_release:
            batch, self.gate_release = self.gate_release == "batch", False
            self.release_many(confirmed=True) if batch else self.release_current()
        else:
            self.show_current()

    def choose(self):
        self.add(QFileDialog.getOpenFileNames(self, tr("选择文件"), "", "PDF、Word、Excel、CSV (*.pdf *.docx *.docm *.doc *.xlsx *.xlsm *.xls *.csv *.PDF *.DOCX *.DOC *.XLSX *.XLS *.CSV)")[0])

    def add(self, paths):
        new, skip, back = [], 0, 0
        for x in map(Path, paths):
            if "已还原" in x.parts or "_已还原" in x.stem:
                back += 1
                continue
            for f in (sorted(x.rglob("*")) if x.is_dir() else [x]):
                if not f.is_file():
                    continue
                if "已还原" in f.parts or "_已还原" in f.stem:
                    back += 1
                    continue
                if not T.wanted(f):
                    skip += not f.name.startswith((".", "~$"))
                    continue
                f = f.resolve()
                if f not in self.files and f not in new:
                    new.append(f)
        if back:
            toast(self, tr("跳过了 %d 个还原后的文件：里面是原文，不能再拿去脱敏外发") % back, ms=5000)
        elif skip:
            toast(self, tr("跳过了 %d 个文件：只支持 PDF、Word、Excel、CSV") % skip, ms=5000)
        if new:
            self.files += new
            self.refill()
            self.start()

    # ---- 处理 ----
    def start(self):
        if not self.ready:                     # 等用户在开始卡片上确认
            self.refill()
            self.show_current()
            return
        if self.worker or self.ocr_worker:
            self.pending = True
            return
        self.files = [f for f in self.files if f.is_file()]
        if not self.files:
            return
        self.banner.hide()
        self.stopped = False
        self.bar.setRange(0, 0)
        self.bar.show()
        self.busy.show()
        w = self.worker = Worker(p=self.p, pw=self.pw, files=list(self.files), v=self.v,
                                 checked=set(self.v.checked), by=self.who, cache=self.cache, ocr=self.ocr_cache)
        w.progress.connect(self.on_progress)
        w.ok.connect(self.on_ok)
        w.failed.connect(self.on_failed)
        w.finished.connect(self.on_idle)
        self.show_current()
        w.start()

    # ---- 扫描件文字识别（可选组件，按需启动） ----
    def ocr_todo(self, files):
        """[(文件, 页码)] 里还没识别过的扫描页，和 {路径: 文件版本}。"""
        tasks, keys = [], {}
        for f in files:
            r = self.results.get(f)
            if not (r and r.get("need_ocr")):
                continue
            key = T.stamp(self.p.key(f), f)
            keys[str(f)] = key
            done = O.pages_of(self.ocr_cache, key)
            tasks += [(f, i) for i in r["scan_pages"] if i not in done]
        return tasks, keys

    def run_ocr(self, files):
        if self.worker or self.ocr_worker or not O.available():
            return
        tasks, keys = self.ocr_todo([f for f in files if f])
        if not tasks:
            self.start()
            return
        self.ocr_keys = keys
        w = self.ocr_worker = OcrWorker(tasks)
        w.progress.connect(self.on_ocr_progress)
        w.done.connect(self.on_ocr_done)
        w.failed.connect(lambda msg: toast(self, tr("文字识别没有完成：") + msg, ms=6000))
        w.finished.connect(self.on_ocr_idle)
        self.bar.setRange(0, len(tasks))
        self.bar.setValue(0)
        self.bar.show()
        self.busy.setText(tr("正在识别扫描件… 0 / %d 页") % len(tasks))
        self.busy.show()
        self.ocr_stop.show()
        self.show_current()
        w.start()

    def on_ocr_progress(self, i, n):
        self.bar.setRange(0, n)
        self.bar.setValue(i)
        self.busy.setText(tr("正在识别扫描件… %d / %d 页") % (i, n))

    def on_ocr_done(self, got, failed):
        for (path, page), lines in got.items():
            key = self.ocr_keys.get(path)
            if key:
                self.ocr_cache.setdefault(key, {})[str(page)] = lines
        try:
            O.save_cache(self.p, self.pw, self.ocr_cache)
        except OSError:
            pass                        # 存不下只是下次要重新识别
        if failed:
            toast(self, tr("有 %d 页没有识别成功，这些文件仍然拦截") % failed, ms=6000)

    def cancel_ocr(self):
        if self.ocr_worker:
            self.ocr_worker.stop = True

    def on_ocr_idle(self):
        self.ocr_worker.deleteLater()
        self.ocr_worker = None
        self.ocr_stop.hide()
        self.bar.hide()
        self.busy.hide()
        self.busy.setText(tr("正在处理…"))
        self.pending = False
        self.start()                    # 用识别结果重新脱敏

    def open_original(self):
        """用系统默认程序打开原件看（WPS、Office、PDF 阅读器），本软件不改原件。"""
        f = self.current()
        if f and Path(f).exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(f)))
        else:
            toast(self, tr("找不到原件，可能已被移动或删除"))

    def ocr_banner(self, r):
        n = len(r.get("scan_pages") or [])
        all_pages = sum(len(x.get("scan_pages") or []) for x in self.results.values() if x.get("need_ocr"))
        if self.ocr_worker:
            self.b_ocr.set(tr("扫描件，正在识别"), tr("识别在本机进行，不联网。识别完后，切到“版面”对照原图核对识别出的字，再放行。"))
        elif O.available():
            self.b_ocr.set(tr("扫描件 %d 页，需要文字识别") % n,
                           tr("预计%s（全部扫描件共 %d 页，%s）。识别在本机进行，不联网，会占用一部分 CPU。")
                           % (O.describe_time(O.estimate(n)), all_pages, O.describe_time(O.estimate(all_pages)))
                           + "\n" + advice.ocr_ready(O.describe_time(O.estimate(n))))
        else:
            self.b_ocr.set(tr("扫描件 %d 页，文字识别用不了") % n, advice.ocr_missing())
        ready = O.available()
        self.ocr_btn.setVisible(ready)
        self.ocr_all_btn.setVisible(ready)
        self.ocr_btn.setEnabled(O.available() and not self.ocr_worker and not self.worker)
        self.ocr_all_btn.setEnabled(self.ocr_btn.isEnabled())
        self.ocr_all_btn.setText(tr("识别全部扫描件（%d 份）") % sum(1 for x in self.results.values() if x.get("need_ocr")))

    def on_progress(self, i, n):
        self.bar.setRange(0, n)
        self.bar.setValue(i)
        self.busy.setText(tr("正在读取和脱敏… %d / %d") % (i, n))

    def on_idle(self):
        self.worker.deleteLater()
        self.worker = None
        self.bar.hide()
        self.busy.hide()
        self.busy.setText(tr("正在处理…"))
        self.refill()
        self.fill_tree()
        if self.after_idle:
            fn, self.after_idle = self.after_idle, None
            fn()
        if self.pending:
            self.pending = False
            self.start()

    def on_ok(self, rs, v):
        self.v = v
        self.results = dict(zip(self.worker.kw["files"], rs))

    def on_failed(self, msg, code):
        self.results, self.stopped = {}, True
        if code == 3:              # 涉密：清空内存里的原文和列表
            self.files, self.pending = [], False
            self.cache.clear()
            self.ocr_cache.clear()
            O.cache_path(self.p).unlink(missing_ok=True)      # 识别出的原文也不留
            QApplication.clipboard().clear()
        self.banner.setText(tr("已停止：") + msg)
        self.banner.show()

    def state(self, f):
        r = self.results.get(f)
        if not r:
            return "stopped" if self.stopped else "new" if self.ready else "todo"
        if r["status"] != "ok":
            return r["status"]
        return "done" if (self.p.out / (r["fid"] + ".txt")).exists() else "wait"

    def refill(self, keep=True):
        """keep：当前文件即使不再符合筛选也先留着，免得处理完一处它就从眼前消失。"""
        cur = self.current()
        self.list.blockSignals(True)
        self.list.clear()
        n = dict.fromkeys(STATE, 0)
        cats = {"all": 0, "wait": 0, "issue": 0, "done": 0}
        for f in self.files:
            s = self.state(f)
            r = self.results.get(f)
            n[s] += 1
            cat = category(s, r)
            cats["all"] += 1
            for c in cat & set(cats):
                cats[c] += 1
            it = QListWidgetItem()
            it.setData(Qt.UserRole, str(f))
            it.setData(Qt.UserRole + 1, "%s %s" % (f.name, STATE[s][1]))
            it.setToolTip(str(f))
            row = FileRow(f, s, r)
            it.setSizeHint(QSize(200, row.minimumHeight() + 4))
            self.list.addItem(it)
            self.list.setItemWidget(it, row)
            it.setHidden(self.filter != "all" and self.filter not in cat and not (keep and f == cur))
            if f == cur:
                self.list.setCurrentItem(it)
        for k, t in (("all", tr("全部 %d")), ("wait", tr("待复核 %d")), ("issue", tr("有问题 %d")), ("done", tr("已放行 %d"))):
            self.filter_btns[k].setText(t % cats[k])
        cur_it = self.list.currentItem()
        if not cur_it or cur_it.isHidden():
            vis = [i for i in range(self.list.count()) if not self.list.item(i).isHidden()]
            if vis:
                self.list.setCurrentRow(vis[0])
            elif cur_it:
                self.list.setCurrentItem(None)
        self.list_empty.setVisible(bool(self.files) and not any(
            not self.list.item(i).isHidden() for i in range(self.list.count())))
        self.list.blockSignals(False)
        self.files_title.setText(tr("文件（%d）") % len(self.files))
        self.done_bar.setRange(0, max(1, len(self.files)))
        self.done_bar.setValue(n["done"])
        self.count.setText(tr("已放行 %d / %d%s") % (
            n["done"], len(self.files), tr("　·　有 %d 个原件已不在原位置") % self.missing if self.missing else ""))
        self.step_btns[0].setText(tr("① 复核脱敏结果  %d/%d") % (n["done"], len(self.files)))
        self.step_btns[1].setText(tr("② 交给 AI  %d") % n["done"] if n["done"] else tr("② 交给 AI"))
        if self.tabs.currentIndex() == 1:
            self.fill_give()
        self.show_current()

    def set_filter(self, key):
        self.filter = key
        self.filter_btns[key].setChecked(True)
        self.refill(keep=False)

    def current(self):
        it = self.list.currentItem()
        return Path(it.data(Qt.UserRole)) if it and not it.isHidden() else None

    def show_current(self):
        f = self.current()
        r = self.results.get(f)
        s = self.state(f) if f else "new"
        table = bool(r and "sheets" in r)
        for h in self.hints.values():
            h.hide()
        self.stack.setCurrentIndex(int(table) if self.files and self.ready else 2)
        self.startcard.set_files(self.files, self.ready)
        self.fill_entity_banner()
        self.sheet.blockSignals(True)
        self.sheet.clear()
        self.sheet.addItems([x["name"] for x in r["sheets"]] if table else [])
        self.sheet.blockSignals(False)
        self.parsed = S.parse(r["masked"]) if table and r["masked"] else []
        coded = (r.get("shown") or {}).get("coded") if table else None      # 表格按编号版定位，格子和给 AI 的一一对应
        self.coded = S.parse(coded) if coded else self.parsed
        self.order, self.pos, self.ospans, self.owarn, self.mwarn = [], -1, {}, [], []
        if table:
            self.order = [(si, ri, ci, m.group()) for si, (_, rows) in enumerate(self.coded)
                          for ri, row in enumerate(rows) for ci, c in enumerate(row) for m in E.TOKEN.finditer(c)]
        self.show_sheet()
        self.fname.setText(self.fname.fontMetrics().elidedText(f.name, Qt.ElideMiddle, 360) if f else
                           (tr("没有符合条件的文件") if self.files else tr("还没有文件")))
        text, tone = STATE_CHIP[s]
        self.state_chip.setText(text)
        self.state_chip.setProperty("tone", tone)
        self.state_chip.style().unpolish(self.state_chip)
        self.state_chip.style().polish(self.state_chip)
        self.state_chip.setVisible(bool(f))
        self.meta.setText(self.meta_text(r) if r else "")
        self.syncing = True
        self.otext = ""
        if table or not r:
            self.orig.setPlainText("")
            self.mask.setPlainText("")
            self.orig.setExtraSelections([])
        else:
            self.otext = "".join("--- 第%d页 ---\n%s\n" % (i, t.strip()) for i, t in enumerate(r["pages"], 1))
            self.ospans = find_spans(self.otext, r)
            self.order = mask_spans(r)
            sus = r.get("suspects") or []
            left = [x for _, x in r.get("left") or []]          # 复查发现没遮住的：在原文里标出来，好找
            done = [x for xs in self.ospans.values() for x in xs]
            self.owarn = [(a, b) for a, b in word_spans(self.otext, sus + left)
                          if not any(c <= a and b <= d for c, d in done)]
            # 大文件在版面视图里先不填文字视图（填几十万字要好几秒），切到“文字”时再填
            if self.view_mode == "layout" and len(r["masked"]) > BIG_TEXT:
                self.orig.setPlainText("")
                self.mask.setPlainText("")
                self.mwarn = []
            else:
                self.fill_panes(r, sus)
        self.syncing = False
        self.lorder = []
        self.view_seg.setVisible(bool(r) and not table)
        if r and not table and self.view_mode == "layout":
            self.show_layout(f, r)
        self.b_stop.setVisible(bool(r) and r["status"] != "ok" and not r.get("need_check") and not r.get("need_ocr"))
        self.b_ocr.setVisible(bool(r and r.get("need_ocr")))
        if r and r.get("need_ocr"):
            self.ocr_banner(r)
        if r and r["status"] != "ok":
            self.b_stop.set(*advice.stop(r))
        self.b_wm.setVisible(bool(r and r.get("need_check")))
        info = self.notes(r) if r else (tr("正在处理，请稍候…") if self.worker else "")
        self.inspector.show_file(r, info, s)
        self.decide_title.setVisible(not self.b_entity.isHidden() or not self.inspector.sus.isHidden())
        self.pos_label.setText(tr("共 %d 处") % len(self.nav()) if self.nav() else "")
        self.buttons()

    def meta_text(self, r):
        table = "sheets" in r
        return "%s　·　%d %s" % (r["fid"], r["n"], tr("个工作表") if table else tr("页"))

    def notes(self, r):
        table = "sheets" in r
        lines = []
        if r["status"] != "ok":
            lines.append(tr("没有输出：") + r["reason"])
        if r.get("shown"):
            lines.append(tr("不是编号、还原不了：") + tr("、").join("%s %d" % (M.names()[m], x) for m, x in r["shown"]["count"].items()))
        if r["wm"]:
            lines.append(tr("已去除水印：") + "；".join(tr("%s（%d 页）") % x for x in r["wm"]))
        if r["wm_maybe"]:
            lines.append(tr("疑似水印，未去除：") + "；".join(r["wm_maybe"]))
        if r["wm_image"]:
            lines.append(tr("图片水印 %d 处，内容读不出，请看原件") % r["wm_image"])
        if r["pictures"]:
            lines.append((tr("%d 张图片没有给 AI") if table else tr("%d 页含图片，图片内容没有给 AI")) % r["pictures"])
        if r.get("ocr"):
            pages = "、".join(str(i + 1) for i in sorted(r["ocr"], key=int))
            lines.append(tr("第 %s 页是扫描件，文字由本机识别，可能有错字：请切到“版面”对照原图核对") % pages)
            if r.get("ocr_low"):
                lines.append(tr("%d 行识别把握不大（版面里用橙色框出）：%s") % (len(r["ocr_low"]), "；".join(r["ocr_low"][:3])))
        if r.get("hidden"):
            lines.append(tr("含 %d 个隐藏工作表，也会给 AI，请逐个切换查看") % r["hidden"])
        if r.get("dropped"):
            d = r["dropped"]
            lines.append(tr("没有给 AI：") + "；".join(d[:4]) + (tr("……共 %d 项") % len(d) if len(d) > 4 else ""))
        return "\n".join("· " + x for x in lines)

    def describe(self, f, r):
        return self.meta_text(r) + "\n" + self.notes(r)

    def show_sheet(self):
        r, i = self.results.get(self.current()), self.sheet.currentIndex()
        ok = bool(r and "sheets" in r and i >= 0)
        left = [[t for t, _ in row] for row in r["sheets"][i]["rows"]] if ok else []
        right = self.parsed[i][1] if ok and i < len(self.parsed) else []
        marks = {}
        for ri, row in enumerate(self.coded[i][1] if right else []):
            for ci, c in enumerate(row):
                m = E.TOKEN.search(c)
                if m:
                    marks[(ri, ci)] = m.group()[1:3]
        self.m1, self.m2 = Grid(left, marks), Grid(right, marks)
        self.gorig.setModel(self.m1)
        self.gmask.setModel(self.m2)

    # ---- 逐处查看 ----
    def fill_panes(self, r, sus):
        self.orig.setPlainText(self.otext)
        self.mask.setPlainText(r["masked"])
        self.mwarn = warn_selections(self.mask.document(), word_spans(r["masked"], sus))
        repl = (r.get("shown") or {}).get("repl", {})
        for a, b, t in self.order:             # 编号由语法高亮上色，其他写法在这里补上同样的底色
            if t in repl:
                s = QTextEdit.ExtraSelection()
                s.format.setBackground(QColor(theme.entity(t[1:3])))
                s.cursor = QTextCursor(self.mask.document())
                s.cursor.setPosition(a)
                s.cursor.setPosition(b, QTextCursor.KeepAnchor)
                self.mwarn.append(s)
        mark_pane(self.orig, self.ospans, warn=self.owarn)
        self.mask.setExtraSelections(self.mwarn)

    # ---- 版面视图 ----
    def set_view(self, mode):
        self.view_mode = mode
        self.view_btns[mode].setChecked(True)
        self.show_current()

    def in_layout(self):
        return self.stack.currentIndex() == 3

    def nav(self):
        """J/K 和检查器跳转用的位置列表：版面视图用版面的，否则用文字的。"""
        return self.lorder if self.in_layout() else self.order

    def show_layout(self, f, r):
        lv = self.layout_view
        self.stack.setCurrentIndex(3)
        if f.suffix.lower() == ".pdf":
            lv.show_pdf(f, r, (r.get("stamp") or str(f)) + ("|ocr" if r.get("ocr") else ""))   # 识别后位置要重算
            self.lorder = lv.order
        else:
            otext = self.otext
            ospans = [(a, b, theme.entity(t[1:3]), t) for t, xs in self.ospans.items() for a, b in xs]
            mtext = r.get("masked") or ""
            mspans = [(a, b, theme.entity(t[1:3]), t) for a, b, t in self.order] if mtext else []
            lv.show_doc(otext, ospans, mtext, mspans)
            self.lorder = lv.order

    def jump(self, token):
        """检查器里点了一项：跳到这一项在当前位置之后的下一处。"""
        idx = [i for i, x in enumerate(self.nav()) if x[-1] == token]
        if idx:
            self.goto(next((i for i in idx if i > self.pos), idx[0]))

    def step(self, d):
        if self.tabs.currentIndex() == 0 and self.nav():
            self.goto((self.pos + d) % len(self.nav()))

    def goto(self, i):
        if self.in_layout():
            self.pos = i
            t = self.lorder[i][-1]
            self.inspector.select(t)
            self.pos_label.setText(tr("第 %d / %d 处") % (i + 1, len(self.lorder)))
            if self.lorder[i][0] is None:
                self.layout_view.goto_doc(i)
            else:
                self.layout_view.goto(i)
            return
        self.pos = i
        occ = self.order[i]
        t = occ[-1]
        self.inspector.select(t)
        self.pos_label.setText(tr("第 %d / %d 处") % (i + 1, len(self.order)))
        self.syncing = True
        if len(occ) == 3:
            a, b, _ = occ
            k = sum(1 for x in self.order[:i] if x[2] == t)
            self.mask.setExtraSelections(self.mwarn + [focus_selection(self.mask.document(), a, b)])
            self.center(self.mask, a)
            xs = self.ospans.get(t, [])
            cur = xs[min(k, len(xs) - 1)] if xs else None
            mark_pane(self.orig, self.ospans, cur, self.owarn)
            if cur:
                self.center(self.orig, cur[0])
        else:
            si, ri, ci, _ = occ
            if self.sheet.currentIndex() != si:
                self.sheet.setCurrentIndex(si)
            for view in (self.gmask, self.gorig):
                ix = view.model().index(ri, ci)
                view.setCurrentIndex(ix)
                view.scrollTo(ix, QAbstractItemView.PositionAtCenter)
        self.syncing = False

    @staticmethod
    def center(pane, pos):
        c = pane.textCursor()
        c.setPosition(pos)
        pane.setTextCursor(c)
        pane.centerCursor()

    def show_hint(self, pane):
        if self.worker:
            return
        h = self.hints[pane]
        r = pane.cursorRect(pane.textCursor())
        h.adjustSize()
        x = min(max(4, r.right() - h.width() // 2), pane.viewport().width() - h.width() - 4)
        y = r.bottom() + 6 if r.bottom() + h.height() + 6 < pane.viewport().height() else r.top() - h.height() - 6
        h.move(x, y)
        h.show()
        h.raise_()

    def grid_menu(self, w, pos):
        if w.picked() and not self.worker:
            m = QMenu(self)
            i = w.currentIndex()
            for t in self.tokens_in_cell(i.row(), i.column()):
                method_actions(m, self.v, t, self.set_item)
            m.addSeparator()
            m.addAction(tr("加入词库…"), lambda: self.add_term(w))
            m.exec(w.viewport().mapToGlobal(pos))

    def next_step(self, f, s, sus):
        """用一句话说清楚现在该做什么。"""
        if not f:
            return ""
        if self.worker or s == "new":
            return tr("正在读取这份文件，请稍候…")
        if s == "wait" and sus:
            return tr("下一步：先处理左上角黄色框里“可能漏掉”的 %d 处 —— 是简称就点“加为简称”，不是就点“不是”。") % sus
        if s == "wait":
            return tr("下一步：对照右边列出的替换看一遍（原件上同色标出）。没问题就点右下角蓝色按钮放行；"
                      "漏掉的，选中它再点“加入词库”；不用脱敏的，去掉右边的勾。")
        if s == "done":
            left = sum(1 for x in self.files if self.state(x) == "wait")
            return (tr("这份已放行。点左边下一份继续（还剩 %d 份）。") % left if left
                    else tr("全部放行了。下一步：点上方的“② 交给 AI”。"))
        if s in ("blocked", "residual"):
            return tr("这份文件不会交给 AI，原因见下面的提示。处理不了的话，点左下角“移出”。")
        if s == "stopped":
            return tr("处理没有完成，原因见上方红色提示。解决后点右下角“重试”。")
        return ""

    def buttons(self):
        f = self.current()
        r = self.results.get(f)
        idle = not self.worker
        s = self.state(f) if f else "new"
        sus = len(r.get("suspects") or []) if r and s == "wait" else 0
        n = sum((r.get("hits") or {}).values()) if r else 0
        self.ok_btn.setEnabled(idle and (s == "wait" and not sus or s == "stopped"))
        if s == "done":
            self.ok_btn.setText(tr("已放行"))
        elif s == "wait" and sus:
            self.ok_btn.setText(tr("先处理 %d 处可能漏掉") % sus)
        elif s == "wait":
            self.ok_btn.setText(tr("确认 %d 处替换，放行") % n if n else tr("确认无需替换，放行"))
        elif s == "stopped":
            self.ok_btn.setText(tr("重试"))
        elif s in ("blocked", "residual"):
            self.ok_btn.setText(tr("无法放行"))
        else:
            self.ok_btn.setText(tr("复核通过，放行"))
        self.copy_btn.setEnabled(idle and s == "done")
        self.copy_btn.setVisible(s == "done")
        self.guide.setText(self.next_step(f, s, sus))
        self.guide.setVisible(bool(self.guide.text()) and self.gate.isHidden())
        self.term_btn.setEnabled(idle and bool(r))
        self.wm_btn.setEnabled(idle)
        self.remove_btn.setEnabled(idle and bool(f))
        ready = self.batch_ready()
        self.okall_btn.setEnabled(idle and bool(ready))
        self.okall_btn.setText(tr("批量放行（%d）…") % len(ready) if ready else tr("批量放行…"))
        self.inspector.tree.setEnabled(idle)
        for x in (self.prev_btn, self.next_btn):
            x.setEnabled(bool(self.nav()))

    def sync(self, a, b):
        if self.syncing or not a.maximum():
            return
        self.syncing = True
        b.setValue(round(a.value() / a.maximum() * b.maximum()))
        self.syncing = False

    # ---- 操作 ----
    def menu(self, w, pos):
        c = w.textCursor()
        if self.worker or not self.current():
            return
        a, b = c.selectionStart(), c.selectionEnd()
        if not c.hasSelection():               # 没选文字：看右键点在哪一处替换上
            a = w.cursorForPosition(pos).position()
            b = a + 1
        m = QMenu(self)
        for t in self.tokens_at(w, a, b)[:4]:
            method_actions(m, self.v, t, self.set_item)
        if c.hasSelection():
            m.addSeparator()
            m.addAction(tr("加入词库…"), lambda: self.add_term(w))
        if m.actions():
            m.exec(w.viewport().mapToGlobal(pos))

    def tap(self, w, pos):
        """点了一处替换（不是选文字）：弹出它的方式菜单，可以直接改成不遮。"""
        if self.worker or not self.current():
            return
        a = w.cursorForPosition(pos).position()
        if self.tokens_at(w, a, a + 1):
            self.menu(w, pos)

    def tokens_at(self, w, a, b):
        """左右两侧某段文字里有哪些已替换的内容。"""
        spans = self.order if w is self.mask else [(x, y, t) for t, xs in self.ospans.items() for x, y in xs]
        return list(dict.fromkeys(t for x, y, t in sorted(spans) if x < b and a < y))

    def tokens_in_cell(self, row, col):
        cell = (self.sheet.currentIndex(), row, col)
        return list(dict.fromkeys(x[-1] for x in self.order if x[:3] == cell))

    def set_item(self, t, method):
        """单独指定一项的脱敏方式（整个项目一样）。稍等一下再重新处理，方便连着改几项。"""
        self.item_todo[t] = method
        self.item_timer.start()

    def apply_items(self, run=True):
        if self.worker and run:
            self.item_timer.start()
            return
        todo = {t: m for t, m in self.item_todo.items() if t in self.v.by_token and M.of_item(self.v, t) != m}
        self.item_todo = {}
        self.item_timer.stop()
        if not todo:
            return
        for t, m in todo.items():
            M.put_item(self.v, t, m)
        self.p.save_vault(self.v, self.pw)
        self.p.log("item_method", by=self.who, items=todo)
        self.show_methods()
        if run:
            n = sum(m == M.PLAIN for m in todo.values())
            toast(self, tr("%d 项不再脱敏，AI 会看到原文；整个项目都一样") % n if n
                  else tr("已改 %d 项的脱敏方式，整个项目都一样") % len(todo))
            self.start()

    def add_term(self, w=None):
        if self.tabs.currentIndex() != 0:
            return
        at = None
        if self.stack.currentIndex() == 1:
            w = w if isinstance(w, GridView) else (self.gmask if self.gmask.hasFocus() else self.gorig)
            text = w.picked()
            rect = w.visualRect(w.currentIndex())
            at = w.viewport().mapToGlobal(rect.bottomLeft())
        else:
            w = w if isinstance(w, QPlainTextEdit) else (self.mask if self.mask.textCursor().hasSelection() else self.orig)
            text = w.textCursor().selectedText().replace(" ", "")
            at = w.viewport().mapToGlobal(w.cursorRect(w.textCursor()).bottomLeft())
        if self.worker or len(E.squash(text)) < 2:
            toast(self, tr("先在左右任一侧选中文字或单元格（至少 2 个字），再加入词库"))
            return
        self.hints[self.orig].hide()
        self.hints[self.mask].hide()
        self.open_term(text, at + QPoint(0, 8))

    def open_term(self, text, at=None):
        self.popover = TermPopover(text, self.p.terms(), self)
        self.popover.done.connect(self.save_term)
        self.popover.popup(at or self.mapToGlobal(self.rect().center()))
        return self.popover

    def add_suspect(self, word):
        if not self.worker:
            self.open_term(word, self.inspector.mapToGlobal(self.inspector.sus.geometry().bottomLeft()))

    def ignore_suspect(self, word):
        if self.worker:
            return
        self.v.ignored.append(word)
        self.p.save_vault(self.v, self.pw)
        self.p.log("suspect_ignored", by=self.who, n=1)
        for r in self.results.values():
            if word in (r.get("suspects") or []):
                r["suspects"].remove(word)
        self.refill()
        toast(self, tr("已确认“%s”在这里不是简称") % word, tr("撤销"), lambda: self.unignore(word), ms=8000)

    def unignore(self, word):
        if word in self.v.ignored:
            self.v.ignored.remove(word)
            self.p.save_vault(self.v, self.pw)
            self.p.log("suspect_unignored", by=self.who, n=1)
            self.start()

    def ignore_all_suspects(self):
        """这份文件里可能漏掉的词一次全部确认“不是简称”（不重要的内容不用一个个点）。可以撤销。"""
        r = self.results.get(self.current())
        words = list((r or {}).get("suspects") or [])
        if self.worker or not words:
            return
        if QMessageBox.question(self, tr("全部不是"), tr("确认这 %d 个词都不是公司简称、不用遮住？\n%s\n\n"
                                                         "确认后它们原样交给 AI。点了还可以撤销。")
                                % (len(words), "、".join(words[:12]) + ("…" if len(words) > 12 else ""))) != QMessageBox.Yes:
            return
        self.v.ignored.extend(w for w in words if w not in self.v.ignored)
        self.p.save_vault(self.v, self.pw)
        self.p.log("suspect_ignored", by=self.who, n=len(words))
        for x in self.results.values():
            if x.get("suspects"):
                x["suspects"] = [w for w in x["suspects"] if w not in words]
        self.refill()
        toast(self, tr("已确认 %d 个词都不是简称") % len(words), tr("撤销"), lambda: self.unignore_all(words), ms=8000)

    def unignore_all(self, words):
        back = [w for w in words if w in self.v.ignored]
        if not back:
            return
        for w in back:
            self.v.ignored.remove(w)
        self.p.save_vault(self.v, self.pw)
        self.p.log("suspect_unignored", by=self.who, n=len(back))
        self.start()

    def save_term(self, kind, text, same=None, common=False, method=""):
        if len(text) < 2 or E.TOKEN.search(text):
            toast(self, tr("内容至少 2 个字，且不能包含占位符"))
            return
        snap = {"own": [(k, f, list(al)) for k, f, al in self.p.own_terms()],
                "common": L.read_csv(L.path(L.DEFAULT)) if common else None,
                "tokens": set(self.v.by_token)}
        try:
            if same:
                self.p.add_term(same[0], same[1], [text])
            else:
                self.p.add_term(kind, text)
            if common:
                T.add_common(same[0] if same else kind, same[1] if same else text, [text] if same else [])
        except (T.Stop, OSError) as e:
            QMessageBox.warning(self, tr("词库"), advice.terms_failed(e))
            return
        if method and not same:                # 先占好编号，才能单独指定方式
            key = E.squash(E.normalize(text))
            M.put_item(self.v, self.v.token(kind, key, key), method)
            self.show_methods()
        self.p.log("term_added", by=self.who, common=bool(common), alias=bool(same), kind=same[0] if same else kind,
                   group=L.DEFAULT if common else "")
        toast(self, tr("已把“%s”加入%s，正在重新处理") % (text, tr("项目词库和“我的常用”") if common else tr("项目词库")),
              tr("撤销"), lambda: self.undo_term(snap), ms=8000)
        self.start()

    def undo_term(self, snap):
        """撤销加词：词库恢复原样；这次新产生、还没放行出去的占位符从映射表删掉，编号不重用。"""
        if self.worker:
            self.after_idle = lambda: self.undo_term(snap)
            return
        try:
            if self.p.quick:
                self.p.mem_terms = snap["own"]
            else:
                T.write_terms(self.p.terms_csv, snap["own"])
            if snap["common"] is not None:
                L.write_csv(L.path(L.DEFAULT), snap["common"])
        except OSError as e:
            QMessageBox.warning(self, tr("词库"), tr("撤销失败：%s") % advice.err(e))
            return
        sent = "".join(f.read_bytes().decode("utf-8") for f in self.p.out.glob("文件*.txt")) if self.p.out.exists() else ""
        for t in set(self.v.by_token) - snap["tokens"]:
            if t not in sent:
                self.v.by_token.pop(t)
                getattr(self.v, "origin", {}).pop(t, None)
                for k in [k for k, x in self.v.by_key.items() if x == t]:
                    self.v.by_key.pop(k)
                self.v.items.pop(t, None)
        self.show_methods()
        self.p.save_vault(self.v, self.pw)
        self.p.log("term_undo", by=self.who)
        toast(self, tr("已撤销，正在重新处理"))
        self.start()

    def set_methods(self, how, clear=False):
        clear = clear and bool(self.v.items)
        if self.worker or (not clear and all(M.of(self.v, k) == m for k, m in how.items())):
            return
        if clear:
            self.v.items = {}
        for k, m in how.items():
            M.put(self.v, k, m)
        self.show_methods()
        self.p.save_vault(self.v, self.pw)
        self.start()

    def show_methods(self):
        self.fill_tree()

    # ---- 会遮住的内容（整个项目） ----
    def fill_tree(self):
        hits, repl, where = {}, {}, {}
        for f in self.files:
            r = self.results.get(f)
            if not r or r.get("status") != "ok":
                continue
            sh = r.get("shown") or {}
            repl.update(sh.get("repl", {}))
            for t, n in list((r.get("hits") or {}).items()) + list(sh.get("plain", {}).items()):
                hits[t] = hits.get(t, 0) + n
                where.setdefault(t, f)
        self.where_tok = where
        mine = {t for t, s in (getattr(self.v, "origin", {}) or {}).items() if s == "项目词库"}      # 你加的，标“新加”
        toks = [t for t in self.v.by_token if t in hits or t in mine]
        groups = {}
        for t in toks:
            n, m = hits.get(t, 0), M.of_item(self.v, t)
            if m == M.PLAIN:
                sub, tone = tr("不遮 · AI 看到原文"), "off"
            else:
                sub, tone = "→ " + (repl.get(t) or (t if m == M.TOKEN else M.show(m, t[1:3], self.v.by_token[t]))), "ok"
            sub += tr(" · %d 处") % n if n else tr(" · 文中没有")
            groups.setdefault(t[1:3], []).append(Row(t, self.v.by_token[t], sub, tone, m != M.PLAIN, t in mine, n))
        order = ["公司", "单位", "人员", "地址", "项目", "账号", "证件", "电话", "邮箱", "网址", "编号", "金额", "其他"]
        kinds = sorted(groups, key=lambda k: order.index(k) if k in order else 99)
        rows = [(k, sorted(groups[k], key=lambda x: (-x.n, x.token))) for k in kinds]
        tree = self.inspector.tree
        tree.set_rows(rows, {k: M.of(self.v, k) for k in kinds})
        tree.set_empty(tr("处理完成后，这里列出所有文件里会遮住的内容") if not self.results else tr("没有需要遮住的内容"))
        total = sum(hits.values())
        off = sum(1 for _, rs in rows for x in rs if not x.on)
        self.inspector.sub.setText((tr("%d 项，共 %d 处，整个项目一起生效") % (len(toks), total)
                                    + (tr("；%d 项不遮") % off if off else "")) if toks else "")

    def tick_items(self, todo):
        """勾选树里勾上 / 去掉：遮住 / 不遮。"""
        for t, on in todo.items():
            if t not in self.v.by_token:
                continue
            how = M.of(self.v, t[1:3])
            self.set_item(t, (M.TOKEN if how == M.PLAIN else how) if on else M.PLAIN)

    def suspect_hits(self, r, word):
        """可能漏掉的词在原文里的位置。复查时是把空白去掉比的，所以字之间允许有空白、换行。
        文字：[(起, 止)]（self.otext 里）；表格：[(工作表, 行, 列)]。"""
        pat = re.compile(r"\s*".join(re.escape(c) for c in word))
        if "sheets" in r:
            def still(si, ri, ci):          # 给 AI 的那一格里还看得到这个词（全称里的已经换成编号了）
                try:
                    return bool(pat.search(self.coded[si][1][ri][ci]))
                except IndexError:
                    return True
            return [(si, ri, ci) for si, s in enumerate(r["sheets"]) for ri, row in enumerate(s["rows"])
                    for ci, (t, _) in enumerate(row) if t and pat.search(str(t)) and still(si, ri, ci)]
        done = [x for xs in self.ospans.values() for x in xs]          # 已经替换掉的（如全称里的那两个字）不算
        return [m.span() for m in pat.finditer(self.otext)
                if not any(c <= m.start() and m.end() <= d for c, d in done)]

    def find_suspect(self, word):
        """跳到原文里这个词出现的地方，好看上下文再决定；再点一次跳到下一处。"""
        r = self.results.get(self.current())
        if not r:
            return
        if "sheets" not in r and self.in_layout():
            self.set_view("text")               # 文字视图里能标出位置、看前后文
        hits = self.suspect_hits(r, word)
        if not hits:
            return toast(self, tr("原文里没找到“%s”，它可能被拆在两个地方（比如跨了格子）") % word)
        key = (str(self.current()), word)                # 每份文件、每个词各记各的
        k = (self.sus_pos.get(key, -1) + 1) % len(hits)
        self.sus_pos[key] = k
        if "sheets" in r:
            si, ri, ci = hits[k]
            if self.sheet.currentIndex() != si:
                self.sheet.setCurrentIndex(si)
            for view in (self.gorig, self.gmask):
                ix = view.model().index(ri, ci)
                if ix.isValid():
                    view.setCurrentIndex(ix)
                    view.scrollTo(ix, QAbstractItemView.PositionAtCenter)
        else:
            a, b = hits[k]
            self.syncing = True
            mark_pane(self.orig, self.ospans, (a, b), self.owarn)
            self.center(self.orig, a)
            self.syncing = False
        toast(self, tr("“%s”：第 %d / %d 处（再点一次看下一处）") % (word, k + 1, len(hits)))

    def pick_token(self, t):
        """点了树里一项：跳到它在文中的位置；这份文件里没有就换到有它的那份。"""
        if not any(x[-1] == t for x in self.nav()):
            f = self.where_tok.get(t)
            if f and f != self.current():
                for i in range(self.list.count()):
                    it = self.list.item(i)
                    if Path(it.data(Qt.UserRole)) == f:
                        it.setHidden(False)
                        self.list.setCurrentItem(it)
                        break
        self.jump(t)

    def item_menu(self, t, at):
        if self.worker:
            return
        m = QMenu(self)
        method_actions(m, self.v, t, self.set_item)
        m.addSeparator()
        m.addAction(tr("追溯 %s：来源、所在文件、外发记录") % t, lambda: self.trace_token(t))
        m.exec(at)

    def import_terms(self):
        if self.worker:
            return
        f = QFileDialog.getOpenFileName(self, tr("导入词库"), str(Path.home()), tr("词库 (*.csv *.txt *.xlsx)"))[0]
        if f:
            self.import_from(f)

    def import_from(self, f):
        """导入 类型,全称,简称… 的表（导出的词库也能导回来）。已有的跳过，不认识的行跳过。"""
        try:
            rows, skipped = L.parse_import(L.read_table(Path(f)))
        except (L.Error, OSError, ValueError) as e:
            toast(self, tr("导入失败：%s") % e, ms=6000)
            return 0
        have = {E.squash(x).lower() for x in self.v.by_token.values()}
        have |= {E.squash(x).lower() for _, x, _ in self.p.own_terms()}
        new = [(k, full, al) for _, k, full, al in rows if E.squash(full).lower() not in have or al]
        try:
            for k, full, al in new:
                self.p.add_term(k, full, al)
        except (T.Stop, OSError) as e:
            QMessageBox.warning(self, tr("词库"), advice.terms_failed(e))
            return 0
        self.p.log("terms_imported", by=self.who, n=len(new), skipped=len(skipped))
        left = len(rows) - len(new) + len(skipped)
        toast(self, tr("导入 %d 项") % len(new) + (tr("，跳过 %d 行（已有或格式不对）") % left if left else "")
              + (tr("，正在重新处理") if new else ""), ms=6000)
        if new:
            self.start()
        return len(new)

    def export_terms(self, what, dst=None):
        """terms：词库（类型,全称,简称；含原文，下个项目可导入）；table：对照表（编号、类型、方式、处数；不含原文）。"""
        import csv
        from chameleon.lexicon import KIND_LIST
        name = tr("词库_含原文_勿外传.csv") if what == "terms" else tr("对照表_不含原文.csv")
        if dst is None:
            dst = QFileDialog.getSaveFileName(self, tr("导出"), str(Path.home() / name), "CSV (*.csv)")[0]
            if not dst:
                return None
        hits = {}
        for r in self.results.values():
            for t, n in list((r.get("hits") or {}).items()) + list(((r.get("shown") or {}).get("plain") or {}).items()):
                hits[t] = hits.get(t, 0) + n
        try:
            if what == "terms":
                rows = [(k, x, list(al)) for k, x, al in self.p.own_terms()]
                for t, o in self.v.by_token.items():
                    if t[1:3] in KIND_LIST and M.of_item(self.v, t) != M.PLAIN and len(E.squash(o)) >= 2:
                        rows = L.merge(rows, t[1:3], E.squash(o), [])
                L.write_csv(dst, rows)
                n = len(rows)
            else:
                with open(dst, "w", encoding="utf-8-sig", newline="") as fh:
                    w = csv.writer(fh)
                    w.writerow([tr("编号"), tr("类型"), tr("方式"), tr("处数")])
                    for t in self.v.by_token:
                        if t in hits:
                            w.writerow([t, kind_name(t[1:3]), M.names()[M.of_item(self.v, t)], hits[t]])
                n = len(hits)
        except (OSError, L.Error) as e:
            QMessageBox.warning(self, tr("导出"), tr("导出失败：%s") % advice.err(e))
            return None
        self.p.log("terms_exported" if what == "terms" else "table_exported", by=self.who, n=n)
        toast(self, tr("已导出 %d 项：%s") % (n, Path(dst).name) + (tr("（含原文，只留在本机）") if what == "terms" else ""), ms=6000)
        return Path(dst)

    def set_side(self, k):
        """AI 版 / 原文 / 左右对照：文字、表格、版面三种视图一起换。"""
        self.side = k
        self.side_btns[k].setChecked(True)
        for sp in self.sides:
            sp.widget(0).setVisible(k != "mask")
            sp.widget(1).setVisible(k != "orig")
        QTimer.singleShot(0, self.layout_view.refit)

    def check_wm(self):
        r = self.results.get(self.current())
        if not r or self.worker:
            return
        if QMessageBox.question(self, tr("图片水印"), tr("你已打开原件看过，确认图片水印不涉密？")) != QMessageBox.Yes:
            return
        self.v.checked.append(r["stamp"])
        self.p.save_vault(self.v, self.pw)
        self.p.log("image_watermark_check", by=self.who, file=r["fid"])
        self.start()

    def release_current(self):
        f = self.current()
        if f and not self.worker and self.state(f) == "stopped":     # 处理出错停下了：按钮是“重试”
            self.start()
            return
        if self.tabs.currentIndex() != 0 or self.worker or not f or self.state(f) != "wait":
            return
        r = self.results[f]
        if self.item_todo:                     # 刚改的还没生效，先处理完再放行
            self.apply_items()
            return
        if r.get("suspects"):
            toast(self, tr("先处理右侧“可能漏掉”的 %d 处：加为简称，或确认不是") % len(r["suspects"]))
            return
        ent, need_pw = self.needs()
        if ent or need_pw:                      # 第一次放行：缺什么问什么，页内完成
            self.gate_release = True
            self.b_entity.hide()
            self.guide.hide()
            self.gate.open(ent, need_pw, self.entity_names(), release=True)
            return
        try:
            why = T.release(self.p, self.v, self.who, [r["fid"]], {r["fid"]: r["masked"]})[r["fid"]]
        except (T.Stop, OSError) as e:
            QMessageBox.warning(self, tr("未放行"), advice.err(e))
            return
        if why:
            if QMessageBox.question(self, tr("这份文件没有放行"), advice.release_held(why)) == QMessageBox.Yes:
                self.start()
            return
        order = [x for x in self.files]
        i = order.index(f)
        nxt = next((order[(i + k) % len(order)] for k in range(1, len(order))
                    if self.state(order[(i + k) % len(order)]) == "wait"), None)
        self.refill()
        left = sum(self.state(x) == "wait" for x in self.files)
        toast(self, tr("已放行 %s　·　%s") % (f.name, tr("还剩 %d 份待复核") % left if left else tr("全部复核完了，可以到第 ② 步交给 AI")))
        if nxt:
            for k in range(self.list.count()):
                it = self.list.item(k)
                if it.data(Qt.UserRole) == str(nxt) and not it.isHidden():
                    self.list.setCurrentRow(k)
                    break

    def batch_ready(self):
        """能一次放行的：处理好了、等复核、没有“可能漏掉”的。有问题的、有可能漏掉的都不算。"""
        return [f for f in self.files if self.state(f) == "wait" and not self.results[f].get("suspects")]

    def release_many(self, confirmed=False):
        """批量放行：问一次，按同样的最后复查一次放行多份。每份照常记进操作日志。"""
        if self.tabs.currentIndex() != 0 or self.worker:
            return
        if self.item_todo:                     # 刚改的还没生效，先处理完再放行
            self.apply_items()
            return
        ready = self.batch_ready()
        if not ready:
            return
        sus = sum(1 for f in self.files if self.state(f) == "wait" and self.results[f].get("suspects"))
        bad = sum(1 for f in self.files if self.state(f) in ("blocked", "residual"))
        skip = [tr("有“可能漏掉”的 %d 份") % sus] * bool(sus) + [tr("无法处理的 %d 份") % bad] * bool(bad)
        text = (tr("一次放行这 %d 份文件，放行后就能交给 AI：") % len(ready) + "\n"
                + "\n".join("· " + f.name for f in ready[:8]) + ("\n…" if len(ready) > 8 else "") + "\n\n"
                + advice.numbered([tr("确认这些文件你都看过一眼，替换得没问题"),
                                   tr("点“是”一次放行；放行前软件照常再复查一遍，没通过的不会放行")])
                + ("\n\n" + tr("%s不会放行，要单独处理。") % tr("、").join(skip) if skip else ""))
        if not confirmed and QMessageBox.question(self, tr("批量放行"), text) != QMessageBox.Yes:
            return
        ent, need_pw = self.needs()
        if ent or need_pw:                      # 第一次放行：缺什么问什么，页内完成，完了接着批量放行
            self.gate_release = "batch"
            self.b_entity.hide()
            self.guide.hide()
            self.gate.open(ent, need_pw, self.entity_names(), release=True)
            return
        fids = {self.results[f]["fid"]: f for f in ready}
        try:
            res = T.release(self.p, self.v, self.who, list(fids), {fid: self.results[f]["masked"] for fid, f in fids.items()})
        except (T.Stop, OSError) as e:
            QMessageBox.warning(self, tr("未放行"), advice.err(e))
            return
        held = {fid: why for fid, why in res.items() if why}
        self.refill()
        toast(self, tr("已放行 %d 份") % (len(fids) - len(held)))
        if held and QMessageBox.question(self, tr("%d 份没有放行") % len(held), advice.release_held(
                tr("、").join(sorted(set(held.values()))))) == QMessageBox.Yes:
            self.start()

    def copy_current(self):
        f = self.current()
        if f and not self.worker and self.state(f) == "done":
            fid = self.results[f]["fid"]
            QApplication.clipboard().setText(T.released_text(self.p, fid))
            n = self.send([fid], "复制单份")
            toast(self, tr("已复制 %s 的脱敏内容　·　外发批次 %d") % (f.name, n))

    def remove_current(self):
        f = self.current()
        if self.worker or not f:
            return
        key = self.p.key(f)
        for fid in [k for k, x in self.v.files.items() if x == key]:
            self.v.files.pop(fid)
            self.v.count["文件"] = max(self.v.count.get("文件", 0), int(fid[2:]))   # 编号不重用
            for d in (self.p.review, self.p.out):
                for ext in (".txt", ".xlsx"):
                    (d / (fid + ext)).unlink(missing_ok=True)
        self.p.save_vault(self.v, self.pw)
        self.files.remove(f)
        self.results.pop(f, None)
        self.refill()

    # ---- 第 ③ 步：还原并核对 ----
    def sent_set(self):
        """有外发记录时，按记录核对“没发过的编号”；老项目没有记录则不核对。"""
        return T.sent_tokens(self.p) if T.batches(self.p) else None

    def hold_items(self, todo):
        """还原哪些：去掉勾的保留编号。"""
        if self.worker:
            return
        for t, on in todo.items():
            if t in self.v.by_token:
                self.v._hold_items[t] = not on
        QTimer.singleShot(0, self.rerestore)

    def set_hold(self, kinds):
        """整类不还原（命令行和旧项目用；界面上在“还原哪些”里勾）。"""
        if self.worker:
            return
        self.v.hold, self.v._hold_items = list(kinds), {}
        self.p.save_vault(self.v, self.pw)
        self.rerestore()

    def paste_answer(self):
        t = QApplication.clipboard().text()
        if not t.strip():
            return toast(self, tr("剪贴板是空的：先在 AI 那里复制它的回答"))
        self.set_rside("both")
        self.ai.setPlainText(t)

    def set_rside(self, k):
        self.rside_btns[k].setChecked(True)
        for sp in self.rsides:
            sp.widget(0).setVisible(k != "orig")
            sp.widget(1).setVisible(k != "mask")

    def rerestore(self):
        """选择变了：粘贴的文字马上重算；已经存成文件的，等用户点按钮再另存一份。"""
        if self.rpaths:
            self.again_btn.show()
            return
        self.restore()

    def restore_again(self):
        self.restore_files(self.rpaths)

    def restore(self):
        if self.worker:
            self.warn.setText(tr("正在处理文件，完成后再改动一下文字即可还原。"))
            return
        t = self.ai.toPlainText()
        out, marks, summary = R.check(t, self.v, self.sent_set())
        self.back.setPlainText(out)
        self.rmarks = marks
        self.rmode, self.rpos = "text", {}
        self.rview.setCurrentIndex(0)
        self.r_title.setText(tr("粘贴的回答"))
        self.r_text_btn.hide()
        self.rsave_btn.setEnabled(not self.p.quick)
        self.fill_rlist([(m[3], m[4]) for m in marks])
        sels = []
        doc = self.back.document()
        for a, b, kind, tok, st in marks:
            f = QTextCharFormat()
            if st == "unknown":
                f.setBackground(QColor(theme.c("danger_soft")))
                f.setForeground(QColor(theme.c("danger_text")))
            elif st == "held":
                f.setForeground(QColor(theme.c("text3")))
            else:
                f.setBackground(QColor(theme.entity(kind)))
                if st == "unsent":
                    f.setUnderlineStyle(QTextCharFormat.WaveUnderline)
                    f.setUnderlineColor(QColor(theme.c("warning")))
            s = QTextEdit.ExtraSelection()
            s.cursor = QTextCursor(doc)
            s.cursor.setPosition(a)
            s.cursor.setPosition(b, QTextCursor.KeepAnchor)
            s.format = f
            sels.append(s)
        for c in summary["calcs"]:
            f = QTextCharFormat()
            if c["error"]:
                f.setBackground(QColor(theme.c("danger_soft")))
                f.setForeground(QColor(theme.c("danger_text")))
            elif c["hint"]:
                f.setUnderlineStyle(QTextCharFormat.DotLine)
                f.setUnderlineColor(QColor(theme.c("primary")))
            else:
                f.setBackground(QColor(theme.c("primary_soft")))
                f.setForeground(QColor(theme.c("primary_text")))
                f.setFontWeight(QFont.Bold)
            s = QTextEdit.ExtraSelection()
            s.cursor = QTextCursor(doc)
            s.cursor.setPosition(c["at"][0])
            s.cursor.setPosition(c["at"][1], QTextCursor.KeepAnchor)
            s.format = f
            sels.append(s)
        self.back.setExtraSelections(sels)
        self.show_check(summary if t.strip() else None)

    def show_check(self, s, lines=()):
        """右侧核对结果。s 为 R.check 的汇总；lines 为拖入文件的逐个结果。"""
        has = bool(s) or bool(lines)
        self.r_empty.setVisible(not has)
        self.r_issue.clear()
        self.fill_calcs(s.get("calcs", []) if s else [])
        if not s:
            self.r_ok.hide()
            self.r_bad.hide()
            self.r_unsent.hide()
            self.r_issue.setVisible(False)
            self.warn.setText("\n".join(lines))
            self.warn.setVisible(bool(lines))
            return
        self.r_ok.setText(tr("还原了 %d 处") % s["n"] + (tr("，其中 %d 处 AI 改了格式，已按编号还原") % s["loose"] if s["loose"] else ""))
        self.r_ok.setProperty("tone", "success" if s["n"] else "neutral")
        self.r_ok.style().unpolish(self.r_ok)
        self.r_ok.style().polish(self.r_ok)
        self.r_ok.show()
        self.r_bad.set(tr("%d 个编号本项目里没有") % len(s["unknown"]), self.r_bad.text.text())
        self.r_bad.setVisible(bool(s["unknown"]))
        self.r_unsent.set(tr("%d 个编号没发给过 AI") % len(s["unsent"]), self.r_unsent.text.text())
        self.r_unsent.setVisible(bool(s["unsent"]))
        for t in s["unknown"]:
            it = QListWidgetItem(tr("✕  %s　没有还原") % t)
            it.setForeground(QColor(theme.c("danger_text")))
            it.setData(Qt.UserRole, t)
            self.r_issue.addItem(it)
        for t in s["unsent"]:
            it = QListWidgetItem(tr("!  %s → %s　没发过，请核对") % (t, self.v.by_token.get(t, "")))
            it.setForeground(QColor(theme.c("warning_text")))
            it.setData(Qt.UserRole, t)
            self.r_issue.addItem(it)
        self.r_issue.setVisible(bool(self.r_issue.count()))
        self.r_issue.setFixedHeight(min(140, self.r_issue.sizeHintForRow(0) * self.r_issue.count() + 8)
                                    if self.r_issue.count() else 0)
        msg = []
        if s["held"]:
            msg.append(tr("按你的选择，%d 个编号没有还原") % len(s["held"]))
        if not s["n"] and not s["unknown"] and not s["held"]:
            msg.append(tr("没有找到本项目的占位符，请确认是本项目的 AI 回答"))
        if self.sent_set() is None:
            msg.append(tr("这个项目还没有外发记录，无法核对哪些编号发给过 AI"))
        self.warn.setText("\n".join(msg + list(lines)))
        self.warn.setVisible(bool(msg or lines))

    def fill_calcs(self, calcs):
        """算式结果：AI 用 {{= }} 写的已写进还原结果；没加标记、看得出是算式的仅供核对。"""
        self.rcalcs = calcs
        self.r_calc.clear()
        for i, c in enumerate(calcs):
            if c["error"]:
                res = tr("算不出：%s") % c["error"]
            else:
                res = c["result"] + ("" if not c["hint"] else tr("（参考）"))
            it = QListWidgetItem("%s\n＝ %s" % (res, c["shown"]))
            it.setData(Qt.UserRole, i)
            if c["error"]:
                it.setForeground(QColor(theme.c("danger_text")))
            elif c["hint"]:
                it.setToolTip(tr("AI 没有用 {{= }} 标出这个算式，软件照算一遍供核对，没有写进还原结果"))
                it.setForeground(QColor(theme.c("text3")))
            else:
                it.setToolTip(tr("已写进还原结果"))
            self.r_calc.addItem(it)
        n = len(calcs)
        bad = sum(bool(c["error"]) for c in calcs)
        self.r_calc_title.setText(tr("计算结果　%d 个") % n + (tr("，%d 个算不出") % bad if bad else ""))
        self.r_calc_title.setVisible(bool(n))
        self.r_calc.setVisible(bool(n))

    def rgoto_calc(self, i):
        if self.rmode != "text" or i is None or i >= len(self.rcalcs):
            return
        a, b = self.rcalcs[i]["at"]
        c = self.back.textCursor()
        c.setPosition(a)
        c.setPosition(b, QTextCursor.KeepAnchor)
        self.back.setTextCursor(c)
        self.back.centerCursor()

    def goto_issue(self, it):
        self.rgoto(it.data(Qt.UserRole))

    # ---- 还原：同格式对照和还原清单 ----
    def fill_rlist(self, occ):
        """occ：[(占位符, 状态)]，按出现顺序。本项目没有的编号不在这里（见左边红色提示）。"""
        count, state = {}, {}
        for t, st in occ:
            count[t] = count.get(t, 0) + 1
            state[t] = st
        groups = {}
        for t in count:
            st = state[t]
            if st == "unknown" or t not in self.v.by_token:
                continue
            if st == "held":
                sub, tone = tr("保持编号，不还原"), "keep"
            else:
                sub = "→ " + self.v.by_token[t].replace("\n", " ")
                tone = "warn" if st == "unsent" else "ok"
                if st == "unsent":
                    sub += tr(" · 没发给过 AI，请核对")
            groups.setdefault(t[1:3], []).append(Row(t, t, sub + tr(" · %d 处") % count[t], tone, st != "held", n=count[t]))
        order = ["公司", "单位", "人员", "地址", "项目", "账号", "证件", "电话", "邮箱", "网址", "编号", "金额", "其他"]
        self.rtree.set_rows([(k, groups[k]) for k in sorted(groups, key=lambda k: order.index(k) if k in order else 99)])
        self.rtree.set_empty(tr("拖入或粘贴 AI 的回答后，这里列出认出的编号；去掉勾的保留编号"))
        n = sum(len(x) for x in groups.values())
        on = sum(r.on for x in groups.values() for r in x)
        self.r_list_title.setText(tr("还原哪些　%d / %d") % (on, n) if n else tr("还原哪些"))
        bad = len({t for t, st in occ if st == "unknown"})
        self.r_sum.setText(tr("认出 %d 个编号：还原 %d，保持编号 %d") % (n, on, n - on) + (tr("，%d 个本项目没有") % bad if bad else "")
                           if n or bad else tr("把 AI 的回答粘贴进来或拖入文件，马上显示还原结果"))

    def rgoto(self, t):
        """跳到占位符 t 的下一处（连续点击依次往后）。"""
        if self.rmode == "grid":
            idx = [i for i, o in enumerate(self.rocc) if o[3] == t]
        else:
            idx = [i for i, m in enumerate(self.rmarks) if m[3] == t]
        if not idx:
            return
        last = self.rpos.get(t, -1)
        i = next((k for k in idx if k > last), idx[0])
        self.rpos[t] = i
        if self.rmode == "text":
            a, b = self.rmarks[i][:2]
            c = self.back.textCursor()
            c.setPosition(a)
            c.setPosition(b, QTextCursor.KeepAnchor)
            self.back.setTextCursor(c)
            self.back.centerCursor()
        elif self.rmode == "doc":
            for x in (self.r_docl, self.r_docr):
                x.scrollToAnchor("m%d" % i)
        else:
            si, ri, ci, _, _ = self.rocc[i]
            if self.r_sheet.currentIndex() != si:
                self.r_sheet.setCurrentIndex(si)
            for view in (self.r_gl, self.r_gr):
                ix = view.model().index(ri, ci)
                view.setCurrentIndex(ix)
                view.scrollTo(ix, QAbstractItemView.PositionAtCenter)

    def restore_typed(self):
        self.rpaths = []                       # 改成粘贴文字了，不再对应刚才的文件
        self.again_btn.hide()
        self.restore()

    def restore_text_mode(self):
        self.rpaths = []
        self.again_btn.hide()
        self.ai.clear()
        self.restore()

    @staticmethod
    def rcolor(kind, st):
        if st == "unknown":
            return theme.c("danger_soft")
        if st == "unsent":
            return theme.c("warning_soft")
        if st == "held":
            return theme.c("surface2")
        return theme.entity(kind)

    def show_restore_doc(self, x, sent):
        """Word：用和复核时一样的读法（正文、表格），两边排版对照。"""
        from chameleon import words as WD
        pages = WD.extract(x).get("pages") or [""]
        text = pages[0] if len(pages) == 1 else "\n".join("--- 第%d页 ---\n%s" % (i, p) for i, p in enumerate(pages, 1))
        # 读 Word 时规范化把【】换成了 []，占位符换回来，免得都算成“AI 改了格式”
        text = re.sub(r"\[(%s)(\d{4,})\]" % E._K, r"【\1\2】", text)
        out, marks, s = R.check(text, self.v, sent)
        left = [(m.start(), m.end(), self.rcolor(k[2], k[4]), None) for m, k in zip(E.TOKEN_LOOSE.finditer(text), marks)]
        right = [(a, b, self.rcolor(kind, st), None) for a, b, kind, _, st in marks]
        self.r_docl.setHtml(doc_html(text, left))
        self.r_docr.setHtml(doc_html(out, right))
        self.rmarks, self.rmode, self.rpos = marks, "doc", {}
        self.rview.setCurrentIndex(1)
        self.rsave_btn.setEnabled(False)          # 文件已经保存在“已还原”
        self.r_title.setText(x.name)
        self.r_title.setToolTip(tr("这里显示正文和表格；保存的 Word 文件里页眉页脚、批注也已还原，格式不变"))
        self.r_text_btn.show()
        self.fill_rlist([(m[3], m[4]) for m in marks])
        return s

    def show_restore_grid(self, x, dst, sent):
        """Excel：AI 的表格和还原后的表格并排，还原过的单元格同色标出。"""
        import openpyxl

        def read(p):
            wb = openpyxl.load_workbook(p, read_only=True)
            try:
                return [(ws.title, [["" if c is None else str(c) for c in row] for row in ws.iter_rows(values_only=True)])
                        for ws in wb.worksheets]
            finally:
                wb.close()
        a, b = read(x), read(dst)
        sent_set = sent
        self.rgrid, self.rocc = [], []
        for si, ((name, lrows), (_, rrows)) in enumerate(zip(a, b)):
            lm, rm = {}, {}
            for ri, row in enumerate(lrows):
                for ci, c in enumerate(row):
                    for m in E.TOKEN_LOOSE.finditer(c):
                        t = "【%s%s】" % (m.group(1), m.group(2))
                        st = "unknown" if t not in self.v.by_token else "held" if self.v.held(t) else (
                            "unsent" if sent_set is not None and t not in sent_set else "ok")
                        lm[(ri, ci)] = rm[(ri, ci)] = "!" if st == "unknown" else m.group(1)
                        self.rocc.append((si, ri, ci, t, st))
            self.rgrid.append((name, lrows, rrows, lm, rm))
        self.rmode, self.rpos = "grid", {}
        self.rsave_btn.setEnabled(False)
        self.r_sheet.blockSignals(True)
        self.r_sheet.clear()
        self.r_sheet.addItems([g[0] for g in self.rgrid])
        self.r_sheet.blockSignals(False)
        self.show_rsheet()
        self.rview.setCurrentIndex(2)
        self.r_title.setText(x.name)
        self.r_title.setToolTip(tr("还原后的表格已保存，公式和格式不变"))
        self.r_text_btn.show()
        self.fill_rlist([(o[3], o[4]) for o in self.rocc])

    def show_rsheet(self):
        i = self.r_sheet.currentIndex()
        if not (0 <= i < len(self.rgrid)):
            return
        _, l, r, lm, rm = self.rgrid[i]
        self.rm1, self.rm2 = Grid(l, lm), Grid(r, rm)
        self.r_gl.setModel(self.rm1)
        self.r_gr.setModel(self.rm2)

    def pick_restore(self):
        self.restore_files(QFileDialog.getOpenFileNames(self, tr("选择 AI 返回的文件"), "", tr("文字、表格或 Word (*.txt *.md *.csv *.xlsx *.docx)"))[0])

    def restore_files(self, paths):
        if self.p.quick:
            self.show_check(None, [tr("快速处理不保存还原文件，请把文字粘贴到左边。")])
            return
        if self.worker:
            self.show_check(None, [tr("正在处理文件，请稍后再拖。")])
            return
        lines, preview, special = [], None, None
        self.rpaths = [] if not paths else list(paths)
        self.again_btn.hide()
        sent = self.sent_set()
        for x in map(Path, paths):
            if self.p.restored.resolve() in x.resolve().parents or "_已还原" in x.stem:
                lines.append(tr("%s：这已经是还原结果（含原文），不再处理") % x.name)
                continue
            try:
                dst, n, unknown, notes = R.restore_file(x, self.p.root, self.v, sent, self.who)
                _, _, s = R.check(R.source_text(x), self.v, sent)
                extra = []
                if unknown:
                    extra.append(tr("%d 个编号本项目没有：%s") % (len(unknown), " ".join(unknown[:6])))
                if s["unsent"]:
                    extra.append(tr("%d 个编号没发给过 AI，请核对：%s") % (len(s["unsent"]), " ".join(s["unsent"][:6])))
                lines.append(tr("%s → 已还原/%s：还原 %d 处%s") % (x.name, dst.name, n, "".join("\n　　" + e for e in extra + list(notes))))
                if len(paths) == 1 and x.suffix.lower() in (".docx", ".xlsx"):
                    special = (x, dst)
                elif len(paths) == 1:
                    preview = R.source_text(x)
            except Exception as e:
                lines.append(tr("%s：没有还原（%s）") % (x.name, e if isinstance(e, (ValueError, OSError)) else type(e).__name__))
        if special:
            x, dst = special
            try:
                if x.suffix.lower() == ".docx":
                    s = self.show_restore_doc(x, sent)
                else:
                    self.show_restore_grid(x, dst, sent)
                    s = R.check(R.source_text(x), self.v, sent)[2]
                self.show_check(s, lines)
            except Exception as e:
                self.show_check(None, lines + [tr("对照显示失败（%s），还原文件已保存") % type(e).__name__])
        elif preview is not None:
            self.ai.blockSignals(True)
            self.ai.setPlainText(preview)
            self.ai.blockSignals(False)
            self.restore()
            self.rpaths = list(paths)
            self.show_check(R.check(preview, self.v, sent)[2], lines)
        else:
            self.show_check(None, lines)
        if any("→ 已还原/" in x for x in lines):
            toast(self, tr("已保存到“已还原”文件夹"), tr("打开"), self.open_restored, ms=5000)

    def save_restore(self):
        if self.p.quick or not self.ai.toPlainText().strip():
            return
        try:
            f = R.save_text(self.back.toPlainText(), self.p.root, self.v, self.ai.toPlainText(), self.sent_set(), self.who)
        except OSError as e:
            return self.warn.setText(tr("保存失败：%s") % advice.err(e))
        toast(self, tr("已保存：已还原/%s") % f.name, tr("打开"), self.open_restored, ms=5000)

    def open_restored(self):
        self.p.restored.mkdir(exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.p.restored)))

    def closeEvent(self, e):
        if self.p.quick and any(self.state(f) == "done" for f in self.files):
            if QMessageBox.question(self, tr("关闭"), tr("关闭后无法还原 AI 的回答，确定关闭？")) != QMessageBox.Yes:
                e.ignore()
                return
        self.layout_view.close_doc()          # 先移出页面、关掉 PDF，窗口销毁时不会重复释放
        if self.ocr_worker:
            self.ocr_worker.stop = True       # 组件进程会被结束
            self.ocr_worker.wait()
        if self.worker:
            self.pending = False
            self.worker.wait()
        self.apply_items(run=False)           # 刚勾掉还没生效的也记住
        e.accept()
        self.closed.emit()
