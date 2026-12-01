"""共用的小工具：操作日志里的“本人”、设置文件、项目计数、安装文字识别组件。

新建、打开项目都在窗口里完成（见 start.py），不再用对话框。
"""
from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QFileDialog

from chameleon import tuomin as T
from chameleon.i18n import tr


def me():
    """操作日志里记录“是谁做的”：电脑登录名，不用填写。"""
    try:
        import getpass
        return getpass.getuser() or tr("本人")
    except Exception:
        return tr("本人")


def settings():
    """设置存在工具自己的文件夹里（测试时是临时文件夹），不写系统偏好。"""
    return QSettings(str(T.base() / "设置.ini"), QSettings.IniFormat)


def counts(p):
    def n(d, pat):
        return len(list(d.glob(pat))) if d.is_dir() else 0
    return n(p.out, "文件*.txt"), n(p.restored, "*")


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
