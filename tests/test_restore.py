"""还原测试。全部为虚构数据。"""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import openpyxl
import pytest

from chameleon import engine as E
from chameleon import restore as R
from test_ui import app  # noqa: F401

PW = "fictional-pass-123"


def make(root, name, company, key=False):
    p = root / name
    (p / "保险库").mkdir(parents=True)
    v = E.Vault()
    v.token("公司", company, company)
    v.token("金额", "-1234.5", "-1,234.50")
    v.token("其他", "=x", "=HYPERLINK(1)")
    v.save(p / "保险库" / "map.enc", PW)
    if key:
        (p / R.KEY_FILE).write_text(PW + "\n", encoding="utf-8")
    return p


@pytest.fixture
def root(tmp_path):
    make(tmp_path, "甲", "北京华澄有限公司", key=True)
    make(tmp_path, "乙", "上海明诺有限公司")
    (tmp_path / "不是项目").mkdir()
    return tmp_path


def test_files(root):
    p = root / "甲"
    v = R.load(p, PW)
    f = root / "答.md"
    f.write_text("**【公司0001】** 与[公司0001]，【公司0099】", encoding="gb18030")
    dst, n, unknown, _ = R.restore_file(f, p, v)
    assert dst.read_text(encoding="utf-8") == "**北京华澄有限公司** 与北京华澄有限公司，【公司0099】"
    assert n == 2 and unknown == ["【公司0099】"]
    assert R.restore_file(f, p, v)[0] != dst            # 不覆盖
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "【公司0001】表"
    ws.append(["【公司0001】", "【金额0001】", "合计【金额0001】元", "【其他0001】", 5])
    wb.save(root / "a.xlsx")
    dst, n, unknown, notes = R.restore_file(root / "a.xlsx", p, v)
    ws = openpyxl.load_workbook(dst).worksheets[0]
    assert [c.value for c in ws[1]] == ["北京华澄有限公司", -1234.5, "合计-1,234.50元", "=HYPERLINK(1)", 5]
    assert ws["D1"].data_type == "s" and ws.title == "北京华澄有限公司表"
    assert (n, unknown, notes) == (5, [], [])
    wb.active["F1"] = '="【公司0001】"&E1'
    wb.save(root / "b.xlsx")
    dst, n, unknown, notes = R.restore_file(root / "b.xlsx", p, v)
    assert openpyxl.load_workbook(dst).worksheets[0]["F1"].value == '="北京华澄有限公司"&E1' and not notes  # 公式里引号中的占位符也还原
    with pytest.raises(ValueError):
        R.restore_file(root / "a.pdf", p, v)
    log = (p / "操作日志.jsonl").read_text(encoding="utf-8")
    assert "华澄" not in log and log.count("restore") == 4
