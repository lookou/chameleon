"""Excel 测试。全部为虚构数据。"""
import datetime
import os
import re

import openpyxl
import pytest
from openpyxl.comments import Comment

from chameleon import engine as E
from chameleon import sheets as S
from chameleon import tuomin as T
from test_ui import PW, app, drop, wait, win  # noqa: F401

NAMES = ["华澄", "明诺", "启岳", "王小明", "李晓华", "中关村", "6222", "张伟明"]


def book(path, extra=None):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "华澄余额表"
    for row in [["科目余额表"], ["编制单位:北京华澄精密制造有限公司", None, "2025年12月"],
                ["科目编码", "科目名称", "期初余额", None, "期末余额", None, "占比"],
                [None, None, "借方", "贷方", "借方", "贷方", None],
                ["1001", "库存现金", 320, 0, 85, 0, None],
                ["1122", "应收账款", 1234567.89, 0, 2000, 0, None],
                ["112201", "上海明诺", 1234567.89, 0, 2000, 0, None],
                ["112202", "启岳贸易", 0.1 + 0.2, 0, 7, 0, None],
                ["1221", "其他应收款-备用金-王小明", 500, 0, 0, 0, None],
                ["100201", "银行存款\\中关村支行", 88, 0, 66, 0, None],
                ["6001", "主营业务收入", 0, 0, 0, 9876, 0.3215]]:
        ws.append(row)
    ws["G11"].number_format = "0.00%"
    w2 = wb.create_sheet("往来明细")
    for row in [["序号", "日期", "客户名称", "经办人", "摘要", "金额", "账号", "联系电话", "注册地址"],
                [1, datetime.datetime(2025, 3, 1), "启岳贸易", "李晓华", "收上海明诺货款", 2000, 6222021234567890, 13812345678, "中关村27"],
                [2, datetime.datetime(2025, 3, 2), "启岳贸易", "李晓华", "王小明报销", "(1,234.50)", "0622201", "010-12345678", "中关村28"]]:
        w2.append(row)
    if extra:
        extra(wb)
    wb.save(path)


def run(p, tmp_path, name="a.xlsx", extra=None):
    f = tmp_path / name
    book(f, extra)
    rs, v = T.run_project(p, PW, [f])
    return rs[0], v


@pytest.fixture
def p(tmp_path):
    p = T.create(tmp_path / "项目")
    p.add_term("公司", "北京华澄精密制造有限公司", ["华澄"])
    return p


def test_balance_sheet(p, tmp_path):
    r, v = run(p, tmp_path)
    assert r["status"] == "ok", r["reason"]
    t = r["masked"]
    print(t)
    for n in NAMES + ["13812345678", "12345678", "1234567", "1,234", "0622201", "9876"]:
        assert n not in t, n
    (n1, a), (n2, b) = S.parse(t)
    assert n1 == "【公司0001】余额表"
    assert a[4][:2] == ["1001", "库存现金"] and a[5][:2] == ["1122", "应收账款"]
    assert re.fullmatch(r"【金额\d+】", a[4][2])           # 320 没有小数和单位也要脱敏
    assert a[4][3] == "0"
    assert a[5][2] == a[6][2] and a[5][4] == a[6][4] == b[1][5]   # 同额同号，跨表一致
    assert re.fullmatch(r"1122【编号\d+】", a[6][0])
    assert a[6][1] in b[1][4]                             # 摘要里的同一客户
    assert a[7][1] == b[1][2] == b[2][2]
    assert a[8][1].startswith("其他应收款-备用金-【人员")
    assert a[10][6] == "32.15%"
    assert b[1][:2] == ["1", "2025-03-01"]
    assert v.by_token[a[7][2]] == "0.3"                   # 去浮点尾差
    assert "(1,234.50)" in v.by_token.values()


