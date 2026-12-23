"""追溯：替换清单（每个占位符从哪来、在哪些文件、哪次外发、哪次还原）和操作记录（日志的中文说明）。
操作记录只来自“操作日志.jsonl”和“外发记录.jsonl”，里面没有原文；替换清单含原文，只在本机显示或导出。"""
import json
import re
from pathlib import Path

from chameleon import engine as E
from chameleon import methods as M
from chameleon import tuomin as T
from chameleon.i18n import kind, tr

KIND_ORDER = ["公司", "单位", "人员", "地址", "项目", "金额", "账号", "证件", "电话", "邮箱", "网址", "编号", "其他"]
CATEGORY = {"open": "打开", "run": "处理", "release": "放行", "send": "外发", "restore": "还原",
            "term_added": "词库", "term_undo": "词库", "suspect_ignored": "复核", "suspect_unignored": "复核", "item_method": "复核",
            "image_watermark_check": "复核", "secret_stop": "涉密停止", "register_export": "导出"}


def read_log(p):
    f = Path(p.root) / "操作日志.jsonl"
    if not f.is_file():
        return []
    out = []
    for line in f.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out


def token_sort(t):
    m = re.match(r"【(\D+)(\d+)】", t)
    k, n = (m.group(1), int(m.group(2))) if m else (t, 0)
    return (KIND_ORDER.index(k) if k in KIND_ORDER else 99, n)


def origin_text(o):
    """来源（存在映射表里，是中文的数据）→ 当前语言的说明。"""
    if not o:
        return tr("未记录（旧版本生成）")
    for head in ("词库·", "规则·"):
        if o.startswith(head):
            rest = o[len(head):]
            if rest.endswith("（内置）"):
                rest = tr("%s（内置）") % tr(rest[:-len("（内置）")])
            elif head == "规则·":
                rest = kind(rest)
            elif rest == "我的常用":
                rest = tr(rest)
            return tr(head) + rest
    return tr(o)


def register(p, v):
    """每个占位符一行：占位符、原文、类型、来源、所在文件 {文件编号: 次数}、外发批次、还原次数。"""
    where = {}
    if p.review.is_dir():
        for f in sorted(p.review.glob("文件*.txt")):
            for t in E.TOKEN.findall(f.read_bytes().decode("utf-8", "replace")):
                d = where.setdefault(t, {})
                d[f.stem] = d.get(f.stem, 0) + 1
    sent = {}
    for b in T.batches(p):
        for t in b.get("tokens", []):
            sent.setdefault(t, []).append(b["batch"])
    back = {}
    for r in read_log(p):
        if r.get("action") == "restore":
            for t in r.get("tokens", []):
                back[t] = back.get(t, 0) + 1
    origin = getattr(v, "origin", {}) or {}
    rows = []
    for t in sorted(v.by_token, key=token_sort):
        rows.append(dict(token=t, original=v.by_token[t], kind=t[1:-1].rstrip("0123456789"),
                         origin=origin.get(t, ""), files=where.get(t, {}), batches=sent.get(t, []),
                         restored=back.get(t, 0)))
    return rows


def files_text(files):
    return "、".join("%s×%d" % (f, n) for f, n in sorted(files.items())) if files else tr("当前文件里没有")


def batches_text(bs):
    return tr("批次 ") + "、".join(map(str, sorted(set(bs)))) if bs else tr("未外发")


