"""脱敏方式和还原范围。全部为虚构数据。"""
import openpyxl
import pytest
from PySide6.QtCore import Qt

from chameleon import engine as E
from chameleon import methods as M
from chameleon import restore as R
from chameleon import tuomin as T
from chameleon.app import choices, project
from test_tuomin import LINES, SECRETS, pdf
from test_ui import app, drop, wait, win  # noqa: F401


def run(tmp_path, how, lines=LINES):
    p = T.create(tmp_path / "项目")
    p.add_term("公司", "北京华澄精密制造有限公司", ["华澄精密", "华澄"])
    pdf(tmp_path / "a.pdf", lines)
    v = E.Vault()
    for k, m in how.items():
        M.put(v, k, m)
    rs, v = T.run_project(p, None, [tmp_path / "a.pdf"], v=v)
    assert rs[0]["status"] == "ok", rs[0]["reason"]
    return p, v, rs[0]


@pytest.mark.parametrize("kind,s,want", [
    ("公司", "杭州启岳智能装备股份有限公司", "启岳"), ("人员", "周明远", "明远"), ("人员", "欧阳明", "阳明"),
    ("电话", "13800001234", "0000"), ("电话", "+86 138-0000-1234", "0000"), ("电话", "0571-88886666", "0571"),
    ("证件", "330100199001011234", "19900101"), ("账号", "6222 0000 1111 2222", "6222"),
    ("地址", "浙江省杭州市滨江区江南大道100号", "滨江"), ("邮箱", "zhou@example.com", "example"),
    ("编号", "HT20250012", "202500"), ("网址", "www.example.com", "example"), ("项目", "云帆项目", "帆"), ("单位", "12345部队", "12345")])
def test_partial_hides_the_identifying_part(kind, s, want):
    out = M.show(M.PARTIAL, kind, s)
    assert want not in out and out != s and out


@pytest.mark.parametrize("s,want", [
    ("52,631.27", "约53,000"), ("380,000.00", "约400,000"), ("38", "约40"), ("5", "不足10"), ("0.00", "0"),
    ("(1,234,567.89)", "约-1,200,000"), ("999,999", "约1,000,000"), ("看不懂", "【金额】")])
def test_rough_amount_never_equals_the_real_one(s, want):
    assert M.show(M.APPROX, "金额", s) == want


def test_default_is_all_numbered(tmp_path):
    p, v, r = run(tmp_path, {})
    assert not r["shown"] and not M.changed(v) and "【公司0001】" in r["masked"]
    assert project.prompt_for(v) == project.PROMPT


@pytest.mark.parametrize("method", [M.PARTIAL, M.HIDE])
def test_every_type_can_be_hidden_and_still_releases(tmp_path, method):
    how = {k: (M.APPROX if k == "金额" and method == M.PARTIAL else method) for g in M.GROUPS for k in g}
    p, v, r = run(tmp_path, how)
    for s in SECRETS:
        assert s not in r["masked"], s
    assert not E.TOKEN.search(r["masked"]) and sum(r["hits"].values()) > 8
    fid = r["fid"]
    assert T.release(p, v, "甲", [fid]) == {fid: ""}
    T.send_batch(p, [fid], "甲", "复制")
    assert not T.sent_tokens(p)
    # AI 编出来的编号会被标成“没发过”
    assert R.check("【人员0001】", v, T.sent_tokens(p))[2]["unsent"] == ["【人员0001】"]


def test_plain_shows_only_the_chosen_type(tmp_path):
    p, v, r = run(tmp_path, {"公司": M.PLAIN})
    assert "北京华澄精密制造有限公司" in r["masked"] and not r["suspects"]
    for s in ("张伟明", "13812345678", "1,234,567", "110101", "中关村"):
        assert s not in r["masked"]
    fid, f = r["fid"], p.review / (r["fid"] + ".txt")
    assert T.release(p, v, "甲", [fid]) == {fid: ""}
    for bad in ("张伟明", "13812345678", "随便一句"):         # 处理后又被改过：一律不放行
        f.write_bytes((r["masked"] + bad).encode("utf-8"))
        assert T.release(p, v, "甲", [fid])[fid], bad
    v.shown.clear()                                         # 就算没有哈希可比，真实信息也照样拦
    f.write_bytes((r["masked"] + "张伟明").encode("utf-8"))
    assert T.release(p, v, "甲", [fid])[fid]


