"""界面测试。全部为虚构数据。"""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from chameleon import engine as E
from chameleon import tuomin as T
from chameleon.app import dialogs, project, theme
from test_tuomin import LINES, SECRETS, pdf, wm_pdf

app = QApplication.instance() or QApplication([])
app.setStyle("Fusion")
app.setStyleSheet(theme.qss("light"))
PW = "fictional-pass-123"


@pytest.fixture
def win(tmp_path, monkeypatch):
    for n in ("information", "warning"):
        monkeypatch.setattr(QMessageBox, n, lambda *a: None)
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    p = T.create(tmp_path / "项目甲")
    p.add_term("公司", "北京华澄精密制造有限公司", ["华澄精密", "华澄"])
    w = project.Window(p, PW, "甲", E.Vault())
    w.show()
    yield w
    w.close()


def wait(w):
    for _ in range(1200):
        if w.worker is None and not w.pending:
            return
        QTest.qWait(50)
    raise AssertionError("处理超时")


def drop(w, *paths):
    m = QMimeData()
    m.setUrls([QUrl.fromLocalFile(str(x)) for x in paths])
    w.dropEvent(QDropEvent(QPointF(5, 5), Qt.CopyAction, m, Qt.LeftButton, Qt.NoModifier))
    wait(w)


def test_drop_shows_result_then_release_copy_restore(win, tmp_path):
    d = tmp_path / "资料"
    d.mkdir()
    pdf(d / "a.pdf", LINES)
    wm_pdf(d / "b.pdf", "仅供王小明查阅")
    (d / "c.pptx").write_bytes(b"x")
    drop(win, d)
    assert [win.state(f) for f in win.files] == ["wait", "wait"]
    assert "华澄" in win.orig.toPlainText()
    for s in SECRETS:
        assert s not in win.mask.toPlainText()
    assert not list(win.p.src.iterdir())                # 不复制原件
    assert not win.copy_btn.isEnabled()
    QApplication.clipboard().setText("x")
    for pane in (win.orig, win.mask):
        pane.selectAll()
        QTest.keyClick(pane, Qt.Key_C, Qt.ControlModifier)
    assert QApplication.clipboard().text() == "x"       # 未放行不能复制
    win.release_current()
    assert win.current().name == "b.pdf"
    assert "仅供王小明查阅" in win.info.text()
    if os.environ.get("SHOT"):
        QTest.qWait(200)
        win.grab().save(os.environ["SHOT"])
    win.list.setCurrentRow(0)
    win.copy_current()
    assert "【公司0001】" in QApplication.clipboard().text()
    win.ai.setPlainText("【公司0001】没问题 【人员9999】")
    assert "北京华澄精密制造有限公司没问题" in win.back.toPlainText() and "9999" in win.warn.text()
    # 补文件后，内容没变的已放行文件保持放行
    pdf(tmp_path / "z.pdf", ["这是另外一份普通的测试文件内容,没有敏感信息,长度足够"])
    drop(win, tmp_path / "z.pdf")
    assert [win.state(f) for f in win.files] == ["done", "wait", "wait"]
    # 加词库后自动重跑，旧放行作废
    win.save_term("其他", "商业秘密")
    wait(win)
    assert "商业秘密" not in win.mask.toPlainText() and win.state(win.files[0]) == "wait"
    # 重新打开项目
    w2 = project.Window(win.p, PW, "甲", T.open_vault(win.p, PW))
    wait(w2)
    assert len(w2.results) == 3
    w2.close()


def test_tampered_review_not_released(win, tmp_path):
    pdf(tmp_path / "a.pdf", LINES)
    drop(win, tmp_path / "a.pdf")
    (win.p.review / "文件0001.txt").write_text("干净但没看过", encoding="utf-8")
    win.release_current()
    assert not list(win.p.out.iterdir())


def test_secret_clears_everything(win, tmp_path):
    pdf(tmp_path / "a.pdf", LINES)
    drop(win, tmp_path / "a.pdf")
    win.release_current()
    assert list(win.p.out.iterdir())
    pdf(tmp_path / "b.pdf", ["秘密★10年", "普通内容文字"])
    drop(win, tmp_path / "b.pdf")
    assert win.banner.isVisible() and not win.files and not win.cache
    assert not win.orig.toPlainText() and not win.mask.toPlainText()
    assert not list(win.p.out.iterdir()) and not list(win.p.review.iterdir())


