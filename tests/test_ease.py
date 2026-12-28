"""给不熟悉电脑的人用：每一步都说清楚下一步做什么、默认记住密码、字号可调大、一键安装识别组件。全部为虚构数据。"""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
from PySide6.QtWidgets import QMessageBox

from chameleon import engine as E
from chameleon import ocr as O
from chameleon import tuomin as T
from chameleon.app import project, theme
from test_tuomin import LINES, pdf
from test_ui import PW, app, drop, wait  # noqa: F401


@pytest.fixture
def win(tmp_path, monkeypatch):
    for n in ("information", "warning"):
        monkeypatch.setattr(QMessageBox, n, lambda *a: None)
    p = T.create(tmp_path / "项目")
    p.add_term("公司", "北京华澄精密制造有限公司", ["华澄精密", "华澄"])
    w = project.Window(p, PW, "甲", E.Vault())
    w.resize(1400, 860)
    w.show()
    yield w
    w.close()


def test_review_says_what_to_do_next(win, tmp_path):
    pdf(tmp_path / "a.pdf", LINES)
    pdf(tmp_path / "b.pdf", LINES)
    drop(win, tmp_path / "a.pdf", tmp_path / "b.pdf")
    wait(win)
    win.list.setCurrentRow(0)
    assert win.guide.isVisible() and "下一步" in win.guide.text() and "放行" in win.guide.text()
    win.release_current()
    wait(win)
    win.list.setCurrentRow(0)
    assert "还剩 1 份" in win.guide.text()
    win.list.setCurrentRow(1)
    win.release_current()
    wait(win)
    win.list.setCurrentRow(1)
    assert "交给 AI" in win.guide.text()


REASONS = ["无法打开（加密或损坏）", "空文件", "水印无法干净去除", "字体编码异常，文字提取不可靠",
           "旧版 Word（.doc）读不了，请用 Word 或 WPS 另存为 .docx 后再处理", "文件解压后过大",
           "内容基本是图片（扫描件），需 OCR", "没有文字", "有公式没有计算结果，请用 Excel 打开并保存一次", "没有数据"]


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_every_stop_reason_has_numbered_steps(lang, monkeypatch):
    """每条“没有输出”都有自己的标题和 1. 2. 步骤；换成英文界面也对得上（引擎的原因是翻译过的）。"""
    from chameleon import i18n
    from chameleon.app import advice
    old = i18n.current()
    monkeypatch.setenv(i18n.ENV, old)
    i18n.set_language(lang)
    try:
        fallback = advice.stop({"status": "blocked", "reason": "解析失败 X"})[0]
        titles = set()
        for why in REASONS:
            title, text = advice.stop({"status": "blocked", "reason": i18n.tr(why)})
            assert title != fallback and "1. " in text and "2. " in text, why
            titles.add(title)
        assert len(titles) == len(REASONS)
        assert "1. " in advice.stop({"status": "blocked", "reason": "解析失败 X"})[1]
        for f in (advice.watermark()[1], advice.ocr_missing(), advice.restore_bad(), advice.restore_unsent(),
                  advice.sync_folder(), advice.release_held("x"), advice.terms_failed(OSError("x"))):
            assert "1. " in f and "2. " in f
    finally:
        i18n.set_language(old)


def test_residual_lists_and_marks_what_was_not_masked(win, tmp_path, monkeypatch):
    """复查没通过：横幅列出没遮住的原文写法、在原文里标橙色，并一步一步说怎么处理；能直接打开原件。"""
    from chameleon.app import advice
    found = []
    m = E.Masker([], E.Vault())
    assert m.residual("联系电话 13900001234，合同金额 380,000.00 元", False, found)
    assert ("电话", "13900001234") in found and ("金额", "380,000.00") in found
    pdf(tmp_path / "a.pdf", LINES)
    drop(win, tmp_path / "a.pdf")
    wait(win)
    win.list.setCurrentRow(0)
    f = win.current()
    r = win.results[f]
    word = next(x for x in win.otext.split() if len(x) >= 4 and "页" not in x)
    r.update(status="residual", reason="有残留：规则残留:金额", left=[("金额", word)], masked="")
    win.set_view("text")
    win.show_current()
    title, text = advice.stop(r)
    assert win.b_stop.isVisible() and win.b_stop.title.text() == title == "还有没遮住的内容，这份文件先不输出"
    assert "“%s”" % word in text and "1. " in text and "＋ 遮住" in text
    i = win.otext.index(word)
    assert (i, i + len(word)) in win.owarn                       # 原文里标出来了
    opened = []
    monkeypatch.setattr(project.QDesktopServices, "openUrl", lambda u: opened.append(u.toLocalFile()))
    win.b_stop.action.click()
    assert opened == [str(f)]