def test_cover_does_not_hide_a_longer_number():
    v = E.Vault()
    v.token("金额", "1381234", "1381234")
    v.token("人员", "张伟明", "张伟明")
    M.put(v, "金额", M.PLAIN)
    assert M.cover("13812345678", v) == "13812345678"
    assert M.cover("付 1381234 元", v) == "付 %s 元" % M.MARK
    assert "张伟明" in M.cover("张伟明", v)


def test_choice_is_saved_and_old_vaults_still_open(tmp_path):
    v = E.Vault()
    M.put(v, "人员", M.HIDE)
    v.hold = ["人员"]
    v._hold_items = {"【公司0001】": True}
    v.save(tmp_path / "m", "x" * 12)
    w = E.Vault.load(tmp_path / "m", "x" * 12)
    assert M.of(w, "人员") == M.HIDE and w.hold == ["人员"] and w._hold_items == {}
    for k in ("methods", "shown", "hold"):
        del v.__dict__[k]
    v.save(tmp_path / "old", "x" * 12)
    w = E.Vault.load(tmp_path / "old", "x" * 12)
    assert M.changed(w) == {} and not w.held("【公司0001】")
    with pytest.raises(ValueError):
        M.put(v, "人员", M.APPROX)


@pytest.fixture
def vault():
    v = E.Vault()
    v.token("公司", "a", "杭州启岳智能装备股份有限公司")
    v.token("人员", "b", "周明远")
    v.token("金额", "1", "380,000.00")
    v.token("金额", "2", "52,631.27")
    return v


TEXT = "【公司0001】欠 {{= 【金额0001】-【金额0002】 }} 元，问【人员0001】，另【金额0002】"


def test_hold_by_type_and_by_item(vault):
    vault.hold = ["人员"]
    out, marks, s = R.check(TEXT, vault)
    assert out == "杭州启岳智能装备股份有限公司欠 327,368.73 元，问【人员0001】，另52,631.27"
    assert s["held"] == ["【人员0001】"] and not s["unknown"]
    vault._hold_items = {"【人员0001】": False, "【公司0001】": True}      # 单项的选择优先
    out = R.check(TEXT, vault)[0]
    assert out.startswith("【公司0001】") and "周明远" in out


def test_held_amount_is_not_revealed_by_a_formula(vault):
    vault.hold = ["金额"]
    out, _, s = R.check(TEXT + " 【金额0001】-【金额0002】=？", vault)
    assert "{{= 【金额0001】-【金额0002】 }}" in out and not s["calcs"]
    assert not any(x in out + str(s) for x in ("327", "380", "52,631"))


