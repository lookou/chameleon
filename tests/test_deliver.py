"""第 ② 步外发与第 ③ 步还原核对。全部为虚构数据。"""
import os
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QMessageBox

from chameleon import engine as E
from chameleon import restore as R
from chameleon import tuomin as T
from chameleon.app import project
from test_tuomin import LINES, SECRETS, pdf
from test_ui import PW, app, drop, wait  # noqa: F401


@pytest.fixture
def win(tmp_path, monkeypatch):
    for n in ("information", "warning"):
        monkeypatch.setattr(QMessageBox, n, lambda *a: None)
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda u: opened.append(u))
    p = T.create(tmp_path / "项目丙")
    p.add_term("公司", "北京华澄精密制造有限公司", ["华澄精密", "华澄"])
    p.add_term("公司", "上海远航物流有限公司", ["远航物流"])
    w = project.Window(p, PW, "甲", E.Vault())
    w.opened = opened
    w.show()
    pdf(tmp_path / "a.pdf", LINES)
    pdf(tmp_path / "b.pdf", ["本年度与远航物流签订运输合同,金额较小", "其余说明文字内容"])
    drop(w, tmp_path / "a.pdf", tmp_path / "b.pdf")
    for i in range(2):
        w.list.setCurrentRow(i)
        w.release_current()
    assert all(w.state(f) == "done" for f in w.files)
    w.step_btns[1].click()
    yield w
    w.close()


def items(w):
    return [w.give_list.item(i) for i in range(w.give_list.count())]


def token_of(w, name):
    return next(t for t, o in w.v.by_token.items() if o == name)


def test_copy_selected_records_batch(win):
    assert [i.checkState() for i in items(win)] == [Qt.Checked, Qt.Checked]
    items(win)[1].setCheckState(Qt.Unchecked)
    assert "已选 1 / 2" in win.sel_label.text()
    win.copy_all()
    clip = QApplication.clipboard().text()
    assert "===== 文件0001 =====" in clip and "文件0002" not in clip
    b = T.batches(win.p)
    assert len(b) == 1 and list(b[0]["files"]) == ["文件0001"] and b[0]["method"] == "复制" and b[0]["by"] == "甲"
    raw = (win.p.root / T.SEND_LOG).read_text(encoding="utf-8")
    for s in SECRETS + ["a.pdf"]:
        assert s not in raw                                    # 外发记录不含原文和原文件名
    texts = [i.text() for i in items(win)]
    assert "已外发 · 批次 1" in texts[0] and "未外发" in texts[1]
    # 默认只勾还没外发的
    assert [i.checkState() for i in items(win)] == [Qt.Unchecked, Qt.Checked]
    assert "批次 1" in win.send_list.item(0).text()


def test_export_zip_has_only_masked_files(win, tmp_path):
    out = win.export_pkg(tmp_path / "包.zip")
    with zipfile.ZipFile(out) as z:
        names = sorted(z.namelist())
        assert names == ["文件0001.txt", "文件0002.txt", "请先读我_给AI的说明.txt"]
        body = b"".join(z.read(n) for n in names).decode("utf-8")
    for s in SECRETS + ["远航"]:
        assert s not in body
    assert "占位符" in body
    assert T.batches(win.p)[0]["method"] == "外发包"


def test_open_folder_counts_as_possible_send_once(win):
    win.open_out()
    win.open_out()
    b = T.batches(win.p)
    assert len(b) == 1 and len(b[0]["files"]) == 2 and "可能外发" in b[0]["method"]
    assert len(win.opened) == 2


def test_restore_flags_unknown_unsent_and_loose(win):
    items(win)[1].setCheckState(Qt.Unchecked)
    win.copy_all()                                            # 只发了文件0001
    a = token_of(win, "北京华澄精密制造有限公司")
    b = token_of(win, "上海远航物流有限公司")                 # 只在文件0002，没发过
    loose = "[%s %s]" % (a[1:3], a[3:-1])
    win.tabs.setCurrentIndex(2)
    win.ai.setPlainText("结论：%s 与 %s 有往来；%s；【人员9999】" % (a, b, loose))
    out = win.back.toPlainText()
    assert out.count("北京华澄精密制造有限公司") == 2 and "上海远航物流有限公司" in out and "【人员9999】" in out
    assert win.r_bad.isVisible() and "1 个编号本项目里没有" in win.r_bad.title.text()
    assert win.r_unsent.isVisible() and "1 个编号没发给过" in win.r_unsent.title.text()
    assert "AI 改了格式" in win.r_ok.text() and any("9999" in win.r_issue.item(i).text() for i in range(win.r_issue.count()))
    assert win.r_issue.count() == 2
    win.goto_issue(win.r_issue.item(1))
    assert win.back.textCursor().selectedText() == "上海远航物流有限公司"
    states = sorted(m[4] for m in win.rmarks)
    assert states == ["ok", "ok", "unknown", "unsent"]


def test_restore_without_send_record_says_so(win):
    win.tabs.setCurrentIndex(2)
    win.ai.setPlainText(token_of(win, "上海远航物流有限公司"))
    assert not win.r_unsent.isVisible() and "还没有外发记录" in win.warn.text()


def test_restored_files_are_not_reprocessed(win, tmp_path):
    win.copy_all()
    f = tmp_path / "回答.txt"
    f.write_text("见 " + token_of(win, "北京华澄精密制造有限公司"), encoding="utf-8")
    win.tabs.setCurrentIndex(2)
    win.restore_files([str(f)])
    done = list(win.p.restored.glob("*_已还原*"))
    assert len(done) == 1 and "北京华澄" in done[0].read_text(encoding="utf-8")
    assert "北京华澄精密制造有限公司" in win.back.toPlainText()
    win.restore_files([str(done[0])])                          # 还原结果不再还原
    assert "已经是还原结果" in win.warn.text()
    n = len(win.files)
    win.tabs.setCurrentIndex(0)
    win.add([str(done[0])])                                    # 也不能拖回第 ① 步
    assert len(win.files) == n


def test_changed_content_needs_resend(win):
    win.copy_all()
    win.tabs.setCurrentIndex(0)
    win.save_term("其他", "运输合同")
    wait(win)
    win.list.setCurrentRow(1)
    win.release_current()
    win.step_btns[1].click()
    texts = [i.text() for i in items(win)]
    assert "已外发 · 批次 1" in texts[0] and "内容已更新" in texts[1]
    assert [i.checkState() for i in items(win)] == [Qt.Unchecked, Qt.Checked]


def test_check_function():
    v = E.Vault()
    t = v.token("公司", "某某", "某某有限公司")
    out, marks, s = R.check("%s 和 【公司0099】" % t, v, sent=set())
    assert out.startswith("某某有限公司") and s["unsent"] == [t] and s["unknown"] == ["【公司0099】"]
