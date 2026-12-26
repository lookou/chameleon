"""把 docs/guide.*.md 转成带截图的 PDF：markdown → HTML（本地文件）→ Chrome 无界面打印。
用法：build/promo/vid/bin/python docs/promo/make_guide_pdf.py"""
import re
import subprocess
import sys
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "build" / "promo"
OUT = ROOT / "dist" / "pdf"
HERE = WORK / "pdf_build"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

CSS = """
@page { size: A4; margin: 16mm 15mm 18mm 15mm; }
html { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
body { font-family: -apple-system, "PingFang SC", "Helvetica Neue", sans-serif; font-size: 10.5pt;
       line-height: 1.65; color: #1f2937; }
.cover { height: 250mm; display: flex; flex-direction: column; justify-content: center; page-break-after: always; }
.cover img { width: 28mm; height: 28mm; }
.cover h1 { font-size: 30pt; margin: 8mm 0 3mm; border: 0; color: #111827; }
.cover .sub { font-size: 14pt; color: #4b5563; }
.cover .meta { margin-top: 18mm; font-size: 10pt; color: #6b7280; }
h1 { font-size: 20pt; color: #111827; border-bottom: 2px solid #2563eb; padding-bottom: 3mm; }
h2 { font-size: 15pt; color: #1e3a8a; margin-top: 9mm; page-break-after: avoid; }
h3 { font-size: 12pt; color: #1f2937; margin-top: 6mm; page-break-after: avoid; }
p, li { orphans: 3; widows: 3; }
img { max-width: 100%; max-height: 105mm; display: block; margin-left: auto !important; margin-right: auto !important; border: 1px solid #e5e7eb; border-radius: 6px; margin: 2mm 0; page-break-inside: avoid;
      box-shadow: 0 1px 3px rgba(0,0,0,.08); }
blockquote { margin: 4mm 0; padding: 3mm 5mm; background: #eff6ff; border-left: 4px solid #2563eb; color: #1e3a8a;
             border-radius: 4px; page-break-inside: avoid; }
blockquote p { margin: 1mm 0; }
code { font-family: Menlo, monospace; font-size: 9pt; background: #f3f4f6; padding: 0 3px; border-radius: 3px; }
table { border-collapse: collapse; margin: 3mm 0; font-size: 9.5pt; page-break-inside: avoid; }
th, td { border: 1px solid #d1d5db; padding: 1.5mm 3mm; text-align: left; }
th { background: #f3f4f6; }
hr { border: 0; border-top: 1px solid #e5e7eb; margin: 6mm 0; }
strong { color: #111827; }
"""

META = {
    "zh": ("脱敏与还原", "使用指南：一步一步来", "离线 · 原件只读 · 图中数据均为虚构", "guide.zh-CN.md", "脱敏与还原-使用指南.pdf"),
    "en": ("Masking and Restore (脱敏与还原)", "User guide, step by step", "Offline · originals read-only · all data shown is fictional",
           "guide.en.md", "Masking-and-Restore-User-Guide.pdf"),
}


LIST = re.compile(r"^(\s*)([-*]|\d+\.)\s")


def lists(md):
    """GitHub 允许列表紧跟在一行字下面；python-markdown 要空一行。补上空行（引用块里补“>”）。"""
    out, prev = [], ""
    for line in md.split("\n"):
        q = line.startswith(">")
        body = line[1:].lstrip() if q else line
        pbody = prev[1:].lstrip() if prev.startswith(">") else prev
        if re.match(r"^ {2,3}[-*] ", body):        # 嵌套列表：python-markdown 要缩进 4 格
            line = ("> " if q else "") + "    " + body.lstrip()
            body = line[2:] if q else line
        if LIST.match(body) and not body.startswith(" ") and pbody.strip() and not LIST.match(pbody.lstrip()):
            out.append(">" if q else "")
        out.append(line)
        prev = line
    return "\n".join(out)


def build(lang):
    title, sub, meta, src, out = META[lang]
    md = (ROOT / "docs" / src).read_text(encoding="utf-8")
    body = markdown.markdown(lists(md), extensions=["tables", "sane_lists"])
    body = body.replace('src="images/', 'src="%s/' % (ROOT / "docs" / "images").as_uri())
    icon = (ROOT / "chameleon/app/assets/app.png").as_uri()
    html = ("<!DOCTYPE html><html lang='%s'><head><meta charset='utf-8'><title>%s</title><style>%s</style></head><body>"
            "<section class='cover'><img src='%s'><h1>%s</h1><div class='sub'>%s</div><div class='meta'>%s</div></section>"
            "%s</body></html>") % (lang, title, CSS, icon, title, sub, meta, body)
    HERE.mkdir(parents=True, exist_ok=True)
    f = HERE / ("guide-%s.html" % lang)
    f.write_text(html, encoding="utf-8")
    OUT.mkdir(parents=True, exist_ok=True)
    pdf = OUT / out
    print_pdf(f, pdf)
    print(pdf, pdf.stat().st_size // 1024, "KB")


def print_pdf(page, pdf):
    """Chrome 打印完有时不退出：等 PDF 写完、大小不再变，再关掉这个 Chrome（只关自己开的）。"""
    import time
    if pdf.exists():
        pdf.unlink()
    p = subprocess.Popen([CHROME, "--headless", "--disable-gpu", "--no-first-run", "--no-pdf-header-footer",
                          "--allow-file-access-from-files", "--user-data-dir=%s" % (HERE / "chrome"),
                          "--virtual-time-budget=8000", "--print-to-pdf=%s" % pdf, page.as_uri()],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    last, same = -1, 0
    for _ in range(240):
        time.sleep(0.5)
        if p.poll() is not None:
            break
        n = pdf.stat().st_size if pdf.exists() else -1
        same = same + 1 if n == last and n > 0 else 0
        last = n
        if same >= 4:
            break
    if p.poll() is None:
        p.terminate()
        try:
            p.wait(10)
        except subprocess.TimeoutExpired:
            p.kill()
    if not pdf.exists():
        raise SystemExit("PDF not written: %s" % pdf)


if __name__ == "__main__":
    for lang in sys.argv[1:] or ["zh", "en"]:
        build(lang)
