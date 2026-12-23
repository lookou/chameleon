"""脱敏方式：每一类内容换成什么样子。

所有内容都先换成编号并查完残留，最后一步才按所选方式改写编号，所以换方式不会绕过识别和复查。
只有“编号”能还原；其余方式写出去的文字里没有编号，AI 的回答也就换不回来。"""
import re
from decimal import ROUND_HALF_UP, Decimal

from chameleon import calc as C
from chameleon import engine as E
from chameleon.i18n import tr

TOKEN, PARTIAL, APPROX, HIDE, PLAIN = "token", "partial", "approx", "hide", "plain"
# 界面上一行对应的类型
GROUPS = (("公司", "单位"), ("人员",), ("地址",), ("金额",), ("电话",), ("证件",), ("账号",), ("编号",), ("邮箱", "网址"),
          ("项目", "其他"))
MARK = "【其他0000】"          # 复查时顶替“按所选方式写出的内容”，当占位符看待


def names():
    return {TOKEN: tr("编号"), PARTIAL: tr("保留一部分"), APPROX: tr("只给大概"), HIDE: tr("全部隐藏"), PLAIN: tr("不脱敏")}


def choices(kind):
    return (TOKEN, APPROX if kind == "金额" else PARTIAL, HIDE, PLAIN)


def of(v, kind):
    if kind == "金额" and v.keep_amounts:
        return PLAIN
    m = v.methods.get(kind, TOKEN)
    return m if m in choices(kind) else TOKEN


def put(v, kind, method):
    if method not in choices(kind):
        raise ValueError(tr("%s 不支持这种脱敏方式") % kind)
    if kind == "金额":
        v.keep_amounts = method == PLAIN
    if method == TOKEN or v.keep_amounts and kind == "金额":
        v.methods.pop(kind, None)
    else:
        v.methods[kind] = method


def changed(v):
    """{类型: 方式}，只列不是“编号”的。"""
    return {k: of(v, k) for g in GROUPS for k in g if of(v, k) != TOKEN}


def of_item(v, t):
    """某一个占位符的方式：单独指定过的优先，否则跟随类型。"""
    m = v.items.get(t)
    return m if m in choices(t[1:3]) else of(v, t[1:3])


def put_item(v, t, method):
    if method not in choices(t[1:3]):
        raise ValueError(tr("%s 不支持这种脱敏方式") % t[1:3])
    if method == of(v, t[1:3]):
        v.items.pop(t, None)            # 和类型一样，不用单独记
    else:
        v.items[t] = method


def active(v):
    """有没有任何内容不是写成编号。"""
    return bool(changed(v)) or any(of_item(v, t) != TOKEN for t in v.items)


def used(v, kind):
    """这一类实际用到的方式（类型的 + 单独指定的）。"""
    return {of(v, kind)} | {of_item(v, t) for t in v.items if t[1:3] == kind}


def shown_names(v, words):
    """疑似简称里，只属于“不脱敏”的公司的那些：全称都给 AI 看了，不用再问。"""
    names = [(o, of_item(v, t) == PLAIN) for t, o in v.by_token.items() if t[1:3] == "公司"]
    out = set()
    for w in words:
        hit = [p for o, p in names if w in o]
        if hit and all(hit):
            out.add(w)
    return out


def _approx(s):
    try:
        d, _ = C.amount(s)
    except C.CalcError:
        return "【金额】"
    if not d:
        return "0"
    a = abs(d)
    if a < 10:
        return "不足10"
    digits = len(a.normalize().as_tuple().digits)
    # 保留两位有效数字；本来就只有一两位的保留一位，免得“大概”就是原数
    keep = 2 if digits > 2 else 1
    unit = Decimal(1).scaleb(a.adjusted() - keep + 1)
    n = (a / unit).quantize(Decimal(1), ROUND_HALF_UP) * unit
    return "约%s%s" % ("-" if d < 0 else "", "{:,}".format(int(n)))


