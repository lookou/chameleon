"""还原时在本机算 AI 写的算式。

金额脱敏后 AI 不知道真实数值，算不对。提示语让 AI 把计算写成 {{= (【金额0003】-【金额0007】)/【金额0003】*100 }}，
还原时把占位符换成真实金额，在这里算出结果。只认数字、占位符、+ - * / 和括号，不执行任何代码。
"""
import re
from decimal import Decimal, DivisionByZero, InvalidOperation, localcontext

from chameleon import engine as E
from chameleon.i18n import tr

# AI 明确写出的算式：{{= 算式 }}
MARK = re.compile(r"\{\{\s*[=＝]([^{}]{1,2000}?)\}\}")
_OPS = str.maketrans({"×": "*", "✕": "*", "＊": "*", "·": "*", "÷": "/", "／": "/", "−": "-", "–": "-", "—": "-",
                      "－": "-", "＋": "+", "（": "(", "）": ")", "％": "%", "，": ","})
_NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+"
_LEX = re.compile(r"\s*(?:(?P<tok>%s)|(?P<num>%s)(?P<pct>\s*%%)?|(?P<op>[-+*/()]))" % (E.TOKEN_LOOSE.pattern, _NUM))
# 没有标记、但看得出是算式的一串（至少一个金额占位符和一个运算符），只算出来供核对，不改原文
_ATOM = r"(?:%s|%s%%?)" % (E.TOKEN_LOOSE.pattern.replace("(%s)" % E._K, "(?:%s)" % E._K).replace(r"(\d{4,})", r"\d{4,}"),
                          _NUM)
_OP = r"[-+*/×÷−－＋／＊]"
BARE = re.compile(r"[(（]*\s*%s(?:\s*[)）]*\s*%s\s*[(（]*\s*%s)+\s*[)）]*" % (_ATOM, _OP, _ATOM))
MAX_DEPTH = 50

_CN_DIGIT = dict(zip("零壹贰叁肆伍陆柒捌玖", range(10)))
_CN_UNIT = {"拾": 10, "佰": 100, "仟": 1000}


class CalcError(ValueError):
    pass


def cn_amount(s):
    """大写金额（壹万贰仟元伍角）→ Decimal；看不懂返回 None。"""
    s = s.strip().rstrip("整正")
    m = re.fullmatch(r"([零壹贰叁肆伍陆柒捌玖拾佰仟万亿]*)[元圆]([零壹贰叁肆伍陆柒捌玖角分]*)", s)
    if not m:
        return None
    total, section, num = 0, 0, 0
    for ch in m.group(1):
        if ch in _CN_DIGIT:
            num = _CN_DIGIT[ch]
        elif ch in _CN_UNIT:
            section += (num or 1) * _CN_UNIT[ch]
            num = 0
        elif ch == "万":
            total += (section + num) * 10000
            section = num = 0
        elif ch == "亿":
            total = (total + section + num) * 100000000
            section = num = 0
    value = Decimal(total + section + num)
    for d, unit in re.findall(r"([壹贰叁肆伍陆柒捌玖])([角分])", m.group(2)):
        value += Decimal(_CN_DIGIT[d]) / (10 if unit == "角" else 100)
    return value


def amount(s):
    """原文里的金额文字 → (Decimal, 小数位数)。"""
    t = re.sub(r"[\s,，¥$€￥]", "", s)
    neg = t.startswith("(") and t.endswith(")")
    t = t.strip("()")
    if re.fullmatch(r"-?\d+(?:\.\d+)?", t):
        d = Decimal(t)
        return (-d if neg else d), max(0, -d.as_tuple().exponent)
    d = cn_amount(s)
    if d is None:
        raise CalcError(tr("“%s”不是能计算的数字") % s.strip())
    return d, (2 if d != d.to_integral_value() else 0)       # 大写金额有角分就按元角分两位显示