def test_release_xlsx_is_clean(p, tmp_path):
    def extra(wb):
        wb.active["A1"].comment = Comment("华澄内部说明", "张伟明")
        wb.active.oddHeader.center.text = "华澄内部"
        wb.properties.creator = "张伟明"
        h = wb.create_sheet("隐藏表")
        h.append(["张伟明工资说明"])
        h.sheet_state = "hidden"
    p.add_term("人员", "张伟明")
    r, v = run(p, tmp_path, extra=extra)
    assert r["hidden"] == 1 and any("页眉" in x for x in r["dropped"])
    assert T.release(p, v, "甲", [r["fid"]], {r["fid"]: r["masked"]}) == {r["fid"]: ""}
    import zipfile
    with zipfile.ZipFile(p.out / (r["fid"] + ".xlsx")) as z:
        blob = "".join(z.read(i).decode("utf-8", "ignore") for i in z.namelist())
    for n in NAMES:
        assert n not in blob, n
    wb = openpyxl.load_workbook(p.out / (r["fid"] + ".xlsx"))
    assert len(wb.sheetnames) == 3
    # 词库变了，旧 xlsx 一起作废
    p.add_term("其他", "库存现金")
    T.run_project(p, PW, [tmp_path / "a.xlsx"], v=v)
    assert not list(p.out.iterdir())


def test_aux_rows_and_default_deny(p, tmp_path):
    f = tmp_path / "x.xlsx"
    wb = openpyxl.Workbook()
    for row in [["科目编号", "科目名称", "科目方向", "级次", "期末余额"],
                ["1101", "交易性金融资产", "借", 1, 0], ["11010101", "启岳成长", "借", 3, 7],
                ["11010101_0600A", "[辅]星野一号", "借", 4, 7], ["0600[A12]", "[辅]星野一号", "借", 4, 7],
                ["KH_003", "[辅]李晓华", "借", 4, 8], ["1101", "交易性金融资产-星野一号", "借", 1, 0],
                ["6602", "管理费用", "借", 1, 0], ["660201", "差旅费", "借", 2, 9],
                ["2221", "应交税费", "贷", 1, 0], ["222101", "应交增值税-进项税额", "贷", 2, 9]]:
        wb.active.append(row)
    wb.save(f)
    r = T.run_project(p, PW, [f])[0][0]
    assert r["status"] == "ok", r["reason"]
    t = r["masked"]
    for n in ("启岳", "星野", "李晓华", "0600", "A12", "KH", "003", "010101"):
        assert n not in E.TOKEN.sub("", t), n
    a = S.parse(t)[0][1]
    assert a[3][1] == a[4][1] and a[3][1].startswith("[辅]【")
    assert a[6][1].startswith("交易性金融资产-【")
    assert a[8][1] == "差旅费" and a[10][1] == "应交增值税-进项税额"
    assert a[3][0].startswith("1101【编号") and a[4][0].startswith("【编号")
    assert a[2][3] == "3"


@pytest.mark.parametrize("where", ["cell", "sheet", "header", "comment"])
def test_secret(p, tmp_path, where):
    def extra(wb):
        ws = wb.active
        if where == "cell":
            ws["H1"] = "秘密★10年"
        elif where == "sheet":
            ws.title = "机密数据"
        elif where == "header":
            ws.oddHeader.center.text = "机密"
        else:
            ws["A1"].comment = Comment("绝密★", "x")
    with pytest.raises(T.Stop) as e:
        run(p, tmp_path, extra=extra)
    assert e.value.code == 3


def test_blocked(p, tmp_path):
    r, _ = run(p, tmp_path, extra=lambda wb: wb.active.__setitem__("H5", "=1+2"))
    assert r["status"] == "blocked" and "公式" in r["reason"]
    f = tmp_path / "b.xlsx"
    f.write_bytes(b"\xd0\xcf\x11\xe0" + b"x" * 100)
    assert T.run_project(p, PW, [f])[0][0]["status"] == "blocked"


def test_xlsx_drawing_text_and_header_image(tmp_path):
    import zipfile
    book(tmp_path / "a.xlsx")
    for name, body, sheet in (("w.xlsx", "仅供查阅", ""), ("s.xlsx", "机密", ""), ("h.xlsx", "", '<picture r:id="rId9"/>')):
        with zipfile.ZipFile(tmp_path / "a.xlsx") as z, zipfile.ZipFile(tmp_path / name, "w") as o:
            for i in z.namelist():
                d = z.read(i)
                if i.endswith("sheet1.xml"):
                    d = d.replace(b"</worksheet>", sheet.replace("r:id", "id").encode() + b"</worksheet>")
                o.writestr(i, d)
            if body:
                o.writestr("xl/drawings/drawing1.xml", "<x><a:p><a:t>%s</a:t></a:p></x>" % body)
    w, s, h = (S.extract(tmp_path / n) for n in ("w.xlsx", "s.xlsx", "h.xlsx"))
    assert "文本框/水印：仅供查阅" in w["dropped"] and not w["raw_secret"]
    assert s["raw_secret"] and h["wm_image"] == 1


