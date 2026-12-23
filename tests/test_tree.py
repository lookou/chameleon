"""勾选树、导入导出、看哪边、放大缩小、第 ② ③ 步的新布局。全部为虚构数据。"""
import csv

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from chameleon import methods as M
from chameleon.app import theme
from chameleon.app.masktree import MaskTree, Row
from test_tuomin import LINES, pdf
from test_ui import app, drop, wait, win  # noqa: F401


def rows():
    return [("公司", [Row("【公司0001】", "甲公司"), Row("【公司0002】", "乙公司"), Row("【公司0003】", "丙公司")]),
            ("人员", [Row("【人员0001】", "张三", on=False, tone="off", new=True)])]


def test_type_row_is_all_some_or_none_and_changes_come_in_one_batch():
    t = MaskTree("mask")
    got = []
    t.toggled.connect(got.append)
    t.set_rows(rows(), {"公司": M.TOKEN, "人员": M.TOKEN})
    assert t.tops["公司"].checkState(0) == Qt.Checked and t.tops["人员"].checkState(0) == Qt.Unchecked
    t.items["【公司0002】"].setCheckState(0, Qt.Unchecked)
    assert t.tops["公司"].checkState(0) == Qt.PartiallyChecked
    t.flush()
    assert got == [{"【公司0002】": False}]
    t.tops["公司"].setCheckState(0, Qt.Unchecked)            # 整类：一次发出，不是一项一次
    t.flush()
    assert got[-1] == {"【公司0001】": False, "【公司0003】": False} and len(got) == 2
    assert "不遮 4" in t.fbtns["off"].text() and "新加 1" in t.fbtns["new"].text()


def test_shift_click_changes_the_whole_range(monkeypatch):
    t = MaskTree("mask")
    got = []
    t.toggled.connect(got.append)
    t.set_rows(rows())
    t.items["【公司0001】"].setCheckState(0, Qt.Unchecked)
    monkeypatch.setattr(QApplication, "keyboardModifiers", staticmethod(lambda: Qt.ShiftModifier))
    t.items["【公司0003】"].setCheckState(0, Qt.Unchecked)
    t.flush()
    assert got == [{"【公司0001】": False, "【公司0003】": False, "【公司0002】": False}]


def test_search_filter_and_restore_mode():
    t = MaskTree("mask")
    t.set_rows(rows())
    t.search.setText("乙")
    assert [k for k, it in t.items.items() if not it.isHidden()] == ["【公司0002】"] and t.tops["人员"].isHidden()
    t.search.setText("")
    t.set_filter("new")
    assert [k for k, it in t.items.items() if not it.isHidden()] == ["【人员0001】"]
    r = MaskTree("restore")
    assert set(r.fbtns) == {"all", "on", "off"} and r.all_btn is not None
    r.set_rows(rows())
    got = []
    r.toggled.connect(got.append)
    r.set_all(True)
    assert got == [{"【人员0001】": True}]


def test_tree_lists_the_whole_project_and_its_method_chips(win, tmp_path):  # noqa: F811
    pdf(tmp_path / "a.pdf", LINES)
    drop(win, tmp_path / "a.pdf")
    tree = win.inspector.tree
    r = win.results[win.files[0]]
    assert set(r["hits"]) <= set(tree.items)
    t = next(t for t, o in win.v.by_token.items() if o == "北京华澄精密制造有限公司")
    assert tree.items[t].data(0, Qt.UserRole + 3)                 # 项目词库里的：标“新加”
    chip = tree.tree.itemWidget(tree.tops["人员"], 1)
    assert chip.text().startswith(M.names()[M.TOKEN]) and len(chip.menu().actions()) >= 4
    win.set_side("mask")
    assert win.orig.parentWidget().isHidden() and not win.mask.parentWidget().isHidden()
    win.set_side("orig")
    assert win.mask.parentWidget().isHidden() and not win.orig.parentWidget().isHidden()
    win.set_side("both")
    assert not win.mask.parentWidget().isHidden() and not win.orig.parentWidget().isHidden()


def test_import_and_export_word_lists(win, tmp_path):  # noqa: F811
    pdf(tmp_path / "a.pdf", LINES + ["云帆项目已经启动"])
    drop(win, tmp_path / "a.pdf")
    src = tmp_path / "导入.csv"
    src.write_text("类型,全称,简称1\n项目,云帆项目,\n公司,北京华澄精密制造有限公司,\n人员,X\n", encoding="utf-8")
    assert win.import_from(src) == 1                             # 已有的、太短的跳过
    wait(win)
    assert "云帆项目" not in win.mask.toPlainText()
    t = next(t for t, o in win.v.by_token.items() if o == "云帆项目")
    assert win.inspector.tree.items[t].data(0, Qt.UserRole + 3)
    terms = win.export_terms("terms", tmp_path / "词库.csv")
    text = terms.read_text(encoding="utf-8-sig")
    assert "云帆项目" in text and "北京华澄精密制造有限公司" in text
    table = win.export_terms("table", tmp_path / "对照表.csv")
    body = table.read_text(encoding="utf-8-sig")
    assert t in body and "云帆项目" not in body and "北京华澄" not in body and "张伟明" not in body
    head = next(csv.reader(body.splitlines()))
    assert head == ["编号", "类型", "方式", "处数"]
    log = (win.p.root / "操作日志.jsonl").read_text(encoding="utf-8")
    assert "terms_imported" in log and "table_exported" in log and "云帆" not in log


def test_zoom_steps_and_resets(win):  # noqa: F811
    try:
        win.zoom_step(1)
        assert theme.zoom > 1 and win.zoom_label.text() == "%d%%" % round(theme.zoom * 100)
        win.set_zoom(1.0)
        assert theme.zoom == 1.0 and win.zoom_label.text() == "100%"
    finally:
        theme.set_zoom(app, 1.0)


def test_give_preview_matches_what_is_copied_and_paste_answer(win, tmp_path):  # noqa: F811
    pdf(tmp_path / "a.pdf", LINES)
    drop(win, tmp_path / "a.pdf")
    win.release_current()
    win.step_btns[1].click()
    pv = win.give_preview.toPlainText()
    assert "===== 文件0001 =====" in pv and "占位符" in pv and "张伟明" not in pv
    win.prompt.setPlainText("只用中文回答。")
    win.copy_all()
    clip = QApplication.clipboard().text()
    assert clip.startswith("只用中文回答。") and clip == win.give_preview.toPlainText()
    win.prompt_first.setChecked(False)
    assert win.give_preview.toPlainText().startswith("===== 文件0001")

    win.step_btns[2].click()
    t = next(t for t, o in win.v.by_token.items() if o == "张伟明")
    QApplication.clipboard().setText("签字人：%s" % t)
    win.paste_answer()
    assert "张伟明" in win.back.toPlainText() and list(win.rtree.items) == [t]
    win.rtree.items[t].setCheckState(0, Qt.Unchecked)
    win.rtree.flush()
    app.processEvents()
    assert t in win.back.toPlainText() and "1 / 1" not in win.r_list_title.text()
    win.set_rside("mask")
    assert win.back.parentWidget().isHidden() and not win.ai.parentWidget().isHidden()
