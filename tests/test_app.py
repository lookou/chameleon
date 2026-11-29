"""一体化流程测试：项目列表 → 新建（文件夹或文件）→ 脱敏 → 放行 → 同一项目里还原。全部为虚构数据。"""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import openpyxl
import pytest
from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QDropEvent
from PySide6.QtWidgets import QMessageBox

from chameleon import tuomin as T
from PySide6.QtWidgets import QApplication
from chameleon.app import dialogs, library, project, shell
from test_tuomin import LINES, SECRETS, pdf
from test_ui import PW, app, wait  # noqa: F401


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    for n in ("information", "warning"):
        monkeypatch.setattr(QMessageBox, n, lambda *a: None)
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)


def new_project(src, name=None, full="北京华澄精密制造有限公司", alias="华澄精密，华澄"):
    d = dialogs.NewDialog(src)
    if name:
        d.name.setText(name)
    d.who.setText("甲")
    d.full.setText(full)
    d.alias.setText(alias)
    d.pw.setText(PW)
    d.pw2.setText(PW)
    d.safe.setChecked(True)
    d.go()
    return d


def drop(w, *paths):
    m = QMimeData()
    m.setUrls([QUrl.fromLocalFile(str(x)) for x in paths])
    w.dropEvent(QDropEvent(QPointF(5, 5), Qt.CopyAction, m, Qt.LeftButton, Qt.NoModifier))


def test_common_terms_merge(tmp_path):
    T.add_common("公司", "上海明诺贸易有限公司", ["明诺"])
    T.add_common("公司", "上海明诺贸易有限公司", ["明诺贸易"])
    assert T.common_terms() == [("公司", "上海明诺贸易有限公司", ["明诺", "明诺贸易"])]
    p = T.create(tmp_path / "p")
    p.add_term("公司", "上海明诺贸易有限公司", ["上海明诺"])
    p.add_term("人员", "王小明")
    assert p.own_terms()[0][2] == ["上海明诺"]                 # 公共词库不写进项目词库
    assert ("公司", "上海明诺贸易有限公司", ["上海明诺", "明诺", "明诺贸易"]) in p.terms()


def test_folder_project_end_to_end(tmp_path):
    src = tmp_path / "原件甲"
    (src / "子").mkdir(parents=True)
    pdf(src / "a.pdf", LINES)
    pdf(src / "子" / "b.pdf", ["本年向明诺销售商品,款项已经收回,其余说明文字内容"])
    (src / "c.pptx").write_bytes(b"x")
    T.add_common("公司", "上海明诺贸易有限公司", ["明诺"])     # 公共词库对新项目直接生效

    h = shell.Home()
    assert h.empty.isVisible() or not h.isVisible()
    d = new_project(src)
    assert d.result() == 1, d.tip.text()
    p = d.result_[0]
    assert p.root == T.base() / "原件甲" and p.source() == src.resolve()
    h.launch(d.result_)
    w = h.win
    wait(w)
    assert [f.name for f in w.files] == ["a.pdf", "b.pdf"]       # 自动载入整个文件夹
    texts = []
    for i in range(2):
        w.list.setCurrentRow(i)
        texts.append(w.mask.toPlainText())
        w.release_current()
    assert all(w.state(f) == "done" for f in w.files)
    for s in SECRETS + ["明诺"]:
        assert all(s not in t for t in texts), s
    assert "【公司" in texts[1]

    # 第 ② 步：交给 AI
    w.step_btns[1].click()
    assert w.tabs.currentIndex() == 1 and "2 / 2" in w.give_title.text() and w.give_list.count() == 2
    assert not w.give_warn.isVisible()
    w.copy_all()
    clip = QApplication.clipboard().text()
    assert "===== 文件0001 =====" in clip and "===== 文件0002 =====" in clip
    assert all(s not in clip for s in SECRETS)
    w.copy_prompt()
    assert "占位符" in QApplication.clipboard().text()

    # 同一窗口里还原：粘贴
    w.tabs.setCurrentIndex(2)
    w.ai.setPlainText(texts[1] + "\n结论：【人员9999】")
    back = w.back.toPlainText()
    assert "明诺" in back and "【公司" not in back and "9999" in w.warn.text()
    w.save_restore()
    # 同一窗口里还原：拖 AI 返回的文件（在还原页拖入不会当作原件）
    ans = tmp_path / "ai.md"
    ans.write_text(texts[0], encoding="utf-8")
    wb = openpyxl.Workbook()
    wb.active.append(["【公司0001】", "说明"])
    wb.save(tmp_path / "ai.xlsx")
    drop(w, ans, tmp_path / "ai.xlsx")
    assert len(w.files) == 2 and "ai.md" in w.warn.text()
    got = (p.restored / "ai_已还原.md").read_text(encoding="utf-8")
    assert "北京华澄精密制造有限公司" in got and "【公司" not in got
    assert openpyxl.load_workbook(p.restored / "ai_已还原.xlsx").active["A1"].value.endswith("有限公司")

    # 原件文件夹里新增文件：重新扫描
    pdf(src / "z.pdf", ["这是另外一份普通的测试文件内容,没有敏感信息,长度足够"])
    w.tabs.setCurrentIndex(0)
    w.scan()
    wait(w)
    assert len(w.files) == 3
    w.close()
    assert h.isVisible() and h.win is None
    assert h.list.count() == 1 and "已放行 2 份" in h.list.item(0).data(Qt.UserRole + 1)

    # 重新打开：密码对才能进
    u = dialogs.UnlockDialog(p)
    u.safe.setChecked(True)
    u.who.setText("甲")
    u.pw.setText("wrong-password")
    u.go()
    assert "密码错误" in u.tip.text()
    u.pw.setText(PW)
    u.go()
    assert u.result() == 1
    h.close()


