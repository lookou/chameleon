"""版面对照测试。全部为虚构数据。"""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QMessageBox

from chameleon import engine as E
from chameleon import tuomin as T
from chameleon.app import project
from chameleon import words as WD
from chameleon.app.layout_view import doc_html, find_boxes
from test_tuomin import LINES, SECRETS, pdf
from test_ui import PW, app, drop  # noqa: F401


def window(tmp_path, monkeypatch):
    for n in ("information", "warning"):
        monkeypatch.setattr(QMessageBox, n, lambda *a: None)
    p = T.create(tmp_path / "项目己")
    p.add_term("公司", "北京华澄精密制造有限公司", ["华澄精密", "华澄"])
    w = project.Window(p, PW, "甲", E.Vault())
    w.resize(1400, 900)
    w.show()
    return w


def test_pdf_layout_marks_every_replacement(tmp_path, monkeypatch):
    w = window(tmp_path, monkeypatch)
    pdf(tmp_path / "a.pdf", LINES)
    drop(w, tmp_path / "a.pdf")
    r = w.results[w.files[0]]
    assert w.in_layout() and w.view_seg.isVisible()
    lv = w.layout_view
    marked = [t for _, rects, t in lv.order if rects]
    assert len(marked) == len(lv.order) and len(lv.order) >= sum(r["hits"].values()) - 1   # 文字层里找得到每一处
    assert set(marked) == set(r["hits"])
    w.step(1)
    page, rects, tok = lv.order[0]
    assert lv.items["orig"][page].current == rects and lv.items["mask"][page].current == rects
    assert "第 1 / %d 处" % len(lv.order) in w.pos_label.text()
    t = next(t for t in r["hits"] if w.v.by_token[t] == "北京华澄精密制造有限公司")
    w.jump(t)
    assert lv.order[w.pos][-1] == t
    lv.zoom(1.25)
    assert abs(lv.left.transform().m11() - lv.right.transform().m11()) < 1e-6     # 两边一起缩放
    w.set_view("text")
    assert w.stack.currentIndex() == 0 and not w.in_layout()
    for s in SECRETS:
        assert s not in w.mask.toPlainText()
    w.close()
    w2 = window(tmp_path / "二", monkeypatch)              # 关掉再开不崩溃
    w2.close()


def test_find_boxes_matches_across_lines_and_numbers():
    chars = [(c, (i * 10, 0, i * 10 + 10, 10)) for i, c in enumerate("甲方北京华澄")] + [("\n", None)] + \
            [(c, (i * 10, 20, i * 10 + 10, 30)) for i, c in enumerate("有限公司21,000")]
    r = {"surf": {"【公司0001】": ["北京华澄有限公司"], "【金额0001】": ["1,000"], "【金额0002】": ["21,000"]}}
    found, warn = find_boxes(chars, r)
    d = dict(found)
    assert len(d["【公司0001】"]) == 2                          # 跨行：每行一个矩形
    assert "【金额0001】" not in d and "【金额0002】" in d        # 1,000 不能命中 21,000 的一部分


def test_word_layout_tables_and_marks(tmp_path, monkeypatch):
    w = window(tmp_path, monkeypatch)
    f = tmp_path / "函.docx"
    WD.write_docx(f, ["致北京华澄精密制造有限公司：", [["单位", "金额"], ["北京华澄精密制造有限公司", "88,000.00"]]])
    drop(w, f)
    lv = w.layout_view
    assert w.in_layout() and lv.stack.currentIndex() == 1
    html_right = lv.dright.toHtml()
    assert "<table" in html_right and "北京华澄" not in lv.dright.toPlainText()
    assert "北京华澄精密制造有限公司" in lv.dleft.toPlainText()
    assert len(lv.order) == sum(w.results[w.files[0]]["hits"].values())
    w.step(1)
    assert w.pos == 0
    w.close()


