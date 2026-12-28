"""脱敏引擎。纯离线。只输出全新文本，不在原 PDF 上改，因此不会带出隐藏层、元数据和图片。"""
import ctypes
import json
import os
import re
import unicodedata
from decimal import Decimal, InvalidOperation
from chameleon.i18n import tr

_K = "公司|单位|人员|地址|金额|编号|证件|账号|电话|邮箱|网址|项目|其他"
TOKEN = re.compile(r"【(?:%s)\d{4,}】" % _K)
TOKEN_LOOSE = re.compile(r"[【\[]\s*(%s)\s*(\d{4,})\s*[】\]]" % _K)
KINDS = {"公司", "单位", "人员", "地址", "项目", "其他"}

_ZW = re.compile("[­​-‏ -‮⁠﻿￾￿]")
_CTRL = re.compile(r"[\x00-\x08\x0b\x0e-\x1f]")


# 部首补充区的字形（有些 PDF 字体把“页”“长”“门”提取成 ⻚ ⻓ ⻔），NFKC 不处理，不换回来词库就对不上
_RADICAL = str.maketrans({
    0x2E9F: "母", 0x2EA0: "民", 0x2EAC: "示", 0x2EC1: "虎", 0x2EC4: "西", 0x2EC5: "见", 0x2EC6: "角", 0x2EC8: "讠",
    0x2EC9: "贝", 0x2ECB: "车", 0x2ECD: "辶", 0x2ED0: "钅", 0x2ED3: "长", 0x2ED4: "门", 0x2ED7: "雨", 0x2ED8: "青",
    0x2EDA: "页", 0x2EDB: "风", 0x2EDC: "飞", 0x2EDD: "食", 0x2EE0: "饣", 0x2EE2: "马", 0x2EE3: "骨", 0x2EE4: "鬼",
    0x2EE5: "鱼", 0x2EE6: "鸟", 0x2EE7: "卤", 0x2EE8: "麦", 0x2EE9: "黄", 0x2EEA: "黾", 0x2EEC: "齐", 0x2EEE: "齿",
    0x2EF0: "龙", 0x2EF3: "龟"})


def normalize_keep(s):
    """规范化但保留【】占位符。"""
    return _ZW.sub("", unicodedata.normalize("NFKC", s)).translate(_RADICAL)


def normalize(s):
    s = _CTRL.sub("", normalize_keep(s))          # NFKC：全角数字、康熙部首等
    s = s.replace("\r\n", "\n").replace("\r", "\n").replace("\f", "\n")
    return s.replace("【", "[").replace("】", "]")   # 避免与占位符冲突


def squash(s):
    return re.sub(r"\s+", "", s)


# ---------- 涉密标志 ----------
_SECRET = [
    re.compile(r"(?:绝\s*密|机\s*密|秘\s*密)\s*[★☆*]"),
    re.compile(r"(?m)^\s*(?:绝\s*密|机\s*密|秘\s*密)\s*(?:$|[\(]|\d+\s*年)"),
    re.compile(r"(?:密级|秘密等级|保密等级)\s*:?\s*(?:绝\s*密|机\s*密|秘\s*密)"),
    re.compile(r"国家秘密载体|涉密文件|涉密项目|军事秘密"),
]


def secret_marked(text):
    return any(p.search(text) for p in _SECRET)


def secret_name(name):
    """文件名、目录名用更严的规则；“商业秘密”不算。"""
    return bool(re.search(r"绝密|机密|涉密|(?<!商业)秘密", normalize(name)))


# ---------- 规则 ----------
H = r"[一-鿿]"
ORG_END = (r"(?:有限责任公司|股份有限公司|有限公司|集团公司|总公司|分公司|事务所|合伙企业|研究院|研究所|"
           r"基地|医院|大学|学院|委员会|管理局|工厂|集团|银行|支行|分行|部队)")
ORG = re.compile(r"(?:%s|[A-Za-z0-9()·]){2,30}?%s(?:\([^()\n]{2,12}\))?(?:%s{2,12}?(?:分公司|支行|分行|分所))?"
                 % (H, ORG_END, H))
UNIT = re.compile(r"(?<!\d)\d{5}\s*部队")
LEAD = re.compile(r"^.*?(?:我们审计了|本公司与|本公司向|公司名称|单位名称|开户银行|客户名称|供应商名称|"
                  r"被审计单位|收款人|付款人|采购自|销售给)")
