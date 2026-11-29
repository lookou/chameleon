"""示例项目：全部是虚构的单位、人名、金额，用来练习和做可用性测试，不需要真实客户文件。

内容故意留了几个要人工处理的地方：
- 被审计单位的一个简称“启岳”没填进词库 → 练习“选中文字，加入词库”；
- 一家供应商只在文中出现、词库里没有 → 看自动识别和“可能漏掉”；
- 证监会、上交所 → 内置“保留”分组，不替换；
- Word 回函的页眉里有公司简称 → 页眉不给 AI，列在“没有给 AI”里。
"""
import shutil

from chameleon import tuomin as T

NAME = "示例项目（虚构数据）"
PASSWORD = "shili-123456"
MARK = ".示例项目"
FULL = "杭州启岳智能装备股份有限公司"
ALIAS = "启岳智能"

PAGES = {
    "审计业务约定书.pdf": [[
        "审计业务约定书",
        "甲方：" + FULL + "（以下简称“启岳智能”）",
        "乙方：某某会计师事务所（特殊普通合伙）",
        "甲方法定代表人：周明远　联系电话：13900001234",
        "审计范围：2025年度财务报表，含合并及母公司报表。",
        "审计费用：人民币 380,000.00 元（大写：叁拾捌万元整）。",
        "甲方联系人：财务总监 林晓雯，邮箱 linxw@example.com",
        "甲方地址：浙江省杭州市余杭区文一西路1888号3幢",
    ]],
    "管理层说明.pdf": [[
        "关于2025年度经营情况的说明",
        "启岳本年实现营业收入 52,631.27 万元，同比增长 18.6%。",
        "主要客户为宁波恒川机电有限公司，占营业收入的 23.4%。",
        "前五大供应商中，苏州澄远精密部件有限公司采购额 6,215.40 万元。",
        "公司已于2025年4月收到中国证券监督管理委员会浙江监管局的问询函，",
        "并按上海证券交易所要求完成回复。",
    ], [
        "关联交易",
        "实际控制人周明远控制的杭州启明投资管理有限公司本年向公司拆借资金 1,200.00 万元，",
        "已于年末归还，按年利率 3.85% 计息。",
        "统一社会信用代码：91330110MA2XYZ7Q8K",
        "银行账号：6217 0012 3456 7890 012",
    ]],
}

LEDGER = [
    ["日期", "客户", "摘要", "金额"],
    ["2025-03-12", "宁波恒川机电有限公司", "销售 AGV 小车", 1286400.00],
    ["2025-06-30", "宁波恒川机电有限公司", "销售 机械臂", 2315000.00],
    ["2025-09-18", "绍兴禾丰纺织有限公司", "销售 输送线", 486250.00],
    ["2025-11-05", FULL, "内部调拨", 0],
    ["2025-12-20", "启岳智能（香港）有限公司", "出口 设备", 3750000.00],
]


WORD = {
    "header": "启岳智能 2025 年度审计　函证",
    "blocks": [
        "企业询证函（回函）",
        FULL + "：",
        "本公司与贵公司的往来款项列示如下，经核对相符：",
        [["截止日期", "贵公司欠", "欠贵公司", "备注"], ["2025-12-31", "2,315,000.00", "", "货款"]],
        "回函单位：宁波恒川机电有限公司（盖章）",
        "经办人：陈立波　电话：0574-87651234　日期：2026年1月15日",
    ],
}


def _pdf(path, pages):
    from PySide6.QtGui import QFont, QPageSize, QPainter, QPdfWriter
    w = QPdfWriter(str(path))
    w.setPageSize(QPageSize(QPageSize.A4))
    w.setResolution(72)
    p = QPainter(w)
    f = QFont()
    f.setFamilies(["PingFang SC", "Microsoft YaHei", "SimSun", "Noto Sans CJK SC", "Heiti SC"])
    f.setPointSize(11)
    p.setFont(f)
    for i, lines in enumerate(pages):
        if i:
            w.newPage()
        for k, s in enumerate(lines):
            p.drawText(56, 70 + 24 * k, s)
    p.end()


def _xlsx(path):
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "销售明细"
    for r in LEDGER:
        ws.append(r)
    wb.save(path)


def root():
    return T.base() / NAME


def exists():
    return (root() / MARK).exists()


def make():
    """（重新）生成示例项目，返回 (Project, 密码)。只会删除带标记的示例项目文件夹。"""
    from chameleon import engine as E
    r = root()
    if r.exists():
        if not (r / MARK).exists():
            raise T.Stop("“%s”不是本软件生成的示例项目，没有改动它" % r)
        shutil.rmtree(r)
    p = T.create(r)
    (r / MARK).write_text("示例项目，全部为虚构数据，可随时删除\n", encoding="utf-8")
    src = r / "原件"
    for name, pages in PAGES.items():
        _pdf(src / name, pages)
    _xlsx(src / "销售明细.xlsx")
    from chameleon import words
    words.write_docx(src / "询证函回函.docx", WORD["blocks"], header=WORD["header"])
    p.set_source(src)
    p.add_term("公司", FULL, [ALIAS])          # 故意没填“启岳”
    p.save_vault(E.Vault(), PASSWORD)
    p.log("open", by="示例", declared_not_secret=True, new=True)
    return p, PASSWORD