def describe(rec, batches=None):
    """一条日志 → (分类, 操作, 涉及文件, 说明)。只用日志里的数量和编号，不含原文。"""
    a = rec.get("action", "")
    cat = CATEGORY.get(a, "其他")
    files, detail = [], ""
    if a == "open":
        op = tr("新建项目") if rec.get("new") else (tr("快速处理") if rec.get("quick") else tr("打开项目"))
        detail = tr("已声明不含涉密文件") if rec.get("declared_not_secret") else ""
    elif a == "run":
        op = tr("处理文件")
        bits = [tr("共 %d 份：可复核 %d，无法处理 %d，残留拦截 %d") % (rec.get("files", 0), rec.get("ok", 0),
                                                         rec.get("blocked", 0), rec.get("residual", 0))]
        if rec.get("auto"):
            bits.append(tr("自动识别名称 %d 个") % rec["auto"])
        if rec.get("new_tokens"):
            bits.append(tr("新增占位符 %d 个：%s") % (len(rec["new_tokens"]), " ".join(rec["new_tokens"][:8])
                                             + (" …" if len(rec["new_tokens"]) > 8 else "")))
        if rec.get("added"):
            bits.append(tr("新文件 %s") % "、".join(rec["added"]))
        if rec.get("changed"):
            bits.append(tr("内容有变化 %s") % "、".join(rec["changed"]))
        if rec.get("withdrawn"):
            bits.append(tr("撤回放行 %s（内容变了，要重新复核）") % "、".join(rec["withdrawn"]))
        if rec.get("keep_amounts"):
            bits.append(tr("不脱敏金额"))
        for k, how in (rec.get("methods") or {}).items():
            if not (k == "金额" and rec.get("keep_amounts")):
                bits.append("%s：%s" % (kind(k), M.names().get(how, how)))
        if rec.get("items"):
            bits.append(tr("%d 项单独指定了方式") % rec["items"])
        detail = "；".join(bits)
        files = sorted(set(rec.get("added", []) + rec.get("changed", []) + rec.get("withdrawn", [])
                           + list(rec.get("held", {}))))
    elif a == "release":
        op = tr("复核放行")
        files = sorted(rec.get("sha256", {}))
        held = rec.get("held_files", {})
        detail = tr("放行 %d 份") % rec.get("released", len(files))
        if files:
            detail += tr("（内容指纹 %s）") % "、".join("%s:%s" % (f, h[:8]) for f, h in sorted(rec["sha256"].items()))
        if held:
            detail += tr("；拦下 %s") % "、".join("%s（%s）" % x for x in sorted(held.items()))
            files = sorted(set(files) | set(held))
    elif a == "send":
        b = next((x for x in batches or [] if x.get("batch") == rec.get("batch")), {})
        op = tr("外发 · 批次 %s") % rec.get("batch", "?")
        files = sorted(b.get("files", {}))
        detail = tr("%s；%d 份文件，%d 个占位符") % (tr(rec.get("method", "")) if rec.get("method") else "", rec.get("files", len(files)), len(b.get("tokens", [])))
    elif a == "restore":
        op = tr("还原 AI 回答")
        bits = [tr("还原 %d 处") % rec["n"]] if "n" in rec else []
        if rec.get("unknown"):
            bits.append(tr("本项目没有的编号 %d 个") % rec["unknown"])
        if rec.get("unsent"):
            bits.append(tr("没发给过 AI 的编号 %d 个") % rec["unsent"])
        if rec.get("held"):
            bits.append(tr("按选择保留编号 %d 个") % rec["held"])
        if rec.get("source"):
            bits.append(rec["source"])
        detail = "；".join(bits) or tr("已保存还原结果")
    elif a == "term_added":
        op = tr("加入词库")
        where = rec.get("group") or (tr("公共词库") if rec.get("common") else "")
        detail = "%s%s%s" % (rec.get("kind", ""), tr("（作为已有名称的简称）") if rec.get("alias") else "",
                             tr("；项目词库") + (tr("和“%s”") % where if where else ""))
        detail += tr("。新产生的占位符见紧接着的“处理文件”")
    elif a == "term_undo":
        op = tr("撤销加词")
        detail = tr("词库恢复原样，还没外发的新占位符已删除")
    elif a == "item_method":
        op = tr("单独指定脱敏方式")
        detail = "；".join("%s：%s" % (t, M.names().get(m, m)) for t, m in rec.get("items", {}).items())
    elif a == "suspect_ignored":
        op = tr("确认“不是简称”")
        detail = tr("%d 个词（词本身不记录）") % rec.get("n", 1)
    elif a == "suspect_unignored":
        op = tr("撤销“不是简称”")
        detail = tr("%d 个词") % rec.get("n", 1)
    elif a == "image_watermark_check":
        op = tr("确认图片水印不涉密")
        files = [rec["file"]] if rec.get("file") else []
    elif a == "register_export":
        op = tr("导出替换清单（含原文）")
        detail = tr("%d 个占位符") % rec.get("n", 0)
    elif a == "secret_stop":
        op = tr("检测到涉密字样，整个项目已停止")
        detail = {"name": tr("出现在文件名或文件夹名"), "content": tr("出现在正文或水印")}.get(rec.get("where"), "")
    else:
        op = a
    return cat, op, files, detail


def timeline(p):
    """[(时间, 人, 分类, 操作, 涉及文件, 说明)]，新的在前。"""
    bs = T.batches(p)
    out = []
    for r in read_log(p):
        cat, op, files, detail = describe(r, bs)
        out.append((r.get("time", "").replace("T", " "), r.get("by") or r.get("reviewer") or "", cat, op, files, detail))
    return out[::-1]


def export_log(p, dst):
    """操作记录导出为 xlsx 或 csv。不含原文，可放进底稿。"""
    rows = [[tr("时间"), tr("操作人"), tr("分类"), tr("操作"), tr("涉及文件"), tr("说明")]]
    rows += [[t, who, cat, op, "、".join(files), detail] for t, who, cat, op, files, detail in timeline(p)]
    _write(dst, rows, tr("操作记录"), (20, 10, 8, 18, 24, 80))
    return len(rows) - 1


def export_register(p, v, dst):
    """替换清单导出。含原文，只供本机底稿使用。"""
    rows = [[tr("占位符"), tr("原文"), tr("类型"), tr("来源"), tr("所在文件"), tr("外发"), tr("还原次数")]]
    for r in register(p, v):
        rows.append([r["token"], r["original"], r["kind"], origin_text(r["origin"]), files_text(r["files"]),
                     batches_text(r["batches"]), r["restored"]])
    _write(dst, rows, tr("替换清单"), (14, 36, 6, 22, 30, 14, 8))
    return len(rows) - 1


def _write(dst, rows, title, widths):
    dst = Path(dst)
    if dst.suffix.lower() == ".xlsx":
        import openpyxl
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = title
        for r in rows:
            ws.append(r)
        ws.freeze_panes = "A2"
        for i, w in enumerate(widths):
            ws.column_dimensions[chr(65 + i)].width = w
        wb.save(dst)
    else:
        import csv
        with open(dst, "w", encoding="utf-8-sig", newline="") as fh:
            csv.writer(fh).writerows(rows)
