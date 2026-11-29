"""画应用图标：蓝底、白色文件、其中一行被遮住（脱敏），右下角一个还原箭头。
输出 chameleon/app/assets/app.png（运行时窗口图标）、packaging/icon/app.icns（macOS）、packaging/icon/app.ico（Windows）。
用法：.venv/bin/python packaging/make_icon.py（需要 Pillow 生成 .ico；macOS 上用 iconutil 生成 .icns）
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath, QPen

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "packaging" / "icon"


def draw(n):
    img = QImage(n, n, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    s = n / 1024
    m = 100 * s                                     # macOS 图标留边
    bg = QRectF(m, m, n - 2 * m, n - 2 * m)
    g = QLinearGradient(bg.topLeft(), bg.bottomRight())
    g.setColorAt(0, QColor("#4a6ff0"))
    g.setColorAt(1, QColor("#2541a8"))
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    p.drawRoundedRect(bg, 185 * s, 185 * s)
    # 文件
    doc = QPainterPath()
    x0, y0, x1, y1, fold = 300 * s, 230 * s, 724 * s, 800 * s, 120 * s
    doc.moveTo(x0 + 30 * s, y0)
    doc.lineTo(x1 - fold, y0)
    doc.lineTo(x1, y0 + fold)
    doc.lineTo(x1, y1 - 30 * s)
    doc.quadTo(x1, y1, x1 - 30 * s, y1)
    doc.lineTo(x0 + 30 * s, y1)
    doc.quadTo(x0, y1, x0, y1 - 30 * s)
    doc.lineTo(x0, y0 + 30 * s)
    doc.quadTo(x0, y0, x0 + 30 * s, y0)
    p.setBrush(QColor("#ffffff"))
    p.drawPath(doc)
    p.setBrush(QColor("#dfe6ff"))
    corner = QPainterPath()
    corner.moveTo(x1 - fold, y0)
    corner.lineTo(x1 - fold, y0 + fold - 20 * s)
    corner.quadTo(x1 - fold, y0 + fold, x1 - fold + 20 * s, y0 + fold)
    corner.lineTo(x1, y0 + fold)
    p.drawPath(corner)
    # 文字行，第二行是遮挡条
    p.setBrush(QColor("#c4cff5"))
    for y, w in ((360, 250), (560, 330), (650, 210)):
        p.drawRoundedRect(QRectF(370 * s, y * s, w * s, 34 * s), 17 * s, 17 * s)
    p.setBrush(QColor("#1b2540"))
    p.drawRoundedRect(QRectF(370 * s, 450 * s, 290 * s, 62 * s), 14 * s, 14 * s)
    # 还原箭头（右下角圆形徽标）
    c = QPointF(735 * s, 735 * s)
    p.setBrush(QColor("#22a06b"))
    p.setPen(QPen(QColor("#ffffff"), 22 * s))
    p.drawEllipse(c, 130 * s, 130 * s)
    pen = QPen(QColor("#ffffff"), 30 * s, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    r = QRectF(c.x() - 62 * s, c.y() - 62 * s, 124 * s, 124 * s)
    p.drawArc(r, 100 * 16, 260 * 16)
    tip = QPointF(c.x() + 10 * s, c.y() - 62 * s)
    p.drawLine(tip, tip + QPointF(-38 * s, -34 * s))
    p.drawLine(tip, tip + QPointF(-38 * s, 34 * s))
    p.end()
    return img


def main():
    QGuiApplication.instance() or QGuiApplication(sys.argv)
    OUT.mkdir(parents=True, exist_ok=True)
    big = draw(1024)
    big.save(str(OUT / "app_1024.png"))
    draw(256).save(str(ROOT / "chameleon" / "app" / "assets" / "app.png"))
    try:
        from PIL import Image
        Image.open(OUT / "app_1024.png").save(OUT / "app.ico", sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
    except ImportError:
        print("没有 Pillow，跳过 .ico")
    if shutil.which("iconutil"):
        iset = OUT / "app.iconset"
        iset.mkdir(exist_ok=True)
        for sz in (16, 32, 128, 256, 512):
            draw(sz).save(str(iset / ("icon_%dx%d.png" % (sz, sz))))
            draw(sz * 2).save(str(iset / ("icon_%dx%d@2x.png" % (sz, sz))))
        subprocess.run(["iconutil", "-c", "icns", str(iset), "-o", str(OUT / "app.icns")], check=True)
        shutil.rmtree(iset)
    print("ok", sorted(x.name for x in OUT.iterdir()))


if __name__ == "__main__":
    main()
