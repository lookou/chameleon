"""界面语言：目录完整、占位符一致、类型只换显示名、英文界面没有漏翻。全部为虚构数据。"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from chameleon import i18n
from chameleon import lexicon as L

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def english():
    i18n.set_language("en")
    yield
    i18n.set_language("zh")


def test_every_catalog_is_complete_and_placeholders_match():
    codes = [c for c, _ in i18n.languages() if c != i18n.SOURCE]
    assert "en" in codes
    for code in codes:
        missing, stale, bad = i18n.check(code)
        assert not missing, (code, missing[:5])
        assert not bad, (code, bad[:5])
        assert not stale, (code, stale[:5])
        cat = json.loads((i18n.LOCALES / ("%s.json" % code)).read_text(encoding="utf-8"))
        assert cat.get("_name")


def test_source_language_is_identity_and_unknown_falls_back():
    assert i18n.set_language("zh") == "zh" and i18n.tr("新建项目") == "新建项目"
    assert i18n.set_language("xx-nope") == "zh"
    assert i18n.tr("没有这句话") == "没有这句话"


def test_english_translates_text_but_not_data(english):
    assert i18n.tr("新建项目") == "New project"
    assert i18n.kind("公司") == "Company" and i18n.tr("项目") == "Projects" and i18n.kind("项目") == "Project"
    # 占位符类型、提示语里的占位符写法不变：还原靠它们
    prompt = i18n.tr("文中【公司0001】【人员0002】【金额0003】这类带方括号和编号的内容是脱敏占位符。请在回答里原样保留它们"
                     "（括号和编号都不要改），不要翻译、改写、合并，也不要自己编新的编号；需要计算金额时，请写出用到的占位符和计算过程。")
    assert "【公司0001】【人员0002】【金额0003】" in prompt and "placeholder" in prompt
    assert os.environ[i18n.ENV] == "en"            # 子进程（多进程脱敏）跟着用同一种语言


def test_missing_translation_shows_source(english, tmp_path, monkeypatch):
    (tmp_path / "en.json").write_text(json.dumps({"_name": "English", "新建项目": ""}), encoding="utf-8")
    monkeypatch.setattr(i18n, "LOCALES", tmp_path)
    i18n.set_language("en")
    assert i18n.tr("新建项目") == "新建项目"


def test_system_language():
    assert i18n.system_language(["zh_CN"]) == "zh"
    assert i18n.system_language(["en_US.UTF-8"]) == "en"
    assert i18n.system_language(["fr_FR"]) == "en"            # 没有法语目录时用英文
    assert i18n.system_language(["", "zh-Hans"]) == "zh"


def test_import_accepts_english_headers_and_types():
    rows, bad = L.parse_import([["Group", "Type", "Full name", "Alias 1", "Alias 2"],
                                ["Clients", "Company", "示例乙贸易有限公司", "示例乙", ""],
                                ["", "Person", "张某某", "", ""],
                                ["", "Planet", "火星基地", "", ""]])
    assert rows == [("Clients", "公司", "示例乙贸易有限公司", ["示例乙"]), (None, "人员", "张某某", [])]
    assert len(bad) == 1 and bad[0][0] == 4
    rows, _ = L.parse_import([["company", "示例甲科技有限公司", "示例甲"]])
    assert rows == [(None, "公司", "示例甲科技有限公司", ["示例甲"])]


SMOKE = r'''
import os, re, sys
sys.path.insert(0, sys.argv[1])
from chameleon import i18n
i18n.set_language("en")
from PySide6.QtWidgets import (QApplication, QAbstractButton, QComboBox, QLabel, QLineEdit, QWidget,
                               QTableWidget, QTreeWidget)
from PySide6.QtTest import QTest
app = QApplication([])
from chameleon.app import project, shell, theme
from chameleon import engine as E, sample
theme.apply(app, "light")
CJK = re.compile(r"[一-鿿]")
# 虚构样例里的名称、文件名、路径是数据，不是界面文字
DATA = re.compile(r"示例|启岳|华澄|恒川|明诺|周明远|林晓雯|某某|叁拾|浙江|杭州|宁波|机电|机械|销售|管理层|询证|业务约定|"
                  r"文件\d{4}|\.pdf|\.xlsx|\.docx|/词库|/原件|简体中文|语言 Language")
seen = set()
def collect(w):
    for c in [w] + w.findChildren(QWidget):
        if not c.isVisibleTo(w):
            continue
        ts = [c.toolTip()]
        if isinstance(c, (QLabel, QAbstractButton)):
            ts.append(re.sub(r"<[^>]+>", "", c.text()))
        elif isinstance(c, QComboBox):
            ts += [c.itemText(i) for i in range(c.count())]
        elif isinstance(c, QLineEdit):
            ts.append(c.placeholderText())
        elif isinstance(c, QTableWidget):
            ts += [c.horizontalHeaderItem(i).text() for i in range(c.columnCount()) if c.horizontalHeaderItem(i)]
        elif isinstance(c, QTreeWidget):
            ts += [c.headerItem().text(i) for i in range(c.columnCount())]
            ts += [c.topLevelItem(i).text(0) for i in range(c.topLevelItemCount())]
        for t in ts:
            for line in (t or "").split("\n"):
                bare = re.sub(r"“[^”]*”|【[^】]*】", "", line)      # 引号里的是真实的文件夹、文件名
                if CJK.search(bare) and not DATA.search(bare):
                    seen.add(line.strip())
h = shell.Home()
h.show()
for i in range(h.pages.count()):
    h.pages.setCurrentIndex(i)
    QTest.qWait(20)
    collect(h)
p, pw = sample.make()
w = project.Window(p, pw, "tester", E.Vault.load(p.vault, pw))
w.resize(1400, 900)
w.show()
w.add(sorted(str(f) for f in (p.root / "原件").iterdir()))
while w.worker or w.pending:
    QTest.qWait(50)
for i in range(w.list.count()):
    w.list.setCurrentRow(i)
    QTest.qWait(30)
    collect(w)
for t in (1, 2, 3):
    w.tabs.setCurrentIndex(t)
    QTest.qWait(30)
    collect(w)
w.close()
print("UNTRANSLATED", sorted(seen))
'''


def test_english_interface_has_no_chinese_ui_text(tmp_path):
    """新开一个进程用英文启动（界面文字在导入时取好），走一遍主要页面，不应再看到中文界面文字。"""
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", TUOMIN_HOME=str(tmp_path), TUOMIN_LANG="en")
    r = subprocess.run([sys.executable, "-c", SMOKE, str(ROOT)], env=env, capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr[-2000:]
    line = [x for x in r.stdout.splitlines() if x.startswith("UNTRANSLATED")][-1]
    assert line == "UNTRANSLATED []", line


def test_masking_is_the_same_in_every_language(tmp_path, monkeypatch):
    """界面语言只改显示：同一批虚构文件，中文和英文界面下替换和“可能漏掉”必须完全一样。"""
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from chameleon import sample, tuomin as T
    out = {}
    for lang in ("zh", "en"):
        monkeypatch.setenv("TUOMIN_HOME", str(tmp_path / lang))
        i18n.set_language(lang)
        try:
            p, pw = sample.make()
            rs, v = T.run_project(p, pw, sorted((p.root / "原件").iterdir()))
            out[lang] = ([(r.get("status"), r.get("hits"), r.get("suspects")) for r in rs], sorted(v.by_token),
                         sorted(v.origin.values()))
        finally:
            i18n.set_language("zh")
    assert out["zh"] == out["en"]
