"""扫描件文字识别测试。全部为虚构数据。识别用源码环境里的组件（TUOMIN_OCR=dev），每页几秒。"""
import hashlib
import json
import os
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPageSize, QPainter, QPdfWriter
from PySide6.QtWidgets import QApplication

from chameleon import engine as E
from chameleon import ocr as O
from chameleon import tuomin as T

app = QApplication.instance() or QApplication([])
PW = "fictional-pass-123"
FULL = "杭州启岳智能装备股份有限公司"
SCAN = ["审计业务约定书", "甲方：" + FULL, "甲方法定代表人：周明远　联系电话：13900001234",
        "审计费用：人民币 380,000.00 元", "主要客户为宁波恒川机电有限公司，占营业收入的 23.4%。",
        "回函单位：启丘智能（盖章）"]


def scan_image(lines):
    img = QImage(1240, 1754, QImage.Format_RGB32)
    img.fill(QColor("#f4f1ea"))
    p = QPainter(img)
    f = QFont()
    f.setFamilies(["PingFang SC", "Heiti SC", "Microsoft YaHei", "Noto Sans CJK SC"])
    f.setPixelSize(30)
    p.setFont(f)
    p.setPen(QColor("#222"))
    for i, s in enumerate(lines):
        p.drawText(120, 200 + 60 * i, s)
    p.end()
    return img.scaled(620, 877, Qt.IgnoreAspectRatio, Qt.SmoothTransformation).scaled(1240, 1754)


def scan_pdf(path, pages, text_pages=()):
    """pages：每页一组行，画成图片（扫描件）；text_pages 里的页码改为普通文字页。"""
    w = QPdfWriter(str(path))
    w.setPageSize(QPageSize(QPageSize.A4))
    w.setResolution(150)
    q = QPainter(w)
    for i, lines in enumerate(pages):
        if i:
            w.newPage()
        if i in text_pages:
            f = QFont()
            f.setFamilies(["PingFang SC", "Heiti SC", "Microsoft YaHei"])
            f.setPointSize(11)
            q.setFont(f)
            for k, s in enumerate(lines):
                q.drawText(100, 150 + 50 * k, s)
        else:
            q.drawImage(QRectF(0, 0, w.width(), w.height()), scan_image(lines))
    q.end()


@pytest.fixture
def p(tmp_path):
    p = T.create(tmp_path / "项目")
    p.add_term("公司", FULL, ["启岳智能"])
    p.add_term("人员", "周明远")
    return p


def recognize(p, f):
    """识别需要识别的页，返回 run_project 用的缓存。"""
    rs, _ = T.run_project(p, PW, [f])
    r = rs[0]
    assert r.get("need_ocr"), r["reason"]
    got, failed = O.run([(f, i) for i in r["scan_pages"]])
    assert not failed
    return {T.stamp(p.key(f), f): {i: got[(str(f), i)] for i in r["scan_pages"]}}


def test_scan_blocked_without_addon(p, tmp_path, monkeypatch):
    monkeypatch.setenv("TUOMIN_OCR", "off")
    assert not O.available() and O.status() == "未安装"
    f = tmp_path / "扫描.pdf"
    scan_pdf(f, [SCAN])
    rs, _ = T.run_project(p, PW, [f])
    assert rs[0]["status"] == "blocked" and rs[0]["need_ocr"] and "需要文字识别" in rs[0]["reason"]
    with pytest.raises(O.Error):
        O.run([(f, 0)])


def test_scan_recognized_masked_and_typo_flagged(p, tmp_path, monkeypatch):
    monkeypatch.setenv("TUOMIN_OCR", "dev")
    f = tmp_path / "扫描.pdf"
    scan_pdf(f, [SCAN, ["第二页只有普通文字，没有名称，用来测试混合文件。"]], text_pages={1})
    cache = recognize(p, f)
    assert list(cache.values())[0].keys() == {0}                  # 文字页不识别
    rs, v = T.run_project(p, PW, [f], ocr=cache)
    r = rs[0]
    assert r["status"] == "ok", r["reason"]
    t = r["masked"]
    for s in ("启岳", "周明远", "13900001234", "恒川", "380"):
        assert s not in t, s
    assert "启丘智能" in r["suspects"]                              # 差一个字：请人确认，不自动替换
    assert r["ocr"] and "第二页只有普通文字" in t
    assert T.release(p, v, "甲", [r["fid"]])[r["fid"]] == ""      # 放行前仍要处理“可能漏掉”（界面里拦）


