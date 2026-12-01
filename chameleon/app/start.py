"""不弹对话框的引导：开始卡片、放行前补齐、首页三步上手、打开项目。

原则：用户少填，必要的东西到真正需要的那一刻再问（见 README“设计原则”）。
"""
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QFrame, QHBoxLayout, QLineEdit, QRadioButton, QVBoxLayout,
                               QSizePolicy, QWidget)

from chameleon import engine as E
from chameleon import sheets as S
from chameleon import words as WD
from chameleon.i18n import tr

from . import keychain, theme
from .widgets import ClickLabel, button, hbox, icon_label, label

DECLARE = tr("确认不含涉密文件，开始脱敏")


def split_alias(text):
    return [x.strip() for x in text.replace("，", ",").replace("、", ",").split(",") if x.strip()]


def summary(files):
    """“PDF 8 · Excel 3 · Word 1”"""
    n = {"PDF": 0, "Excel": 0, "Word": 0, "CSV": 0}
    for f in files:
        ext = Path(f).suffix.lower()
        if ext == ".csv":
            n["CSV"] += 1
        elif ext in S.EXT:
            n["Excel"] += 1
        elif ext in WD.EXT:
            n["Word"] += 1
        else:
            n["PDF"] += 1
    return " · ".join("%s %d" % (k, v) for k, v in n.items() if v)


def centered(w, width=640):
    box = QWidget()
    lay = QHBoxLayout(box)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.addStretch()
    w.setMaximumWidth(width)
    lay.addWidget(w, 1)
    lay.addStretch()
    return box


class EntityFields(QWidget):
    """被审计单位：全称、简称。"""

    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.full, self.alias = QLineEdit(), QLineEdit()
        self.full.setPlaceholderText(tr("全称，例如：北京某某有限公司"))
        self.alias.setPlaceholderText(tr("简称，多个用逗号隔开（可不填）"))
        lay.addWidget(self.full)
        lay.addWidget(self.alias)

    def value(self):
        full, alias = self.full.text().strip(), split_alias(self.alias.text())
        return full, alias


class StartCard(QWidget):
    """项目刚打开、还没开始处理时：放原件、（可选）填被审计单位、一键确认开始。"""
    start = Signal(str, list)
    pick_dir = Signal()
    pick_files = Signal()

    def __init__(self):
        super().__init__()
        body = QFrame(objectName="card")
        lay = QVBoxLayout(body)
        lay.setContentsMargins(28, 24, 28, 22)
        lay.setSpacing(12)
        self.title = label("", "h1")
        lay.addLayout(hbox(icon_label("upload", theme.c("primary"), 26), self.title, stretch_at=2))
        self.drop = ClickLabel(tr("把放原件的文件夹或文件拖到这里　·　或点这里选择"), "bigdrop")
        self.drop.clicked.connect(self.pick_dir.emit)
        lay.addWidget(self.drop)
        self.files = label("", "muted", wrap=False)
        self.more = button(tr("添加文件…"), self.pick_files.emit, "ghost", "plus")
        self.more_dir = button(tr("添加文件夹…"), self.pick_dir.emit, "ghost", "folder")
        self.files_row = QWidget()
        self.files_row.setLayout(hbox(self.files, self.more_dir, self.more, stretch_at=1))
        lay.addWidget(self.files_row)
        self.entity_btn = button(tr("＋ 填写被审计单位（可选，填了更不容易漏掉简称）"), self.toggle_entity, "ghost")
        lay.addWidget(self.entity_btn, 0, Qt.AlignLeft)
        self.entity = EntityFields()
        self.entity.hide()
        lay.addWidget(self.entity)
        self.tip = label("", "error")
        self.tip.hide()
        lay.addWidget(self.tip)
        self.go_btn = button(DECLARE, self.go, "primary", "check")
        lay.addWidget(self.go_btn, 0, Qt.AlignLeft)
        lay.addWidget(label(tr("原件只读，不复制、不修改；全程在这台电脑上处理，不联网。涉密项目不能使用本工具。"), "faint"))
        outer = QVBoxLayout(self)
        outer.addStretch()
        outer.addWidget(centered(body))
        outer.addStretch(2)
        self.set_files([])

    def toggle_entity(self):
        self.entity.setVisible(not self.entity.isVisible())
        if self.entity.isVisible():
            self.entity.full.setFocus()

    def set_files(self, files, ready=False):
        """ready：已经确认开始过（之后拖进来的文件直接处理），只剩放原件这一件事。"""
        has = bool(files)
        self.title.setText(tr("准备好了：%d 份文件") % len(files) if has else tr("把原件放进来"))
        self.drop.setVisible(not has)
        self.files_row.setVisible(has)
        self.files.setText(summary(files))
        self.go_btn.setEnabled(has)
        self.go_btn.setVisible(not ready)
        self.entity_btn.setVisible(not ready)
        if ready:
            self.entity.hide()

    def go(self):
        full, alias = self.entity.value()
        if full and len(full) < 2 or any(len(a) < 2 for a in alias):
            self.tip.setText(tr("名称至少 2 个字"))
            self.tip.show()
            return
        if E.secret_name(full):
            self.tip.setText(tr("名称含涉密字样，涉密项目不能使用本工具"))
            self.tip.show()
            return
        self.tip.hide()
        self.start.emit(full, alias)


