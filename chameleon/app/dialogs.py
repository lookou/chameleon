"""新建、打开、快速处理。"""
from pathlib import Path

from PySide6.QtCore import (QSettings, Qt)
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget)

from chameleon import engine as E
from chameleon import restore as R
from chameleon import tuomin as T
from chameleon.i18n import tr

from . import keychain
from .widgets import (button, card, hbox, label)

SYNC = ("onedrive", "dropbox", "icloud", "mobile documents", "google drive", "googledrive", "坚果云", "nutstore",
        "百度网盘", "baidunetdisk", "wpsdrive", "wps云盘")


def me():
    """操作日志里记录“是谁放行的”。一个人用时就是自己：默认取电脑登录名，可在设置里改。"""
    name = (settings().value("who", "") or "").strip()
    if name:
        return name
    try:
        import getpass
        return getpass.getuser() or tr("本人")
    except Exception:
        return tr("本人")


class OpenDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("打开或新建项目"))
        self.setMinimumWidth(560)
        self.quick_base = T.base() / "快速处理"
        self.mode = QComboBox()
        self.mode.addItems([tr("按项目（有词库，可长期还原）"), tr("快速处理（不建项目，拖文件就处理）")])
        self.path = QLineEdit(str(T.base() / "新项目"))
        pick = QPushButton(tr("选择…"))
        pick.clicked.connect(self.pick)
        row = QWidget()
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.addWidget(self.path)
        rl.addWidget(pick)
        self.who, self.full, self.alias = QLineEdit(me()), QLineEdit(), QLineEdit()
        self.alias.setPlaceholderText(tr("多个简称用逗号隔开"))
        self.pw, self.pw2 = QLineEdit(), QLineEdit()
        for x in (self.pw, self.pw2):
            x.setEchoMode(QLineEdit.Password)
        self.pw.setPlaceholderText(tr("至少 10 位，丢失后无法还原"))
        self.safe = QCheckBox(tr("我确认：本项目不含涉密文件"))
        self.tip = QLabel()
        self.tip.setWordWrap(True)
        self.tip.setObjectName("error")
        self.form = QFormLayout()
        self.form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        self.row = row
        self.full.setPlaceholderText(tr("快速处理可不填，但强烈建议填"))
        for a, b in ((tr("方式"), self.mode), (tr("项目文件夹"), row), (tr("被审计单位全称"), self.full),
                     (tr("简称"), self.alias), (tr("项目密码"), self.pw), (tr("再输一次密码"), self.pw2), ("", self.safe)):
            self.form.addRow(a, b)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText(tr("进入"))
        bb.button(QDialogButtonBox.Cancel).setText(tr("取消"))
        bb.accepted.connect(self.go)
        bb.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(self.form)
        lay.addWidget(self.tip)
        lay.addWidget(bb)
        self.path.textChanged.connect(self.refresh)
        self.mode.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def pick(self):
        d = QFileDialog.getExistingDirectory(self, tr("选择项目文件夹"), str(Path.home()))
        if d:
            self.path.setText(d)

    def refresh(self):
        quick = self.mode.currentIndex() == 1
        self.exists = not quick and T.Project(self.path.text()).vault.exists()
        for x in (self.full, self.alias):
            self.form.setRowVisible(x, not self.exists)
        self.form.setRowVisible(self.row, not quick)
        self.form.setRowVisible(self.pw, not quick)
        self.form.setRowVisible(self.pw2, not quick and not self.exists)
        low = "" if quick else self.path.text().lower()
        self.tip.setText(tr("这个文件夹像是网盘同步目录，原文可能被上传，请换位置。") if any(k in low for k in SYNC) else "")

    def go(self):
        quick = self.mode.currentIndex() == 1
        root = str(self.quick_base) if quick else self.path.text().strip()
        pw, who, full = self.pw.text(), self.who.text().strip() or me(), self.full.text().strip()
        err = ""
        if any(k in root.lower() for k in SYNC):
            err = tr("请不要放在网盘同步目录")
        elif not root or E.secret_name(root):
            err = tr("项目文件夹为空或含涉密字样")
        elif not quick and len(pw) < 10:
            err = tr("密码至少 10 位")
        elif not quick and not self.exists and pw != self.pw2.text():
            err = tr("两次密码不一致")
        elif not quick and not self.exists and len(full) < 2:
            err = tr("请填写被审计单位全称")
        elif not self.safe.isChecked():
            err = tr("请确认不含涉密文件；涉密项目不能使用本工具")
        if not err:
            try:
                p = T.create_quick(root) if quick else T.create(root)
                v = T.open_vault(p, pw) if self.exists else E.Vault()
                if not self.exists:
                    alias = [x.strip() for x in self.alias.text().replace("，", ",").replace("、", ",").split(",")]
                    alias = [x for x in alias if x]
                    if full or alias:
                        p.add_term("公司", full or alias[0], alias)
                    p.save_vault(v, pw)
                p.log("open", by=who, quick=quick, declared_not_secret=True)
                self.result_ = (p, pw, who, v)
                self.accept()
                return
            except (T.Stop, OSError) as e:
                err = str(e)
        self.tip.setText(err)