# 省级和主要地级地名：公司名几乎都从地名或字号开始，名称中间出现地名、前面又有引导词，说明吞进了正文
REGION = ("北京|上海|天津|重庆|河北|山西|辽宁|吉林|黑龙江|江苏|浙江|安徽|福建|江西|山东|河南|湖北|湖南|广东|海南|四川|贵州|云南|"
          "陕西|甘肃|青海|台湾|内蒙古|广西|西藏|宁夏|新疆|香港|澳门|中国|"
          "石家庄|唐山|保定|廊坊|沧州|邯郸|太原|大同|沈阳|大连|鞍山|长春|吉林|哈尔滨|大庆|南京|无锡|徐州|常州|苏州|南通|扬州|镇江|"
          "泰州|盐城|连云港|淮安|宿迁|杭州|宁波|温州|嘉兴|湖州|绍兴|金华|衢州|舟山|台州|丽水|义乌|合肥|芜湖|蚌埠|马鞍山|安庆|"
          "福州|厦门|泉州|漳州|莆田|南昌|赣州|九江|济南|青岛|烟台|潍坊|淄博|济宁|临沂|威海|日照|郑州|洛阳|开封|新乡|南阳|武汉|宜昌|"
          "襄阳|长沙|株洲|湘潭|岳阳|常德|广州|深圳|珠海|汕头|佛山|东莞|中山|惠州|江门|湛江|肇庆|海口|三亚|成都|绵阳|德阳|宜宾|"
          "贵阳|遵义|昆明|西安|宝鸡|咸阳|兰州|西宁|呼和浩特|包头|鄂尔多斯|南宁|柳州|桂林|拉萨|银川|乌鲁木齐|雄安|浦东|滨海")
LEAD_WORD = re.compile(r"^(.*?(?:为|是|与|向|及|对|在|由|系|和|包括|其中|以及|子公司|母公司|关联方|股东|客户|供应商|"
                       r"委托|聘请|收到|支付给|来自))(?=(?:%s))" % REGION)


def cut_lead(name):
    """去掉自动识别时吞进名称前面的正文：“……控制的杭州某某有限公司”“主要客户为宁波某某有限公司”。"""
    i = name.rfind("的")
    if 0 <= i < len(name) - 6:
        name = name[i + 1:]
    while True:
        m = LEAD_WORD.match(name)
        if not m or len(name) - m.end() < 6:
            return name
        name = name[m.end():]


GENERIC = re.compile(r"^(?:本|该|子|母|贵|各|我|及其|其他|所属|合并|关联)*(?:有限责任公司|股份有限公司|有限公司|"
                     r"集团公司|总公司|分公司|集团|银行|部队|委员会)$")

SURN = ("赵钱孙李周吴郑王冯陈褚卫蒋沈韩杨朱秦尤许何吕施张孔曹严华金魏陶姜戚谢邹喻柏水窦章云苏潘葛奚范彭郎鲁韦昌马苗凤花方俞任袁柳"
        "鲍史唐费廉岑薛雷贺倪汤滕殷罗毕郝安常乐于时傅皮卞齐康伍余元卜顾孟平黄和穆萧尹姚邵湛汪祁毛禹狄米贝明臧计伏成戴宋庞熊纪舒"
        "屈项祝董梁杜阮蓝闵席季麻强贾路江童颜郭梅盛林钟徐邱骆高夏蔡田樊胡凌霍虞万柯卢莫房解应宗丁宣邓单洪包左石崔吉龚程邢裴陆荣翁"
        "荀惠曲封靳段焦谷侯班秋仲伊宫宁仇甘武符刘景龙叶黎白蒲池乔闻党翟谭申冉桑桂牛边燕温庄晏柴瞿阎连习艾容向古易廖耿寇广欧师巩聂晁"
        "敖冷辛简饶曾关查游权付代肖闫")
PERSON = re.compile(
    r"(?:法定代表人|法人代表|负责人|经办人|联系人|签字人|制表人|复核人|审核人|审批人|批准人|出纳|会计|主管|董事长|总经理|"
    r"财务总监|项目经理|注册会计师|股东|姓名|户名|收件人|借款人|担保人)"
    r"(?:\([^()\n]{1,8}\))?[ \t]*:?[ \t]*"
    r"((?:欧阳|上官|司马|诸葛|皇甫|尉迟|[%s])[ \t]*%s(?:[ \t]?%s)?)(?!%s)" % (SURN, H, H, H))
