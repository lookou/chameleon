"""还原时的本机计算（{{= 算式 }}、Excel 公式）。全部为虚构数据。"""
import json
import os
from decimal import Decimal

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import openpyxl
import pytest

from chameleon import calc as C
from chameleon import engine as E
from chameleon import restore as R
from chameleon import words as WD


@pytest.fixture
def v():
    v = E.Vault()
    v.token("金额", "1234000.00", "1,234,000.00")    # 【金额0001】
    v.token("金额", "234000.00", "234,000.00")       # 【金额0002】
    v.token("公司", "虚构甲公司", "虚构甲公司")         # 【公司0001】
    v.token("金额", "壹万贰仟伍佰元伍角整", "壹万贰仟伍佰元伍角整")  # 【金额0003】
    v.token("金额", "0", "0")                        # 【金额0004】
    v.token("金额", "-1234.5", "-1,234.50")          # 【金额0005】
    return v


def calc(text, v, sent=None):
    out, _, s = R.check(text, v, sent)
    return out, s["calcs"], s


def test_marked_formula_is_calculated_with_real_amounts(v):
    out, cs, s = calc("毛利率为 {{= (【金额0001】-【金额0002】)/【金额0001】*100 }}%。", v)
    assert out == "毛利率为 81.0373%。"
    (c,) = cs
    assert c["shown"] == "(1,234,000.00-234,000.00)/1,234,000.00*100" and not c["hint"] and not c["error"]
    assert out[c["at"][0]:c["at"][1]] == "81.0373"
    assert s["n"] == 3                       # 算式里的占位符也算还原了


def test_formatting_and_operators(v):
    assert calc("{{=【金额0001】+【金额0002】}}", v)[0] == "1,468,000.00"
    assert calc("{{= 【金额0001】 × 13% }}", v)[0] == "160,420.00"           # 税率不影响小数位
    assert calc("{{＝ （【金额0001】－【金额0002】）÷ 2 }}", v)[0] == "500,000.00"  # 全角符号
    assert calc("{{= 【金额0003】*2 }}", v)[0] == "25,001.00"                 # 大写金额
    assert calc("{{= 【金额0005】 - 1 }}", v)[0] == "-1,235.50"
    assert calc("{{= 10/4 }}", v)[0] == "2.50"
    assert calc("{{= 1/3 }}", v)[0] == "0.3333"
    assert calc("{{= -(-2)*3 }}", v)[0] == "6"


@pytest.mark.parametrize("expr, why", [
    ("【金额0001】/【金额0004】", "除数是 0"),
    ("【公司0001】+1", "不是金额"),
    ("【金额0099】+1", "本项目里没有"),
    ("(1+", "算式不完整"),
    ("(1+2", "括号没有配对"),
    ("1 2", "写法不对"),
    ("__import__('os')", "看不懂"),
    ("2**3", "写法不对"),
])
def test_errors_are_marked_not_guessed(v, expr, why):
    out, (c,), s = calc("结果 {{= %s }} 完" % expr, v)
    assert why in c["error"] and out.startswith("结果 〔无法计算：") and out.endswith("〕 完")
    if "0099" in expr:
        assert s["unknown"] == ["【金额0099】"]


def test_nesting_limit(v):
    _, (c,), _ = calc("{{= %s1%s }}" % ("(" * 200, ")" * 200), v)
    assert "复杂" in c["error"]


def test_unmarked_formula_is_only_a_hint(v):
    text = "差额 = 【金额0001】 - 【金额0002】（见附注），日期 2025-01-01，【公司0001】"
    out, (c,), s = calc(text, v)
    assert out == "差额 = 1,234,000.00 - 234,000.00（见附注），日期 2025-01-01，虚构甲公司"   # 正文不改
    assert c["hint"] and c["result"] == "1,000,000.00"
    assert out[c["at"][0]:c["at"][1]] == "1,234,000.00 - 234,000.00"
    assert s["n"] == 3                       # 不重复计数
    assert calc("只有【金额0001】，没有算式", v)[1] == []


def test_unsent_tokens_inside_formulas_are_flagged(v):
    _, _, s = calc("{{= 【金额0001】+【金额0002】 }}", v, sent={"【金额0001】"})
    assert s["unsent"] == ["【金额0002】"]


def test_text_file_and_log_keep_no_amounts(tmp_path, v):
    f = tmp_path / "答.md"
    f.write_text("合计 {{= 【金额0001】+【金额0002】 }} 元；{{= 1/0 }}", encoding="utf-8")
    proj = tmp_path / "项目"
    proj.mkdir()
    dst, n, unknown, _ = R.restore_file(f, proj, v)
    assert dst.read_text(encoding="utf-8").startswith("合计 1,468,000.00 元；〔无法计算")
    log = (proj / "操作日志.jsonl").read_text(encoding="utf-8")
    rec = json.loads(log.splitlines()[-1])
    assert rec["calcs"] == 2 and rec["calc_errors"] == 1 and rec["tokens"] == ["【金额0001】", "【金额0002】"]
    assert "1,468,000" not in log and "1234000" not in log