def test_broken_file_banner_gives_steps_and_opens_original(win, tmp_path, monkeypatch):
    bad = tmp_path / "坏.pdf"
    bad.write_bytes(b"%PDF-1.4 not really a pdf")
    drop(win, bad)
    wait(win)
    win.list.setCurrentRow(0)
    assert win.b_stop.isVisible() and win.b_stop.title.text() == "文件打不开：有打开密码，或文件已损坏"
    assert "1. " in win.b_stop.text.text() and "打开这份原件" in win.b_stop.text.text()
    assert win.b_stop.action.text() == "打开这份原件"


def test_release_gate_defaults_to_no_password(monkeypatch):
    from chameleon.app import keychain
    from chameleon.app.start import ReleaseGate
    monkeypatch.setattr(keychain, "available", lambda: True)
    g = ReleaseGate()
    g.open(False, True)
    assert g.device.isChecked() and not g.device.isHidden() and g.fields.isHidden()
    monkeypatch.setattr(keychain, "available", lambda: False)          # 没有钥匙串：只能设密码
    g.open(False, True)
    assert g.own.isChecked() and g.device.isHidden() and not g.fields.isHidden()


def test_large_text_scales_every_font():
    try:
        theme.apply(app, "light", "large")
        css = theme.qss()
        assert "font-size: 16px" in css and "font-size: 11px" not in css      # 13 → 16, 11 → 13
        assert app.font().pixelSize() == 16
    finally:
        theme.apply(app, "light", "normal")
    assert "font-size: 13px" in theme.qss()


def test_finds_addon_package_in_downloads(tmp_path):
    down, desk = tmp_path / "Downloads", tmp_path / "Desktop"
    down.mkdir()
    desk.mkdir()
    assert O.find_package([down, desk]) is None
    (down / "审计脱敏OCR组件-0.9.0-other-cpu.zip").write_bytes(b"x")        # 别的平台的不算
    assert O.find_package([down, desk]) is None
    old = down / ("审计脱敏OCR组件-0.9.0-%s.zip" % O.platform_tag())
    new = desk / ("审计脱敏OCR组件-0.10.0-%s.zip" % O.platform_tag())
    old.write_bytes(b"x")
    new.write_bytes(b"x")
    os.utime(old, (1, 1))
    assert O.find_package([down, desk, tmp_path / "没有"]) == new


def test_scan_banner_says_reinstall_when_ocr_missing(win, tmp_path, monkeypatch):
    """正式安装包自带文字识别；缺了只会是程序不完整：提示重新安装，不让人去找组件包或字体。"""
    monkeypatch.setenv("TUOMIN_OCR", "off")
    from test_ocr import SCAN, scan_pdf
    f = tmp_path / "扫描.pdf"
    scan_pdf(f, [SCAN])
    drop(win, f)
    wait(win)
    win.list.setCurrentRow(0)
    assert win.b_ocr.isVisible() and not win.ocr_btn.isVisible() and not win.ocr_all_btn.isVisible()
    text = win.b_ocr.text.text()
    assert "重新下载最新版" in text and "1. " in text and "组件包" not in text and not hasattr(win, "ocr_install_btn")


def test_page_view_keeps_its_place_after_reprocess(monkeypatch):
    """加词重新处理后回到一份 PDF：左右两页的横向位置不能被旧位置推偏（行首被挤出去）。"""
    from PySide6.QtTest import QTest
    from chameleon import sample
    from chameleon.app.layout_view import PageView
    p, pw = sample.make()
    w = project.Window(p, pw, "甲", E.Vault.load(p.vault, pw))
    w.resize(1280, 800)
    w.show()
    w.add(sorted(str(f) for f in (p.root / "原件").iterdir()))
    wait(w)
    names = [f.name for f in w.files]
    views = w.layout_view.findChildren(PageView)

    def settled():                       # 等版面排好（机器忙时适应宽度会晚一点），再读位置
        last = None
        for _ in range(40):
            QTest.qWait(50)
            now = [v.horizontalScrollBar().value() for v in views]
            if now == last:
                return now
            last = now
        return last

    w.list.setCurrentRow(names.index("审计业务约定书.pdf"))
    before = settled()
    w.list.setCurrentRow(names.index("管理层说明.pdf"))
    w.save_term("公司", "启岳", ("公司", sample.FULL))
    QTest.qWait(300)
    wait(w)
    w.list.setCurrentRow(names.index("审计业务约定书.pdf"))
    after = settled()
    assert all(abs(a - b) <= 2 for a, b in zip(after, before)), (before, after)
    w.close()