def settings():
    """设置存在工具自己的文件夹里（测试时是临时文件夹），不写系统偏好。"""
    return QSettings(str(T.base() / "设置.ini"), QSettings.IniFormat)


def counts(p):
    def n(d, pat):
        return len(list(d.glob(pat))) if d.is_dir() else 0
    return n(p.out, "文件*.txt"), n(p.restored, "*")


def split_alias(text):
    return [x.strip() for x in text.replace("，", ",").replace("、", ",").split(",") if x.strip()]


class NewDialog(QDialog):
    """新建项目：一个项目 = 一个文件夹或一个文件。"""

    def __init__(self, src="", parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("新建项目"))
        self.setMinimumWidth(620)
        self.src, self.name = QLineEdit(), QLineEdit()
        self.src.setPlaceholderText(tr("拖到这里，或点右边按钮选择（也可以先不选，进入后再拖）"))
        self.src.textChanged.connect(self.auto_name)
        self.named = False
        self.name.textEdited.connect(lambda *_: setattr(self, "named", True))
        row = QWidget()
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.addWidget(self.src)
        rl.addWidget(button(tr("选文件夹…"), self.pick_dir))
        rl.addWidget(button(tr("选单个文件…"), self.pick_file))
        self.who = QLineEdit(me())          # 不再单独填写；只用于操作日志
        self.full, self.alias = QLineEdit(), QLineEdit()
        self.alias.setPlaceholderText(tr("多个简称用逗号隔开"))
        self.pw, self.pw2 = QLineEdit(), QLineEdit()
        for x in (self.pw, self.pw2):
            x.setEchoMode(QLineEdit.Password)
        self.pw.setPlaceholderText(tr("至少 10 位；还原时要用，丢失后无法还原"))
        self.keep_pw = QCheckBox(tr("在这台电脑上记住密码（存入系统钥匙串，打开项目时不用再输）"))
        self.keep_pw.setVisible(keychain.available())
        self.keep_pw.setChecked(keychain.available())      # 默认记住：忘了密码就没法还原
        self.safe = QCheckBox(tr("我确认：本项目不含涉密文件"))
        self.tip = QLabel()
        self.tip.setWordWrap(True)
        self.tip.setObjectName("error")
        self.setAcceptDrops(True)
        self.full.setPlaceholderText(tr("例如：北京某某有限公司"))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(12)
        lay.addWidget(label(tr("新建项目"), "h1"))
        sections = ((tr("1  原件在哪里"), tr("可以是文件夹（含子文件夹）或单个文件，原件不会被复制或修改"), ((tr("位置"), row), (tr("项目名称"), self.name))),
                    (tr("2  被审计单位"), tr("这些名称一定会被替换；左侧“词库”里启用的分组也会一起使用"), ((tr("全称"), self.full), (tr("简称"), self.alias))),
                    (tr("3  项目密码"), tr("还原 AI 回答时要用这个密码，丢失后无法还原。记在钥匙串里也请另外抄一份放在安全的地方"),
                     ((tr("密码"), self.pw), (tr("再输一次"), self.pw2), ("", self.keep_pw))))
        heads = []
        for title, hint, rows in sections:
            form = QFormLayout()
            form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
            form.setLabelAlignment(Qt.AlignRight)
            for a, b in rows:
                x = QLabel(a)
                x.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                heads.append(x)
                form.addRow(x, b)
            c, _ = card(label(title, "h2"), label(hint, "muted"), form, margins=14, spacing=6)
            lay.addWidget(c)
        # 三组的标签一样宽，按最长的一个（英文等语言比中文长）
        width = max([64] + [x.fontMetrics().horizontalAdvance(x.text()) + 8 for x in heads])
        for x in heads:
            x.setFixedWidth(width)
        lay.addWidget(self.safe)
        lay.addWidget(self.tip)
        ok = button(tr("建立并开始脱敏"), self.go, "primary")
        ok.setDefault(True)
        where = label("", "muted", wrap=False)
        where.setText(where.fontMetrics().elidedText(tr("项目保存在：%s") % T.base(), Qt.ElideMiddle, 300))
        where.setToolTip(str(T.base()))
        lay.addLayout(hbox(where, button(tr("取消"), self.reject), ok, stretch_at=1))
        self.src.setText(str(src) if src else "")

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        urls = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if urls:
            self.src.setText(urls[0])

    def auto_name(self):
        if not self.named and self.src.text().strip():
            self.name.setText(Path(self.src.text().strip()).stem)

    def pick_dir(self):
        d = QFileDialog.getExistingDirectory(self, tr("选择原件文件夹"), str(Path.home()))
        if d:
            self.src.setText(d)

    def pick_file(self):
        f = QFileDialog.getOpenFileName(self, tr("选择原件"), str(Path.home()),
                                        "PDF、Word、Excel、CSV (*.pdf *.docx *.docm *.doc *.xlsx *.xlsm *.xls *.csv *.PDF *.DOCX *.DOC *.XLSX *.XLS *.CSV)")[0]
        if f:
            self.src.setText(f)

    def go(self):
        src = Path(self.src.text().strip()) if self.src.text().strip() else None
        name, who, full = self.name.text().strip(), self.who.text().strip() or me(), self.full.text().strip()
        pw, alias = self.pw.text(), split_alias(self.alias.text())
        root = T.base() / name
        err = ""
        if not name or any(c in name for c in '/\\:*?"<>|') or name.startswith("."):
            err = tr("请填写项目名称（不能含 / \\ : * ? \" < > |）")
        elif E.secret_name(name) or (src and E.secret_name(str(src))):
            err = tr("项目名称或原件路径含涉密字样，涉密项目不能使用本工具")
        elif any(k in str(T.base()).lower() for k in SYNC):
            err = tr("项目位置像是网盘同步目录，原文可能被上传")
        elif src and not src.exists():
            err = tr("原件位置不存在")
        elif src and src.is_file() and not T.wanted(src):
            err = tr("只支持 PDF、Word（docx）、Excel（xlsx、xlsm、xls）、CSV")
        elif src and src.is_dir() and (root.resolve() == src.resolve() or src.resolve() in root.resolve().parents):
            err = tr("项目不能建在原件文件夹里面，请把原件放到别处")
        elif (root / "保险库" / "map.enc").exists():
            err = tr("同名项目已存在，请在项目列表里直接打开，或换个名称")
        elif len(pw) < 10:
            err = tr("密码至少 10 位")
        elif pw != self.pw2.text():
            err = tr("两次密码不一致")
        elif len(full) < 2 and not alias and not T.common_terms():
            err = tr("请填写被审计单位全称")
        elif not self.safe.isChecked():
            err = tr("请确认不含涉密文件；涉密项目不能使用本工具")
        if err:
            self.tip.setText(err)
            return
        try:
            p = T.create(root)
            p.set_source(src.resolve() if src else None)
            if full or alias:
                p.add_term("公司", full or alias[0], alias)
            v = E.Vault()
            p.save_vault(v, pw)
            p.log("open", by=who, declared_not_secret=True, new=True)
        except (T.Stop, OSError) as e:
            self.tip.setText(str(e))
            return
        if self.keep_pw.isChecked():
            keychain.put(p.root, pw)
        self.result_ = (p, pw, who, v)
        self.accept()


