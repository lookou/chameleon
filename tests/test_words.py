"""Word 测试。全部为虚构数据。"""
import zipfile
import xml.etree.ElementTree as ET

import pytest

from chameleon import engine as E
from chameleon import restore as R
from chameleon import tuomin as T
from chameleon import words as WD

PW = "fictional-pass-123"
FULL = "北京华澄精密制造有限公司"
PIC = '<w:p><w:r><w:drawing><wp:inline><a:graphic><a:graphicData><a:blip r:embed="rId9"/></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>'


def runs(*parts, rpr=""):
    """一段里多段格式：Word 经常把一个名称拆开存。"""
    return "<w:p>%s</w:p>" % "".join('<w:r>%s<w:t xml:space="preserve">%s</w:t></w:r>' % (rpr, WD.esc(x)) for x in parts)


@pytest.fixture
def p(tmp_path):
    p = T.create(tmp_path / "项目")
    p.add_term("公司", FULL, ["华澄"])
    p.add_term("人员", "王小明")
    return p


def run(p, f, **kw):
    rs, v = T.run_project(p, PW, [f], **kw)
    return rs[0], v


def test_body_table_header_and_split_runs(p, tmp_path):
    f = tmp_path / "约定书.docx"
    wm = '<w:p><w:r><w:pict><v:shape id="PowerPlusWaterMarkObject1"><v:textpath string="仅供王小明查阅"/></v:shape></w:pict></w:r></w:p>'
    WD.write_docx(f, ["审计业务约定书", [["单位", "联系人", "电话"], [FULL, "王小明", "13912345678"]]],
                  header=(wm + WD.para("华澄 2025 年度审计"),),
                  body_xml=runs("本次审计由北京华澄", "精密制造有限公司", "负责配合。", rpr="<w:rPr><w:b/></w:rPr>")
                  + runs("合同金额 380,000.00 元。"))
    assert T.wanted(f) and not T.wanted(tmp_path / "~$约定书.docx")
    r, v = run(p, f)
    assert r["status"] == "ok", r["reason"]
    body = r["masked"]
    for s in ("华澄", "王小明", "13912345678", "380,000.00"):
        assert s not in body
    assert body.count(v.token("公司", FULL, FULL)) == 2                 # 表格里和拆开的那处是同一个占位符
    assert "| 【人员" in body and "--- 第1页 ---" in body
    assert "仅供" not in body and "年度审计" not in body                  # 页眉、水印不给 AI
    assert r["wm"] == [("仅供王小明查阅", 1)]
    assert any(x.startswith("页眉页脚：") for x in r["dropped"])
    assert T.release(p, v, "甲", [r["fid"]])[r["fid"]] == ""
    assert (p.out / (r["fid"] + ".txt")).read_text(encoding="utf-8") == body
    assert f.read_bytes()[:2] == b"PK"                                   # 原件没动


def test_hidden_deleted_textbox_footnote(p, tmp_path):
    f = tmp_path / "说明.docx"
    hidden = '<w:p><w:r><w:rPr><w:vanish/></w:rPr><w:t>隐藏的王小明</w:t></w:r><w:r><w:t>正文可见内容一二三四五六七</w:t></w:r></w:p>'
    deleted = '<w:p><w:del><w:r><w:delText>删除的上海明诺科技有限公司</w:delText></w:r></w:del><w:ins><w:r><w:t>新增的一句话内容</w:t></w:r></w:ins></w:p>'
    box = ('<w:p><w:r><mc:AlternateContent><mc:Choice Requires="wps"><w:drawing><wps:txbx><w:txbxContent>%s</w:txbxContent>'
           '</wps:txbx></w:drawing></mc:Choice><mc:Fallback><w:pict><v:textbox><w:txbxContent>%s</w:txbxContent></v:textbox>'
           '</w:pict></mc:Fallback></mc:AlternateContent></w:r></w:p>') % (WD.para("文本框里的华澄"), WD.para("文本框里的华澄"))
    foot = ('<?xml version="1.0" encoding="UTF-8"?><w:footnotes %s><w:footnote w:type="separator" w:id="-1">%s</w:footnote>'
            '<w:footnote w:id="1">%s</w:footnote></w:footnotes>') % (WD.NS, WD.para("———"), WD.para("脚注：华澄提供的数据"))
    WD.write_docx(f, [], body_xml=hidden + deleted + box, parts={"word/footnotes.xml": foot})
    r, v = run(p, f)
    assert r["status"] == "ok", r["reason"]
    t = r["masked"]
    assert "隐藏的" not in t and "删除的" not in t and "明诺" not in t
    assert "新增的一句话内容" in t
    assert t.count("文本框里的") == 1                                    # 新旧两种格式只算一次
    assert "脚注1:脚注:【公司" in t and "———" not in t
    d = "；".join(r["dropped"])
    assert "隐藏文字或删除的修订" in d and "修订痕迹" in d