def test_word_formula_split_across_runs(v):
    xml = ('<w:body><w:p><w:r><w:t>合计 {{= 【金额</w:t></w:r><w:r><w:rPr><w:b/></w:rPr><w:t>0001】+【金额0002】</w:t>'
           '</w:r><w:r><w:t> }} 元，【公司0001】</w:t></w:r></w:p><w:p><w:r><w:t>无占位符</w:t></w:r></w:p></w:body>')
    out, n, unknown = R._docx_part(xml, v)
    text = "".join(m.group(1) for m in R._WT.finditer(out))
    assert text == "合计 1,468,000.00 元，虚构甲公司无占位符" and n == 3 and not unknown
    assert "<w:b/>" in out and "<w:t>无占位符</w:t>" in out      # 格式和没占位符的段落原样


def test_word_file(tmp_path, v):
    ai = tmp_path / "AI.docx"
    WD.write_docx(ai, ["增长额 {{= 【金额0001】-【金额0002】 }} 元", [["项目", "金额"], ["差额", "{{= 【金额0002】*2 }}"]]])
    proj = tmp_path / "项目"
    proj.mkdir()
    dst, n, unknown, _ = R.restore_file(ai, proj, v)
    t = R.source_text(dst)
    assert "增长额 1,000,000.00 元" in t and "468,000.00" in t and "{{" not in t


def test_excel_cells_and_formulas(tmp_path, v):
    ai = tmp_path / "AI表.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["收入", "【金额0001】"])
    ws.append(["成本", "【金额0002】"])
    ws.append(["毛利", "=B1-B2"])                                       # 引用单元格的公式：原样
    ws.append(["毛利率", "=(【金额0001】-【金额0002】)/【金额0001】"])       # 公式里直接写了占位符
    ws.append(["说明", '="【公司0001】"&"合计"'])
    ws.append(["算式", "{{= 【金额0001】+【金额0002】 }}"])
    ws.append(["句子", "合计 {{= 【金额0001】+【金额0002】 }} 元"])
    ws.append(["坏", "{{= 【金额0001】/0 }}"])
    wb.save(ai)
    proj = tmp_path / "项目"
    proj.mkdir()
    dst, n, unknown, notes = R.restore_file(ai, proj, v)
    out = openpyxl.load_workbook(dst)
    c = {r[0].value: r[1] for r in out.active.iter_rows()}
    assert c["收入"].value == 1234000.0 and c["成本"].value == 234000.0
    assert c["毛利"].value == "=B1-B2" and c["毛利"].data_type == "f"
    assert c["毛利率"].value == "=(1234000.00-234000.00)/1234000.00" and c["毛利率"].data_type == "f"
    assert c["说明"].value == '="虚构甲公司"&"合计"'
    assert c["算式"].value == 1468000.0
    assert c["句子"].value == "合计 1,468,000.00 元" and c["句子"].data_type == "s"
    assert c["坏"].value.startswith("〔无法计算")
    assert out.calculation.fullCalcOnLoad                               # 打开时用真实金额重算
    assert any("算不出" in x for x in notes) and not unknown


def test_excel_formula_quotes_and_leftovers(v):
    f, n, left, unknown = R.formula_restore('=IF(【金额0005】<0,"【公司0001】说""好""",【公司0001】)&【金额0099】', v)
    assert f == '=IF((-1234.50)<0,"虚构甲公司说""好""",【公司0001】)&【金额0099】'
    assert n == 2 and left == 2 and unknown == {"【金额0099】"}


def test_cn_amount():
    assert C.cn_amount("壹万贰仟伍佰元伍角整") == Decimal("12500.5")
    assert C.cn_amount("叁亿零伍万元整") == Decimal(300050000)
    assert C.cn_amount("拾元") == Decimal(10)
    assert C.cn_amount("壹佰元零伍分") == Decimal("100.05")
    assert C.cn_amount("不是金额") is None


def test_prompt_explains_formulas():
    from chameleon.app.project import PROMPT
    assert "{{= " in PROMPT and "【金额0003】" in PROMPT and "=C5-C9" in PROMPT
    # 提示语里的例子本身就能被识别
    ex = PROMPT[PROMPT.index("{{="):PROMPT.index("}}") + 2]
    assert C.MARK.fullmatch(ex)


def test_restore_page_lists_calculations(tmp_path, monkeypatch, v):
    from test_layout import window
    from test_ui import app  # noqa: F401
    w = window(tmp_path, monkeypatch)
    w.v = v
    w.ai.setPlainText("合计 {{= 【金额0001】+【金额0002】 }} 元；差额 【金额0001】-【金额0002】；{{= 1/0 }}")
    w.restore()
    assert w.back.toPlainText().startswith("合计 1,468,000.00 元")
    assert not w.r_calc.isHidden() and w.r_calc.count() == 3
    rows = [w.r_calc.item(i).text().split("\n") for i in range(3)]
    assert rows[0] == ["1,468,000.00", "＝ 1,234,000.00+234,000.00"]
    assert rows[1][0].startswith("1,000,000.00") and "参考" in rows[1][0]
    assert "除数是 0" in rows[2][0] and "1 个算不出" in w.r_calc_title.text()
    w.rgoto_calc(0)
    assert w.back.textCursor().selectedText() == "1,468,000.00"
    w.ai.setPlainText("没有算式")
    w.restore()
    assert w.r_calc.isHidden()
    w.close()
