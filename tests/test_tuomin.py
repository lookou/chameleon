"""全部为虚构数据。"""
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen import canvas

from chameleon import engine as E

pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
PW = "fictional-pass-123\n"
HERE = Path(__file__).resolve().parent.parent      # 项目根目录
LINES = ["审计报告 2024年度", "被审计单位:北京华澄精密制造有限公司", "华澄精密2024年度营业收入 1,234,567.89 元",
         "合并报表中营业收入 1234567.89 元,毛利率 32.15%", "法定代表人:张伟明  联系电话:13812345678",
         "张伟明签署了合同 HT-2024-00123", "身份证号 110101199003074514", "统一社会信用代码 91110108MA01ABCD2X",
         "账号 6222 0212 3456 7890 123", "注册地址:北京市海淀区中关村大街27号101室", "邮箱 zhang.wm@example.com",
         "供应商上海明诺电", "子科技有限公司应付账款 88.50 万元", "大写:壹佰贰拾万元整", "本公司重视商业秘密保护"]
SECRETS = ["华澄", "张伟明", "1,234,567", "1234567", "13812345678", "110101", "MA01ABCD2X", "6222", "中关村",
           "example.com", "明诺", "88.50", "壹佰", "00123"]


def pdf(path, lines=None, image=False):
    c = canvas.Canvas(str(path))
    if image:
        c.drawImage(ImageReader(Image.new("RGB", (600, 800), "gray")), 0, 0, 595, 842)
    y = 800
    for s in lines or []:
        c.setFont("STSong-Light", 11)
        c.drawString(50, y, s)
        y -= 22
    c.showPage()
    c.save()


def cli(*a, inp=PW):
    return subprocess.run([sys.executable, "-m", "chameleon", *map(str, a)], input=inp, text=True, cwd=HERE,
                          encoding="utf-8", capture_output=True, env=dict(os.environ, PYTHONIOENCODING="utf-8"))


@pytest.fixture
def proj(tmp_path):
    p = tmp_path / "项目甲"
    cli("new", p)
    (p / "词库.csv").write_text("类型,全称,简称\n公司,北京华澄精密制造有限公司,华澄精密,华澄\n", encoding="gb18030")
    return p


def read(p):
    return (p / "待复核" / "文件0001.txt").read_text(encoding="utf-8")


def test_end_to_end(proj):
    pdf(proj / "原件" / "华澄报告.pdf", LINES)
    r = cli("run", proj)
    assert "待复核 1" in r.stdout, r.stdout + r.stderr + (proj / "复核清单_含原文勿外传.csv").read_text("utf-8")
    t = read(proj)
    print(t)
    flat = re.sub(r"\s", "", t)
    for s in SECRETS:
        assert s not in flat, s
    assert "32.15%" in t
    am = re.findall(r"营业收入 (【金额\d+】)", t)
    assert len(am) == 2 and am[0] == am[1]           # 不同写法同一金额
    assert t.count("【公司0001】") == 2                # 全称与简称同号
    assert cli("release", proj, "--reviewer", "甲").returncode == 2
    assert not list((proj / "可给AI").iterdir())
    r = cli("release", proj, "--reviewer", "甲", "--confirm")
    assert "放行 1" in r.stdout, r.stdout + r.stderr
    assert "华澄".encode() not in (proj / "保险库" / "map.enc").read_bytes()
    assert "华澄" not in (proj / "操作日志.jsonl").read_text(encoding="utf-8")
    ans = proj / "ans.txt"
    ans.write_text("[公司0001] 收入 " + am[0] + " 【公司9999】", encoding="utf-8")
    assert "【公司9999】" in cli("restore", proj, ans).stdout
    got = (proj / "已还原" / "ans.txt").read_text(encoding="utf-8")
    assert "北京华澄精密制造有限公司 收入 1,234,567.89" in got
    assert cli("restore", proj, ans, inp="wrong-password-1\n").returncode == 2


def test_rerun_stable(proj):
    pdf(proj / "原件" / "a.pdf", LINES)
    cli("run", proj)
    a = read(proj)
    cli("run", proj)
    assert a == read(proj)


def test_secret_stops_whole_project(proj):
    pdf(proj / "原件" / "a.pdf", LINES)
    cli("run", proj)
    assert list((proj / "待复核").iterdir())
    pdf(proj / "原件" / "b.pdf", ["秘密★10年", "普通内容文字"])
    assert cli("run", proj).returncode == 3
    assert not list((proj / "待复核").iterdir())


@pytest.mark.parametrize("s,exp", [("机密★", 1), ("绝 密 ★ 20年", 1), ("机密\n", 1), ("密级:秘密", 1),
                                   ("商业秘密保护条款", 0), ("保守国家机密的义务", 0)])
def test_secret_rules(s, exp):
    assert E.secret_marked(s) == bool(exp)


def test_scan_and_broken_blocked(proj):
    pdf(proj / "原件" / "scan.pdf", image=True)
    pdf(proj / "原件" / "ocr.pdf", LINES, image=True)      # 扫描件自带 OCR 层
    (proj / "原件" / "bad.pdf").write_bytes(b"not a pdf")
    r = cli("run", proj)
    assert "待复核 0，未处理 3" in r.stdout, r.stdout + r.stderr


