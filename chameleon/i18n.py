"""Interface languages / 界面语言。

The source strings in the code are Simplified Chinese and are the built-in language. Every other
language is one JSON file in locales/:  {"_name": "English", "<中文原文>": "<translation>", ...}

Add a language:
    python -m chameleon.i18n template xx      # writes locales/xx.json with every string still to translate
    (translate the values; keep %s %d %(name)s {} placeholders and \\n exactly)
    python -m chameleon.i18n check xx         # lists missing, stale and placeholder-mismatched entries
The new language then shows up in Settings → Language automatically.

Only interface text is translated. Data stays as it is: placeholder types inside 【公司0001】,
project folder names on disk, detection rules and word lists.
"""
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent          # chameleon/（打包后在程序目录里）
LOCALES = HERE / "locales"
SOURCE = "zh"
ENV = "TUOMIN_LANG"            # child processes inherit the choice through this variable
_state = {"lang": None, "cat": {}}


def languages():
    """[(code, display name)], the built-in Chinese first."""
    out = [(SOURCE, "简体中文")]
    for f in sorted(LOCALES.glob("*.json")):
        try:
            out.append((f.stem, json.loads(f.read_text(encoding="utf-8")).get("_name", f.stem)))
        except (OSError, ValueError):
            continue
    return out


def _load(code):
    if code == SOURCE:
        return {}
    try:
        cat = json.loads((LOCALES / ("%s.json" % code)).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return {k: v for k, v in cat.items() if not k.startswith("_") and isinstance(v, str) and v}


def set_language(code):
    """Switch language for strings looked up from now on. Unknown codes fall back to Chinese."""
    cat = _load(code)
    if cat is None:
        code, cat = SOURCE, {}
    _state.update(lang=code, cat=cat)
    os.environ[ENV] = code
    return code


def current():
    if _state["lang"] is None:
        set_language(os.environ.get(ENV) or SOURCE)
    return _state["lang"]


def startup():
    """程序启动时调用：用设置里选的语言；没选过就按系统语言。"""
    code = ""
    try:
        from PySide6.QtCore import QSettings
        from chameleon import tuomin as T
        code = QSettings(str(T.base() / "设置.ini"), QSettings.IniFormat).value("language", "") or ""
    except Exception:
        pass
    return set_language(code or system_language())


def system_language(names=None):
    """The language to start with when the user has not chosen one: Chinese on Chinese systems, a language we
    have a catalog for if the system uses it, otherwise English."""
    if names is None:
        import locale
        names = [os.environ.get(k, "") for k in ("LC_ALL", "LC_MESSAGES", "LANG")]
        try:
            names.append(locale.getlocale()[0] or "")
        except ValueError:
            pass
        try:
            from PySide6.QtCore import QLocale
            names.insert(0, QLocale.system().name())
        except ImportError:
            pass
    for n in names:
        if n:
            n = n.lower()
            if n.startswith("zh") or n.startswith("chinese"):
                return SOURCE
            code = n.split("_")[0].split("-")[0].split(".")[0]
            return code if any(code == c for c, _ in languages()) else "en"
    return "en"


def tr(s):
    """Translate one interface string (the Chinese source text). Missing translations show the source."""
    current()
    return _state["cat"].get(s, s)


KIND = "类型:"                 # catalog key prefix for placeholder types, e.g. "类型:公司": "Company"


def kind(k):
    """Display name of a placeholder type such as 公司. The type itself never changes (it is data)."""
    current()
    return _state["cat"].get(KIND + k, k)


# ---------- tooling: find strings, check catalogs ----------
PLACEHOLDER = re.compile(r"%(?:\(\w+\))?[-#0 +]*\d*(?:\.\d+)?[sdfrxi%]|\{[^{}]*\}")


def placeholders(s):
    return sorted(PLACEHOLDER.findall(s))


def source_strings(root=None):
    """Every literal passed to tr()/kind() in the program, found by reading the code."""
    import ast
    root = Path(root or HERE)
    files = [p for p in root.glob("*.py")] + list((root / "app").glob("*.py"))
    out = set()
    for f in files:
        try:
            tree = ast.parse(f.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        for n in ast.walk(tree):
            name = getattr(n.func, "id", getattr(n.func, "attr", None)) if isinstance(n, ast.Call) else None
            if name in ("tr", "kind") and n.args and isinstance(n.args[0], ast.Constant) \
                    and isinstance(n.args[0].value, str):
                out.add((KIND if name == "kind" else "") + n.args[0].value)
    try:                                  # 内置词库分组的名称和说明也显示在界面上
        from chameleon import builtin_terms
        out |= {g["name"] for g in builtin_terms.BUILTIN} | {g["desc"] for g in builtin_terms.BUILTIN if g.get("desc")}
    except ImportError:
        pass
    return out | set(EXTRA)


def check(code, root=None):
    """(missing, stale, bad placeholders) for locales/<code>.json."""
    cat = json.loads((LOCALES / ("%s.json" % code)).read_text(encoding="utf-8"))
    src = source_strings(root)
    keys = {k for k in cat if not k.startswith("_")}
    missing = sorted(s for s in src if not cat.get(s))
    stale = sorted(keys - src)
    # 占位符要一致；按钮文字里单独的 & 会被 Qt 当成快捷键标记吃掉，译文里不要用
    bad = sorted(k for k in keys & src if cat[k] and (placeholders(k) != placeholders(cat[k])
                                                      or re.search(r"(?<!&)&(?!&)", cat[k])))
    return missing, stale, bad


# Strings translated through a variable (tr(x)) rather than a literal; listed so tools find them.
EXTRA = [KIND + k for k in ("公司", "单位", "人员", "地址", "项目", "账号", "证件", "电话", "邮箱", "编号", "金额", "网址", "其他")] + [
         # 操作记录的类别（records.describe 返回，界面筛选用）
         "全部操作", "处理", "复核", "放行", "外发", "还原", "词库", "打开", "导出", "涉密停止",
         # 词库来源（保存在映射表里）
         "项目词库", "自动识别", "表格识别", "词库·", "规则·",
         # 词库分组用途（lexicon.TYPES）
         "替换", "保留",
         # 外发方式（存在外发记录里，显示时翻译）
         "复制", "外发包", "打开文件夹（可能外发）", "复制单份",
         # 默认的自建分组（lexicon.DEFAULT，名称是数据，显示时翻译）
         "我的常用"]


def main(argv):
    if len(argv) < 2 or argv[0] not in ("check", "template"):
        print(__doc__)
        return 2
    code = argv[1]
    f = LOCALES / ("%s.json" % code)
    if argv[0] == "template":
        old = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {"_name": code}
        new = {"_name": old.get("_name", code)}
        for s in sorted(source_strings()):
            new[s] = old.get(s, "")
        f.parent.mkdir(exist_ok=True)
        f.write_text(json.dumps(new, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print("%s: %d strings, %d to translate" % (f, len(new) - 1, sum(1 for k, v in new.items() if not v)))
        return 0
    missing, stale, bad = check(code)
    for name, xs in (("missing", missing), ("stale (no longer in the code)", stale), ("placeholders differ", bad)):
        print("%s: %d" % (name, len(xs)))
        for x in xs[:50]:
            print("   ", repr(x))
    return 1 if missing or bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