def test_hold_in_returned_excel(vault, tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "【人员0001】"
    ws.append(["【公司0001】", "【人员0001】", "【金额0001】", "{{= 【金额0001】-【金额0002】 }}"])
    ws["A2"] = '=IF(【金额0002】>1,"【人员0001】","【公司0001】")'
    ws["A3"] = "【人员0001】"
    wb.save(tmp_path / "r.xlsx")
    vault.hold = ["人员"]
    dst, _, unknown, _ = R.restore_file(tmp_path / "r.xlsx", tmp_path, vault)
    ws = openpyxl.load_workbook(dst).active
    assert not unknown and ws["A1"].value.startswith("杭州") and ws["B1"].value == ws["A3"].value == "【人员0001】"
    assert ws["C1"].value == 380000 and ws["D1"].value == 327368.73
    assert "周明远" not in ws["A2"].value and "启岳" in ws["A2"].value and "周明远" not in ws.title
    vault.hold = ["金额"]
    dst, _, _, _ = R.restore_file(tmp_path / "r.xlsx", tmp_path, vault)
    ws = openpyxl.load_workbook(dst).active
    assert ws["C1"].value == "【金额0001】" and "{{=" in ws["D1"].value and "52631" not in ws["A2"].value


def test_ui_table_marks_every_changed_cell(win, tmp_path):  # noqa: F811
    wb = openpyxl.Workbook()
    for row in (["客户名称", "期末余额"], ["杭州云帆贸易有限公司", 52631.27], ["宁波恒川机电有限公司", 380000]):
        wb.active.append(row)
    wb.save(tmp_path / "t.xlsx")
    M.put(win.v, "金额", M.APPROX)
    M.put(win.v, "公司", M.HIDE)
    drop(win, tmp_path / "t.xlsx")
    m = win.gmask.model()
    assert [m.index(1, c).data() for c in (0, 1)] == ["【公司】", "约53,000"]
    assert all(m.index(r, c).data(Qt.BackgroundRole) is not None for r in (1, 2) for c in (0, 1))
    assert len(win.order) == 4


def test_prompt_follows_the_choice(vault):
    M.put(vault, "金额", M.APPROX)
    M.put(vault, "人员", M.HIDE)
    t = project.prompt_for(vault)
    assert "大概" in t and "{{=" not in t and "不要猜测原文" in t


def test_ui_choose_methods_then_choose_what_to_restore(win, tmp_path):  # noqa: F811
    pdf(tmp_path / "a.pdf", LINES)
    drop(win, tmp_path / "a.pdf")
    win.release_current()
    tree = win.inspector.tree                                   # 类型行右侧的方式
    chips = {k: tree.tree.itemWidget(it, 1) for k, it in tree.tops.items()}
    assert chips["人员"].text().startswith("编号")
    pick = lambda k, m: next(a for a in chips[k].menu().actions() if a.text().startswith(M.names()[m])).trigger()
    pick("人员", M.PARTIAL)
    wait(win)
    chips = {k: tree.tree.itemWidget(it, 1) for k, it in tree.tops.items()}
    pick("金额", M.PLAIN)
    wait(win)
    t = win.mask.toPlainText()
    assert "张**" in t and "张伟明" not in t and "1,234,567.89" in t and "【公司0001】" in t
    r = win.results[win.files[0]]                               # 复核人看到的，处处和给 AI 的一致
    person = next(t for t, s in r["shown"]["repl"].items() if s == "张**")
    assert "→ 张**" in win.inspector.items[person].data(0, Qt.UserRole + 1) and not any("金额" in x for x in r["hits"])
    assert all(t[a:b] == r["shown"]["repl"].get(x, x) for a, b, x in r["shown"]["spots"]) and win.order == r["shown"]["spots"]
    pages = win.layout_view.items["mask"]
    assert person in {x for it in pages for x, _ in it.marks} and pages[0].repl[person] == "张**"
    assert win.v.keep_amounts and tree.tops["金额"].checkState(0) == Qt.Unchecked     # 整类不遮：类型行不勾
    assert win.state(win.files[0]) == "wait"                    # 换了方式，旧放行作废
    win.release_current()
    assert win.state(win.files[0]) == "done"
    win.tabs.setCurrentIndex(1)
    assert "{{=" not in win.prompt.toPlainText()

    win.tabs.setCurrentIndex(2)
    win.ai.setPlainText("【公司0001】和【公司0002】，电话【电话0001】")
    name = win.v.by_token["【公司0001】"]
    assert name in win.back.toPlainText()
    rt = win.rtree
    rt.tops["电话"].setCheckState(0, Qt.Unchecked)                # 整类不还原
    app.processEvents()
    app.processEvents()
    assert "【电话0001】" in win.back.toPlainText() and name in win.back.toPlainText()
    assert "保持编号" in rt.items["【电话0001】"].data(0, Qt.UserRole + 1)
    rt.items["【公司0001】"].setCheckState(0, Qt.Unchecked)
    app.processEvents()
    app.processEvents()
    assert win.back.toPlainText().startswith("【公司0001】") and win.v.by_token["【公司0002】"] in win.back.toPlainText()

    f = tmp_path / "ans.txt"                                    # 文件：改了选择，点按钮才另存一份
    f.write_text("【公司0002】【电话0001】", encoding="utf-8")
    win.restore_files([f])
    assert len(list(win.p.restored.iterdir())) == 1 and win.again_btn.isHidden()
    win.set_hold([])
    assert not win.again_btn.isHidden() and len(list(win.p.restored.iterdir())) == 1
    win.restore_again()
    out = sorted(win.p.restored.iterdir(), key=lambda x: x.stat().st_mtime)
    assert len(out) == 2 and any("13812345678" in x.read_text(encoding="utf-8") for x in out)


# ---------- 单独指定某一项 ----------
def token_of(v, original):
    return next(t for t, o in v.by_token.items() if o == original)


def test_cancel_or_change_one_item_only(tmp_path):
    p, v, r = run(tmp_path, {})
    person, phone = token_of(v, "张伟明"), token_of(v, "13812345678")
    M.put_item(v, person, M.PLAIN)
    M.put_item(v, phone, M.PARTIAL)
    rs, v = T.run_project(p, None, [tmp_path / "a.pdf"], v=v)
    r = rs[0]
    assert r["status"] == "ok", r["reason"]
    assert "张伟明" in r["masked"] and "138****5678" in r["masked"] and "【公司0001】" in r["masked"]
    for s in SECRETS:
        if s != "张伟明":
            assert s not in r["masked"], s
    assert person in r["shown"]["plain"] and person not in r["hits"]
    fid, f = r["fid"], p.review / (r["fid"] + ".txt")
    assert T.release(p, v, "甲", [fid]) == {fid: ""}
    f.write_bytes((r["masked"] + "中关村").encode("utf-8"))
    assert T.release(p, v, "甲", [fid])[fid]


def test_mask_one_item_of_a_type_that_is_not_masked(tmp_path):
    p, v, r = run(tmp_path, {"金额": M.PLAIN})
    t = token_of(v, "1,234,567.89")
    M.put_item(v, t, M.TOKEN)
    rs, v = T.run_project(p, None, [tmp_path / "a.pdf"], v=v)
    assert t in rs[0]["masked"] and "1234567.89" not in rs[0]["masked"] and "88.50" in rs[0]["masked"]
    assert T.release(p, v, "甲", [rs[0]["fid"]])[rs[0]["fid"]] == ""
    assert "{{=" in project.prompt_for(v)                         # 还有金额是编号，算式说明要留着


def test_item_setting_follows_type_and_is_saved(tmp_path):
    v = E.Vault()
    t = v.token("人员", "张伟明", "张伟明")
    M.put_item(v, t, M.HIDE)
    v.save(tmp_path / "m", "x" * 12)
    assert M.of_item(E.Vault.load(tmp_path / "m", "x" * 12), t) == M.HIDE
    M.put_item(v, t, M.TOKEN)
    assert not v.items and not M.active(v)
    with pytest.raises(ValueError):
        M.put_item(v, t, M.APPROX)


def test_no_alias_question_only_for_names_the_ai_may_see():
    v = E.Vault()
    a = v.token("公司", "a", "杭州启岳智能装备股份有限公司")
    v.token("公司", "b", "宁波恒川机电有限公司")
    M.put_item(v, a, M.PLAIN)
    assert M.shown_names(v, ["启岳", "恒川"]) == {"启岳"}
    v.token("公司", "c", "启岳贸易有限公司")                        # 还有一家要脱敏的也叫启岳：照样要问
    assert M.shown_names(v, ["启岳"]) == set()


def test_ui_untick_retick_and_add_with_method(win, tmp_path):  # noqa: F811
    pdf(tmp_path / "a.pdf", LINES)
    drop(win, tmp_path / "a.pdf")
    win.release_current()
    person, mail = token_of(win.v, "张伟明"), token_of(win.v, "zhang.wm@example.com")
    for t in (person, mail):
        win.inspector.items[t].setCheckState(0, Qt.Unchecked)
    win.inspector.tree.flush()
    assert set(win.item_todo) == {person, mail} and win.worker is None      # 连着勾只处理一次
    win.apply_items()
    wait(win)
    t = win.mask.toPlainText()
    assert "张伟明" in t and "zhang.wm@example.com" in t and "13812345678" not in t
    assert win.state(win.files[0]) == "wait" and not list(win.p.out.glob("*.txt"))      # 旧放行撤回
    row = win.inspector.items[person]
    assert row.checkState(0) == Qt.Unchecked and "2 项不遮" in win.inspector.sub.text()

    row.setCheckState(0, Qt.Checked)
    win.inspector.tree.flush()
    win.release_current()                                          # 还没生效就点放行：先处理，不放行旧内容
    wait(win)
    assert win.state(win.files[0]) == "wait" and "张伟明" not in win.mask.toPlainText()

    i = win.otext.index("13812345678")
    assert win.tokens_at(win.orig, i + 2, i + 3) == [token_of(win.v, "13812345678")]

    pop = win.open_term("商业秘密")
    pop.kind.setCurrentIndex(pop.kind.findData("其他"))
    pop.how.setCurrentIndex(pop.how.findData(M.HIDE))
    pop.go()
    wait(win)
    assert "重视【其他】保护" in win.mask.toPlainText()
    log = (win.p.root / "操作日志.jsonl").read_text(encoding="utf-8")
    assert "item_method" in log and "张伟明" not in log and "example.com" not in log
    win.release_current()
    assert win.state(win.files[0]) == "done"

    win.set_methods({k: M.TOKEN for g in M.GROUPS for k in g}, clear=True)
    wait(win)
    assert not win.v.items and "【其他0001】" in win.mask.toPlainText()


def test_ui_add_then_undo_forgets_its_method(win, tmp_path):  # noqa: F811
    pdf(tmp_path / "a.pdf", LINES)
    drop(win, tmp_path / "a.pdf")
    before = {"own": win.p.own_terms(), "common": None, "tokens": set(win.v.by_token)}
    win.save_term("其他", "商业秘密", method=M.HIDE)
    wait(win)
    assert win.v.items
    win.undo_term(before)
    wait(win)
    assert not win.v.items and "商业秘密" in win.mask.toPlainText()


def test_ui_table_cell_knows_its_item(win, tmp_path):  # noqa: F811
    wb = openpyxl.Workbook()
    for row in (["客户名称", "期末余额"], ["杭州云帆贸易有限公司", 52631.27], ["宁波恒川机电有限公司", 380000]):
        wb.active.append(row)
    wb.save(tmp_path / "t.xlsx")
    drop(win, tmp_path / "t.xlsx")
    t = win.tokens_in_cell(1, 0)
    assert t == [token_of(win.v, "杭州云帆贸易有限公司")]
    win.set_item(t[0], M.PLAIN)
    win.apply_items()
    wait(win)
    m = win.gmask.model()
    assert m.index(1, 0).data() == "杭州云帆贸易有限公司" and "【公司" in m.index(2, 0).data()


def test_ui_old_project_without_folders_still_works(win, tmp_path):  # noqa: F811
    """早期版本建的项目没有“待复核”“可给AI”文件夹：照样能处理、放行。"""
    import shutil
    shutil.rmtree(win.p.review)
    shutil.rmtree(win.p.out)
    pdf(tmp_path / "a.pdf", LINES)
    drop(win, tmp_path / "a.pdf")
    f = win.files[0]
    assert win.state(f) == "wait", win.banner.text()
    win.release_current()
    assert win.state(f) == "done"


def test_ui_failure_says_stopped_and_can_retry(win, tmp_path, monkeypatch):  # noqa: F811
    real = T.run_project
    monkeypatch.setattr(T, "run_project", lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError("x")))
    pdf(tmp_path / "a.pdf", LINES)
    drop(win, tmp_path / "a.pdf")
    f = win.files[0]
    assert win.state(f) == "stopped" and not win.banner.isHidden()
    assert win.ok_btn.isEnabled() and win.ok_btn.text() == "重试"
    assert "请稍候" not in win.guide.text()
    monkeypatch.setattr(T, "run_project", real)
    win.release_current()                 # 按钮此时是“重试”
    wait(win)
    assert win.state(f) == "wait" and win.banner.isHidden()