class UnlockDialog(QDialog):
    def __init__(self, p, parent=None):
        super().__init__(parent)
        self.p = p
        self.setWindowTitle(tr("打开项目 · %s") % p.root.name)
        self.setMinimumWidth(480)
        self.who = QLineEdit(me())
        saved = keychain.get(p.root)
        self.from_file = not saved and bool(R.saved_password(p.root))
        self.pw = QLineEdit(saved or R.saved_password(p.root))
        self.pw.setEchoMode(QLineEdit.Password)
        self.keep_pw = QCheckBox(tr("在这台电脑上记住密码（系统钥匙串）"))
        self.keep_pw.setChecked(bool(saved) or self.from_file)
        self.keep_pw.setVisible(keychain.available())
        self.saved = bool(saved)
        self.safe = QCheckBox(tr("我确认：本项目不含涉密文件"))
        self.tip = QLabel()
        self.tip.setWordWrap(True)
        self.tip.setObjectName("error")
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        form.addRow(tr("项目密码"), self.pw)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(10)
        lay.addWidget(label(p.root.name, "h1"))
        lay.addWidget(label(tr("原件：%s") % (p.source() or tr("拖入的文件")), "muted"))
        lay.addLayout(form)
        if self.saved:
            lay.addWidget(label(tr("已从系统钥匙串读取密码"), "okbox"))
        elif self.from_file:
            lay.addWidget(label(tr("已读取项目文件夹里的明文密码文件（%s）。建议勾选下面的“记住密码”改存钥匙串，"
                                "再自己删除那个文件。") % R.KEY_FILE, "note"))
        lay.addWidget(self.keep_pw)
        lay.addWidget(self.safe)
        lay.addWidget(self.tip)
        ok = button(tr("打开"), self.go, "primary")
        ok.setDefault(True)
        lay.addLayout(hbox(button(tr("取消"), self.reject), ok, stretch_at=0))

    def go(self):
        who = self.who.text().strip() or me()
        if not self.safe.isChecked():
            return self.tip.setText(tr("请确认不含涉密文件；涉密项目不能使用本工具"))
        try:
            v = T.open_vault(self.p, self.pw.text().strip())
            self.p.log("open", by=who, declared_not_secret=True)
        except (T.Stop, OSError) as e:
            return self.tip.setText(str(e))
        if self.keep_pw.isChecked():
            keychain.put(self.p.root, self.pw.text().strip())
        elif self.saved:
            keychain.forget(self.p.root)
        self.result_ = (self.p, self.pw.text().strip(), who, v)
        self.accept()



