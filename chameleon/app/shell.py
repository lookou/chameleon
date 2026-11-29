"""主窗口：左侧导航（项目 · 词库 · 设置 · 帮助），项目在同一个窗口里打开。"""
import datetime
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QListWidget,
                               QListWidgetItem, QMainWindow, QMessageBox, QScrollArea, QStackedWidget, QVBoxLayout,
                               QWidget, QAbstractItemView)

from chameleon import engine as E
from chameleon import tuomin as T

from . import theme
from .dialogs import NewDialog, OpenDialog, UnlockDialog, counts, me, settings
from .library import LibraryPage
from .project import PROMPT, Window
from . import keychain
from .widgets import (Banner, ClickLabel, EmptyState, NavRail, SearchField, button, card, chip, hbox, icon_label,
                      label, page_header, toast)

from chameleon.version import APP_NAME, VERSION  # noqa: E402
from chameleon.i18n import tr


def last_used(p):
    f = p.root / "操作日志.jsonl"
    try:
        return datetime.datetime.fromtimestamp((f if f.exists() else p.root).stat().st_mtime)
    except OSError:
        return datetime.datetime.min


def when(t):
    if t == datetime.datetime.min:
        return "—"
    d = (datetime.date.today() - t.date()).days
    return tr("今天 %s") % t.strftime("%H:%M") if d == 0 else tr("昨天") if d == 1 else tr("%d 天前") % d if d < 7 else t.strftime("%Y-%m-%d")


def scroll(w):
    s = QScrollArea()
    s.setWidget(w)
    s.setWidgetResizable(True)
    s.setFrameShape(QFrame.NoFrame)
    s.setStyleSheet("QScrollArea { background: transparent; } QScrollArea > QWidget > QWidget { background: transparent; }")
    return s


def page(margins=(32, 26, 32, 26)):
    w = QWidget(objectName="page")
    lay = QVBoxLayout(w)
    lay.setContentsMargins(*margins)
    lay.setSpacing(16)
    return w, lay


# ---------------------------------------------------------------- 项目
class ProjectCard(QFrame):
    def __init__(self, p, home):
        super().__init__(objectName="projectCard")
        self.p, self.home = p, home
        out, back = counts(p)
        src = p.source()
        self.setCursor(Qt.PointingHandCursor)
        tile = QFrame()
        tile.setFixedSize(44, 44)
        tile.setStyleSheet("background:%s; border-radius:10px;" % theme.c("primary_soft"))
        tl = QVBoxLayout(tile)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.addWidget(icon_label("file" if src and src.suffix else "folder", theme.c("primary"), 22), 0, Qt.AlignCenter)
        name = label(p.root.name, "h2", wrap=False)
        path = label("", "faint", wrap=False)
        path.setText(path.fontMetrics().elidedText(str(src or tr("原件：拖入的文件")), Qt.ElideMiddle, 520))
        path.setToolTip(str(src or ""))
        chips = hbox(chip(tr("已放行 %d 份") % out, "success" if out else "neutral"),
                     chip(tr("已还原 %d 份") % back, "info" if back else "neutral"),
                     chip(tr("最近使用：") + when(last_used(p)), "neutral"), stretch_at=3)
        chips.setSpacing(6)
        text = QVBoxLayout()
        text.setSpacing(4)
        text.addWidget(name)
        text.addWidget(path)
        text.addLayout(chips)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(14)
        lay.addWidget(tile, 0, Qt.AlignTop)
        lay.addLayout(text, 1)
        lay.addWidget(button(tr("显示文件夹"), lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(p.root))), "ghost", "open"))
        lay.addWidget(button(tr("打开"), lambda: home.open(p), "primary", "next"))
        self.summary = tr("%s 已放行 %d 份 已还原 %d 份 %s") % (p.root.name, out, back, src or "")

    def mouseDoubleClickEvent(self, e):
        self.home.open(self.p)