def test_csv_and_xls(p, tmp_path):
    f = tmp_path / "a.csv"
    f.write_text("客户名称,金额\n启岳贸易,5000\n启岳贸易,0\n", encoding="gb18030")
    r = T.run_project(p, PW, [f])[0][0]
    assert r["status"] == "ok" and "启岳" not in r["masked"] and "5000" not in r["masked"]
    xlwt = pytest.importorskip("xlwt")
    wb = xlwt.Workbook()
    ws = wb.add_sheet("表")
    for i, row in enumerate([["客户名称", "金额"], ["启岳贸易", 5000]]):
        for j, x in enumerate(row):
            ws.write(i, j, x)
    wb.save(str(tmp_path / "a.xls"))
    r = T.run_project(p, PW, [tmp_path / "a.xls"])[0][0]
    assert r["status"] == "ok" and "启岳" not in r["masked"] and "5000" not in r["masked"]


def test_formula_injection_is_text(tmp_path):
    S.write_xlsx("--- 工作表1 表 ---\n=1+1\t=cmd\n", tmp_path / "o.xlsx")
    c = openpyxl.load_workbook(tmp_path / "o.xlsx").worksheets[0]["A1"]
    assert c.data_type == "s" and c.value == "=1+1"


def test_ui_table(win, tmp_path):  # noqa: F811
    book(tmp_path / "a.xlsx")
    (tmp_path / "~$a.xlsx").write_bytes(b"x")
    drop(win, tmp_path / "a.xlsx")
    assert win.stack.currentIndex() == 1 and win.sheet.count() == 2
    assert win.gorig.model().index(6, 1).data() == "上海明诺"
    assert "【" in win.gmask.model().index(6, 1).data()
    if os.environ.get("SHOT2"):
        from PySide6.QtTest import QTest
        QTest.qWait(200)
        win.grab().save(os.environ["SHOT2"])
    win.sheet.setCurrentIndex(1)
    assert win.gorig.model().index(1, 2).data() == "启岳贸易"
    win.gorig.setCurrentIndex(win.gorig.model().index(0, 4))
    assert win.gorig.picked() == "摘要"
    win.release_current()
    assert sorted(x.suffix for x in win.p.out.iterdir()) == [".txt", ".xlsx"]
    win.remove_current()
    assert not list(win.p.out.iterdir())


def test_keep_amounts(p, tmp_path):
    book(tmp_path / "a.xlsx")
    v = E.Vault()
    v.keep_amounts = True
    rs, v = T.run_project(p, PW, [tmp_path / "a.xlsx"], v=v)
    r = rs[0]
    assert r["status"] == "ok", r["reason"]
    for n in NAMES + ["13812345678", "12345678\t", "0622201"]:
        assert n not in r["masked"], n
    assert "【金额" not in r["masked"] and "1234567.89" in r["masked"] and "320" in r["masked"]
    assert T.release(p, v, "甲", [r["fid"]]) == {r["fid"]: ""}
    ws = openpyxl.load_workbook(p.out / (r["fid"] + ".xlsx")).worksheets[0]
    assert ws["C6"].value == 1234567.89 and ws["C5"].value == 320 and ws["A5"].value == "1001"
    f = p.review / (r["fid"] + ".txt")
    for bad in ("华 澄", "13812345678", "6222021234567890"):
        f.write_bytes((r["masked"] + bad + "\n").encode("utf-8"))
        assert T.release(p, v, "甲", [r["fid"]])[r["fid"]], bad


def test_ui_keep_amounts_toggle(win, tmp_path):  # noqa: F811
    from test_tuomin import LINES, SECRETS, pdf
    pdf(tmp_path / "a.pdf", LINES)
    drop(win, tmp_path / "a.pdf")
    win.release_current()
    win.inspector.tree.kind_method.emit("金额", "plain")      # 金额一行的方式：不脱敏
    wait(win)
    t = win.mask.toPlainText()
    assert "1,234,567.89" in t or "1234567.89" in t
    assert win.state(win.files[0]) == "wait"          # 旧放行作废
    for s in SECRETS:
        if s not in ("1,234,567", "1234567", "88.50", "壹佰"):
            assert s not in t, s
    win.release_current()
    assert win.state(win.files[0]) == "done"