ADDR_LABEL = re.compile(r"(?:注册地址|办公地址|通讯地址|经营地址|联系地址|住所|地址)[ \t]*:[ \t]*([^\n,。;]{4,60})")
ADDR = re.compile(r"(?:%s{2,8}(?:省|自治区))?%s{2,8}?(?:市|县|州|旗)%s{0,16}?(?:路|街|道|巷|村|镇)\s*\d+\s*号?"
                  r"(?:[一-鿿\d\-A-Z]{0,20}?(?:室|楼|层|栋|座))?" % (H, H, H))

GAP = r"[ \t\-]?"
SIMPLE = [
    ("邮箱", re.compile(r"[A-Za-z0-9._%+\-]+\s?@\s?[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")),
    ("网址", re.compile(r"(?:https?://|www\.)[A-Za-z0-9./?=&_%#:\-]+", re.I)),
    ("证件", re.compile(r"(?<![0-9A-Za-z])\d{6}" + GAP + r"(?:18|19|20)\d{2}" + GAP + r"\d{4}" + GAP
                      + r"\d{3}[0-9Xx](?![0-9A-Za-z])")),
    ("证件", re.compile(r"(?<![0-9A-Za-z])[0-9A-HJ-NPQRTUWXY]{2}\d{6}[0-9A-HJ-NPQRTUWXY]{10}(?![0-9A-Za-z])")),
    ("账号", re.compile(r"(?<!\d)\d{4}(?:[ \-]\d{4}){2,4}(?:[ \-]\d{1,4})?(?!\d)")),
    ("账号", re.compile(r"(?<!\d)\d{15,25}(?!\d)")),
    ("电话", re.compile(r"(?<!\d)(?:\+?86[ \-]?)?1[3-9]\d[ \-]?\d{4}[ \-]?\d{4}(?!\d)")),
    ("电话", re.compile(r"(?<!\d)(?:\(0\d{2,3}\)|0\d{2,3}[ \-])\s?\d{7,8}(?:-\d{1,5})?(?!\d)")),
    ("金额", re.compile(r"[壹贰叁肆伍陆柒捌玖拾佰仟][零壹贰叁肆伍陆柒捌玖拾佰仟万亿]*[元圆](?:[零壹贰叁肆伍陆柒捌玖角分]+)?整?")),
    ("金额", re.compile(r"(?<![A-Za-z0-9_.,])-?\d{1,3}(?:,\d{3})+(?:\.\d+)?(?!\d)(?!\s*%)")),
    ("金额", re.compile(r"(?<![\d.])-?\d+(?:\.\d+)?(?=\s*[十百千万亿]*\s*(?:元|美元|欧元|港元|港币|人民币|RMB|CNY|USD))")),
    ("金额", re.compile(r"(?<=[¥$€])\s*-?\d+(?:\.\d+)?")),
    ("金额", re.compile(r"(?<![\d.])-?\d+\.\d{2}(?![\d.])(?!\s*%)")),
    # 字母数字混排的长串整体替换（写错或识别错的信用代码、合同号等），免得只换掉前面的数字、后半截被复查拦下
    ("编号", re.compile(r"(?<![A-Za-z0-9])(?=[A-Za-z0-9]*\d)(?=[A-Za-z0-9]*[A-Za-z])[A-Za-z0-9]{10,}(?![A-Za-z0-9])")),
    ("编号", re.compile(r"(?<![A-Za-z0-9])[A-Z]{1,8}[\-_]?\d[A-Za-z0-9\-_]{4,}")),
    ("编号", re.compile(r"\d{5,}")),               # 兜底：任何 5 位以上连续数字都不放行
]


# 名称后面括号里的批注：（盖章）（签字）（以下简称“某某”）（注1）。不是名称的一部分；（香港）（集团）（特殊普通合伙）不动
NOTE = re.compile(r"\([^()]*(?:章|签字|签名|简称|下称|以下|统称|合称|注)[^()]*\)?$")


def trim_parens(name):
    """去掉两头多出来的括号和点；成对的括号（“…事务所(特殊普通合伙)”）保留。"""
    while True:
        old = name
        name = name.strip("·")
        if name.endswith("(") or (name.endswith(")") and name.count(")") > name.count("(")):
            name = name[:-1]
        if name.startswith(")") or (name.startswith("(") and name.count("(") > name.count(")")):
            name = name[1:]
        if name == old:
            return name