def test_scan_secret_mark_stops(p, tmp_path, monkeypatch):
    monkeypatch.setenv("TUOMIN_OCR", "dev")
    f = tmp_path / "扫描.pdf"
    scan_pdf(f, [["机密★5年", "关于某事项的说明，全部为虚构内容"]])
    cache = recognize(p, f)
    with pytest.raises(T.Stop) as e:
        T.run_project(p, PW, [f], ocr=cache)
    assert e.value.code == 3 and not list(p.review.glob("*"))


def test_cache_encrypted_in_project(p):
    data = {"a.pdf|1|2": {0: [["文字", [0, 0, 10, 10], 0.99]]}}
    O.save_cache(p, PW, data)
    raw = O.cache_path(p).read_bytes()
    assert "文字".encode("utf-8") not in raw
    back = O.load_cache(p, PW)
    assert O.pages_of(back, "a.pdf|1|2") == {0: [["文字", [0, 0, 10, 10], 0.99]]}
    assert O.load_cache(p, "wrong-password") == {}


def test_rows_order_and_low_confidence():
    lines = [["右边", [300, 100, 360, 120], 0.99], ["左边", [50, 102, 110, 122], 0.98],
             ["下一行", [50, 150, 140, 170], 0.5]]
    assert O.page_text(lines) == "左边　右边\n下一行"
    r = {"need_ocr": True, "scan_pages": [0], "pages": [""], "status": "blocked", "reason": "x", "raw_secret": False}
    out = O.apply(r, {0: lines + [["多一些文字让它不算空页", [50, 200, 300, 220], 0.99]]})
    assert out["status"] == "ok" and out["ocr_low"] == ["下一行"] and r["pages"] == [""]   # 不改缓存里的原结果
    boxes = O.char_boxes(lines)
    assert boxes[0] == ("左", (50, 102, 80, 122))
    mixed = O.char_boxes([["金额12", [0, 0, 31, 10], 0.99]])      # 汉字 1、数字 0.55 → 10+10+5.5+5.5
    assert [round(b[2] - b[0], 1) for _, b in mixed[:4]] == [10.0, 10.0, 5.5, 5.5]


def test_cancel_kills_helpers(tmp_path, monkeypatch):
    monkeypatch.setenv("TUOMIN_OCR", "dev")
    f = tmp_path / "扫描.pdf"
    scan_pdf(f, [SCAN] * 3)
    with pytest.raises(O.Error, match="取消"):
        O.run([(f, i) for i in range(3)], cancelled=lambda: True)


# ---------- 安装组件（签名） ----------
def keypair():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    k = Ed25519PrivateKey.generate()
    return k, k.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def fake_dir(d, selftest_ok=True):
    """用 sh 脚本冒充组件程序（虚构）。"""
    d.mkdir(parents=True)
    exe = d / "ocr_helper"
    exe.write_text("#!/bin/sh\necho '{\"ok\": %s}'\n" % ("true" if selftest_ok else "false"))
    exe.chmod(0o755)
    (d / "模型.onnx").write_bytes(b"fictional model bytes")
    (d / "lib").mkdir()
    (d / "lib" / "a.dylib").write_bytes(b"lib")
    os.symlink("lib/a.dylib", d / "a.dylib")
    return d


def signed_zip(tmp_path, name, key, selftest_ok=True, **info):
    meta = dict({"version": "9.9", "model": "PP-OCRv4", "platform": O.platform_tag(), "entry": "ocr/ocr_helper"}, **info)
    out = tmp_path / name
    O.build_zip(out, fake_dir(tmp_path / (name + ".src"), selftest_ok), meta, key)
    return out


def rewrite(src, dst, change=None, add=None, drop=(), manifest=None, key=None):
    """复制组件包并改动：change 改文件内容，add 加文件，drop 删文件，manifest 改清单（给 key 就重新签名）。"""
    import base64
    with zipfile.ZipFile(src) as a, zipfile.ZipFile(dst, "w") as b:
        data = a.read("manifest.json")
        if manifest:
            m = json.loads(data)
            manifest(m)
            data = json.dumps(m).encode()
        for i in a.infolist():
            if i.filename in drop:
                continue
            body = a.read(i)
            if i.filename == "manifest.json":
                body = data
            elif i.filename == "manifest.sig" and key:
                body = base64.b64encode(key.sign(data))
            elif change and i.filename in change:
                body = change[i.filename]
            b.writestr(i, body)
        for k, v in (add or {}).items():
            b.writestr(k, v)
    return dst


@pytest.fixture
def addon(tmp_path, monkeypatch):
    monkeypatch.delenv("TUOMIN_OCR", raising=False)
    d = tmp_path / "配置" / "OCR组件"
    monkeypatch.setattr(O, "addon_dir", lambda: d)
    key, pub = keypair()
    monkeypatch.setattr(O, "pubkeys", lambda: [pub])
    return d, key


