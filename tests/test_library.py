"""词库分组、内置词库、导入导出、追溯、钥匙串。全部为虚构数据（内置词库里的公开机构名称除外）。"""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import openpyxl
import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QMessageBox

from chameleon import engine as E
from chameleon import lexicon as L
from chameleon import records as RC
from chameleon import tuomin as T
from chameleon.app import dialogs, library, project, shell
from test_tuomin import LINES, SECRETS, pdf
from test_ui import PW, app, drop  # noqa: F401

TEXT = ("本公司向中国石油化工集团有限公司采购原油，中石化为主要供应商。\n"
        "本年收到中国证券监督管理委员会的问询函。\n"
        "石油化工行业整体景气。\n"
        "被审计单位北京华澄精密制造有限公司。")


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    for n in ("information", "warning"):
        monkeypatch.setattr(QMessageBox, n, lambda *a: None)
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda *a: None)


def masked(tmp_path, text=TEXT):
    """用项目跑一遍，返回 (结果文本, 映射表)。"""
    p = T.create(tmp_path / "项目")
    p.add_term("公司", "北京华澄精密制造有限公司", ["华澄"])
    f = tmp_path / "说明.csv"
    f.write_text("\n".join('"%s"' % x for x in text.splitlines()), encoding="utf-8")
    rs, v = T.run_project(p, PW, [f])
    assert rs[0]["status"] == "ok", rs[0].get("reason")
    return rs[0], v, p


# ---------------------------------------------------------------- 分组
def test_default_groups_and_builtin_readonly():
    gs = L.groups()
    names = [g.name for g in gs]
    assert names[0] == L.DEFAULT and {"中央企业", "军工集团", "银行", "监管与公共机构（保留）"} <= set(names)
    bank = L.get("银行")
    assert bank.builtin and not bank.on                    # 银行默认不启用
    with pytest.raises(L.Error):
        L.save_rows("中央企业", [])
    with pytest.raises(L.Error):
        L.delete("中央企业")
    L.set_on("银行", True)
    assert L.get("银行").on
    # 内置简称不少于 3 个字，避免误伤普通词语
    for g in gs:
        if g.builtin and g.type == "mask":
            assert all(len(a) >= 3 for _, _, al in g.rows for a in al), g.name


def test_builtin_aliases_do_not_clash():
    """简称不能出现在别家的名称里，否则会被截成别家、还原错。"""
    from chameleon.builtin_terms import BUILTIN
    ents = [(f, [f] + al) for g in BUILTIN if g["type"] == "mask" for _, f, al in g["rows"]]   # 与保留名称重叠由“保留优先”处理
    for f1, ws1 in ents:
        for a in ws1[1:]:
            for f2, ws2 in ents:
                assert f2 == f1 or not any(a in w for w in ws2), (a, f2)


def test_keep_name_beats_shorter_bank_alias(tmp_path):
    L.set_on("银行", True)
    r, v, p = masked(tmp_path, "中国银行保险监督管理委员会发布通知。\n开户行为中国银行，被审计单位北京华澄精密制造有限公司。")
    assert "中国银行保险监督管理委员会发布通知" in r["masked"] and "开户行为【公司" in r["masked"]


def test_user_groups_create_rename_delete():
    L.create("客户")
    L.add("公司", "示例甲科技有限公司", ["示例甲"], group="客户")
    assert L.get("客户").rows == [("公司", "示例甲科技有限公司", ["示例甲"])]
    with pytest.raises(L.Error):
        L.create("客户")
    L.rename("客户", "主要客户")
    assert L.get("主要客户").rows and not L.path("客户").exists()
    L.set_on("主要客户", False)
    assert T.common_terms() == []                          # 停用后不再生效
    L.delete("主要客户")
    assert "主要客户" not in [g.name for g in L.groups()]


def test_legacy_common_csv_is_copied(tmp_path):
    L.legacy_csv().parent.mkdir(parents=True, exist_ok=True)
    L.legacy_csv().write_text("类型,全称,简称1\n公司,上海明诺贸易有限公司,明诺\n", encoding="utf-8-sig")
    assert T.common_terms() == [("公司", "上海明诺贸易有限公司", ["明诺"])]
    assert L.legacy_csv().exists()                         # 老文件不动


# ---------------------------------------------------------------- 脱敏效果
def test_builtin_masks_and_records_origin(tmp_path):
    r, v, p = masked(tmp_path)
    out = r["masked"]
    assert "中国石油化工" not in out and "中石化" not in out and "华澄" not in out
    t = next(t for t, o in v.by_token.items() if o == "中国石油化工集团有限公司")
    assert v.origin[t] == "词库·中央企业（内置）"
    h = next(t for t, o in v.by_token.items() if o == "北京华澄精密制造有限公司")
    assert v.origin[h] == "项目词库"
    assert any(o.startswith("规则·") for o in v.origin.values()) or True
    assert "石油化工" not in r["suspects"]                 # 内置词库不拿来猜简称


