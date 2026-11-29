"""词库：分组管理、内置词库、导入导出。

存放位置：<存储位置>/词库/
  分组.json        分组顺序、用途、是否启用（也记内置分组是否启用）
  <分组名>.csv     每个自建分组一个文件，格式：类型,全称,简称1,简称2…（Excel 可直接打开）
内置分组在 builtin_terms.py 里，只读。

分组用途：
  mask  替换：名称出现就换成占位符
  keep  保留：自动识别到这些名称时不替换（例如证监会、上交所）。词库里的名称永远照样替换。
"""
import csv
import io
import json
import os
import re
import shutil
from pathlib import Path

from chameleon import engine as E
from chameleon.builtin_terms import BUILTIN
from chameleon.i18n import tr

DEFAULT = "我的常用"
KIND_LIST = ["公司", "单位", "人员", "地址", "项目", "其他"]
TYPES = {"mask": "替换", "keep": "保留"}
HEADER = ["分组", "类型", "全称", "简称1", "简称2", "简称3"]


class Error(Exception):
    pass


def home():
    from chameleon import storage
    return storage.base()


def folder():
    return home() / "词库"


def meta_file():
    return folder() / "分组.json"


def legacy_csv():
    return home() / "公共词库.csv"


# ---------------------------------------------------------------- CSV
def parse_rows(text, default_kind="公司", name="文件"):
    """读 类型,全称,简称… 格式。返回 [(kind, full, aliases)]。"""
    rows = []
    for i, row in enumerate(csv.reader(text.splitlines()), 1):
        row = [c.strip() for c in row if c.strip()]
        if not row or row[0] in ("类型", "分组") or row[0].startswith("#"):
            continue
        if row[0] not in E.KINDS or len(row) < 2:
            raise Error(tr("%s第 %d 行格式不对，应为：类型,全称,简称…") % (name, i))
        rows.append((row[0], row[1], row[2:]))
    return rows


def decode(raw):
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("gb18030")       # Windows Excel 默认编码


def read_csv(path):
    path = Path(path)
    if not path.exists():
        return []
    return parse_rows(decode(path.read_bytes()), name=path.name)


def write_csv(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["类型", "全称", "简称1", "简称2"])
        w.writerows([k, f, *al] for k, f, al in rows)
    os.replace(tmp, path)


def merge(rows, kind, full, aliases=()):
    """同一全称则并入简称。"""
    out, new = [], True
    for k, f, al in rows:
        al = list(al)
        if E.squash(f) == E.squash(full):
            al, new = al + [x for x in aliases if x not in al and E.squash(x) != E.squash(f)], False
        out.append((k, f, al))
    if new:
        out.append((kind, full, [x for x in aliases if E.squash(x) != E.squash(full)]))
    return out


# ---------------------------------------------------------------- 分组
class Group:
    def __init__(self, name, type="mask", on=True, builtin=False, desc="", rows=None, gid=""):
        self.name, self.type, self.on, self.builtin, self.desc = name, type, on, builtin, desc
        self._rows, self.gid = rows, gid or name

    @property
    def rows(self):
        if self._rows is None:
            self._rows = read_csv(path(self.name))
        return self._rows

    @property
    def label(self):
        """存进映射表的来源名（数据，不随界面语言变；engine 靠“内置”二字认内置词库）。显示用 title。"""
        return "%s（内置）" % self.name if self.builtin else self.name

    @property
    def title(self):
        """显示用的名称：内置分组按界面语言显示，自建分组原样（名称本身是数据）。"""
        return tr(self.name) if self.builtin or self.name == DEFAULT else self.name

    @property
    def about(self):
        return tr(self.desc) if self.builtin and self.desc else self.desc


def path(name):
    return folder() / (name + ".csv")


def _meta():
    try:
        return json.loads(meta_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_meta(m):
    folder().mkdir(parents=True, exist_ok=True)
    tmp = meta_file().with_suffix(".tmp")
    tmp.write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, meta_file())