class ReleaseGate(QFrame):
    """第一次放行前，只在缺什么时问什么：被审计单位、密码（可不设）。"""
    done = Signal(dict)
    cancel = Signal()
    shown = Signal(bool)          # 显示时让出位置（文件预览先收起来），否则会被挤扁

    def __init__(self):
        super().__init__(objectName="card")
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        self.need_entity = self.need_pw = False
        lay.setSpacing(8)
        self.title = label("", "h2")
        lay.addWidget(self.title)
        # 被审计单位
        self.ent = QWidget()
        el = QVBoxLayout(self.ent)
        el.setContentsMargins(0, 0, 0, 0)
        el.setSpacing(6)
        el.addWidget(label(tr("被审计单位是哪家？"), "h3"))
        el.addWidget(label(tr("填了以后，它的简称漏掉时软件能提醒你。点一个文件里找到的名称，或自己填。"), "muted"))
        self.chips = QHBoxLayout()
        self.chips.setSpacing(6)
        el.addLayout(self.chips)
        self.entity = EntityFields()
        el.addWidget(self.entity)
        self.none = QCheckBox(tr("这些文件不属于某一家单位，不用填"))
        el.addWidget(self.none)
        lay.addWidget(self.ent)
        # 密码
        self.pwbox = QWidget()
        pl = QVBoxLayout(self.pwbox)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(6)
        pl.addWidget(label(tr("还原 AI 回答时怎么开锁？"), "h3"))
        self.device = QRadioButton(tr("不设密码：只在这台电脑上还原（推荐，什么都不用记）"))
        self.own = QRadioButton(tr("设一个密码：换一台电脑也能还原"))
        g = QButtonGroup(self)
        g.addButton(self.device)
        g.addButton(self.own)
        self.pw, self.pw2 = QLineEdit(), QLineEdit()
        for x in (self.pw, self.pw2):
            x.setEchoMode(QLineEdit.Password)
        self.pw.setPlaceholderText(tr("至少 10 位"))
        self.pw2.setPlaceholderText(tr("再输一次"))
        self.keep = QCheckBox(tr("在这台电脑上记住，打开时不用再输"))
        self.keep.setChecked(True)
        self.fields = QWidget()
        fl = QVBoxLayout(self.fields)
        fl.setContentsMargins(22, 0, 0, 0)
        fl.setSpacing(6)
        fl.addWidget(self.pw)
        fl.addWidget(self.pw2)
        fl.addWidget(self.keep)
        fl.addWidget(label(tr("密码丢了就无法还原，请另外抄一份放在安全的地方。"), "faint"))
        for x in (self.device, self.own, self.fields):
            pl.addWidget(x)
        self.own.toggled.connect(self.fields.setVisible)
        lay.addWidget(self.pwbox)
        self.tip = label("", "error")
        self.tip.hide()
        lay.addWidget(self.tip)
        self.ok = button(tr("保存并放行"), self.go, "primary", "check")
        lay.addLayout(hbox(button(tr("取消"), self.cancel.emit, "ghost"), self.ok, stretch_at=0))
        self.hide()

    def open(self, entity, password, names=(), release=True):
        """entity / password：这两样是否还缺。names：文件里自动找到的公司名（按出现次数）。
        release：是放行时问的（按钮是“保存并放行”），还是用户自己点开的（按钮是“保存”）。"""
        self.need_entity, self.need_pw = entity, password
        n = int(entity) + int(password)
        if release:
            self.title.setText(tr("放行前还差 %d 件事") % n if n > 1 else tr("放行前还差 1 件事"))
        else:
            self.title.setText(tr("被审计单位"))
        self.ok.setText(tr("保存并放行") if release else tr("保存"))
        self.ent.setVisible(entity)
        while self.chips.count():
            w = self.chips.takeAt(0).widget()
            if w:
                w.deleteLater()
        for name in list(names)[:3]:
            self.chips.addWidget(button(name, lambda *_, x=name: self.pick(x)))
        self.chips.addStretch()
        self.pwbox.setVisible(password)
        can = keychain.available()
        self.device.setVisible(can)
        (self.device if can else self.own).setChecked(True)
        self.fields.setVisible(not can)
        self.keep.setVisible(can)
        self.tip.hide()
        self.show()

    def showEvent(self, e):
        super().showEvent(e)
        self.shown.emit(True)

    def hideEvent(self, e):
        super().hideEvent(e)
        self.shown.emit(False)

    def pick(self, name):
        self.entity.full.setText(name)
        core = E.core_names(name)
        if core and core != name and len(core) >= 2 and not self.entity.alias.text().strip():
            self.entity.alias.setText(core)
        self.none.setChecked(False)

    def fail(self, msg):
        self.tip.setText(msg)
        self.tip.show()

    def go(self):
        out = {}
        if self.need_entity:
            full, alias = self.entity.value()
            if not full and not alias and not self.none.isChecked():
                return self.fail(tr("请点一个名称、自己填写，或勾选“不属于某一家单位”"))
            if (full and len(full) < 2) or any(len(a) < 2 for a in alias):
                return self.fail(tr("名称至少 2 个字"))
            out["entity"] = None if self.none.isChecked() and not (full or alias) else (full or alias[0], alias)
        if self.need_pw:
            if self.device.isChecked():
                out["password"] = None
            else:
                pw = self.pw.text()
                if len(pw) < 10:
                    return self.fail(tr("密码至少 10 位"))
                if pw != self.pw2.text():
                    return self.fail(tr("两次密码不一致"))
                out["password"] = pw
                out["keep"] = self.keep.isChecked() and keychain.available()
        self.tip.hide()
        self.done.emit(out)