def test_repo_has_public_key_and_no_private_key():
    from pathlib import Path
    keys = O.pubkeys()
    assert keys and all(len(k) == 32 for k in keys)
    root = Path(O.SRC)
    assert not [f for f in root.rglob("*.pem") if not {".venv", "build", "dist"} & set(f.parts)]


@pytest.mark.skipif(os.name == "nt", reason="用 sh 脚本冒充组件")
def test_bundled_helper_is_found_and_used(tmp_path, addon, monkeypatch):
    """正式安装包自带组件：Windows 在程序旁边的 ocr/，Mac 在 .app/Contents/Resources/ocr/。装了组件包时优先用组件包。"""
    import sys
    from pathlib import Path
    assert O.bundled() is None                                  # 源码运行：没有自带组件
    for layout in ("win", "mac"):
        app_dir = tmp_path / layout / "MacOS"
        helper = (app_dir / "ocr" if layout == "win" else app_dir.parent / "Resources" / "ocr") / "ocr_helper"
        helper.parent.mkdir(parents=True)
        helper.write_text('#!/bin/sh\necho \'{"ok": true, "chars": 20}\'\n')
        helper.chmod(0o755)
        assert O.bundled(app_dir) == helper
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(app_dir / "脱敏与还原"))
    assert O.available() and O.command() == [str(helper)]
    assert O.status().startswith("已内置") and O.selftest_bundled() == 20
    d, key = addon
    O.install(signed_zip(tmp_path, "ocr.zip", key))
    assert O.command() == [str(d / "ocr" / "ocr_helper")]       # 组件包优先
    O.uninstall()
    assert O.command() == [str(helper)]                         # 卸载后回到自带的
    helper.write_text("#!/bin/sh\nexit 1\n")
    with pytest.raises(O.Error, match="自检失败"):
        O.selftest_bundled()
    assert Path(O.bundled()).name == "ocr_helper"


@pytest.mark.skipif(os.name == "nt", reason="用 sh 脚本冒充组件")
def test_install_signed_addon_and_selftest(tmp_path, addon):
    d, key = addon
    good = signed_zip(tmp_path, "ocr.zip", key)
    assert O.install(good).startswith("已安装　组件 9.9")
    assert O.available() and O.command() == [str(d / "ocr" / "ocr_helper")]
    assert os.readlink(d / "ocr" / "a.dylib") == "lib/a.dylib"
    bad = signed_zip(tmp_path, "bad.zip", key, selftest_ok=False)
    with pytest.raises(O.Error, match="自检"):
        O.install(bad)
    assert O.available()                                          # 装坏了不影响已装好的
    O.uninstall()
    assert not O.available() and O.status() == "未安装"


@pytest.mark.skipif(os.name == "nt", reason="用 sh 脚本冒充组件")
def test_install_rejects_unsigned_foreign_or_tampered(tmp_path, addon, monkeypatch):
    d, key = addon
    good = signed_zip(tmp_path, "ocr.zip", key)
    other, _ = keypair()
    cases = {
        "没有签名": rewrite(good, tmp_path / "1.zip", drop=["manifest.sig"]),
        "别人签的": signed_zip(tmp_path, "2.zip", other),
        "改了程序": rewrite(good, tmp_path / "3.zip", change={"ocr/ocr_helper": b"#!/bin/sh\necho '{\"ok\": true}'; curl x\n"}),
        "多塞文件": rewrite(good, tmp_path / "4.zip", add={"ocr/多出来.so": b"x"}),
        "少了文件": rewrite(good, tmp_path / "5.zip", drop=["ocr/模型.onnx"]),
        "改清单": rewrite(good, tmp_path / "6.zip", manifest=lambda m: m.update(entry="ocr/模型.onnx")),
        "改链接": rewrite(good, tmp_path / "7.zip", change={"ocr/a.dylib": b"../../../usr/lib/x"}),
        "不是zip": tmp_path / "8.zip",
    }
    cases["不是zip"].write_bytes(b"not a zip")
    msgs = {}
    for name, z in cases.items():
        with pytest.raises(O.Error) as e:
            O.install(z)
        msgs[name] = str(e.value)
        assert not d.exists() and not O.available(), name
    assert "没有签名" in msgs["没有签名"] and "不是有效" in msgs["不是zip"]
    assert "签名不对" in msgs["别人签的"] and "签名不对" in msgs["改清单"]
    assert "不符" in msgs["改了程序"] and "不一致" in msgs["改链接"]
    assert "不一致" in msgs["多塞文件"] and "不一致" in msgs["少了文件"]
    monkeypatch.setattr(O, "pubkeys", lambda: [])
    with pytest.raises(O.Error, match="公钥"):
        O.install(good)