def _init():
    """第一次使用：建默认分组；老版本的“公共词库.csv”复制进“我的常用”（原文件不动）。"""
    m = _meta()
    if m.get("groups") is not None:
        return m
    m = {"groups": [{"name": DEFAULT, "type": "mask", "on": True}], "builtin": {}}
    if not path(DEFAULT).exists():
        if legacy_csv().is_file():
            folder().mkdir(parents=True, exist_ok=True)
            shutil.copyfile(legacy_csv(), path(DEFAULT))
            m["migrated_from"] = legacy_csv().name
        else:
            write_csv(path(DEFAULT), [])
    _save_meta(m)
    return m


def groups():
    """自建分组在前，内置分组在后。"""
    m = _init()
    out = [Group(g["name"], g.get("type", "mask"), g.get("on", True)) for g in m["groups"]]
    for b in BUILTIN:
        out.append(Group(b["name"], b["type"], m["builtin"].get(b["id"], b["on"]), True, b["desc"],
                         [(k, f, list(al)) for k, f, al in b["rows"]], b["id"]))
    return out


def get(name):
    for g in groups():
        if g.name == name:
            return g
    raise Error(tr("没有这个分组：%s") % name)


def check_name(name, exclude=None):
    name = name.strip()
    if not name or any(c in name for c in '/\\:*?"<>|') or name.startswith("."):
        raise Error(tr("分组名不能为空，也不能含 / \\ : * ? \" < > |"))
    if len(name) > 30:
        raise Error(tr("分组名最多 30 个字"))
    if any(g.name == name and g.name != exclude for g in groups()):
        raise Error(tr("已经有叫“%s”的分组") % name)
    return name


def create(name, type="mask", rows=()):
    name = check_name(name)
    m = _init()
    write_csv(path(name), list(rows))
    m["groups"].append({"name": name, "type": type, "on": True})
    _save_meta(m)
    return name


def rename(old, new):
    new = check_name(new, exclude=old)
    m = _init()
    for g in m["groups"]:
        if g["name"] == old:
            os.replace(path(old), path(new)) if path(old).exists() else write_csv(path(new), [])
            g["name"] = new
            _save_meta(m)
            return new
    raise Error(tr("内置分组不能改名"))


def delete(name):
    m = _init()
    left = [g for g in m["groups"] if g["name"] != name]
    if len(left) == len(m["groups"]):
        raise Error(tr("内置分组不能删除，可以停用"))
    m["groups"] = left
    _save_meta(m)
    path(name).unlink(missing_ok=True)


def set_on(name, on):
    m = _init()
    for g in m["groups"]:
        if g["name"] == name:
            g["on"] = bool(on)
            return _save_meta(m)
    for b in BUILTIN:
        if b["name"] == name:
            m["builtin"][b["id"]] = bool(on)
            return _save_meta(m)
    raise Error(tr("没有这个分组：%s") % name)


def set_type(name, type):
    m = _init()
    for g in m["groups"]:
        if g["name"] == name:
            g["type"] = type
            return _save_meta(m)
    raise Error(tr("内置分组的用途不能改"))


def move(name, d):
    m = _init()
    names = [g["name"] for g in m["groups"]]
    i = names.index(name)
    j = max(0, min(len(names) - 1, i + d))
    m["groups"].insert(j, m["groups"].pop(i))
    _save_meta(m)


def save_rows(name, rows):
    if get(name).builtin:
        raise Error(tr("内置分组只读。可以“复制为我的分组”再修改"))
    write_csv(path(name), rows)


def add(kind, full, aliases=(), group=DEFAULT):
    names = {g.name: g for g in groups()}
    if group not in names:
        create(group)
    elif names[group].builtin:
        raise Error(tr("内置分组只读"))
    write_csv(path(group), merge(read_csv(path(group)), kind, full, aliases))


