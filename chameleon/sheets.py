"""Excel / CSV 读取。按表头和科目编码判断每个单元格是什么，拿不准的数字一律当金额。只读，不改原件。"""
import csv
import datetime
import re
import zipfile
from pathlib import Path

from chameleon import engine as E
from chameleon.i18n import tr

EXT = {".xlsx", ".xlsm", ".xls", ".csv"}
MAX_UNZIPPED = 1 << 30

HEAD = re.compile(r"科目|编码|代码|编号|名称|余额|借方|贷方|金额|日期|摘要|序号|行次|方向|年|月|凭证|客户|供应商|单位|户名|账号|"
                  r"姓名|期初|期末|本期|发生额|累计|合同|电话|地址|数量|单价|比例|备注|税|人$|银行|开户行|部门|项目|币种|账龄")
NOT_NAME = re.compile(r"编码|编号|代码|数量|类别|类型|分类|账号|金额|余额|日期|时间|电话|地址|比例|性质|级")
ROLES = [                       # 先匹配先用
    ("code", re.compile(r"科目(?:代码|编码|编号|号)")),
    ("acct", re.compile(r"科目名称|会计科目|一级科目|明细科目|^科目$")),
    ("addr", re.compile(r"地址|住所")),
    ("tel", re.compile(r"电话|手机|联系方式|传真")),
    ("acc", re.compile(r"账号|帐号|卡号|银行账户")),
    ("id", re.compile(r"身份证|证件号|信用代码|税号|纳税人识别号")),
    ("keep", re.compile(r"^(?:序号|行次|年度?|年份|月份?|日|会计期间|期间|级次|方向|账龄)$|比例|比率|占比|%|税率|利率|毛利率|增长率|变动率")),
    ("org", re.compile(r"客户|供应商|往来单位|往来户|对方单位|对方户名|单位名称|公司名称|开户行|开户银行|银行名称|交易对手|债务人|债权人|"
                       r"被投资单位|股东|户名|收款人|付款人|购买方|销售方|核算单位|关联方")),
    ("person", re.compile(r"姓名|经办|制单|审核人|复核人|记账人?$|出纳|员工|业务员|负责人|法人|法定代表人|联系人|编制人|借款人")),
    ("proj", re.compile(r"项目名称|工程名称|合同名称|研发项目")),
    ("num", re.compile(r"编号|编码|代码|凭证|票号|发票号|合同号|单号|字号")),
]
LABEL = re.compile(r"^(?:(被审计单位|编制单位|核算单位|单位名称|公司名称|客户名称|供应商)|(编制人?|复核人?|审核人?|制表人?|法定代表人|负责人))\s*(:?)$")

ENT_CODE = ("1002", "1012", "1121", "1122", "1123", "1131", "1132", "1221", "1511", "2001", "2201", "2202", "2203",
            "2205", "2231", "2232", "2241", "2501", "4001")
ENT_ACCT = {"银行存款", "其他货币资金", "应收票据", "应收账款", "预付账款", "预付款项", "应收股利", "应收利息", "其他应收款", "长期股权投资",
            "短期借款", "应付票据", "应付账款", "预收账款", "预收款项", "合同负债", "合同资产", "应付利息", "应付股利", "其他应付款",
            "长期借款", "长期应收款", "长期应付款", "实收资本", "股本"}
COMMON = ENT_ACCT | set(
    "合计 小计 总计 累计 其他 其它 无 暂无 本期 期初 期末 借 贷 平 借方 贷方 库存现金 原材料 库存商品 固定资产 累计折旧 无形资产 在建工程 "
    "应交税费 应付职工薪酬 资本公积 盈余公积 本年利润 利润分配 未分配利润 主营业务收入 主营业务成本 其他业务收入 其他业务成本 营业收入 营业成本 "
    "税金及附加 销售费用 管理费用 财务费用 研发费用 信用减值损失 资产减值损失 投资收益 营业外收入 营业外支出 所得税费用 净利润 利润总额 营业利润 "
    "资产总计 负债合计 所有者权益合计 流动资产 非流动资产 流动负债 货币资金 存货 押金 保证金 投标保证金 履约保证金 备用金 质保金 暂估 暂估应付款 "
    "代扣代缴 代扣社保 代扣公积金 社保 社会保险 公积金 住房公积金 工资 奖金 个人 单位 客户 供应商 员工 职工 关联方 非关联方 内部往来 外部往来 "
    "货款 工程款 设备款 材料款 服务费 房租 水电费 差旅费 运费 人民币 美元 欧元 港币 本金 利息 减值准备 坏账准备 信用借款 保证借款 抵押借款 质押借款 "
    "法人 自然人 国内 国外 境内 境外 基本户 一般户 专用户 借款 报销款 往来款 代垫款 暂收款 应付费用 预提费用 成本 损益调整".split())