def test_edited_review_file_rechecked(proj):
    pdf(proj / "原件" / "a.pdf", LINES)
    cli("run", proj)
    f = proj / "待复核" / "文件0001.txt"
    f.write_text(f.read_text(encoding="utf-8") + "华 澄", encoding="utf-8")
    assert "放行 0" in cli("release", proj, "--reviewer", "甲", "--confirm").stdout


def test_cross_page_name(proj):
    c = canvas.Canvas(str(proj / "原件" / "x.pdf"))
    for s in ("这是第一页的正文内容,客户为华", "澄精密,款项已经全部结清"):
        c.setFont("STSong-Light", 11)
        c.drawString(50, 800, s)
        c.showPage()
    c.save()
    r = cli("run", proj)
    assert "待复核 1" in r.stdout, r.stdout + r.stderr
    assert "澄" not in read(proj)


@pytest.mark.parametrize("s", ["手机13812345678", "营收３５．６亿元", "¥500", "甲乙\n丙丁公司", "63921部队的",
                               "20241231123456", "预付500万元", "损失(1,234.50)", "共计88.5万美元"])
def test_rules(s):
    m = E.Masker([("公司", "甲乙丙丁公司", [])], E.Vault())
    o = E.TOKEN.sub("", m.mask(E.normalize(s)))
    assert not re.search(r"13812345678|35\.6|500|丙丁|63921|20241231|1,234|88\.5", o), o


def wm_pdf(path, word, kind="skew", pages=3):
    c = canvas.Canvas(str(path))
    for n in range(pages):
        if kind == "image":
            c.drawImage(ImageReader(Image.new("RGB", (300, 400), "#eeeeee")), 0, 0, 595, 842)
        if kind == "form":
            if n == 0:
                c.beginForm("wm")
                c.setFont("STSong-Light", 40); c.rotate(45); c.drawString(300, 100, word)
                c.endForm()
            c.doForm("wm")
        if kind == "marked":
            c._code.append("/Artifact <</Subtype /Watermark /Type /Pagination>> BDC")
            c.setFont("STSong-Light", 12); c.drawString(200, 400, word)
            c._code.append("EMC")
            c._code.append("/Artifact <</Subtype /Header /Type /Pagination>> BDC")
            c.setFont("STSong-Light", 9); c.drawString(50, 825, "审计底稿页眉")
            c._code.append("EMC")
        for i, s in enumerate(LINES):
            c.setFont("STSong-Light", 11); c.drawString(50, 800 - i * 22, s)
        if kind == "skew":
            c.saveState(); c.setFillGray(0.8); c.setFont("STSong-Light", 40)
            c.translate(50, 560); c.rotate(45); c.drawString(0, 0, word); c.restoreState()
        c.showPage()
    c.save()


@pytest.mark.parametrize("kind", ["skew", "form", "marked"])
def test_watermark_found_and_removed(proj, kind):
    src = proj / "原件" / "a.pdf"
    wm_pdf(src, "仅供王小明查阅", kind)
    before = src.read_bytes()
    r = cli("run", proj)
    assert "待复核 1" in r.stdout and "水印的文件 1 个" in r.stdout, r.stdout + r.stderr
    t = re.sub(r"\s", "", read(proj))
    for ch in "仅供王小明查阅":
        if ch not in "".join(LINES):          # 正文里本来就有的字（“供应商”“明诺”）不算
            assert ch not in t, ch
    assert "仅供" not in t and "查阅" not in t
    for s in SECRETS:
        assert s not in t, s
    assert "本公司重视商业秘密保护" in t
    assert kind != "marked" or t.count("审计底稿页眉") == 3
    assert "仅供王小明查阅" in (proj / "复核清单_含原文勿外传.csv").read_text("utf-8-sig")
    assert src.read_bytes() == before


def test_watermark_removal_keeps_body_identical(tmp_path):
    wm_pdf(tmp_path / "a.pdf", "仅供王小明查阅")
    wm_pdf(tmp_path / "b.pdf", "", "none")
    a, b = E.extract(tmp_path / "a.pdf"), E.extract(tmp_path / "b.pdf")
    assert a["wm"] == [("仅供王小明查阅", 3)] and b["wm"] == []
    assert [E.squash(x) for x in a["pages"]] == [E.squash(x) for x in b["pages"]]


@pytest.mark.parametrize("word,code", [("机密", 3), ("内部秘密资料", 3), ("商业秘密", 0)])
def test_secret_watermark_stops(proj, word, code):
    wm_pdf(proj / "原件" / "a.pdf", word)
    assert cli("run", proj).returncode == code


def test_image_watermark_needs_human(proj):
    wm_pdf(proj / "原件" / "a.pdf", "", "image")
    r = cli("run", proj)
    assert "待复核 0" in r.stdout, r.stdout + r.stderr
    assert "待复核 1" in cli("run", proj, "--image-watermark-checked", "甲").stdout


def test_scan_with_watermark_still_blocked(proj):
    c = canvas.Canvas(str(proj / "原件" / "s.pdf"))
    for i in range(3):
        c.drawImage(ImageReader(Image.new("RGB", (600, 800), (i * 50, 9, 9))), 0, 0, 595, 842)
        c.setFont("STSong-Light", 40); c.rotate(45); c.drawString(300, 100, "仅供某人查阅"); c.showPage()
    c.save()
    assert "未处理 1" in cli("run", proj).stdout