def test_unmask_one_account_code_after_its_kept_prefix(tmp_path):
    """科目编码“100201”脱敏成“1002【编号0001】”；单独取消后写回“100201”，复查不能把它当残留拦下。"""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["科目编码", "科目名称", "期末余额"])
    ws.append(["1002", "银行存款", 8888888.90])
    ws.append(["100201", "银行存款-工行", 1234567.89])
    ws.append(["100202", "银行存款-建行", 7654321.01])
    wb.save(tmp_path / "余额表.xlsx")
    p = T.create(tmp_path / "项目")
    v = E.Vault()
    M.put(v, "金额", M.PLAIN)
    rs, v = T.run_project(p, None, [tmp_path / "余额表.xlsx"], v=v)
    assert rs[0]["status"] == "ok", rs[0]["reason"]
    t = token_of(v, "01")
    M.put_item(v, t, M.PLAIN)
    rs, v = T.run_project(p, None, [tmp_path / "余额表.xlsx"], v=v)
    assert rs[0]["status"] == "ok", rs[0]["reason"]
    out = (p.review / (rs[0]["fid"] + ".txt")).read_text(encoding="utf-8")
    assert "100201" in out and "100202" not in out
    assert M.cover("9100201", v) == "9100201"      # 前面 5 位以上的数字照样不放过