class _Parser:
    def __init__(self, expr, resolve):
        self.items, self.i, self.resolve = [], 0, resolve
        self.places, self.divides = 0, False
        pos, expr = 0, expr.translate(_OPS)
        while pos < len(expr):
            if not expr[pos:].strip():
                break
            m = _LEX.match(expr, pos)
            if not m:
                raise CalcError(tr("算式里有看不懂的内容：%s") % expr[pos:].strip()[:20])
            self.items.append(m)
            pos = m.end()

    def peek(self):
        m = self.items[self.i] if self.i < len(self.items) else None
        return m.group("op") if m is not None and m.group("op") else None

    def take(self):
        if self.i >= len(self.items):
            raise CalcError(tr("算式不完整"))
        self.i += 1
        return self.items[self.i - 1]

    def expr(self, depth=0):
        if depth > MAX_DEPTH:
            raise CalcError(tr("算式太复杂"))
        v = self.term(depth)
        while self.peek() in ("+", "-"):
            op = self.take().group("op")
            r = self.term(depth)
            v = v + r if op == "+" else v - r
        return v

    def term(self, depth):
        v = self.factor(depth)
        while self.peek() in ("*", "/"):
            op = self.take().group("op")
            r = self.factor(depth)
            if op == "*":
                v *= r
            else:
                if r == 0:
                    raise CalcError(tr("除数是 0"))
                self.divides = True
                v /= r
        return v

    def factor(self, depth):
        m = self.take()
        op = m.group("op")
        if op in ("+", "-"):
            v = self.factor(depth + 1)
            return -v if op == "-" else v
        if op == "(":
            v = self.expr(depth + 1)
            if self.peek() != ")":
                raise CalcError(tr("括号没有配对"))
            self.take()
            return v
        if op:
            raise CalcError(tr("算式写法不对"))
        if m.group("tok"):
            d, places = amount(self.resolve(E.TOKEN_LOOSE.match(m.group("tok").strip())))
        else:
            d = Decimal(m.group("num").replace(",", ""))
            places = max(0, -d.as_tuple().exponent)
            if m.group("pct"):
                d /= 100
                places = 0              # 13% 这样的税率不决定结果保留几位
        self.places = max(self.places, places)
        return d


def fmt(d, places, divides):
    """结果显示：除过的保留 2–4 位小数；否则按用到的金额的小数位数。千分位。"""
    if divides:
        q = d.quantize(Decimal("0.0001"))
        s = format(q, ",f").rstrip("0")
        whole, _, frac = s.partition(".")
        return "%s.%s" % (whole, frac.ljust(2, "0"))
    places = min(places, 4)
    q = d.quantize(Decimal(1).scaleb(-places)) if places else d.quantize(Decimal(1))
    return format(q, ",f")


def evaluate(expr, resolve):
    """算出 expr。resolve(占位符的 re.Match) 返回它的原文金额，或抛 CalcError。
    返回 (结果 Decimal, 显示文字)；算不出抛 CalcError。"""
    with localcontext() as ctx:
        ctx.prec = 34
        try:
            p = _Parser(expr, resolve)
            if not p.items:
                raise CalcError(tr("算式是空的"))
            v = p.expr()
            if p.i != len(p.items):
                raise CalcError(tr("算式写法不对"))
        except (InvalidOperation, DivisionByZero, OverflowError):
            raise CalcError(tr("算式写法不对"))
        return v, fmt(v, p.places, p.divides)


def substitute(expr, resolve_text):
    """把算式里的占位符换成原文，显示给复核人看算的是什么。"""
    return E.TOKEN_LOOSE.sub(lambda m: resolve_text(m), expr).strip()


def bare(text):
    """文中没加标记、但看得出是含金额占位符的算式的位置 [(起, 止)]。"""
    out = []
    for m in BARE.finditer(text):
        s = m.group()
        if not re.search(_OP, s) or not any(t.group(1) == "金额" for t in E.TOKEN_LOOSE.finditer(s)):
            continue
        a = m.start() + len(s) - len(s.lstrip())
        b = m.end() - (len(s) - len(s.rstrip()))
        while b > a and text[b - 1] in ")）" and text[a:b].count("(") + text[a:b].count("（") < \
                text[a:b].count(")") + text[a:b].count("）"):
            b -= 1                              # 多出来的右括号属于外面的句子
        while a < b and text[a] in "(（" and text[a:b].count("(") + text[a:b].count("（") > \
                text[a:b].count(")") + text[a:b].count("）"):
            a += 1
        out.append((a, b))
    return out