def test_image_watermark_button(win, tmp_path):
    wm_pdf(tmp_path / "a.pdf", "", "image")
    drop(win, tmp_path / "a.pdf")
    assert win.wm_btn.isVisible() and not win.ok_btn.isEnabled()
    win.check_wm()
    wait(win)
    assert win.ok_btn.isEnabled()


def test_remove_and_scan(win, tmp_path):
    pdf(tmp_path / "a.pdf", image=True)
    drop(win, tmp_path / "a.pdf")
    assert "需要文字识别" in win.info.text() and not win.ok_btn.isEnabled()
    win.remove_current()
    pdf(tmp_path / "b.pdf", LINES)
    drop(win, tmp_path / "b.pdf")
    assert win.results[win.files[0]]["fid"] == "文件0002"


def test_open_dialog(tmp_path):
    d = dialogs.OpenDialog()
    d.path.setText(str(tmp_path / "新"))
    d.who.setText("甲")
    d.full.setText("某某公司")
    d.pw.setText(PW)
    d.pw2.setText(PW)
    d.go()
    assert "涉密" in d.tip.text()
    d.safe.setChecked(True)
    d.go()
    assert d.result() == 1 and d.result_[0].vault.exists()
    d2 = dialogs.OpenDialog()
    d2.path.setText(str(tmp_path / "新"))
    d2.who.setText("甲")
    d2.safe.setChecked(True)
    d2.pw.setText("wrong-password")
    d2.go()
    assert "密码错误" in d2.tip.text()
    d2.path.setText(str(tmp_path / "OneDrive" / "x"))
    assert "网盘" in d2.tip.text()


def test_quick_mode_leaves_no_original_on_disk(tmp_path, monkeypatch):
    for n in ("information", "warning"):
        monkeypatch.setattr(QMessageBox, n, lambda *a: None)
    ans = [QMessageBox.No]
    monkeypatch.setattr(QMessageBox, "question", lambda *a: ans[0])
    d = dialogs.OpenDialog()
    d.quick_base = tmp_path / "快速"
    d.mode.setCurrentIndex(1)
    assert d.who.text()                 # 不用填，自动用本人
    d.go()
    assert "涉密" in d.tip.text()
    d.safe.setChecked(True)
    d.go()
    assert d.result() == 1
    w = project.Window(*d.result_)
    w.show()
    assert w.note.isVisible()
    pdf(tmp_path / "华澄.pdf", LINES)
    drop(w, tmp_path / "华澄.pdf")
    assert w.state(w.files[0]) == "wait"
    r = w.results[w.files[0]]
    assert "华澄精密" not in w.mask.toPlainText() or r["suspects"]
    if r["suspects"]:                   # 可能漏掉的没处理，不能放行
        assert w.inspector.sus.isVisible() and not w.ok_btn.isEnabled()
        w.release_current()
        assert w.state(w.files[0]) == "wait"
    w.save_term("公司", "华澄")
    wait(w)
    for s in SECRETS:
        assert s not in w.mask.toPlainText(), s
    w.release_current()
    w.ai.setPlainText("【公司0001】")
    assert "【" not in w.back.toPlainText()
    names = [x for x in d.quick_base.rglob("*") if x.is_file()]
    assert sorted(x.suffix for x in names) == [".jsonl", ".txt", ".txt"]
    for x in names:
        b = x.read_bytes()
        for s in SECRETS:
            assert s.encode("utf-8") not in b and s not in x.name
    w.close()
    assert w.isVisible()                # 关闭前提醒
    ans[0] = QMessageBox.Yes
    w.close()
    assert not w.isVisible()


def test_quick_mode_secret_and_suspect(tmp_path):
    p = T.create_quick(tmp_path / "q")
    pdf(tmp_path / "a.pdf", ["客户名称:北京启岳贸易有限公司", "本年向启岳销售商品,款项已经收回", "其余说明文字内容"])
    rs, v = T.run_project(p, "", [tmp_path / "a.pdf"])
    assert rs[0]["suspects"] == ["启岳"] and not p.vault.exists()
    pdf(tmp_path / "b.pdf", ["机密★", "普通内容文字"])
    with pytest.raises(T.Stop):
        T.run_project(p, "", [tmp_path / "a.pdf", tmp_path / "b.pdf"], v=v)
    assert not list(p.review.iterdir())