# 这些科目的下级一般是费用、税种、资产类别，保留；其余下级科目名称默认替换
SAFE_SUB = ("1601", "1602", "1603", "1701", "1702", "1703", "2211", "2221", "4101", "4104", "6403", "6601", "6602", "6603", "6801")
NUMSTR = re.compile(r"^[¥$€]?\s*\(?[-+]?[\d,]*\d(?:\.\d+)?\)?$")


def clean(s):
    return re.sub(r"\s+", " ", E.normalize(s)).strip()


def number(v):
    """15 位有效数字，去掉浮点尾差。"""
    s = "%.15g" % v
    if "e" in s:
        s = format(v, "f").rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def cell(v, pct=False):
    """返回 (文本, 是否数值)"""
    if v is None:
        return "", False
    if isinstance(v, bool):
        return ("是" if v else "否"), False
    if isinstance(v, (int, float)):
        if pct:
            return "%.6g%%" % (v * 100), False
        return number(v), True
    if isinstance(v, datetime.datetime):
        return v.strftime("%Y-%m-%d" if (v.hour, v.minute, v.second) == (0, 0, 0) else "%Y-%m-%d %H:%M"), False
    if isinstance(v, (datetime.date, datetime.time)):
        return v.isoformat(), False
    return clean(str(v)), False


def kind_of(name):
    return "人员" if re.match(r"^[%s]%s{1,2}$" % (E.SURN, E.H), name) else "公司"


def useful(s):
    return (2 <= len(s) <= 40 and s not in COMMON and re.search(r"[一-鿿A-Za-z]{2}", s)
            and not E.TOKEN.search(s) and not NUMSTR.match(s))


def name_kind(s, default="其他"):
    s = E.squash(s)
    if re.search(E.ORG_END + r"(?:\([^()]*\))?$", s):
        return "公司"
    return "人员" if kind_of(s) == "人员" else default


def sub_parts(t, code, tops):
    """科目名称拆段。返回 ((文本, 类型或 None 表示按正文处理), ...)"""
    m = re.match(r"^(\[[^\]]{1,6}\]\s*)(.+)$", t)
    if m:                                       # [辅]xxx、[客商]xxx：辅助核算，整段替换
        s = m.group(2).strip()
        return ((m.group(1), None), (s, None if s in COMMON else name_kind(s)))
    ent = code.startswith(ENT_CODE)
    safe = len(code) <= 4 or code.startswith(SAFE_SUB)
    out = []
    for i, x in enumerate(re.split(r"([-_\\/|—·:]+)", t)):
        s = x.strip()
        keep = (i % 2 or not s or s in COMMON or s in tops or (safe and not (i and ent)) or NUMSTR.match(s))
        if code == "" and i == 0:
            keep = keep or not re.search(r"[-_\\/|—·:]", t)      # 没有编码列：只处理下级
        out.append((x, None if keep else name_kind(s, "公司" if ent else "其他")))
    return tuple(out)


def is_header(row):
    texts = [t for t, n in row if t]
    if len(texts) < 2 or any(n or NUMSTR.match(t) for t, n in row if t):
        return False
    hit = sum(len(t) <= 12 and bool(HEAD.search(t)) and t not in COMMON - {"借方", "贷方", "期初", "期末", "本期"} for t in texts)
    return hit >= max(2, 0.6 * len(texts))


def role_of(t):
    for role, p in ROLES:
        if p.search(t) and not (role in ("org", "person", "proj") and NOT_NAME.search(t)):
            return role
    return ""