def collect(text):
    """第一遍：从一份文本里找出机构、人员，供整个项目统一替换。"""
    found = set()
    joined = re.sub(r"(?<=[一-鿿])[ \t]*\n[ \t]*(?=[一-鿿])", "", text)
    for t in (text, joined):          # 再把换行拼起来找一遍，抓跨行名称
        for m in ORG.finditer(t):
            name = cut_lead(trim_parens(LEAD.sub("", NOTE.sub("", squash(m.group())))))
            if len(name) >= 5 and not GENERIC.match(name):
                found.add(("公司", name))
    for m in UNIT.finditer(text):
        found.add(("单位", squash(m.group())))
    for m in PERSON.finditer(text):
        found.add(("人员", squash(m.group(1))))
    return found


def trim_lead(name, fulls):
    """自动识别有时把前面的正文也吞进名称（“本年度与某某集团有限公司”）。名称里含词库全称、
    或以词库全称的前半截结尾时，去掉这个词库名称，返回前面那段；不是这种情况返回 None。
    词库名称后面还跟着 2 个以上汉字（如“…有限公司北京分行”）是更具体的机构，不动。"""
    for f in fulls:
        i = name.find(f)
        if i > 0 and len(re.findall(H, name[i + len(f):])) < 2:
            return name[:i]
        if i < 0 and len(f) >= 6:
            for j in range(len(f) - 1, 5, -1):
                if len(name) > j and name.endswith(f[:j]):
                    return name[:-j]
    return None


GENERIC_CORE = set("中国 中央 中华 国家 国际 全国 人民 工商 农业 建设 交通 招商 科技 技术 实业 投资 贸易 工程 信息 管理 服务 "
                   "会计 财务 审计 资产 公司 单位 市场 北方 南方 东方 西部 华东 华北 华南 第一 第二 应收 应付 其他 本公 我们".split())


def core_names(name):
    """公司名去掉地名和后缀后的字号，用于抓简称。"""
    n = re.sub(r"\(.*?\)", "", name)
    n = re.sub(ORG_END + "$", "", n)
    n = re.sub(r"^(?:%s{2,3}(?:省|市|自治区))+" % H, "", n)
    return re.sub(r"^(?:北京|上海|天津|重庆|深圳|广州|江苏|浙江|山东|广东|四川|湖北|湖南|河南|河北|安徽|福建|陕西|辽宁|中国)", "", n)


class Vault:
    """映射表。内存中明文，落盘用 scrypt + AES-256-GCM 加密。"""

    def __init__(self):
        self.by_key, self.by_token, self.count, self.files = {}, {}, {}, {}
        self.checked = []          # 已人工确认图片水印的文件
        self.keep_amounts = False  # 保留金额
        self.methods = {}          # 类型 → 脱敏方式（见 methods.py），没写的用编号
        self.items = {}            # 占位符 → 单独指定的脱敏方式，优先于类型的方式
        self.shown = {}            # 文件编号 → 按所选方式写出的内容哈希，放行时核对没被改过
        self.hold = []             # 还原时不换回原文的类型
        self._hold_items = {}      # 这次单独勾选的占位符 → 是否不还原（不保存）
        self.ignored = []          # 复核人确认“不是简称”的疑似简称
        self.origin = {}           # 占位符 → 来源（词库分组、自动识别、规则），用于追溯；不含原文

    def token(self, kind, key, original):
        k = kind + "\0" + key
        if k not in self.by_key:
            self.count[kind] = self.count.get(kind, 0) + 1
            t = "【%s%04d】" % (kind, self.count[kind])
            self.by_key[k], self.by_token[t] = t, original
        return self.by_key[k]

    def held(self, t):
        """用户选择不还原的占位符。"""
        return self._hold_items.get(t, t[1:3] in self.hold)

    @staticmethod
    def _key(pw, salt):
        """旧格式（TMv1 / TMc1）的密钥：scrypt N=2^15。只用来读旧文件。"""
        return _derive(KDF_SCRYPT15, pw, salt)

    def save(self, path, pw):
        data = json.dumps({k: v for k, v in self.__dict__.items() if not k.startswith("_")}, ensure_ascii=False)
        blob = seal_bytes(data.encode(), pw, b"TMv2")
        tmp = str(path) + ".tmp"
        with open(tmp, "wb") as f:
            f.write(blob)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)

    @classmethod
    def load(cls, path, pw):
        with open(path, "rb") as f:
            b = f.read()
        data = open_bytes(b, pw, b"TMv1", b"TMv2", tr("密码错误或映射表已损坏"))
        v = cls()
        v.__dict__.update(json.loads(data))
        if b[:4] == b"TMv1":               # 旧格式：密码对了就顺手换成新的密钥算法（原子写入；只读位置就算了）
            try:
                v.save(path, pw)
            except OSError:
                pass
        return v