def _partial(kind, s):
    s = E.squash(s)
    if kind in ("公司", "单位"):
        core = E.core_names(s)
        if core and core in s and core != s:
            return s.replace(core, "**")
        end = re.search(E.ORG_END + "$", s)
        return "**" + (end.group() if end and end.group() != s else "")
    if kind == "人员":
        return s[:1] + "*" * max(1, len(s) - 1)
    if kind == "地址":
        m = re.match(r"(?:%s{2,8}?(?:省|自治区))?%s{2,6}?(?:市|自治州)" % (E.H, E.H), s)
        return (m.group() if m and m.group() != s else "") + "**"
    if kind == "电话":
        d = re.sub(r"\D", "", s)
        if len(d) == 13 and d.startswith("86"):
            d = d[2:]
        return d[:3] + "****" + d[-4:] if re.fullmatch(r"1\d{10}", d) else "****" + d[-4:]
    if kind in ("证件", "账号"):
        return "****" + s[-4:] if len(s) >= 12 else "****"
    if kind == "编号":
        return s[:2] + "****" + s[-2:] if len(s) >= 8 else "****"
    if kind == "邮箱":
        return s[:1] + "***@***"
    if kind == "网址":
        return "【网址】"
    return s[:1] + "**"


def show(method, kind, original):
    if method == HIDE:
        return "【%s】" % kind
    if method == APPROX:
        return _approx(original)
    if method == PARTIAL:
        return _partial(kind, original)
    return re.sub(r"\t", " ", re.sub(r"\s*[\n\x1e]\s*", "", original)).strip()       # 不脱敏；换行会打乱表格


def render(text, v):
    """把占位符按所选方式改写。返回 (新文字, 复核用的信息)。没有改写时信息是 {}，否则：
    count {方式: 处数}；coded 只把“不脱敏”的换回、其余仍是编号的文字，用来对出每一处是哪个占位符；
    plain {占位符: 处数} 没有脱敏的；spots 新文字里每一处替换的 (起, 止, 占位符)；repl {占位符: 写成了什么}（仍用编号的不列）。"""
    how, count, memo, plain = {}, {}, {}, {}
    if not active(v):
        return text, {}

    def write(m):
        t = m.group()
        method = how.get(t)
        if method is None:
            method = how[t] = of_item(v, t) if t in v.by_token else TOKEN
        if method == TOKEN:
            return t
        if method == PLAIN:
            plain[t] = plain.get(t, 0) + 1
        count[method] = count.get(method, 0) + 1
        if t not in memo:
            memo[t] = show(method, t[1:3], v.by_token[t])
        return memo[t]
    coded = E.TOKEN.sub(lambda m: write(m) if of_item(v, m.group()) == PLAIN else m.group(), text)
    out, spots, pos, size = [], [], 0, 0
    for m in E.TOKEN.finditer(coded):
        new = write(m)
        out += [coded[pos:m.start()], new]
        size += m.start() - pos
        spots.append((size, size + len(new), m.group()))
        size += len(new)
        pos = m.end()
    if not count:
        return text, {}
    repl = {t: x for t, x in memo.items() if how[t] != PLAIN}
    return "".join(out + [coded[pos:]]), dict(count=count, coded=coded, spots=spots, repl=repl, plain=plain)


def cover(text, v):
    """复查前把“按所选方式写出的内容”盖住，剩下的照常严格复查。只认映射表里有的，多一个字都不放过。"""
    trie = {}
    if not active(v):
        return text
    for t, o in v.by_token.items():
        method = of_item(v, t)
        if method != TOKEN:
            node = trie
            for c in show(method, t[1:3], o):
                node = node.setdefault(c, {})
            node[""] = True
    out, i, n = [], 0, len(text)
    while i < n:
        node, j, end = trie, i, 0
        k = i
        while k and text[k - 1].isdigit() and i - k <= 4:
            k -= 1
        # 不从一串数字中间开始；科目编码前 4 位照常显示（“1002【编号0005】”），紧跟在它后面的可以
        if not (i and text[i].isdigit() and text[i - 1].isdigit()) or i - k <= 4:
            while j < n and text[j] in node:
                node = node[text[j]]
                j += 1
                if "" in node and not (j < n and text[j].isdigit() and text[j - 1].isdigit()):
                    end = j
        if end:
            out.append(MARK)
            i = end
        else:
            out.append(text[i])
            i += 1
    return "".join(out)
