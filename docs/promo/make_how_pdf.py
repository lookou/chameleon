"""工作原理页（how-it-works.html）打印成 PDF；加一点打印样式：浅色、A4、不在图中间分页。"""
from pathlib import Path
from make_guide_pdf import HERE, OUT, print_pdf
src = Path(__file__).resolve().parent / "how-it-works.html"
css = ("<style>@page{size:A4;margin:12mm 10mm}html{-webkit-print-color-adjust:exact;print-color-adjust:exact}"
       ":root{color-scheme:light}body{font-size:14px}header,section,footer{padding:18px 4px}"
       "figure,table,.layer,.side,.steps li,.keys>div,.limits{page-break-inside:avoid}h2{page-break-after:avoid}footer{page-break-before:avoid;padding-top:6px}footer p{margin:0 0 2px}.limits{padding:14px 12px}</style></head>")
html = src.read_text(encoding="utf-8").replace("</head>", css, 1)
HERE.mkdir(parents=True, exist_ok=True)
f = HERE / "how.html"
f.write_text(html, encoding="utf-8")
pdf = OUT / "脱敏与还原-工作原理.pdf"
print_pdf(f, pdf)
print(pdf, pdf.stat().st_size // 1024, "KB")