# ---------- 密码加密 ----------
# 格式：标记(4) + 算法(1) + 盐(16) + nonce(12) + AES-256-GCM 密文；标记和算法字节一起作为附加数据受认证保护。
# 旧格式 TMv1 / TMc1：标记(4) + 盐 + nonce + 密文，密钥 scrypt N=2^15（低于 OWASP 的最低要求，只读不写）。
KDF_ARGON2ID = 1        # Argon2id，64 MiB，3 轮，4 路（RFC 9106 第二推荐值；OWASP 首选算法）
KDF_SCRYPT17 = 2        # scrypt N=2^17, r=8, p=1（OWASP 的 scrypt 最低要求）；没有 Argon2id 时用
KDF_SCRYPT15 = 0        # 旧格式


def _derive(kdf, pw, salt):
    pw = pw.encode()
    if kdf == KDF_ARGON2ID:
        from cryptography.hazmat.primitives.kdf.argon2 import Argon2id
        return Argon2id(salt=salt, length=32, iterations=3, lanes=4, memory_cost=64 * 1024).derive(pw)
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
    if kdf == KDF_SCRYPT17:
        return Scrypt(salt=salt, length=32, n=2 ** 17, r=8, p=1).derive(pw)
    if kdf == KDF_SCRYPT15:
        return Scrypt(salt=salt, length=32, n=2 ** 15, r=8, p=1).derive(pw)
    raise ValueError("unknown kdf")


def _new_kdf():
    try:
        _derive(KDF_ARGON2ID, "probe", b"0" * 16)       # 需要 OpenSSL 3.2+；没有就退回 scrypt
        return KDF_ARGON2ID
    except Exception:
        return KDF_SCRYPT17


def seal_bytes(data, pw, tag):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    kdf = _state.setdefault("kdf", _new_kdf())
    salt, nonce = os.urandom(16), os.urandom(12)
    head = tag + bytes([kdf])
    return head + salt + nonce + AESGCM(_derive(kdf, pw, salt)).encrypt(nonce, data, head)


def open_bytes(b, pw, old_tag, new_tag, msg):
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    try:
        if b[:4] == new_tag and len(b) > 33:
            head, salt, nonce, body = b[:5], b[5:21], b[21:33], b[33:]
            return AESGCM(_derive(b[4], pw, salt)).decrypt(nonce, body, head)
        if b[:4] == old_tag:
            return AESGCM(_derive(KDF_SCRYPT15, pw, b[4:20])).decrypt(b[20:32], b[32:], old_tag)
        raise InvalidTag
    except (InvalidTag, ValueError):
        raise ValueError(msg)


_state = {}


def seal(obj, pw):
    """任意 JSON 数据用密码加密（与映射表相同：Argon2id + AES-256-GCM）。"""
    return seal_bytes(json.dumps(obj, ensure_ascii=False).encode(), pw, b"TMc2")


def unseal(blob, pw):
    return json.loads(open_bytes(blob, pw, b"TMc1", b"TMc2", tr("密码错误或文件已损坏")))


def sealed_old(blob):
    """旧格式（弱一些的密钥算法），读出后应当重新保存。"""
    return blob[:4] in (b"TMv1", b"TMc1")


def near(text, names):
    """和名称只差一个字的写法（扫描件识别错字）。返回 {写法: 名称}。只看 4 字以上的名称。"""
    found = {}
    for n in names:
        if len(n) < 4:
            continue
        for m in _near_re(n).finditer(text):
            if m.group() != n:
                found.setdefault(m.group(), n)
    return found


_NEAR = {}


def _near_re(n):
    if n not in _NEAR:
        _NEAR[n] = re.compile("|".join(re.escape(n[:i]) + r"[^\s\[\]【】|]" + re.escape(n[i + 1:]) for i in range(len(n))))
    return _NEAR[n]


