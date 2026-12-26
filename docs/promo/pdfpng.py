"""PDF 页面拼成一张缩略图，用来检查排版。用法：pdfpng.py file.pdf out.png [起始页] [页数]"""
import sys
import pypdfium2 as pdfium
from PIL import Image
d = pdfium.PdfDocument(sys.argv[1])
start = int(sys.argv[3]) if len(sys.argv) > 3 else 0
n = min(int(sys.argv[4]) if len(sys.argv) > 4 else 6, len(d) - start)
print("pages", len(d))
imgs = [d[start + i].render(scale=1.1).to_pil() for i in range(n)]
w, h = imgs[0].size
cols = 3
sheet = Image.new("RGB", (cols * w + (cols + 1) * 10, ((n + cols - 1) // cols) * (h + 10) + 10), (120, 120, 120))
for i, im in enumerate(imgs):
    sheet.paste(im, (10 + (i % cols) * (w + 10), 10 + (i // cols) * (h + 10)))
sheet.save(sys.argv[2])