class GuidePanel(QWidget):
    """首页还没有项目时（和“帮助”页）：三步上手。"""

    def __init__(self, open_dir=None, sample=None):
        super().__init__()
        body = QFrame(objectName="card")
        lay = QVBoxLayout(body)
        lay.setContentsMargins(28, 24, 28, 24)
        lay.setSpacing(14)
        lay.addLayout(hbox(icon_label("shield", theme.c("primary"), 28), label(tr("三步上手"), "h1", wrap=False),
                           stretch_at=2))
        for no, title, text in (
                ("1", tr("打开放原件的文件夹"), tr("文件夹名就是项目名。也可以打开单个文件，或直接拖进窗口。原件只读，不会被修改。")),
                ("2", tr("复核后交给 AI"), tr("公司名、人名、金额、账号会换成【公司0001】这样的编号。照着每份文件上方的“下一步”提示做，看完放行，再复制给 AI。")),
                ("3", tr("还原 AI 的回答"), tr("把 AI 的回答粘贴回来，编号换回真实名称；需要计算的金额由软件在本机算出。"))):
            num = label(no, "stepno", wrap=False)
            num.setAlignment(Qt.AlignCenter)
            num.setFixedSize(28, 28)
            col = QVBoxLayout()
            col.setSpacing(2)
            col.addWidget(label(title, "h3"))
            col.addWidget(label(text, "muted"))
            row = QHBoxLayout()
            row.setSpacing(12)
            row.addWidget(num, 0, Qt.AlignTop)
            row.addLayout(col, 1)
            lay.addLayout(row)
        lay.addWidget(label(tr("内置词库（央企、银行、监管机构等）已经启用，可在左侧“词库”里调整。全程不联网；涉密项目不能使用本工具。"),
                            "faint"))
        self.buttons = []
        if open_dir or sample:
            row = []
            if open_dir:
                b = button(tr("打开文件夹…"), open_dir, "primary", "folder")
                row.append(b)
            if sample:
                row.append(button(tr("用示例项目练一练"), sample, "", "sparkle"))
            self.buttons = row
            lay.addLayout(hbox(*row, stretch_at=len(row)))
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addStretch()
        outer.addWidget(centered(body, 680))
        outer.addStretch(2)