def kept(name, keep):
    """自动识别到的名称是否属于“保留”名单（如证监会）。
    以保留名称结尾（前面是“本年收到”之类的正文），或去掉保留名称后只剩不到 2 个汉字，才算。"""
    if not keep:
        return False
    n = squash(normalize(name)).lower()
    if n in keep:
        return True
    for k in keep:
        if len(k) >= 4 and k in n and (n.endswith(k) or len(re.findall(H, n.replace(k, ""))) < 2):
            return True
    return False


def _sub(pattern, fn, text):
    """只处理占位符以外的片段。"""
    out, pos = [], 0
    for m in TOKEN.finditer(text):
        out += [pattern.sub(fn, text[pos:m.start()]), m.group()]
        pos = m.end()
    return "".join(out + [pattern.sub(fn, text[pos:])])


class Masker:
    """terms: [(类型, 全称, [别名...])]。长词优先。"""

    def __init__(self, terms, vault, origin=None, keep=()):
        """origin: {规范化全称: 来源}；keep: 保留名单（只影响自动识别的复查）。"""
        self.v, self.lookup = vault, {}
        self.origin, self.keep = origin or {}, set(keep)
        for kind, full, aliases in terms:
            full = squash(normalize(full))
            for a in [full] + list(aliases):
                a = squash(normalize(a)).lower()
                if len(a) >= 2:
                    self.lookup.setdefault(a, (kind, full))
        # 保留名称也进字典树但不替换：更长的“中国银行保险监督管理委员会”不会被短的“中国银行”截走
        self.keep_words = {k for k in self.keep if len(k) >= 4 and k not in self.lookup}
        # 字典树：几千个客户名也能线性扫描
        self.trie = {}
        for w in list(self.lookup) + sorted(self.keep_words):
            node = self.trie
            for c in w:
                node = node.setdefault(c, {})
            node[""] = w
        self.memo = {}
        self.surf = {}      # 占位符 → 原文里实际出现的写法。只在内存，供复核时两侧高亮

    def _tok(self, kind, key, original, surface=None, src=None):
        t = self.v.token(kind, key, original)
        src = self.origin.get(key) or src or "规则·" + kind
        if not hasattr(self.v, "origin"):
            self.v.origin = {}
        self.v.origin[t] = src
        s = (surface if surface is not None else original).strip()
        if s:
            self.surf.setdefault(t, set()).add(s)
        return t

    def _terms(self, text):
        """最长匹配。字间允许空白：名称可能被换行、空格、分页拆开。"""
        out, i, n = [], 0, len(text)
        while i < n:
            node, j, hit, end = self.trie, i, None, i
            while j < n:
                c = text[j]
                if c.isspace() and j > i:
                    j += 1
                    continue
                c = c.lower()
                node = node.get(c)
                if node is None:
                    break
                j += 1
                if "" in node:
                    hit, end = node[""], j
            if hit in self.keep_words:
                out.append(text[i:end])
                i = end
            elif hit:
                kind, full = self.lookup[hit]
                out.append(self._tok(kind, full, full, text[i:end]))
                i = end
            else:
                out.append(text[i])
                i += 1
        return "".join(out)

    def mask_cell(self, t, role):
        """Excel 单元格。数字按角色处理，其余按正文规则。"""
        if not t:
            return ""
        if isinstance(role, tuple):              # 科目名称：分段处理
            return "".join(self._part(x, k) for x, k in role[1])
        if role == "amt":
            digits = re.sub(r"\D", "", t)
            if not digits.strip("0"):
                return "0"                      # 零不暴露信息，保留
            if re.fullmatch(r"1[3-9]\d{9}", t):
                return self._tok("电话", t, t)
            if len(digits) >= 15 and "." not in t:
                return self._tok("账号", digits, t)
            return self._amount(t)
        if role == "code":
            rest = t[4:].strip()
            return t[:4] + (self._tok("编号", t, t[4:]) if rest else "")
        if role in ("num", "acc", "id", "tel"):
            kind = {"num": "编号", "acc": "账号", "id": "证件", "tel": "电话"}[role]
            return self._tok(kind, re.sub(r"[\s,\-]", "", t), t)
        if role == "addr":
            return self._tok("地址", squash(t), t)
        if t not in self.memo:
            self.memo[t] = self.mask(t)
        return self.memo[t]

    def _part(self, x, kind):
        if not kind:
            if x not in self.memo:
                self.memo[x] = self.mask(x)
            return self.memo[x]
        s = squash(x)
        if s.lower() in self.lookup:
            kind, s = self.lookup[s.lower()]
        return self._tok(kind, s, s, x, "表格识别")

    def _amount(self, s):
        neg = bool(re.match(r"^\W*\(.*\)$", s))
        num = re.sub(r"[^\d.\-]", "", s)
        try:
            key = str(Decimal(num).normalize())
        except InvalidOperation:
            key = s
        if neg:                                 # (1,234.50) 是负数
            key = "-" + key
        return self._tok("金额", key, s)

    def _simple(self, kind):
        def fn(m):
            s = m.group()
            key = re.sub(r"[\s,\-]", "", s)
            if kind == "金额":
                try:
                    key = str(Decimal(s.strip().replace(",", "")).normalize())  # 1,000.00 与 1000 同号
                except InvalidOperation:
                    key = s
            return self._tok(kind, key, s)
        return fn

    def mask(self, text):
        def addr_label(m):
            return m.group()[:m.start(1) - m.start()] + self._tok("地址", squash(m.group(1)), m.group(1).strip())
        text = _sub(ADDR_LABEL, addr_label, text)
        parts, pos = [], 0
        for m in TOKEN.finditer(text):
            parts += [self._terms(text[pos:m.start()]), m.group()]
            pos = m.end()
        text = "".join(parts + [self._terms(text[pos:])])
        text = _sub(ADDR, lambda m: self._tok("地址", squash(m.group()), m.group()), text)
        for kind, r in SIMPLE:
            text = _sub(r, self._simple(kind), text)
        return text

    def suspects(self, text):
        """已知公司名的字号开头还出现在结果里，多半是没进词库的简称。只提示，不拦截。"""
        flat = re.sub(r"[ \t\n\x1e]+", "", TOKEN.sub("\u0001", normalize_keep(text)))
        out = set()
        names = set(self.lookup.values())
        builtin = [f for _, f in names if "内置" in self.origin.get(f, "")]
        for kind, full in names:
            # 内置词库太大，不拿来猜简称；自动识别出的内置名称片段（“某某集团”）也一样
            if kind != "公司" or "内置" in self.origin.get(full, "") or any(full != g and full in g for g in builtin):
                continue
            core = core_names(full)
            for k in range(min(4, len(core)), 1, -1):
                if re.fullmatch(H + "+", core[:k]) and core[:k] not in GENERIC_CORE and core[:k] in flat:
                    out.add(core[:k])
                    break
        return sorted(out)

    def residual(self, text, table=False, found=None):
        """独立复查：去掉占位符后再找词库原文和规则命中。返回类别，不返回原文。
        found：给一个列表时，把命中的原文写法（类别, 文字）放进去，只给界面在本机标出位置用，不写盘、不进日志。"""
        if found is None:
            found = []
        norm = normalize_keep(text)
        plain = TOKEN.sub("\n", norm)
        for k in sorted(getattr(self, "keep_words", ()), key=len, reverse=True):   # 保留名称断开，不参与疑似名称复查
            plain = plain.replace(k, "\n")
        if table:                       # 单元格之间不拼接
            norm = re.sub(r"[\t\n]", "\u0001", norm)
            plain = plain.replace("\t", "\n")
        low = squash(TOKEN.sub("\u0001", norm)).lower()
        bad = set()
        for k in sorted(getattr(self, "keep_words", ()), key=len, reverse=True):   # 保留名称里包含的短词不算残留
            low = low.replace(k, "\u0001")
        for w, (kind, full) in self.lookup.items():
            if w in low:
                bad.add(tr("词库残留:") + kind)
                found.append((kind, full))
        for kind, r in SIMPLE:
            for x in r.finditer(plain):
                bad.add(tr("规则残留:") + kind)
                found.append((kind, x.group().strip()))
        # 占位符处断开且保留行，只查单段内的疑似名称
        for seg in set(plain.split("\n")):
            for kind, name in collect(seg):
                if not kept(name, self.keep):
                    bad.add(tr("疑似残留:") + kind)
                    found.append((kind, name))
        if secret_marked(plain):
            bad.add(tr("涉密标志"))
        return sorted(bad)