def test_pages_follow_word(p, tmp_path):
    f = tmp_path / "分页.docx"
    WD.write_docx(f, ["第一页的内容，有足够多的文字"], body_xml=
                  '<w:p><w:r><w:lastRenderedPageBreak/><w:t>第二页的内容，华澄</w:t></w:r></w:p>'
                  '<w:p><w:r><w:br w:type="page"/></w:r></w:p><w:p><w:r><w:lastRenderedPageBreak/><w:t>第三页</w:t></w:r></w:p>')
    r, _ = run(p, f)
    assert r["n"] == 3 and "--- 第3页 ---\n第三页" in r["masked"]


@pytest.mark.parametrize("where", ["header", "body", "watermark", "doc"])
def test_secret_stops_project(p, tmp_path, where):
    f = tmp_path / ("a.doc" if where == "doc" else "a.docx")
    if where == "doc":
        f.write_bytes(b"\xd0\xcf\x11\xe0" + "机密★".encode("utf-16-le") + b"\0" * 100)
    elif where == "header":
        WD.write_docx(f, ["正常的正文内容一二三四五六七八九十"], header="机密文件 请勿外传")
    elif where == "body":
        WD.write_docx(f, ["绝密★一年", "正常的正文内容一二三四五六七八九十"])
    else:
        WD.write_docx(f, ["正常的正文内容一二三四五六七八九十"], header=(
            '<w:p><w:r><w:pict><v:shape><v:textpath string="秘密"/></v:shape></w:pict></w:r></w:p>',))
    with pytest.raises(T.Stop) as e:
        run(p, f)
    assert e.value.code == 3
    assert not list(p.review.glob("*")) and not list(p.out.glob("*"))


def test_header_picture_needs_check(p, tmp_path):
    f = tmp_path / "函.docx"
    WD.write_docx(f, ["致" + FULL + "：本函仅用于审计目的。"], header=(PIC,))
    r, _ = run(p, f)
    assert r["status"] == "blocked" and r["need_check"] and r["wm_image"] == 1
    r, _ = run(p, f, checked=True)
    assert r["status"] == "ok" and r["pictures"] == 0


@pytest.mark.parametrize("kind,why", [("doc", "另存为 .docx"), ("junk", "无法打开"), ("dtd", "结构异常"),
                                      ("scan", "OCR"), ("empty", "没有文字"), ("notword", "不是 Word")])
def test_blocked_cleanly(p, tmp_path, kind, why):
    f = tmp_path / ("a.doc" if kind == "doc" else "a.docx")
    if kind == "doc":
        f.write_bytes(b"\xd0\xcf\x11\xe0" + b"\0" * 200)
    elif kind == "junk":
        f.write_bytes(b"not a zip")
    elif kind == "dtd":
        WD.write_docx(f, ["x"], parts={WD.MAIN: '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><w:document %s/>' % WD.NS})
    elif kind == "scan":
        WD.write_docx(f, [], body_xml=PIC + PIC)
    elif kind == "empty":
        WD.write_docx(f, [])
    else:
        with zipfile.ZipFile(f, "w") as z:
            z.writestr("a.txt", "x")
    r, _ = run(p, f)
    assert r["status"] == "blocked" and why in r["reason"], r["reason"]


def test_comments_charts_embeddings_listed(p, tmp_path):
    f = tmp_path / "附注.docx"
    com = ('<?xml version="1.0"?><w:comments %s><w:comment w:id="0">%s</w:comment></w:comments>'
           % (WD.NS, WD.para("请王小明核对")))
    WD.write_docx(f, ["正文里有一段足够长的文字，用来测试附件。"], parts={
        "word/comments.xml": com, "word/charts/chart1.xml": "<c:chartSpace xmlns:c='c'><c:v>华澄</c:v></c:chartSpace>",
        "word/embeddings/oleObject1.bin": b"\0"})
    r, _ = run(p, f)
    assert r["status"] == "ok"
    d = "；".join(r["dropped"])
    assert "批注 1 条" in d and "图表" in d and "oleObject1.bin" in d
    assert "核对" not in r["masked"]


# ---------- 还原 Word ----------
def ai_docx(path, v, extra=""):
    t = v.token("公司", FULL, FULL)
    a, b = t[:4], t[4:]
    WD.write_docx(path, ["结论"], header="【公司%s】审计备忘" % t[3:7], body_xml=
                  runs("建议关注", a, b, " 与 A&B <公司> 的往来。", rpr='<w:rPr><w:color w:val="FF0000"/></w:rPr>')
                  + runs("另：【公司9999】未知。") + WD.table([[t, "【人员0001】"]]) + extra)
    return t