def copy_group(name, new=None):
    g = get(name)
    new = new or "%s（我的）" % g.name
    i = 2
    base = new
    while any(x.name == new for x in groups()):
        new, i = "%s %d" % (base, i), i + 1
    return create(new, g.type, g.rows)


# ---------------------------------------------------------------- 给脱敏用
def active():
    """启用的分组。返回 (替换条目 [(kind, full, aliases, 来源)], 保留名称集合)。自建分组排在内置之前。"""
    mask, keep = [], set()
    for g in groups():
        if not g.on:
            continue
        if g.type == "keep":
            for _, f, al in g.rows:
                keep |= {E.squash(E.normalize(x)).lower() for x in [f] + list(al)}
        else:
            mask += [(k, f, list(al), "词库·" + g.label) for k, f, al in g.rows]
    return mask, keep


def user_rows():
    """启用的自建替换分组，合并后的条目（不含内置）。"""
    rows = []
    for g in groups():
        if g.on and not g.builtin and g.type == "mask":
            for k, f, al in g.rows:
                rows = merge(rows, k, f, al)
    return rows


# ---------------------------------------------------------------- 导入导出
def _cells_from_xlsx(p):
    import openpyxl
    wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
    out = []
    for ws in wb.worksheets:
        for row in ws.iter_rows(values_only=True):
            out.append(["" if c is None else str(c).strip() for c in row])
    wb.close()
    return out


def read_table(p):
    """文件 → 二维文字表。支持 csv、txt（每行一个名称或逗号分隔）、xlsx。"""
    p = Path(p)
    suf = p.suffix.lower()
    if suf in (".xlsx", ".xlsm"):
        return _cells_from_xlsx(p)
    if suf not in (".csv", ".txt"):
        raise Error(tr("只支持 xlsx、csv、txt"))
    text = decode(p.read_bytes())
    if suf == ".txt":
        return [re.split(r"[,，、\t]", line) for line in text.splitlines()]
    return list(csv.reader(io.StringIO(text)))


# 导入时也认英文表头和英文类型名（Group, Type, Full name, Alias…；Company, Person…）
HEAD_ALIAS = {"group": "分组", "type": "类型", "kind": "类型", "full name": "全称", "fullname": "全称", "name": "全称"}
KIND_ALIAS = {"company": "公司", "organization": "单位", "organisation": "单位", "unit": "单位", "person": "人员",
              "people": "人员", "address": "地址", "project": "项目", "other": "其他"}


def _head(c):
    low = c.lower().strip()
    if low.startswith(("alias", "short name", "abbreviation")):
        return "简称"
    return HEAD_ALIAS.get(low, c)


def _kind(k):
    return KIND_ALIAS.get(k.lower().strip(), k)


def parse_import(table, default_kind="公司"):
    """二维表 → [(分组或 None, 类型, 全称, [简称])], [跳过的行号和原因]。
    有表头时按表头认列（分组、类型、全称、简称…，或英文 Group、Type、Full name、Alias…）；
    没有表头时：第一列是类型就按 类型,全称,简称…，否则 全称,简称…。"""
    rows, skipped = [], []
    cols = None
    for i, raw in enumerate(table, 1):
        cells = [str(c).strip() for c in raw]
        if not any(cells):
            continue
        heads = [_head(c) for c in cells]
        if cols is None and "全称" in heads:
            cols = {}
            for j, c in enumerate(heads):
                if c in ("分组", "类型", "全称"):
                    cols[c] = j
                elif c.startswith("简称") or c in ("别名", "简称"):
                    cols.setdefault("简称", []).append(j)
            continue
        if cells[0].startswith("#"):
            continue
        if cols:
            pick = lambda k: cells[cols[k]] if k in cols and cols[k] < len(cells) else ""
            group, kind, full = pick("分组") or None, _kind(pick("类型")) or default_kind, pick("全称")
            al = [cells[j] for j in cols.get("简称", []) if j < len(cells) and cells[j]]
        else:
            vals = [c for c in cells if c]
            if _kind(vals[0]) in E.KINDS:
                kind, vals = _kind(vals[0]), vals[1:]
            else:
                kind = default_kind
            group, full, al = None, vals[0] if vals else "", vals[1:]
        full = E.squash(full)
        al = [E.squash(x) for x in al]
        if kind not in E.KINDS:
            skipped.append((i, tr("类型“%s”不认识，应为：%s") % (kind, "、".join(KIND_LIST))))
        elif len(full) < 2 or any(len(x) < 2 for x in al):
            skipped.append((i, tr("全称和简称都至少 2 个字")))
        elif E.TOKEN.search(full + "".join(al)):
            skipped.append((i, tr("含占位符")))
        else:
            rows.append((group, kind, full, al))
    return rows, skipped