@pytest.mark.skipif(os.name == "nt", reason="用 sh 脚本冒充组件")
def test_install_checks_platform_protocol_version_and_paths(tmp_path, addon):
    d, key = addon
    other = "win-amd64" if O.platform_tag() != "win-amd64" else "mac-arm64"
    with pytest.raises(O.Error, match="这台电脑需要"):
        O.install(signed_zip(tmp_path, "p.zip", key, platform=other))
    with pytest.raises(O.Error, match="不兼容"):
        O.install(rewrite(signed_zip(tmp_path, "q.zip", key), tmp_path / "q2.zip",
                          manifest=lambda m: m.update(protocol=O.PROTOCOL + 1), key=key))
    with pytest.raises(O.Error, match="太旧"):
        O.install(signed_zip(tmp_path, "v.zip", key, version="0.0.0"))
    # 即使签了名（例如私钥泄露），不安全的路径和链接也不装
    good = signed_zip(tmp_path, "e.zip", key)
    evil = rewrite(good, tmp_path / "e2.zip", add={"../逃出去.txt": b"x"},
                   manifest=lambda m: m["files"].update({"../逃出去.txt": hashlib.sha256(b"x").hexdigest()}), key=key)
    with pytest.raises(O.Error, match="不安全"):
        O.install(evil)
    link = rewrite(good, tmp_path / "e3.zip", change={"ocr/a.dylib": b"../../../../etc/passwd"},
                   manifest=lambda m: m["links"].update({"ocr/a.dylib": "../../../../etc/passwd"}), key=key)
    with pytest.raises(O.Error, match="不安全"):
        O.install(link)
    assert not (tmp_path / "配置" / "逃出去.txt").exists() and not d.exists()


@pytest.mark.parametrize("text", ["人民币380,000.00元", "金额为1,234,567.89", "合计12,000"])
def test_amount_right_after_chinese_masked_whole(text):
    out = E.Masker([], E.Vault()).mask(E.normalize(text))
    assert not any(c.isdigit() for c in out.replace("【金额0001】", "")), out


def test_radical_lookalikes_normalized():
    assert E.normalize("北京⻓城⻔业有限公司第⼀⻚") == "北京长城门业有限公司第一页"
    m = E.Masker([("公司", "北京长城门业有限公司", [])], E.Vault())
    assert "长城" not in m.mask(E.normalize("客户:北京⻓城⻔业有限公司"))


# ---------- 界面 ----------
def wait_all(w):
    from PySide6.QtTest import QTest
    for _ in range(2400):
        if w.worker is None and w.ocr_worker is None and not w.pending:
            return
        QTest.qWait(50)
    raise AssertionError("超时")


def test_window_ocr_on_demand(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    from chameleon.app import project
    from test_ui import drop
    for n in ("information", "warning"):
        monkeypatch.setattr(QMessageBox, n, lambda *a: None)
    monkeypatch.setenv("TUOMIN_OCR", "off")
    p = T.create(tmp_path / "项目戊")
    p.add_term("公司", FULL, ["启岳智能"])
    p.add_term("人员", "周明远")
    w = project.Window(p, PW, "甲", E.Vault())
    w.show()
    f = tmp_path / "扫描.pdf"
    scan_pdf(f, [SCAN[:5]])
    drop(w, f)
    wait_all(w)
    assert w.state(f) == "blocked" and w.b_ocr.isVisible() and not w.b_stop.isVisible()
    assert "重新下载最新版" in w.b_ocr.text.text() and not w.ocr_btn.isVisible()
    monkeypatch.setenv("TUOMIN_OCR", "dev")
    w.show_current()
    assert w.ocr_btn.isEnabled() and "预计" in w.b_ocr.text.text()
    w.ocr_btn.click()
    assert w.ocr_worker is not None
    wait_all(w)
    assert w.state(f) == "wait", w.results[f]["reason"]
    assert not w.b_ocr.isVisible() and FULL not in w.mask.toPlainText() and "【公司" in w.mask.toPlainText()
    assert "扫描件，文字由本机识别" in w.info.text()
    assert O.cache_path(p).is_file()
    w.close()
    w2 = project.Window(p, PW, "甲", E.Vault.load(p.vault, PW))        # 再打开：用加密缓存，不再识别
    w2.show()
    wait_all(w2)
    assert w2.state(w2.files[0]) in ("wait", "done") and w2.ocr_worker is None
    w2.close()