def test_doc_html_escapes_and_marks():
    text = "a<b> 北京\n| x | 北京 |"
    h = doc_html(text, [(5, 7, "#ff0000", None), (12, 14, "#00ff00", None)])
    assert "a&lt;b&gt;" in h and "<table" in h and h.count("<span") == 2


# ---------- 还原：同格式对照 ----------
def released_window(tmp_path, monkeypatch):
    w = window(tmp_path, monkeypatch)
    pdf(tmp_path / "a.pdf", LINES)
    drop(w, tmp_path / "a.pdf")
    w.release_current()
    w.tabs.setCurrentIndex(2)
    return w


def test_restore_word_side_by_side_with_list(tmp_path, monkeypatch):
    w = released_window(tmp_path, monkeypatch)
    t = next(t for t, o in w.v.by_token.items() if o == "北京华澄精密制造有限公司")
    ai = tmp_path / "AI报告.docx"
    WD.write_docx(ai, ["结论：%s 收入真实。" % t, [["单位", "意见"], [t, "无保留"], ["【公司9999】", "待查"]]])
    w.restore_files([str(ai)])
    assert w.rmode == "doc" and w.rview.currentIndex() == 1 and w.r_title.text() == ai.name and w.r_text_btn.isVisible()
    assert "<table" in w.r_docr.toHtml() and "北京华澄精密制造有限公司" in w.r_docr.toPlainText()
    assert t not in w.r_docr.toPlainText() and t in w.r_docl.toPlainText()
    rows = w.rtree.items                                    # 本项目没有的编号不在树里，左边红色提示
    assert rows[t].data(0, Qt.UserRole + 1) == "→ 北京华澄精密制造有限公司 · 2 处" and "【公司9999】" not in rows
    assert w.r_bad.isVisible() and w.r_issue.count() == 1
    w.rgoto(t)
    w.rgoto(t)
    assert w.rpos[t] == 1                                   # 连续点击依次跳到下一处
    w.restore_text_mode()
    assert w.rmode == "text" and w.rview.currentIndex() == 0 and not w.r_text_btn.isVisible()
    w.close()


def test_restore_excel_side_by_side(tmp_path, monkeypatch):
    import openpyxl
    w = released_window(tmp_path, monkeypatch)
    t = next(t for t, o in w.v.by_token.items() if o == "北京华澄精密制造有限公司")
    ai = tmp_path / "AI表.xlsx"
    wb = openpyxl.Workbook()
    wb.active.append(["单位", "说明"])
    wb.active.append([t, "【公司9999】"])
    wb.save(ai)
    w.restore_files([str(ai)])
    assert w.rmode == "grid" and w.rview.currentIndex() == 2
    assert w.rm2.rows[1][0] == "北京华澄精密制造有限公司" and w.rm1.rows[1][0] == t
    assert w.rm2.marks[(1, 0)] == "公司" and w.rm2.marks[(1, 1)] == "!"
    w.rgoto(t)
    assert w.r_gr.currentIndex().row() == 1 and w.r_gr.currentIndex().column() == 0
    assert list(w.rtree.items) == [t]
    w.close()


def test_restore_pasted_text_list(tmp_path, monkeypatch):
    w = released_window(tmp_path, monkeypatch)
    t = next(t for t, o in w.v.by_token.items() if o == "北京华澄精密制造有限公司")
    w.ai.setPlainText("%s 和 %s，还有【人员9999】" % (t, t))
    assert w.rmode == "text" and list(w.rtree.items) == [t]
    w.rgoto(t)
    assert w.back.textCursor().selectedText() == "北京华澄精密制造有限公司"
    w.close()


def test_suspect_outlines_are_rects():
    chars = [(c, (i * 10, 0, i * 10 + 10, 10)) for i, c in enumerate("客户华澄精密")]
    found, warn = find_boxes(chars, {"surf": {}, "suspects": ["华澄"]})
    assert len(warn) == 1 and hasattr(warn[0], "adjusted")