def test_restore_docx_keeps_format(tmp_path):
    v = E.Vault()
    ai = tmp_path / "AI报告.docx"
    t = ai_docx(ai, v, extra="")
    v.token("人员", "王小明", "王小明")
    proj = tmp_path / "项目"
    proj.mkdir()
    dst, n, unknown, notes = R.restore_file(ai, proj, v)
    assert dst.suffix == ".docx" and dst.parent.name == "已还原"
    assert unknown == ["【公司9999】"] and n == 4 and not notes
    with zipfile.ZipFile(dst) as z:
        doc = z.read(WD.MAIN).decode("utf-8")
        ET.fromstring(doc.encode("utf-8"))                     # 仍是合法 XML
        assert z.namelist() == zipfile.ZipFile(ai).namelist()
        assert FULL + "审计备忘" in z.read("word/header1.xml").decode("utf-8")
    assert doc.count('<w:color w:val="FF0000"/>') == 4         # 格式原样
    assert "A&amp;B &lt;公司&gt;" in doc and t not in doc
    text = R.source_text(dst)
    assert "建议关注" + FULL in text and "王小明" in text and "【公司9999】" in text
    r = WD.extract(dst)
    assert r["status"] == "ok" and FULL in r["pages"][0]


def test_restore_docx_chart_note(tmp_path):
    v = E.Vault()
    t = v.token("公司", FULL, FULL)
    ai = tmp_path / "图.docx"
    WD.write_docx(ai, [t], parts={"word/charts/chart1.xml": "<c:chartSpace xmlns:c='c'><c:v>%s</c:v></c:chartSpace>" % t})
    proj = tmp_path / "项目"
    proj.mkdir()
    _, n, _, notes = R.restore_file(ai, proj, v)
    assert n == 1 and "图表" in notes[0]


# ---------- 名称后面的括号 ----------
@pytest.mark.parametrize("text,name", [
    ("回函单位：宁波恒川机电有限公司（盖章）", "宁波恒川机电有限公司"),
    ("甲方：杭州启岳智能装备股份有限公司（以下简称“启岳智能”）", "杭州启岳智能装备股份有限公司"),
    ("某某会计师事务所（特殊普通合伙）出具", "某某会计师事务所(特殊普通合伙)"),
    ("启岳智能（香港）有限公司", "启岳智能(香港)有限公司"),
    ("（宁波恒川机电有限公司）", "宁波恒川机电有限公司"),
])
def test_names_keep_only_real_brackets(text, name):
    assert ("公司", name) in E.collect(E.normalize(text))


def test_sample_word_file(tmp_path):
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from chameleon import sample as SP
    p, pw = SP.make()
    rs, v = T.run_project(p, pw, p.source_files())
    r = next(x for x in rs if x["key"].endswith(".docx"))
    assert r["status"] == "ok", r["reason"]
    t = "\n".join(x["masked"] for x in rs)
    for s in ("恒川", "陈立波", "0574", "2,315,000", "启岳"):
        assert s not in r["masked"]
    heng = [k for k, o in v.by_token.items() if "恒川" in o]
    assert len(heng) == 1 and t.count(heng[0]) >= 3              # 四份文件里同一个占位符
    assert any("页眉页脚：" + SP.ALIAS in x for x in r["dropped"])


# ---------- 界面 ----------
def test_window_drop_word_and_restore_word(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    from chameleon.app import project
    from test_ui import drop
    for n in ("information", "warning"):
        monkeypatch.setattr(QMessageBox, n, lambda *a: None)
    p = T.create(tmp_path / "项目丁")
    p.add_term("公司", FULL, ["华澄"])
    w = project.Window(p, PW, "甲", E.Vault())
    w.show()
    f = tmp_path / "说明.docx"
    WD.write_docx(f, ["本年度" + FULL + "营业收入增长较快，华澄的主要客户稳定。"])
    drop(w, f)
    assert [w.state(x) for x in w.files] == ["wait"]
    assert FULL in w.orig.toPlainText() and FULL not in w.mask.toPlainText()
    assert w.meta.text().endswith("1 页")
    w.release_current()
    assert w.state(w.files[0]) == "done"
    ai = tmp_path / "AI回答.docx"
    WD.write_docx(ai, ["结论：" + next(t for t, o in w.v.by_token.items() if o == FULL) + "收入真实。"])
    w.tabs.setCurrentIndex(2)
    w.restore_files([str(ai)])
    done = list(p.restored.glob("*_已还原*.docx"))
    assert len(done) == 1 and FULL in R.source_text(done[0])
    assert w.rmode == "doc" and FULL in w.r_docr.toPlainText()          # Word 按同样格式对照显示
    w.close()


def test_table_rows_do_not_merge_names(p, tmp_path):
    f = tmp_path / "表.docx"
    WD.write_docx(f, ["往来情况如下，全部为虚构数据：", [["客户", "金额"], ["上海明诺科技有限公司", "88,000.00"], ["备注", "杭州远澄贸易有限公司"]]])
    r, v = run(p, f)
    names = sorted(o for t, o in v.by_token.items() if t.startswith("【公司"))
    assert names == ["上海明诺科技有限公司", "杭州远澄贸易有限公司"], names
    assert "| 客户 | 金额 |" in r["masked"] and "| 备注 | 【公司" in r["masked"]