def install_ocr(parent, path=None, confirm=True):
    """安装文字识别组件（设置页和复核页共用）。没给路径时先在“下载”“桌面”等处找组件包，找到就一键安装。
    返回 (是否成功, 说明)。"""
    from chameleon import ocr as O
    from PySide6.QtCore import QThread
    from PySide6.QtWidgets import QMessageBox, QProgressDialog
    if not path and confirm:
        found = O.find_package()
        if found:
            box = QMessageBox(QMessageBox.Question, tr("文字识别"),
                              tr("找到了组件包：\n%s\n\n现在安装吗？大约需要 1 分钟。") % found, parent=parent)
            yes = box.addButton(tr("安装"), QMessageBox.AcceptRole)
            other = box.addButton(tr("选择其他文件…"), QMessageBox.ActionRole)
            box.addButton(tr("取消"), QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is yes:
                path = str(found)
            elif box.clickedButton() is not other:
                return False, ""
    if not path:
        path = QFileDialog.getOpenFileName(parent, tr("选择 OCR 组件包"), str(Path.home() / "Downloads"),
                                           tr("OCR 组件包 (*.zip)"))[0]
    if not path:
        return False, ""

    class Job(QThread):
        result = (False, "")

        def run(self):
            try:
                self.result = (True, O.install(path))
            except O.Error as e:
                self.result = (False, str(e))
            except Exception as e:
                from chameleon import errors
                self.result = (False, errors.friendly(e))
    job = Job()
    dlg = QProgressDialog(tr("正在安装并自检文字识别组件，约需 1 分钟…"), None, 0, 0, parent)
    dlg.setWindowTitle(tr("文字识别"))
    dlg.setMinimumDuration(0)
    job.finished.connect(dlg.close)
    job.start()
    if confirm:
        dlg.exec()
    job.wait()
    dlg.close()
    ok, msg = job.result
    if confirm:
        (QMessageBox.information if ok else QMessageBox.warning)(parent, tr("文字识别"), (tr("安装完成。") + msg) if ok else msg)
    return ok, msg