# ---------------------------------------------------------------- 设置
class SettingsPage(QWidget):
    def __init__(self, home):
        super().__init__(objectName="page")
        self.home = home
        inner, lay = page()
        head, _ = page_header(tr("设置"), tr("这些设置只保存在这台电脑上"))
        lay.addLayout(head)

        self.theme = QComboBox()
        self.theme.addItems([tr("浅色"), tr("深色"), tr("跟随系统")])
        self.theme.setCurrentIndex(["light", "dark", "system"].index(settings().value("theme", "light")))
        self.theme.currentIndexChanged.connect(self.set_theme)
        from chameleon import i18n
        self.lang = QComboBox()
        for code, name in i18n.languages():
            self.lang.addItem(name, code)
        self.lang.setCurrentIndex(max(0, self.lang.findData(i18n.current())))
        self.lang.currentIndexChanged.connect(self.set_language)
        self.size = QComboBox()
        self.size.addItem(tr("标准"), "normal")
        self.size.addItem(tr("大"), "large")
        self.size.setCurrentIndex(max(0, self.size.findData(settings().value("text_size", "normal"))))
        self.size.currentIndexChanged.connect(self.set_size)
        c1, l1 = card(label(tr("外观"), "h2"), margins=18)
        l1.addLayout(hbox(label(tr("主题")), self.theme, stretch_at=2))
        l1.addLayout(hbox(label(tr("文字大小")), self.size, stretch_at=2))
        l1.addLayout(hbox(label(tr("语言 Language")), self.lang, stretch_at=2))
        lay.addWidget(c1)

        from PySide6.QtWidgets import QLineEdit
        self.who = QLineEdit(settings().value("who", ""))
        self.who.setPlaceholderText(tr("不填则用电脑登录名：%s") % me())
        self.who.editingFinished.connect(lambda: settings().setValue("who", self.who.text().strip()))
        c2, l2 = card(label(tr("你的名字"), "h2"), label(tr("只用于操作日志：记录每份文件是谁看过后放行的、什么时候外发的，便于放进底稿。一个人使用时不需要另设复核人。"), "muted"), self.who, margins=18)
        lay.addWidget(c2)

        import os
        from chameleon import storage
        path = label("", "muted", wrap=False)
        path.setText(path.fontMetrics().elidedText(str(T.base()), Qt.ElideMiddle, 520))
        path.setToolTip(str(T.base()))
        self.move_btn = button(tr("更改位置…"), self.change_location, "", "folder")
        self.move_btn.setEnabled(not os.environ.get("TUOMIN_HOME"))
        hint = storage.cloud_hint(T.base())
        warn = Banner("warning", tr("像是网盘同步目录（%s）") % hint, tr("明文内容可能被同步到云端，建议换到本机加密磁盘。")) if hint else None
        c3, l3 = card(label(tr("存储位置"), "h2"),
                      label(tr("项目、词库、设置都在这个文件夹。项目里的脱敏结果、复核清单、已还原文件和词库是明文，"
                            "请放在加密磁盘上（macOS FileVault / Windows BitLocker），不要放在网盘同步目录。"), "muted"),
                      *([warn] if warn else []),
                      hbox(path, button(tr("在文件夹中显示"), lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(T.base()))),
                                        "ghost", "open"), self.move_btn, stretch_at=1), margins=18)
        lay.addWidget(c3)

        self.kc_label = label("", "muted", wrap=False)
        self.kc_btn = button(tr("全部忘记"), self.forget_all, "danger", "trash")
        c5, l5 = card(label(tr("记住的密码"), "h2"), label(tr("打开或新建项目时勾选“记住密码”，密码存进系统钥匙串（macOS 钥匙串 / Windows 凭据管理器），"
                                                     "不写进项目文件夹。换电脑或重装系统后要重新输入，所以请另外保管好密码。"), "muted"),
                      hbox(self.kc_label, self.kc_btn, stretch_at=1), margins=18)
        lay.addWidget(c5)
        self.kc_refresh()

        self.ocr_label = label("", "muted", wrap=False)
        self.ocr_install = button(tr("安装组件…"), self.install_ocr, "", "download")
        self.ocr_remove = button(tr("卸载"), self.remove_ocr, "ghost", "trash")
        c6, l6 = card(label(tr("文字识别（扫描件，可选）"), "h2"),
                      label(tr("扫描件要先识别出文字才能脱敏。识别组件默认不安装：下载约 110 MB、装好约 300 MB，识别时较耗 CPU（普通笔记本每页 3–5 秒）。"
                            "需要时从正式发布的“OCR 组件包”安装（会核对签名）；全程在本机，不联网。"
                            "装好后，扫描件不会自动识别，在复核页点“识别”才开始。"), "muted"),
                      hbox(self.ocr_label, self.ocr_remove, self.ocr_install, stretch_at=1), margins=18)
        lay.addWidget(c6)
        self.ocr_refresh()

        c4, l4 = card(label(tr("关于"), "h2"), label(tr("审计脱敏与还原 %s　·　全程离线，不联网，不上传任何内容。") % VERSION, "muted"),
                      margins=18)
        lay.addWidget(c4)
        lay.addStretch()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll(inner))

    def ocr_refresh(self):
        from chameleon import ocr as O
        self.ocr_label.setText(tr("状态：") + O.status())
        self.ocr_remove.setVisible(O.manifest() is not None)
        self.ocr_install.setText(tr("更新组件…") if O.manifest() else tr("安装组件…"))

    def install_ocr(self, path=None, confirm=True):
        from .dialogs import install_ocr
        result = install_ocr(self, path, confirm)
        self.ocr_refresh()
        return result

    def remove_ocr(self, confirm=True):
        from chameleon import ocr as O
        if confirm and QMessageBox.question(self, tr("文字识别"), tr("卸载文字识别组件？已识别的结果保留在各项目里（加密），"
                                                             "新的扫描件要重新安装后才能识别。")) != QMessageBox.Yes:
            return
        O.uninstall()
        self.ocr_refresh()
        toast(self, tr("已卸载文字识别组件"))

    def kc_refresh(self):
        if not keychain.available():
            self.kc_label.setText(tr("这台电脑上没有可用的系统钥匙串，无法记住密码。"))
            self.kc_btn.hide()
            return
        n = len(keychain.remembered())
        self.kc_label.setText(tr("已记住 %d 个项目的密码") % n if n else tr("还没有记住任何项目的密码"))
        self.kc_btn.setVisible(bool(n))

    def forget_all(self, confirm=True):
        if confirm and QMessageBox.question(self, tr("忘记密码"), tr("从系统钥匙串删除全部已记住的项目密码？\n项目和映射表不受影响，"
                                                               "下次打开要重新输入密码。")) != QMessageBox.Yes:
            return
        keychain.forget_all()
        self.kc_refresh()
        toast(self, tr("已忘记全部密码"))

    def change_location(self, folder=None, confirm=True):
        """把整个“审计脱敏”文件夹复制到新位置、逐个核对、切换；旧文件夹由用户决定删不删。"""
        import shutil
        from chameleon import storage
        from PySide6.QtWidgets import QProgressDialog

        def ask(title, text, default=QMessageBox.No):
            return not confirm or QMessageBox.question(self, title, text, QMessageBox.Yes | QMessageBox.No, default) == QMessageBox.Yes
        old = T.base()
        if folder is None:
            folder = QFileDialog.getExistingDirectory(self, tr("选择新的存储位置（建议加密磁盘）"), str(old.parent))
            if not folder:
                return
        new = storage.target_for(folder)
        if storage.inside(new, old) or storage.inside(old, new):
            QMessageBox.warning(self, tr("不能用这个位置"), tr("新位置不能在现在的文件夹里面，也不能是它的上级。"))
            return
        c = storage.cloud_hint(new)
        if c and not ask(tr("像是网盘目录"), tr("“%s”看起来是网盘同步目录（%s）。明文内容可能被上传到云端。\n仍然使用这个位置？") % (new, c)):
            return
        if storage.has_data(new):
            if not ask(tr("那里已有数据"), tr("“%s”里已经有本软件的数据。\n直接切换过去使用？现在位置的数据不会复制过去，也不会删除。") % new):
                return
            storage.set_base(new)
            self.home.rebuild(page=2)
            toast(self.home, tr("已切换到 %s") % new)
            return
        n = len(storage.inventory(old)) if old.is_dir() else 0
        if not ask(tr("更改存储位置"), tr("把现在的 %d 个文件复制到：\n%s\n\n复制完逐个核对，然后改用新位置。旧文件夹先保留，最后问你删不删。\n"
                   "原件不在这个文件夹里的，不受影响。") % (n, new), QMessageBox.Yes):
            return
        left = storage.outside_sources(old, T.projects())      # 有原件直接放在旧文件夹里的，不能删旧文件夹
        bar = QProgressDialog(tr("正在复制…"), None, 0, max(n, 1), self)
        bar.setWindowModality(Qt.WindowModal)
        bar.setMinimumDuration(300)

        def step(i, total):
            bar.setValue(i)
            QApplication.processEvents()
        try:
            storage.copy_all(old, new, step)
        except storage.Error as e:
            bar.close()
            QMessageBox.warning(self, tr("没有更改"), tr("%s\n原来的位置照常使用，没有任何改动。") % e)
            return
        bar.close()
        storage.set_base(new)
        moved = keychain.rekey(old, new)          # 记住的密码清单在新位置的设置里
        msg = tr("已复制 %d 个文件并核对无误，现在使用：\n%s") % (n, new)
        if moved:
            msg += tr("\n记住的密码已一并转移（%d 个）。") % moved
        if left:
            msg += tr("\n\n旧文件夹里放着 %d 个项目的原件，所以没有删除旧文件夹，请自己整理。") % len(left)
            if confirm:
                QMessageBox.information(self, tr("存储位置已更改"), msg)
        elif old.is_dir() and ask(tr("删除旧文件夹？"), msg + tr("\n\n旧位置还有一份明文副本：\n%s\n现在删除它吗？"
                                                "（不删也可以，以后自己删除）") % old):
            shutil.rmtree(old, ignore_errors=True)
            msg += tr("\n旧文件夹已删除。")
        self.home.rebuild(page=2)
        toast(self.home, tr("存储位置已更改"))

    def set_language(self, i):
        from chameleon import i18n
        code = self.lang.itemData(i)
        settings().setValue("language", code)
        if code != i18n.current():
            # 界面文字在窗口建立时就定了：重新打开后整体换语言，不会一半中文一半英文
            toast(self.home, tr("重新打开软件后换成新的语言") + " · Restart the app to switch language")

    def set_size(self, i):
        settings().setValue("text_size", self.size.itemData(i))
        theme.apply(QApplication.instance(), settings().value("theme", "light"), self.size.itemData(i))
        self.home.rebuild(page=2)

    def set_theme(self, i):
        pref = ["light", "dark", "system"][i]
        settings().setValue("theme", pref)
        theme.apply(QApplication.instance(), pref)
        self.home.rebuild(page=2)


