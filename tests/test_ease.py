"""给不熟悉电脑的人用：每一步都说清楚下一步做什么、默认记住密码、字号可调大、一键安装识别组件。全部为虚构数据。"""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
from PySide6.QtWidgets import QMessageBox

from chameleon import engine as E
from chameleon import ocr as O
from chameleon import tuomin as T
from chameleon.app import dialogs, project, theme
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


def test_scan_banner_offers_install_when_missing(win, tmp_path, monkeypatch):
    monkeypatch.setenv("TUOMIN_OCR", "off")
    from test_ocr import SCAN, scan_pdf
    f = tmp_path / "扫描.pdf"
    scan_pdf(f, [SCAN])
    drop(win, f)
    wait(win)
    win.list.setCurrentRow(0)
    assert win.b_ocr.isVisible() and win.ocr_install_btn.isVisible() and not win.ocr_btn.isVisible()
    called = []
    monkeypatch.setattr(dialogs, "install_ocr", lambda parent, *a, **k: called.append(parent) or (False, ""))
    win.ocr_install_btn.click()
    assert called == [win]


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
