"""宣传单页 PDF：brochure.html（截图用 docs/images/zh）→ Chrome 打印。"""
from pathlib import Path
from make_guide_pdf import HERE, OUT, ROOT, print_pdf
src = Path(__file__).resolve().parent / "brochure.html"
html = src.read_text(encoding="utf-8").replace("{ROOT}", ROOT.as_uri()).replace("{IMG}", (ROOT / "docs/images/zh").as_uri())
HERE.mkdir(parents=True, exist_ok=True)
f = HERE / "brochure.html"
f.write_text(html, encoding="utf-8")
OUT.mkdir(parents=True, exist_ok=True)
pdf = OUT / "脱敏与还原-功能介绍.pdf"
print_pdf(f, pdf)
print(pdf, pdf.stat().st_size // 1024, "KB")