class UnlockPage(QWidget):
    """打开已有项目：页内，不弹窗。钥匙串里有密码时只要点一下。"""
    opened = Signal(object)        # (项目, 密码, 映射表)
    back = Signal()

    def __init__(self, p):
        super().__init__()
        from chameleon import restore as R
        from chameleon import tuomin as T
        self.T, self.p = T, p
        saved = keychain.get(p.root)
        self.from_file = not saved and bool(R.saved_password(p.root))
        self.saved = bool(saved)
        self.lost = p.device_key and not saved
        bar = QFrame(objectName="topbar")
        tl = QHBoxLayout(bar)
        tl.setContentsMargins(12, 10, 16, 10)
        tl.addWidget(button(tr("项目"), self.back.emit, "ghost", "back"))
        tl.addStretch()
        body = QFrame(objectName="card")
        lay = QVBoxLayout(body)
        lay.setContentsMargins(28, 24, 28, 22)
        lay.setSpacing(10)
        lay.addLayout(hbox(icon_label("lock", theme.c("primary"), 26), label(p.root.name, "h1", wrap=False), stretch_at=2))
        lay.addWidget(label(tr("原件：%s") % (p.source() or tr("拖入的文件")), "muted"))
        self.pw = QLineEdit(saved or R.saved_password(p.root))
        self.pw.setEchoMode(QLineEdit.Password)
        self.pw.setPlaceholderText(tr("项目密码"))
        self.pw.returnPressed.connect(self.go)
        self.keep = QCheckBox(tr("在这台电脑上记住密码"))
        self.keep.setChecked(self.saved or self.from_file)
        self.tip = label("", "error")
        self.tip.hide()
        self.ok = button(tr("确认不含涉密文件，打开"), self.go, "primary", "check")
        self.ok.setDefault(True)
        if self.lost:
            lay.addWidget(label(tr("这个项目没有设密码，只能在建立它的那台电脑、那个登录账号上打开和还原。"
                                   "这台电脑上找不到它的密钥。"), "warnbox"))
            self.ok.setEnabled(False)
        elif self.saved:
            lay.addWidget(label(tr("密码已记在这台电脑上，点下面的按钮就能打开。"), "okbox"))
        else:
            lay.addWidget(self.pw)
            if keychain.available():
                lay.addWidget(self.keep)
            if self.from_file:
                lay.addWidget(label(tr("已读取项目文件夹里的明文密码文件（%s）。建议勾选“记住密码”改存钥匙串，再自己删除那个文件。")
                                    % R.KEY_FILE, "note"))
        lay.addWidget(self.tip)
        lay.addWidget(self.ok, 0, Qt.AlignLeft)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(bar)
        outer.addStretch()
        outer.addWidget(centered(body, 560))
        outer.addStretch(2)

    def go(self):
        if self.lost:
            return
        from .dialogs import me
        pw = self.pw.text().strip()
        try:
            v = self.T.open_vault(self.p, pw)
            self.p.log("open", by=me(), declared_not_secret=True)
        except (self.T.Stop, OSError) as e:
            self.tip.setText(str(e))
            self.tip.show()
            return
        if not self.saved and not self.p.device_key:
            if self.keep.isChecked() and keychain.available():
                keychain.put(self.p.root, pw)
        self.opened.emit((self.p, pw, v))

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            return self.go()
        super().keyPressEvent(e)
