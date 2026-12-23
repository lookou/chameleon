"""第 ① 步复核体验：检查器、两侧高亮、逐处查看、浮层加词与撤销、可能漏掉的确认、筛选。全部为虚构数据。"""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import openpyxl
import pytest
from PySide6.QtWidgets import QMessageBox, QPushButton

from chameleon import engine as E
from chameleon import tuomin as T
from PySide6.QtCore import Qt
from chameleon.app import project
from chameleon.app.widgets import Toast
from test_tuomin import LINES, pdf
from test_ui import PW, app, drop, wait  # noqa: F401


@pytest.fixture
def win(tmp_path, monkeypatch):
    for n in ("information", "warning"):
        monkeypatch.setattr(QMessageBox, n, lambda *a: None)
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    p = T.create(tmp_path / "项目乙")
    p.add_term("公司", "北京华澄精密制造有限公司", ["华澄精密", "华澄"])
    w = project.Window(p, PW, "甲", E.Vault())
    w.resize(1400, 860)
    w.show()
    yield w
    w.close()


def click_toast_action():
    for b in Toast.last.findChildren(QPushButton):
        b.click()
        return True
    return False


def test_inspector_lists_every_replacement_and_both_sides_highlight(win, tmp_path):
    pdf(tmp_path / "a.pdf", LINES)
    drop(win, tmp_path / "a.pdf")
    win.set_view("text")
    r = win.results[win.files[0]]
    masked = win.mask.toPlainText()
    assert sum(r["hits"].values()) == len(E.TOKEN.findall(masked)) > 5
    assert set(win.inspector.items) == set(r["hits"])                  # 每个占位符都在检查器里
    assert "确认 %d 处替换" % sum(r["hits"].values()) in win.ok_btn.text()
    # 原文一侧：简称“华澄精密”也按公司颜色标出
    orig = win.orig.toPlainText()
    t = next(t for t in r["hits"] if win.v.by_token[t] == "北京华澄精密制造有限公司")
    found = {orig[a:b] for a, b in win.ospans[t]}
    assert {"北京华澄精密制造有限公司", "华澄精密"} <= found
    assert len(win.orig.extraSelections()) >= sum(len(x) for x in win.ospans.values())
    # J / K 逐处查看：两侧同步到同一项
    win.step(1)
    assert win.pos == 0 and "第 1 / " in win.pos_label.text()
    a, b, tok = win.order[0]
    assert masked[a:b] == tok and win.inspector.tree.tree.currentItem().data(0, Qt.UserRole) == tok
    win.jump(t)
    a, b, _ = win.order[win.pos]
    assert masked[a:b] == t
    last = win.orig.extraSelections()[-1]
    sel = last.cursor.selectedText()
    assert sel in r["surf"][t]
    win.step(-1)
    assert win.pos == (win.order.index((a, b, t)) - 1) % len(win.order)


def test_popover_add_term_then_undo(win, tmp_path):
    pdf(tmp_path / "a.pdf", ["本年度与远航物流签订运输合同,金额较小", "其余说明文字内容"])
    drop(win, tmp_path / "a.pdf")
    win.release_current()
    assert win.state(win.files[0]) == "done"
    pop = win.open_term("远航物流")
    pop.kind.setCurrentText("公司")
    pop.go()
    wait(win)
    assert "远航物流" not in win.mask.toPlainText()
    assert win.state(win.files[0]) == "wait"                           # 内容变了，旧放行作废
    assert any(f == "远航物流" for _, f, _ in win.p.own_terms())
    assert click_toast_action()                                         # 撤销
    wait(win)
    assert "远航物流" in win.mask.toPlainText()
    assert not any(f == "远航物流" for _, f, _ in win.p.own_terms())
    assert "远航物流" not in win.v.by_token.values()                    # 没放行出去的占位符删掉
    win.release_current()                                               # 撤销后可以重新放行
    assert win.state(win.files[0]) == "done"


def test_popover_guesses_alias_owner(win):
    pop = win.open_term("华澄")
    assert pop.same.currentData() == ("公司", "北京华澄精密制造有限公司")
    pop.text.setText("x")
    pop.go()
    assert pop.err.isVisible()
    pop.close()


def test_suspect_must_be_resolved_before_release(win, tmp_path):
    win.p.add_term("公司", "北京启岳贸易有限公司")
    pdf(tmp_path / "a.pdf", ["客户名称:北京启岳贸易有限公司", "本年向启岳销售商品,款项已经收回", "其余说明文字内容"])
    drop(win, tmp_path / "a.pdf")
    assert win.results[win.files[0]]["suspects"] == ["启岳"]
    assert win.inspector.sus.isVisible() and not win.ok_btn.isEnabled() and "可能漏掉" in win.ok_btn.text()
    win.set_filter("issue")
    assert win.current() == win.files[0]
    win.ignore_suspect("启岳")
    assert win.ok_btn.isEnabled() and not win.inspector.sus.isVisible()
    assert win.current() == win.files[0]                               # 处理完先留在眼前
    win.set_filter("issue")
    assert win.current() is None                                       # 不再算“有问题”
    win.set_filter("all")
    w2 = project.Window(win.p, PW, "甲", T.open_vault(win.p, PW))           # 确认结果存进加密映射表
    wait(w2)
    assert w2.results[w2.files[0]]["suspects"] == []
    w2.close()
    win.release_current()
    assert win.state(win.files[0]) == "done"
    log = (win.p.root / "操作日志.jsonl").read_text(encoding="utf-8")
    assert "suspect_ignored" in log and "启岳" not in log               # 日志不记原文


def test_filters(win, tmp_path):
    pdf(tmp_path / "a.pdf", LINES)
    pdf(tmp_path / "b.pdf", image=True)
    drop(win, tmp_path / "a.pdf", tmp_path / "b.pdf")
    win.list.setCurrentRow(0)
    win.release_current()
    win.set_filter("done")
    vis = [win.list.item(i).data(Qt.UserRole) for i in range(win.list.count()) if not win.list.item(i).isHidden()]
    assert [os.path.basename(x) for x in vis] == ["a.pdf"]
    assert win.filter_btns["issue"].text() == "有问题 1"
    win.set_filter("wait")
    assert win.current() is None and win.list_empty.isVisible()
    win.set_filter("all")


def test_excel_grid_marks_and_steps(win, tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["客户名称", "金额"])
    ws.append(["北京华澄精密制造有限公司", 1234.5])
    ws.append(["华澄精密", 88])
    wb.save(tmp_path / "表.xlsx")
    drop(win, tmp_path / "表.xlsx")
    assert win.stack.currentIndex() == 1 and win.order
    assert win.m1.marks                                                 # 原表一侧按结果标色
    win.step(1)
    si, ri, ci, tok = win.order[0]
    assert win.gmask.currentIndex().row() == ri and tok in win.m2.rows[ri][ci]