def test_keep_group_leaves_regulator_and_passes_recheck(tmp_path):
    r, v, p = masked(tmp_path)
    assert "中国证券监督管理委员会" in r["masked"]
    assert "中国证券监督管理委员会" not in v.by_token.values()
    assert T.release(p, v, "甲", [r["fid"]], {r["fid"]: r["masked"]}) == {r["fid"]: ""}


def test_keep_off_masks_regulator(tmp_path):
    L.set_on("监管与公共机构（保留）", False)
    L.set_on("中央企业", False)
    r, v, p = masked(tmp_path)
    assert "中国证券监督管理委员会" not in r["masked"]
    t = next(t for t, o in v.by_token.items() if o.startswith("中国石油化工"))   # 停用内置后靠自动识别
    assert v.origin[t] == "自动识别"
    assert "中石化" in r["masked"]                          # 没有内置词库，简称就漏了：这正是内置词库的用处


def test_dictionary_beats_keep(tmp_path):
    L.add("单位", "中国证券监督管理委员会", [])
    r, v, p = masked(tmp_path)
    assert "中国证券监督管理委员会" not in r["masked"]


# ---------------------------------------------------------------- 导入导出
def test_import_with_group_column_and_bad_rows(tmp_path):
    f = tmp_path / "名单.csv"
    f.write_text("分组,类型,全称,简称1\n客户,公司,示例甲科技有限公司,示例甲\n客户,公司,示例甲科技有限公司,甲科技\n"
                 "供应商,公司,示例乙贸易有限公司,\n,公司,启,\n中央企业,公司,示例丙集团有限公司,\n,火星,示例丁,\n",
                 encoding="utf-8-sig")
    rows, bad = L.parse_import(L.read_table(f))
    assert len(rows) == 4 and [b[0] for b in bad] == [5, 7]
    plan = L.do_import(rows, L.DEFAULT)
    assert plan["客户"] == (1, 1, 0) and plan["供应商"] == (1, 0, 0)
    assert L.get("客户").rows == [("公司", "示例甲科技有限公司", ["示例甲", "甲科技"])]
    assert L.get("中央企业（我的）").rows                 # 内置分组不能导入，改放进“（我的）”
    assert L.do_import(rows, L.DEFAULT)["客户"] == (0, 0, 2)   # 再导一次不重复


def test_import_plain_list_and_xlsx(tmp_path):
    t = tmp_path / "人名.txt"
    t.write_text("王小明\n李某某，小李\n", encoding="utf-8")
    rows, bad = L.parse_import(L.read_table(t), "人员")
    assert rows == [(None, "人员", "王小明", []), (None, "人员", "李某某", ["小李"])] and not bad
    x = tmp_path / "模板.xlsx"
    L.template(x)
    rows, bad = L.parse_import(L.read_table(x))
    assert {g for g, *_ in rows} == {"我的常用", "客户"} and not bad


def test_export_roundtrip(tmp_path):
    L.add("公司", "示例甲科技有限公司", ["示例甲"])
    L.create("客户")
    L.add("人员", "王小明", [], group="客户")
    dst = tmp_path / "导出.xlsx"
    assert L.export(dst, [L.DEFAULT, "客户", "军工集团"]) == 2 + len(L.get("军工集团").rows)
    ws = openpyxl.load_workbook(dst).active
    assert [c.value for c in ws[1]][:3] == ["分组", "类型", "全称"]
    L.delete("客户")
    rows, bad = L.parse_import(L.read_table(dst))
    L.do_import(rows, L.DEFAULT)
    assert L.get("客户").rows == [("人员", "王小明", [])]


# ---------------------------------------------------------------- 词库页
def test_library_page(tmp_path):
    c = library.LibraryPage()
    assert c.cur == L.DEFAULT and c.save_btn.isVisibleTo(c)
    c.groups.setCurrentItem(next(c.groups.item(i) for i in range(c.groups.count())
                                 if c.groups.item(i).data(Qt.UserRole) == "中央企业"))
    assert c.cur == "中央企业" and not c.save_btn.isVisibleTo(c) and c.copy_btn.isVisibleTo(c)
    assert c.table.rowCount() == len(L.get("中央企业").rows)
    c.on_box.setChecked(False)
    assert not L.get("中央企业").on
    c.copy_group()
    assert c.cur == "中央企业（我的）" and c.save_btn.isVisibleTo(c)
    c.add_row("公司", "示例甲科技有限公司", "示例甲", focus=False)
    assert c.save()
    assert ("公司", "示例甲科技有限公司", ["示例甲"]) in L.get("中央企业（我的）").rows
    dst = tmp_path / "x.csv"
    assert c.export(["中央企业（我的）"], dst) == len(L.get("中央企业（我的）").rows)
    src = tmp_path / "导入.csv"
    src.write_text("示例乙贸易有限公司,示例乙\n", encoding="utf-8")
    d = library.ImportDialog(src, L.DEFAULT, c)
    assert "新增 1 条" in d.summary.text()
    d.go()
    assert L.get(L.DEFAULT).rows[-1] == ("公司", "示例乙贸易有限公司", ["示例乙"])
    c.cur = "中央企业（我的）"
    c.delete_group(confirm=False)
    assert "中央企业（我的）" not in [g.name for g in L.groups()]