def analyze(grid):
    """grid: [[(文本, 是否数值)]] → (rows: [[(文本, 角色)]], 发现的名称)"""
    roles, rows, found, last_head, tops, codes = {}, [], set(), -9, set(), set()

    def add(kind, s):
        s = E.squash(s)
        if useful(s):
            found.add((kind or kind_of(s), s))
    for i, row in enumerate(grid):
        if is_header(row):
            if i - last_head > 1:
                roles = {}
            last_head = i
            for j, (t, _) in enumerate(row):
                if t and role_of(t):
                    roles[j] = role_of(t)
            rows.append([(t, "head") for t, _ in row])
            for t, _ in row:
                found |= E.collect(t)
            continue
        out, code = [], ""
        for j, (t, _) in enumerate(row):
            if roles.get(j) == "code" and t:
                code = re.match(r"^[\d.\-]*", t).group().replace(".", "").replace("-", "")
        for j, (t, isnum) in enumerate(row):
            role = roles.get(j, "")
            if not t:
                out.append(("", ""))
                continue
            if role == "code":
                code = re.match(r"^[\d.\-]*", t).group().replace(".", "").replace("-", "")
                if re.fullmatch(r"[1-6]\d{3}", t):
                    codes.add(t)
                    out.append((t, "keep"))
                elif code[:4] in codes and re.match(r"^\d{4}", t):
                    out.append((t, "code"))          # 留一级科目，其余替换
                else:
                    out.append((t, "num"))           # 辅助核算编码，整个替换
                    code = "?"
                continue
            if isnum or NUMSTR.match(t):
                if role in ("keep", "num", "tel", "acc", "id"):
                    out.append((t, role))
                elif not isnum and (len(re.sub(r"\D", "", t)) >= 15 or re.match(r"^0\d", t)):
                    out.append((t, "num"))
                else:
                    out.append((t, "amt"))
                continue
            if role in ("org", "person", "proj"):
                add({"org": None, "person": "人员", "proj": "项目"}[role], t)
            elif role == "acct":
                if len(code) == 4:
                    tops.add(t)
                parts = sub_parts(t, code, tops)
                if parts[0][0] in ENT_ACCT and not code:
                    parts = tuple((x, k and name_kind(x, "公司")) for x, k in parts)
                for x, k in parts:
                    # 2-3 字的短词只替换本格；往来、银行等科目和人名例外
                    if k and (len(E.squash(x)) >= 4 or k == "人员" or code.startswith(ENT_CODE)):
                        add(k, x)
                found |= E.collect(t)
                out.append((t, ("parts", parts)))
                continue
            m = LABEL.match(t)
            if m and (m.group(3) or t in ("被审计单位", "编制单位", "核算单位")):
                right = next((x for x, _ in row[j + 1:] if x), "")
                if right and not LABEL.match(right):
                    add("公司" if m.group(1) else "人员", right)
            m = re.match(r"^(?:被审计单位|编制单位|核算单位|单位名称|公司名称)\s*:\s*(.{2,40})$", t)
            if m:
                add("公司", m.group(1))
            found |= E.collect(t)
            out.append((t, "addr" if role == "addr" else ""))
        rows.append(out)
    return rows, found


def _xlsx(path, r, block, secret):
    import openpyxl
    if not zipfile.is_zipfile(path):
        return block(tr("无法打开（加密或损坏）"))
    with zipfile.ZipFile(path) as z:
        if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED:
            return block(tr("文件解压后过大"))
        for i in z.infolist():
            low = i.filename.lower()
            if low.startswith("xl/media/"):
                r["pictures"] += 1
            if not low.endswith((".xml", ".rels", ".vml")):
                continue
            x = z.read(i).decode("utf-8", "replace")
            if "<!DOCTYPE" in x or "<!ENTITY" in x:
                return block(tr("文件结构异常"))
            if low.startswith("xl/worksheets/sheet"):
                if re.search(r"<legacyDrawingHF\b|<picture\b", x):
                    r["wm_image"] += 1            # 页眉图片、背景图：Excel 常见的水印做法
                if re.search(r"<f\b(?:[^>]*/>|[^>]*>[^<]*</f>)\s*(?:<v\s*/>|<v></v>)?\s*</c>", x):
                    block(tr("有公式没有计算结果，请用 Excel 打开并保存一次"))
                for m in re.finditer(r"<(?:odd|even|first)(?:Header|Footer)>([^<]*)<", x):
                    t = clean(re.sub(r"&amp;(?:\"[^\"]*\"|[A-Z]|\d+)|&quot;[^&]*&quot;", "", m.group(1)))
                    if t:
                        r["dropped"].append(tr("页眉页脚：") + t)
                        secret(t, True)
            elif low.startswith(("xl/drawings/", "xl/comments", "xl/threadedcomments", "docprops/", "xl/charts/")):
                # 段内拼接，段间换行
                x2 = re.sub(r"</(?:a:p|comment|threadedComment|c:pt|[\w:]*title|[\w:]*subject|[\w:]*creator)>", "\n", x)
                t = E.normalize(re.sub(r"<[^>]+>", "", x2))
                if "drawing" in low and low.endswith(".xml"):
                    parts = {clean(y) for y in t.split("\n") if clean(y)}
                    for y in parts:
                        r["dropped"].append(tr("文本框/水印：") + y)
                        secret(y, True)
                secret(t, False)
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True, keep_links=False)
    try:
        for ws in wb.worksheets:
            ws.reset_dimensions()
            grid = [[cell(c.value, "%" in str(c.number_format or "")) for c in row] for row in ws.iter_rows()]
            yield ws.title, ws.sheet_state != "visible", grid
    finally:
        wb.close()