def restore(text, vault):
    unknown = set()

    def fn(m):
        t = "【%s%s】" % (m.group(1), m.group(2))
        if t in vault.by_token and vault.held(t):
            return m.group()
        if t in vault.by_token:
            return vault.by_token[t]
        unknown.add(t)
        return m.group()
    return TOKEN_LOOSE.sub(fn, text), sorted(unknown)


# ---------- PDF ----------
def extract(path):
    from chameleon import sheets
    from chameleon import words
    ext = os.path.splitext(str(path))[1].lower()
    if ext in sheets.EXT:
        return sheets.extract(path)
    if ext in words.EXT:
        return words.extract(path)
    return extract_pdf(path)


def extract_pdf(path):
    """逐页提取文字并去水印。任何拿不准的情况都不放行。"""
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw
    from collections import Counter
    from chameleon import watermark as W
    r = {"path": str(path), "n": 0, "scan": 0, "status": "ok", "reason": "", "pages": [], "pictures": 0,
         "wm": [], "wm_maybe": [], "wm_image": 0, "raw_secret": False, "scan_pages": []}

    def block(why):
        if r["status"] == "ok":
            r.update(status="blocked", reason=why)
    try:
        pdf = pdfium.PdfDocument(str(path))
    except Exception:
        block(tr("无法打开（加密或损坏）"))
        return r
    try:
        r["n"] = len(pdf)
        if not r["n"]:
            block(tr("空文件"))
        info, keys = [], Counter()
        for page in pdf:
            w, h = page.get_size()
            objs = W.objects(page)
            runs = W.text_runs(page, {W._addr(o) for o, _, mk in objs if mk})
            imgs = []
            for o, form, mk in objs:
                if raw.FPDFPageObj_GetType(o) != raw.FPDF_PAGEOBJ_IMAGE:
                    continue
                b = [ctypes.c_float() for _ in range(4)]
                pw, ph = ctypes.c_uint(), ctypes.c_uint()
                raw.FPDFPageObj_GetBounds(o, *b)
                raw.FPDFImageObj_GetImagePixelSize(o, pw, ph)
                size = abs(b[2].value - b[0].value) * abs(b[3].value - b[1].value) / (w * h)
                if form and pw.value * ph.value > 300000:   # 表单内坐标不可靠，大图按整页算
                    size = 1.0
                imgs.append((W.image_key(o), size, mk))
            keys.update({k for k, size, _ in imgs if k and size > 0.15})
            shown = sum(len(squash(x["text"])) for x in runs.values() if x["visible"])
            info.append((page, objs, runs, imgs, shown, W.annotations(page)))

        found, maybe_all, n_img = Counter(), set(), 0
        for (page, objs, runs, imgs, shown, ann), (sure, maybe) in zip(info, W.classify([x[2] for x in info])):
            # 先查涉密，再去水印
            before = normalize(page.get_textpage().get_text_bounded())
            marks = [normalize(W._clean(runs[k]["text"])) for k in sure] + [normalize(x) for x in ann if x]
            if secret_marked(before) or any(secret_name(x) for x in marks + sorted(maybe)):
                r["raw_secret"] = True
            found.update(set(marks))
            maybe_all |= maybe
            n_img += sum(1 for x in ann if not x)
            text = before
            if sure:
                if not W.remove(page, objs, sure):
                    block(tr("水印无法干净去除"))
                text = normalize(page.get_textpage().get_text_bounded())
            area = 0.0
            for k, size, mk in imgs:
                # 同一大图在多页重复、且页上有可见文字 → 图片水印/底图，不当扫描件
                if shown >= 20 and size > 0.15 and (mk or (k and keys[k] >= 2)):
                    n_img += 1
                else:
                    area += size
            n = len(squash(text))
            has = any(True for _ in imgs)
            if area > 0.5 or (has and n < 20) or (n < 5 and len(objs) > len(sure)):
                r["scan"] += 1            # 含扫描件自带 OCR 层、无字矢量页
                r["scan_pages"].append(len(r["pages"]))
                text = ""                 # 扫描件自带的文字层不可靠，用组件重新识别
            elif len(re.findall("[\ue000-\uf8ff\ufffd]", text)) > 0.02 * n:
                block(tr("字体编码异常，文字提取不可靠"))
            elif has:
                r["pictures"] += 1
            r["pages"].append(text)
        r["wm"], r["wm_maybe"], r["wm_image"] = sorted(found.items()), sorted(maybe_all), n_img
        if r["scan"] and r["status"] == "ok":       # 只差识别：装了文字识别组件可以继续
            r["need_ocr"] = True
            block(tr("含 %d 页扫描页，需要文字识别") % r["scan"])
        elif r["scan"]:
            block(tr("含 %d 页扫描/图片页，需 OCR") % r["scan"])
    except Exception as e:
        block(tr("解析失败 ") + type(e).__name__)
    return r