def plan_import(rows, target):
    """预演导入。target：没有分组列时放进的分组。返回 {分组: (新增, 合并简称, 已有)}。"""
    out, cur = {}, {}
    names = {g.name: g for g in groups()}
    for group, kind, full, al in rows:
        g = group or target
        if g not in cur:
            cur[g] = list(names[g].rows) if g in names else []
        before = {E.squash(f): list(a) for _, f, a in cur[g]}
        cur[g] = merge(cur[g], kind, full, al)
        n = out.setdefault(g, [0, 0, 0])
        if E.squash(full) not in before:
            n[0] += 1
        elif any(x not in before[E.squash(full)] for x in al if E.squash(x) != E.squash(full)):
            n[1] += 1
        else:
            n[2] += 1
    return {k: tuple(v) for k, v in out.items()}, cur


def do_import(rows, target, type="mask"):
    """执行导入。不存在的分组自动新建；内置分组不能导入，改放进同名的“（我的）”分组。返回 plan。"""
    names = {g.name: g for g in groups()}
    fixed = []
    for group, kind, full, al in rows:
        g = group or target
        if g in names and names[g].builtin:
            g = g + "（我的）"
        fixed.append((g, kind, full, al))
    plan, cur = plan_import(fixed, target)
    names = {g.name: g for g in groups()}
    for g, rs in cur.items():
        if g in names:
            save_rows(g, rs)
        else:
            create(g, type, rs)
    return plan


def export(dst, names):
    """导出分组到 xlsx 或 csv，带“分组”列，可再导入。返回条数。"""
    dst = Path(dst)
    table = [HEADER]
    width = len(HEADER)
    for name in names:
        g = get(name)
        for k, f, al in g.rows:
            table.append([g.name, k, f] + list(al))
            width = max(width, 3 + len(al))
    table[0] = HEADER[:3] + ["简称%d" % i for i in range(1, width - 2)]
    if dst.suffix.lower() == ".xlsx":
        import openpyxl
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "词库"
        for r in table:
            ws.append(r)
        ws.freeze_panes = "A2"
        for col, wdt in zip("ABC", (16, 8, 36)):
            ws.column_dimensions[col].width = wdt
        wb.save(dst)
    else:
        with open(dst, "w", encoding="utf-8-sig", newline="") as fh:
            csv.writer(fh).writerows(table)
    return len(table) - 1


def template(dst):
    """空白模板，带示例行（虚构）。"""
    dst = Path(dst)
    rows = [HEADER[:5], ["我的常用", "公司", "示例甲科技有限公司", "示例甲", "甲科技"],
            ["我的常用", "人员", "张某某", "", ""], ["客户", "公司", "示例乙贸易有限公司", "示例乙", ""]]
    if dst.suffix.lower() == ".xlsx":
        import openpyxl
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "词库"
        for r in rows:
            ws.append(r)
        wb.save(dst)
    else:
        with open(dst, "w", encoding="utf-8-sig", newline="") as fh:
            csv.writer(fh).writerows(rows)