def test_single_file_project(tmp_path):
    pdf(tmp_path / "合同.pdf", LINES)
    pdf(tmp_path / "别的.pdf", LINES)
    d = new_project(tmp_path / "合同.pdf")
    assert d.result() == 1, d.tip.text()
    assert d.result_[0].root.name == "合同"
    w = project.Window(*d.result_)
    wait(w)
    assert [f.name for f in w.files] == ["合同.pdf"]
    w.close()


def test_new_dialog_guards(tmp_path):
    src = tmp_path / "x"
    src.mkdir()
    assert new_project(src).result() == 1
    assert "已存在" in new_project(src).tip.text()
    assert "涉密" in new_project(tmp_path / "机密资料").tip.text()
    assert "不存在" in new_project(tmp_path / "没有", name="y").tip.text()
    (tmp_path / "a.pptx").write_bytes(b"x")
    assert "只支持" in new_project(tmp_path / "a.pptx").tip.text()
    d = new_project(T.base(), name="内")                 # 项目会建在原件文件夹里
    assert "原件文件夹里面" in d.tip.text()


def test_common_dialog_and_home_drop(tmp_path, monkeypatch):
    c = library.LibraryPage()
    c.add_row("人员", "王小明", "小明")
    c.add_row("公司", "启", "")
    c.save()
    assert "至少 2 个字" in c.tip.text()
    c.table.removeRow(1)
    c.save()
    assert T.common_terms() == [("人员", "王小明", ["小明"])]
    h = shell.Home()
    assert "启用 4 个分组" in h.common.sub.text() and h.common.table.rowCount() == 1
    seen = []
    monkeypatch.setattr(h, "new", lambda src="": seen.append(("new", src)))
    monkeypatch.setattr(h, "open", lambda p: seen.append(("open", p.root)))
    h.dropped(tmp_path)
    T.create(tmp_path / "proj").vault.parent.mkdir(exist_ok=True)
    (tmp_path / "proj" / "保险库" / "map.enc").write_bytes(b"x")
    h.dropped(tmp_path / "proj")
    assert seen == [("new", tmp_path), ("open", tmp_path / "proj")]


def test_other_location_listed(tmp_path):
    T.create(tmp_path / "别处" / "项目乙")
    (tmp_path / "别处" / "项目乙" / "保险库" / "map.enc").write_bytes(b"x")
    T.remember(tmp_path / "别处" / "项目乙")
    assert [p.root.name for p in T.projects()] == ["项目乙"]