# ---------------------------------------------------------------- 帮助
class HelpPage(QWidget):
    STEPS = (("folder", tr("1  新建项目"), tr("选原件所在的文件夹或单个文件，填被审计单位和密码。原件不复制、不修改。")),
             ("eye", tr("2  复核脱敏结果"), tr("左边原文、中间脱敏结果、右边“检测到的内容”。点任一项或按 J / K 逐处核对；“可能漏掉”的词要先确认；看到漏掉的名称，选中后点“加入词库”。逐份确认放行。")),
             ("send", tr("3  交给 AI"), tr("勾选已放行的文件，复制或导出外发包（已含提示语）。每次外发自动记一个批次：时间、文件编号、内容指纹。")),
             ("restore", tr("4  还原 AI 回答"), tr("粘贴 AI 的回答或拖入 AI 返回的文件。右边核对：AI 编出来的编号、没发过的编号都会标出来，不会悄悄还原错。")))
    RULES = (tr("涉密项目不得导入本工具；发现涉密字样会立即停止并清空。"),
             tr("只有“可给AI”里的文件可以外发；原件、词库、复核清单、已还原文件都含原文。"),
             tr("在哪个项目里脱敏，就在哪个项目里还原。不同项目的编号都从 0001 开始，放错会还原成别家名称。"),
             tr("密码丢失无法还原。"),
             tr("扫描件、加密 PDF、旧版 doc 会被拦截；图片里的文字不会给 AI。Word 的页眉页脚、批注、隐藏文字也不给 AI。"),
             tr("词库导出文件和替换清单含名称明文；操作记录只有编号和数量，可以放进底稿。"))
    KEYS = ((tr("右键检测项"), tr("追溯这个占位符：来源、所在文件、外发批次")), ("Ctrl/⌘ + Enter", tr("确认放行，看下一份")), ("J / K", tr("下一处 / 上一处替换")), ("A", tr("把选中的文字加入词库")), ("Ctrl/⌘ + 1 2 3 4", tr("切换到 ① 复核 ② 交给 AI ③ 还原 / 记录与追溯")), ("Ctrl/⌘ + N", tr("新建项目")), (tr("拖入文件"), tr("在第 ① 步是添加原件，在第 ③ 步是还原 AI 返回的文件")))

    def __init__(self, home=None):
        super().__init__(objectName="page")
        inner, lay = page()
        head, _ = page_header(tr("帮助"), tr("四步完成一次脱敏和还原"),
                              *([button(tr("打开示例项目"), home.sample, "", "folder")] if home else []),
                              button(tr("重新看新手引导"), lambda: Welcome(home or self).exec(), "", "sparkle"))
        lay.addLayout(head)
        grid = QHBoxLayout()
        grid.setSpacing(12)
        for ic, t, d in self.STEPS:
            c, cl = card(icon_label(ic, theme.c("primary"), 24), label(t, "h3"), label(d, "muted"), margins=16, spacing=8)
            cl.addStretch()
            grid.addWidget(c)
        lay.addLayout(grid)
        c, cl = card(label(tr("安全规则"), "h2"), margins=18, spacing=8)
        for r in self.RULES:
            cl.addLayout(hbox(icon_label("shield", theme.c("success"), 16), label(r), stretch_at=None))
        lay.addWidget(c)
        c, cl = card(label(tr("快捷操作"), "h2"), margins=18, spacing=8)
        for k, d in self.KEYS:
            x = chip(k, "neutral")
            x.setMinimumWidth(130)
            cl.addLayout(hbox(x, label(d, "muted", wrap=False), stretch_at=2))
        lay.addWidget(c)
        c, cl = card(label(tr("发给 AI 的提示语"), "h2"), label(PROMPT, "muted"), margins=18)
        cl.addLayout(hbox(button(tr("复制提示语"), lambda: (QApplication.clipboard().setText(PROMPT), toast(self, tr("已复制提示语"))),
                                 "", "copy"), stretch_at=1))
        lay.addWidget(c)
        lay.addStretch()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll(inner))