def _xls(path, r, block, secret):
    import xlrd
    with open(path, "rb") as f:
        raw = f.read()
    if any((w + "★").encode(enc) in raw for w in ("绝密", "机密", "秘密") for enc in ("utf-16-le", "gb18030")):
        r["raw_secret"] = True
    r["dropped"].append(tr("旧版 xls：批注、文本框、页眉、图片未检查，请看原件"))
    wb = xlrd.open_workbook(file_contents=raw, formatting_info=False)
    for s in wb.sheets():
        grid = []
        for i in range(s.nrows):
            row = []
            for c in s.row(i):
                v = c.value
                if c.ctype == xlrd.XL_CELL_DATE:
                    try:
                        v = xlrd.xldate_as_datetime(v, wb.datemode)
                    except Exception:
                        pass
                elif c.ctype == xlrd.XL_CELL_BOOLEAN:
                    v = bool(v)
                elif c.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK, xlrd.XL_CELL_ERROR):
                    v = None
                row.append(cell(v))
            grid.append(row)
        yield s.name, s.visibility != 0, grid


def _csv(path, r, block, secret):
    raw = Path(path).read_bytes()
    try:
        s = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        s = raw.decode("gb18030")
    yield "CSV", False, [[cell(x) for x in row] for row in csv.reader(s.splitlines())]


def extract(path):
    path = Path(path)
    r = {"path": str(path), "n": 0, "scan": 0, "status": "ok", "reason": "", "pages": [], "pictures": 0, "wm": [],
         "wm_maybe": [], "wm_image": 0, "raw_secret": False, "sheets": [], "terms": set(), "dropped": [], "hidden": 0}

    def block(why):
        if r["status"] == "ok":
            r.update(status="blocked", reason=why)

    def secret(t, strict):
        if E.secret_marked(t) or (strict and E.secret_name(t)):
            r["raw_secret"] = True
    reader = {".xls": _xls, ".csv": _csv}.get(path.suffix.lower(), _xlsx)
    try:
        for name, hidden, grid in reader(path, r, block, secret):
            name = clean(name)
            secret(name, True)
            for row in grid:
                for t, n in row:
                    if t and not n and "密" in t:
                        secret(t, False)
            while grid and not any(t for t, _ in grid[-1]):
                grid.pop()
            width = max((j + 1 for row in grid for j, (t, _) in enumerate(row) if t), default=0)
            rows, found = analyze([row[:width] for row in grid])
            r["hidden"] += bool(hidden)
            r["terms"] |= found | E.collect(name)
            r["sheets"].append({"name": name + ("（隐藏）" if hidden else ""), "rows": rows})
        r["n"] = len(r["sheets"])
        if not any(s["rows"] for s in r["sheets"]):
            block(tr("没有数据"))
    except Exception as e:
        block(tr("无法读取（加密、损坏或格式不支持，%s）") % type(e).__name__)
    r["dropped"] = sorted(set(r["dropped"]))
    return r


# ---------- 脱敏文本与表格互转 ----------
MARK = "--- 工作表%d %s ---"
MARK_RE = re.compile(r"^--- 工作表\d+ (.*) ---$")


def is_table(text):
    return bool(MARK_RE.match(text.split("\n", 1)[0]))


def dump(sheets):
    out = []
    for i, (name, rows) in enumerate(sheets, 1):
        out.append(MARK % (i, name))
        out += ["\t".join(row) for row in rows]
    return "\n".join(out) + "\n"


def parse(text):
    sheets = []
    for line in text.rstrip("\n").split("\n"):
        m = MARK_RE.match(line)
        if m:
            sheets.append((m.group(1), []))
        elif sheets:
            sheets[-1][1].append(line.split("\t"))
    return sheets


def write_xlsx(text, path, numbers=False):
    """由复核过的文本生成全新 xlsx，不含公式。numbers: 金额写成数字（编码、科目列除外）。"""
    import openpyxl
    from openpyxl.cell import WriteOnlyCell
    wb = openpyxl.Workbook(write_only=True)
    for i, (name, rows) in enumerate(parse(text), 1):
        ws = wb.create_sheet("%d %s" % (i, re.sub(r"[\[\]:*?/\\']", "_", name)[:26]))
        fixed = {j for row in rows[:20] for j, t in enumerate(row)
                 if len(t) <= 12 and not NUMSTR.match(t) and re.search("编码|编号|代码|科目|凭证|账号|电话|证件", t)}
        for row in rows:
            cells = []
            for j, t in enumerate(row):
                num = (numbers and j not in fixed and len(t) <= 18
                       and re.fullmatch(r"-?(?:0|[1-9]\d*)(?:\.\d+)?", t))
                c = WriteOnlyCell(ws, value=(float(t) if "." in t else int(t)) if num else t or None)
                if t and not num:
                    c.data_type = "s"
                cells.append(c)
            ws.append(cells)
    wb.save(path)