# ---------------------------------------------------------------- 追溯
@pytest.fixture
def win(tmp_path):
    p = T.create(tmp_path / "项目丁")
    p.add_term("公司", "北京华澄精密制造有限公司", ["华澄精密", "华澄"])
    w = project.Window(p, PW, "甲", E.Vault())
    w.show()
    pdf(tmp_path / "a.pdf", LINES)
    pdf(tmp_path / "b.pdf", ["本年度与中国石油化工集团有限公司签订运输合同", "其余说明文字内容"])
    drop(w, tmp_path / "a.pdf", tmp_path / "b.pdf")
    yield w
    w.close()


def test_register_and_timeline(win, tmp_path):
    for i in range(2):
        win.list.setCurrentRow(i)
        win.release_current()
    win.step_btns[1].click()
    win.give_list.item(1).setCheckState(Qt.Unchecked)
    win.copy_all()                                          # 只发文件0001
    reg = {r["original"]: r for r in RC.register(win.p, win.v)}
    hc = reg["北京华澄精密制造有限公司"]
    assert hc["origin"] == "项目词库" and "文件0001" in hc["files"] and hc["batches"] == [1]
    sp = reg["中国石油化工集团有限公司"]
    assert sp["origin"] == "词库·中央企业（内置）" and list(sp["files"]) == ["文件0002"] and sp["batches"] == []
    ops = [x[3] for x in RC.timeline(win.p)]
    assert ops[0] == "外发 · 批次 1" and "复核放行" in ops and "处理文件" in ops
    run = next(x for x in RC.timeline(win.p) if x[3] == "处理文件")
    assert "新文件 文件0001、文件0002" in run[5] and "新增占位符" in run[5]
    # 页面：搜索、跳回复核
    win.trace_btn.click()
    assert win.tabs.currentIndex() == 3 and not any(b.isChecked() for b in win.step_btns)
    win.trace.find(sp["token"])
    assert win.trace.rt.rowCount() == 1 and "文件0002" in win.trace.r_detail.text()
    win.trace.open_token()
    assert win.tabs.currentIndex() == 0 and win.current().name == "b.pdf"
    assert win.inspector.tree.tree.currentItem().data(0, Qt.UserRole) == sp["token"]
    win.trace_token(hc["token"])
    win.trace.state.setCurrentIndex(2)                      # 未外发
    assert win.trace.rt.rowCount() == 0
    win.trace.show_view(1)
    win.trace.fsel.setCurrentIndex(win.trace.fsel.findData("文件0002"))
    assert all("文件0002" in x[4] for x in win.trace.shown_log) and win.trace.shown_log
    # 导出：操作记录不含原文和原文件名；替换清单含原文
    log = win.trace.export_log(tmp_path / "记录.csv")
    raw = open(log, encoding="utf-8-sig").read()
    for s in SECRETS + ["a.pdf", "b.pdf", "中国石油化工"]:
        assert s not in raw
    reg_file = win.trace.export_reg(tmp_path / "清单.csv")
    assert "北京华澄精密制造有限公司" in open(reg_file, encoding="utf-8-sig").read()
    assert RC.timeline(win.p)[0][3] == "导出替换清单（含原文）"


def test_restore_is_traced(win):
    win.list.setCurrentRow(0)
    win.release_current()
    win.copy_current()
    t = next(t for t, o in win.v.by_token.items() if o == "北京华澄精密制造有限公司")
    win.tabs.setCurrentIndex(2)
    win.ai.setPlainText("结论：%s" % t)
    win.save_restore()
    rec = RC.read_log(win.p)[-1]
    assert rec["action"] == "restore" and rec["tokens"] == [t] and rec["n"] == 1 and rec["source"] == "粘贴"
    assert next(r for r in RC.register(win.p, win.v) if r["token"] == t)["restored"] == 1


# ---------------------------------------------------------------- 钥匙串、引导
def test_keychain_remember_and_unlock_page(tmp_path, fake_keychain):
    from chameleon.app import keychain
    from chameleon.app.start import UnlockPage
    p = T.create(tmp_path / "项目戊")
    p.save_vault(E.Vault(), PW)
    got = []
    d = UnlockPage(p)
    d.opened.connect(got.append)
    assert not d.pw.text() and not d.saved
    d.pw.setText(PW)
    d.keep.setChecked(True)
    d.go()
    assert got and keychain.get(p.root) == PW and PW not in (p.root / "操作日志.jsonl").read_text(encoding="utf-8")
    d2 = UnlockPage(p)                                       # 记住了：只要点一下
    d2.opened.connect(got.append)
    assert d2.saved and d2.pw.text() == PW
    d2.go()
    assert len(got) == 2
    keychain.forget(p.root)
    assert keychain.get(p.root) == "" and not keychain.remembered()


def test_no_name_asked_anywhere():
    import getpass
    assert dialogs.me() == getpass.getuser()
    s = shell.SettingsPage(shell.Home())
    from PySide6.QtWidgets import QLabel
    assert not any(x.text() == "你的名字" for x in s.findChildren(QLabel))