# ---------------------------------------------------------------- 主窗口
class Home(QMainWindow):
    """项目列表。脱敏和还原都从这里进同一个项目。"""

    def __init__(self):
        super().__init__()
        self.setWindowTitle(tr("审计脱敏与还原"))
        self.resize(1280, 820)
        self.setMinimumSize(1000, 680)
        self.setAcceptDrops(True)
        self.win = None
        self.rebuild()
        QShortcut(QKeySequence.New, self, lambda: self.win is None and self.new())      # ⌘N / Ctrl+N 新建项目

    def rebuild(self, page=0):
        self.rail = NavRail([("folder", tr("项目")), ("book", tr("词库")), (None, None), ("settings", tr("设置")), ("help", tr("帮助"))])
        self.pages = QStackedWidget()
        self.pages.addWidget(self.projects_page())
        self.common = LibraryPage()
        self.common.saved.connect(self.refresh)
        self.pages.addWidget(self.common)
        self.pages.addWidget(SettingsPage(self))
        self.pages.addWidget(HelpPage(self))
        self.rail.changed.connect(self.go)
        root = QWidget()
        lay = QHBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.rail)
        lay.addWidget(self.pages, 1)
        self.setCentralWidget(root)
        self.refresh()
        self.go(page)
        self.rail.select(page)

    def go(self, i):
        if i == 1:
            self.common.load()
        self.pages.setCurrentIndex(i)

    def projects_page(self):
        w, lay = page()
        self.new_btn = button(tr("新建项目"), self.new, "primary", "plus")
        head, _ = page_header(tr("项目"), tr("一个项目对应一个文件夹或一个文件：先复核脱敏结果交给 AI，再在同一个项目里还原 AI 的回答。"),
                              button(tr("快速处理"), self.quick, "", "zap"), self.new_btn)
        lay.addLayout(head)
        self.drop = ClickLabel(tr("把原件所在的文件夹或单个文件拖到这里，就能新建项目　·　或点这里选择"), "bigdrop")
        self.drop.clicked.connect(self.new)
        lay.addWidget(self.drop)
        self.search = SearchField(tr("搜索项目"))
        self.search.textChanged.connect(self.filter)
        self.count_label = label("", "count", wrap=False)
        self.list_head = QWidget()
        lh = hbox(label(tr("最近的项目"), "h2", wrap=False), self.count_label, self.search, stretch_at=2)
        self.list_head.setLayout(lh)
        lay.addWidget(self.list_head)
        self.search.setMaximumWidth(260)
        self.list = QListWidget(objectName="projects")
        self.list.setSpacing(5)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.list.setSelectionMode(QAbstractItemView.NoSelection)
        self.empty = EmptyState("folder", tr("还没有项目"),
                                tr("把原件所在的文件夹拖进窗口，或点“新建项目”。\n所有处理都在这台电脑上完成，不联网。"),
                                tr("新建项目"), self.new)
        lay.addWidget(self.list, 1)
        lay.addWidget(self.empty, 1)
        lay.addLayout(hbox(button(tr("打开其他位置的项目…"), self.open_other, "ghost", "folder"),
                           button(tr("示例项目（虚构数据，用来练习）"), self.sample, "ghost", "sparkle"), stretch_at=2))
        return w

    def sample(self, regenerate=None):
        """生成并打开示例项目。regenerate：None 时有旧的就问；测试里直接传 True/False。"""
        from chameleon import sample as SP
        if SP.exists() and regenerate is None:
            box = QMessageBox(QMessageBox.Question, tr("示例项目"), tr("示例项目已经有了。继续上次的练习，还是重新生成一份干净的？"), parent=self)
            again = box.addButton(tr("重新生成"), QMessageBox.AcceptRole)
            box.addButton(tr("继续上次"), QMessageBox.RejectRole)
            box.exec()
            regenerate = box.clickedButton() is again
        try:
            if regenerate or not SP.exists():
                p, pw = SP.make()
            else:
                p, pw = T.Project(SP.root()), SP.PASSWORD
            v = E.Vault.load(p.vault, pw)
        except (T.Stop, OSError, ValueError) as e:
            QMessageBox.warning(self, tr("示例项目"), str(e))
            return
        self.launch((p, pw, me(), v))
        toast(self.win, tr("示例项目全部是虚构数据　·　密码 %s") % pw, ms=6000)

    PAGE = 30          # 项目多了以后只画最近的一批，其余搜索或点“显示更多”

    def refresh(self):
        ps = sorted(T.projects(), key=last_used, reverse=True)
        self.all = [(p, ("%s %s" % (p.root.name, p.source() or "")).lower()) for p in ps]
        self.count_label.setText(tr("%d 个") % len(ps) if ps else "")
        self.empty.setVisible(not ps)
        self.list.setVisible(bool(ps))
        self.drop.setVisible(bool(ps))
        self.list_head.setVisible(bool(ps))
        self.search.setVisible(len(ps) > 3)
        self.limit = self.PAGE
        self.render()

    def filter(self, text):
        self.limit = self.PAGE
        self.render()

    def render(self):
        text = self.search.text().strip().lower()
        hits = [p for p, s in getattr(self, "all", []) if not text or text in s]
        self.list.clear()
        for p in hits[:self.limit]:
            c = ProjectCard(p, self)
            it = QListWidgetItem()
            it.setData(Qt.UserRole, str(p.root))
            it.setData(Qt.UserRole + 1, c.summary)
            it.setSizeHint(c.sizeHint())
            self.list.addItem(it)
            self.list.setItemWidget(it, c)
        rest = len(hits) - self.limit
        note = (tr("显示更多（还有 %d 个）") % rest) if rest > 0 else (tr("没有找到“%s”") % self.search.text().strip()) if text and not hits else ""
        if note:
            it = QListWidgetItem()
            it.setFlags(Qt.NoItemFlags)
            w = button(note, self.more, "ghost") if rest > 0 else label(note, "muted", wrap=False)
            it.setSizeHint(w.sizeHint() + QSize(0, 12))
            self.list.addItem(it)
            self.list.setItemWidget(it, w)

    def more(self):
        self.limit += self.PAGE * 3
        self.render()

    def current(self):
        it = self.list.currentItem() or (self.list.item(0) if self.list.count() == 1 else None)
        return T.Project(it.data(Qt.UserRole)) if it else None

    # ---- 拖入 ----
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() and not self.win:
            self.hot(True)
            e.acceptProposedAction()

    def dragLeaveEvent(self, e):
        self.hot(False)

    def hot(self, on):
        self.drop.setProperty("hot", on)
        self.drop.style().unpolish(self.drop)
        self.drop.style().polish(self.drop)

    def dropEvent(self, e):
        self.hot(False)
        e.acceptProposedAction()
        paths = [Path(u.toLocalFile()) for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.dropped(paths[0])

    def dropped(self, x):
        if (x / "保险库" / "map.enc").is_file():
            return self.open(T.Project(x))
        self.new(x)

    # ---- 打开 ----
    def new(self, src=""):
        d = NewDialog(src, self)
        if d.exec() == QDialog.Accepted:
            self.launch(d.result_)

    def open_other(self):
        d = QFileDialog.getExistingDirectory(self, tr("选择项目文件夹（里面有“保险库”）"), str(T.base()))
        if not d:
            return
        if not (Path(d) / "保险库" / "map.enc").is_file():
            QMessageBox.information(self, tr("打开项目"), tr("这个文件夹不是项目（里面没有“保险库/map.enc”）。"))
            return
        T.remember(d)
        self.open(T.Project(d))

    def open(self, p):
        d = UnlockDialog(p, self)
        if d.exec() == QDialog.Accepted:
            self.launch(d.result_)

    def quick(self):
        d = OpenDialog(self)
        d.mode.setCurrentIndex(1)
        d.form.setRowVisible(d.mode, False)
        if d.exec() == QDialog.Accepted:
            self.launch(d.result_)

    def launch(self, result):
        self.win = Window(*result)
        self.win.setWindowFlags(Qt.Widget)
        self.win.closed.connect(self.back)
        self.pages.addWidget(self.win)
        self.pages.setCurrentWidget(self.win)
        self.rail.hide()
        self.setWindowTitle(tr("审计脱敏与还原 · %s") % (tr("快速处理") if result[0].quick else result[0].root.name))
        self.show()

    def back(self):
        w, self.win = self.win, None
        if w is not None:
            self.pages.removeWidget(w)
            w.deleteLater()
        self.setWindowTitle(tr("审计脱敏与还原"))
        self.rail.show()
        self.rail.select(0)
        self.pages.setCurrentIndex(0)
        self.refresh()
        self.show()

    def closeEvent(self, e):
        if self.win is not None:
            self.win.close()
            if self.win is not None:        # 项目窗口拒绝关闭（快速处理未确认）
                e.ignore()
                return
        e.accept()


class Welcome(QDialog):
    """第一次打开时的新手引导：这是什么、怎么用、选内置词库、名字和密码。"""
    PAGES = (
        ("shield", tr("欢迎使用审计脱敏与还原"),
         tr("把审计资料交给 AI 之前，先把公司名、人名、金额、账号等换成【公司0001】这样的占位符；"
         "AI 回答后，再在同一个项目里换回真实名称。\n\n全程在这台电脑上完成，不联网，不上传任何内容。"
         "原件只读，不复制、不修改。涉密项目不得使用本工具。")),
        ("list", tr("三步完成一次"),
         tr("① 复核：左边原文，中间是 AI 会看到的内容，右边列出每一处替换。“可能漏掉”的词要先确认，再逐份放行。\n\n"
         "② 交给 AI：勾选放行的文件，复制或导出外发包。每次外发自动记一个批次。\n\n"
         "③ 还原：粘贴 AI 的回答，占位符换回原名；AI 编出来的、没发过的编号会标出来。\n\n"
         "随时点项目顶部的“记录与追溯”，查看每个占位符的来龙去脉和全部操作记录。")),
        ("book", tr("选择内置词库"), ""),
        ("lock", tr("最后两件事"), ""),
    )

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("新手引导"))
        self.setMinimumSize(620, 470)
        from chameleon import lexicon as L
        self.L = L
        self.stack = QStackedWidget()
        self.boxes = {}
        from PySide6.QtWidgets import QCheckBox, QLineEdit
        for i, (ic, title, text) in enumerate(self.PAGES):
            w = QWidget()
            lay = QVBoxLayout(w)
            lay.setContentsMargins(6, 6, 6, 6)
            lay.setSpacing(12)
            lay.addLayout(hbox(icon_label(ic, theme.c("primary"), 28), label(title, "h1", wrap=False), stretch_at=2))
            if text:
                lay.addWidget(label(text))
            if i == 2:
                lay.addWidget(label(tr("内置词库随软件提供，所有项目都会用。以后可以在左侧“词库”里随时开关、复制修改，"
                                    "也可以导入自己整理的客户名单（Excel）。"), "muted"))
                for g in L.groups():
                    if g.builtin:
                        b = QCheckBox(tr("%s（%d 条，%s）") % (g.title, len(g.rows), tr("替换") if g.type == "mask" else tr("保留不替换")))
                        b.setChecked(g.on)
                        b.setToolTip(g.about)
                        self.boxes[g.name] = b
                        lay.addWidget(b)
                        lay.addWidget(label(g.about, "faint"))
            if i == 3:
                self.who = QLineEdit(settings().value("who", ""))
                self.who.setPlaceholderText(tr("不填则用电脑登录名：%s") % me())
                lay.addWidget(label(tr("你的名字"), "h3"))
                lay.addWidget(label(tr("只写进操作日志（谁放行、谁外发），方便放进底稿。"), "muted"))
                lay.addWidget(self.who)
                lay.addWidget(label(tr("项目密码"), "h3"))
                lay.addWidget(label(tr("每个项目一个密码，用来加密映射表。还原 AI 回答时要用，丢了就无法还原。"
                                    "可以勾选“记住密码”存进系统钥匙串，但请另外保管一份。"), "muted"))
            lay.addStretch()
            self.stack.addWidget(w)
        self.dots = label("", "faint", wrap=False)
        self.prev_btn = button(tr("上一步"), lambda: self.go(-1))
        self.next_btn = button(tr("下一步"), lambda: self.go(1), "primary")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 18)
        lay.addWidget(self.stack, 1)
        lay.addLayout(hbox(self.dots, button(tr("跳过"), self.finish, "ghost"), self.prev_btn, self.next_btn, stretch_at=1))
        self.go(0)

    def go(self, d):
        i = self.stack.currentIndex() + d
        if i >= self.stack.count():
            return self.finish()
        self.stack.setCurrentIndex(i)
        self.prev_btn.setEnabled(i > 0)
        self.next_btn.setText(tr("开始使用") if i == self.stack.count() - 1 else tr("下一步"))
        self.dots.setText("  ".join("●" if j == i else "○" for j in range(self.stack.count())))

    def finish(self):
        for name, b in self.boxes.items():
            self.L.set_on(name, b.isChecked())
        if self.who.text().strip():
            settings().setValue("who", self.who.text().strip())
        settings().setValue("welcomed", VERSION)
        self.accept()


def main():
    import sys
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(VERSION)
    from pathlib import Path
    from PySide6.QtGui import QIcon
    icon = Path(__file__).resolve().parent / "assets" / "app.png"
    if icon.exists():
        app.setWindowIcon(QIcon(str(icon)))
    theme.apply(app, settings().value("theme", "light"), settings().value("text_size", "normal"))
    h = Home()
    h.show()
    if not settings().value("welcomed", ""):
        Welcome(h).exec()
        h.refresh()
    sys.exit(app.exec())
