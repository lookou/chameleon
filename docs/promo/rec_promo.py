"""功能宣传片：开场 → 功能一览 → 每个功能一屏（标题 + 三条要点 + 软件真实画面慢推）→ 收尾。
豆包 3.0 配音（知性女声），字幕跟着配音走。画面全部来自虚构数据的录屏截图。"""
import os
import sys
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "build" / "promo"
OUT = WORK / "video"
STILLS = OUT / "stills"

HOOK = ("把资料交给 AI 帮忙分析，最担心的是什么？是客户名称、金额这些敏感信息泄露出去。"
        "脱敏与还原，就是为这件事准备的。")
OVERVIEW = ("它的主要功能包括：自动识别脱敏、遮哪些怎么遮由你选、左右对照复核、一键交给 AI、一键还原，"
            "还有全程留痕。下面我们一个一个来看。")
FEATURES = ["自动识别脱敏", "遮法自己选", "左右对照复核", "一键交给 AI", "一键还原", "还原哪些自己选", "加密保存", "全程留痕"]

SCENES = [
    # (截图, 编号, 标题, 要点, 配音, 推近的焦点 (x, y, 倍数))
    ("02_start", "01", "打开文件夹\n马上开始",
     ["文件夹名就是项目名", "不用填表，也不用设置", "原件只读，不复制、不改动"],
     "用起来非常简单。打开放资料的文件夹，就能直接开始，不用填表，也不用做任何设置；原件只读取，不会被改动。",
     (0.55, 0.30, 1.25)),
    ("03_review", "02", "敏感信息\n自动换成编号",
     ["公司、人名、金额、账号、电话、地址", "内置央企、军工、银行、监管机构词库", "同一个名称，全文同一个编号"],
     "软件会自动找出文件里的公司名、人名、金额、账号、电话这些敏感信息，统一换成编号。同一个名称，在所有文件里都是同一个编号，AI 读起来不会乱。",
     (0.85, 0.45, 1.3)),
    ("03d_methods", "03", "遮哪些、怎么遮\n由你决定",
     ["按类型整组勾选，也能一项一项勾", "编号、部分遮住、约数、隐藏、不遮", "搜索、添加、导入导出名单"],
     "遮哪些、怎么遮，都由你决定。右边的勾选树可以整类勾选，也可以一项一项勾；每一类还能选遮法：换成编号、部分遮住、改成约数、整个隐藏，或者不遮。",
     (0.85, 0.40, 1.3)),
    ("06_suspect", "04", "左右对照\n漏了会提醒",
     ["AI 版、原文、左右对照，随意切换", "可能漏掉的简称，主动提醒", "整个界面可放大缩小"],
     "每一份文件，原件和脱敏结果都能左右对照着看，也可以只看 AI 版，还能放大缩小。万一有漏掉的简称，软件会主动提醒你，点一下就能补上。",
     (0.3, 0.30, 1.25)),
    ("08_give", "05", "发之前看清楚\n一键交给 AI",
     ["AI 会收到的内容，一字不差先给你看", "给 AI 的说明可以自己改", "一键复制，或导出外发包"],
     "交给 AI 之前，软件把 AI 会收到的全部内容一字不差地给你看。确认没问题，一键复制就能交给 AI。真实的名称和数字，一个都不会发出去。",
     (0.45, 0.4, 1.2)),
    ("09_restore_text", "06", "一键还原\n金额本机精算",
     ["粘贴回答，编号自动换回真实名称", "需要计算的金额，在本机精确算好", "没发给过 AI 的编号，也会提醒核对"],
     "AI 回答完，点粘贴回答，编号一键换回真实名称。需要计算的金额，软件会在本机精确算好，不用担心 AI 算错。",
     (0.45, 0.3, 1.25)),
    ("09b_rtree", "07", "还原哪些\n也由你选",
     ["按类型或一项一项选择还原", "不还原的，保持编号", "结果给别人看，也不露名字"],
     "还原哪些，也由你选。去掉勾的内容保持编号，把结果拿给别人看时，也不会露出名字。",
     (0.85, 0.35, 1.3)),
    ("10_restore_xlsx", "08", "AI 做的表格和报告\n也能还原",
     ["Excel 底稿：金额还原，公式照样能算", "Word 报告：格式、页眉页脚不变", "统一存进本项目的“已还原”文件夹"],
     "就连 AI 生成的 Excel 底稿和 Word 报告，也能直接拖进来还原，公式和格式都保持不变。",
     (0.5, 0.35, 1.25)),
    ("05_gate", "09", "加密保存\n还支持密码保护",
     ["对照表加密保存在你自己的电脑上", "设个密码，换台电脑也能还原", "不想记密码？也可以不设"],
     "安全方面，对照表始终加密保存在你自己的电脑上。我们还支持密码保护：设一个密码，换一台电脑也能还原；如果不想记密码，也完全可以不设。",
     (0.45, 0.42, 1.3)),
    ("12_records", "10", "每一步\n都有记录可查",
     ["谁、什么时候放行了哪份文件", "每份文件都有 SHA-256 指纹", "每一次外发，都能追溯到批次"],
     "另外，谁在什么时候放行了哪份文件、每一次发给 AI 的是哪一批，都有完整记录，随时可以追溯。",
     (0.4, 0.35, 1.2)),
]
END = "全程离线，原件只读，开源免费，Windows 和 Mac 都能用。"
CLOSE = "脱敏与还原，让你放心把资料交给 AI。"


def main():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    sys.path.insert(0, str(HERE))
    from PySide6.QtCore import QPointF, QRect, QRectF, Qt
    from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath
    from PySide6.QtWidgets import QApplication
    import vidlib as V
    app = QApplication(sys.argv)  # noqa: F841

    pipe = V.Pipe(OUT / "promo_silent.mp4")
    voice = V.Voice(OUT / "voice_promo", session=str(uuid.uuid4()))
    icon = QImage(str(ROOT / "chameleon/app/assets/app.png"))

    def ease(t):
        t = max(0.0, min(1.0, t))
        return t * t * (3 - 2 * t)

    def background(p):
        g = QLinearGradient(0, 0, V.W, V.H)
        g.setColorAt(0, QColor(15, 23, 42))
        g.setColorAt(1, QColor(30, 41, 59))
        p.fillRect(0, 0, V.W, V.H, g)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(59, 130, 246, 28))
        p.drawEllipse(QPointF(V.W * 0.85, V.H * 0.1), 520, 520)
        p.setBrush(QColor(16, 185, 129, 18))
        p.drawEllipse(QPointF(V.W * 0.05, V.H * 0.95), 420, 420)

    def text(p, rect, s, px, color, bold=False, align=Qt.AlignLeft | Qt.AlignTop, alpha=1.0):
        c = QColor(color)
        c.setAlphaF(max(0.0, min(1.0, alpha)) * c.alphaF())
        p.setPen(c)
        p.setFont(V.font(px, bold))
        p.drawText(rect, align | Qt.TextWordWrap, s)

    def chrome(p, now):
        """左上角小标识 + 底部字幕。"""
        text(p, QRect(100, 46, 900, 40), "脱敏与还原　·　画面均为虚构数据", 22, "#64748b")
        sub = voice.caption_at(now)
        if sub:
            p.setFont(V.font(40, True))
            w = p.fontMetrics().horizontalAdvance(sub) + 64
            r = QRectF((V.W - w) / 2, 958, w, 72)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 150))
            p.drawRoundedRect(r, 12, 12)
            text(p, r.toRect(), sub, 40, "white", True, Qt.AlignCenter)

    def new_frame():
        img = QImage(V.W, V.H, QImage.Format_RGB888)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.setRenderHint(QPainter.TextAntialiasing)
        background(p)
        return img, p

    def scene_frame(shot, num, title, bullets, focus, t, dur, now):
        img, p = new_frame()
        cw = 1080
        ch = int(cw * shot.height() / shot.width())
        cx, cy = 760, (V.H - ch) // 2 - 40
        k = ease(t / dur)
        fx, fy, z = focus
        zoom = 1 + (z - 1) * k
        sw, sh = shot.width() / zoom, shot.height() / zoom
        sx = min(max(fx * shot.width() - sw / 2, 0), shot.width() - sw)
        sy = min(max(fy * shot.height() - sh / 2, 0), shot.height() - sh)
        slide = (1 - ease(t / 0.6)) * 60
        r = QRectF(cx + slide, cy, cw, ch)
        for i in range(12, 0, -3):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 10))
            p.drawRoundedRect(r.adjusted(-i, -i + 10, i, i + 10), 18 + i, 18 + i)
        path = QPainterPath()
        path.addRoundedRect(r, 16, 16)
        p.save()
        p.setClipPath(path)
        p.drawImage(r, shot, QRectF(sx, sy, sw, sh))
        p.restore()
        a0 = ease(t / 0.5)
        text(p, QRect(100, 200 - int(20 * (1 - a0)), 600, 60), num, 40, "#60a5fa", True, alpha=a0)
        text(p, QRect(100, 260 - int(20 * (1 - a0)), 640, 200), title, 64, "white", True, alpha=a0)
        y = 480
        for i, b in enumerate(bullets):
            a = ease((t - 0.6 - i * 0.35) / 0.4)
            p.setPen(Qt.NoPen)
            c = QColor(96, 165, 250)
            c.setAlphaF(a)
            p.setBrush(c)
            p.drawEllipse(QPointF(110, y + 22), 6, 6)
            text(p, QRect(135 - int(16 * (1 - a)), y, 580, 120), b, 30, "#e2e8f0", alpha=a)
            p.setFont(V.font(30))
            y += p.fontMetrics().boundingRect(QRect(0, 0, 580, 400), Qt.TextWordWrap, b).height() + 26
        chrome(p, now)
        p.end()
        return img

    def card_frame(title, t, now, sub=None, small=None):
        img, p = new_frame()
        a = ease(t / 0.8)
        if not icon.isNull():
            p.setOpacity(a)
            s = 170
            p.drawImage(QRect(V.W // 2 - s // 2, 230 - int(20 * (1 - a)), s, s), icon)
            p.setOpacity(1)
        text(p, QRect(0, 430, V.W, 120), title, 92, "white", True, Qt.AlignHCenter | Qt.AlignTop, alpha=a)
        if sub:
            text(p, QRect(0, 570, V.W, 70), sub, 42, "#cbd5e1", False, Qt.AlignHCenter | Qt.AlignTop, alpha=ease((t - 0.6) / 0.8))
        if small:
            text(p, QRect(0, 670, V.W, 60), small, 30, "#60a5fa", False, Qt.AlignHCenter | Qt.AlignTop, alpha=ease((t - 1.2) / 0.8))
        chrome(p, now)
        p.end()
        return img

    def overview_frame(t, now):
        img, p = new_frame()
        a = ease(t / 0.6)
        text(p, QRect(0, 190, V.W, 100), "主要功能", 72, "white", True, Qt.AlignHCenter | Qt.AlignTop, alpha=a)
        cols, w, h, gap = 4, 410, 150, 36
        x0 = (V.W - (cols * w + (cols - 1) * gap)) // 2
        for i, f in enumerate(FEATURES):
            ai = ease((t - 0.8 - i * 0.45) / 0.5)
            x = x0 + (i % cols) * (w + gap)
            y = 360 + (i // cols) * (h + gap) + int(24 * (1 - ai))
            r = QRectF(x, y, w, h)
            p.setPen(Qt.NoPen)
            c = QColor(30, 58, 138)
            c.setAlphaF(0.55 * ai)
            p.setBrush(c)
            p.drawRoundedRect(r, 20, 20)
            text(p, QRect(x + 34, y + 22, 100, 50), "%02d" % (i + 1), 30, "#60a5fa", True, alpha=ai)
            text(p, QRect(x + 34, y + 68, w - 60, 60), f, 42, "white", True, alpha=ai)
        chrome(p, now)
        p.end()
        return img

    prev = {"img": None}

    def play(render, speech, least=4.0):
        start = pipe.t
        d = voice.say(start + 0.35, speech)
        dur = max(least, d + 1.0)
        for i in range(round(dur * V.FPS)):
            t = i / V.FPS
            img = render(t, dur, start + t)
            if prev["img"] is not None and t < 0.4:
                mix = QImage(prev["img"])
                p = QPainter(mix)
                p.setOpacity(ease(t / 0.4))
                p.drawImage(0, 0, img)
                p.end()
                img = mix
            pipe.write(img)
        prev["img"] = img

    play(lambda t, d, n: card_frame("脱敏与还原", t, n, "资料脱敏交给 AI，AI 的回答一键还原", "PDF　·　Word　·　Excel　　全程离线"), HOOK)
    play(lambda t, d, n: overview_frame(t, n), OVERVIEW)
    for shot_name, num, title, bullets, speech, focus in SCENES:
        shot = QImage(str(STILLS / (shot_name + ".png")))
        shot.setDevicePixelRatio(1.0)
        play(lambda t, d, n, s=shot, a=(num, title, bullets, focus): scene_frame(s, a[0], a[1], a[2], a[3], t, d, n), speech)
    play(lambda t, d, n: card_frame("全程离线　·　原件只读", t, n, "开源免费（Apache-2.0）　·　支持 Windows 和 macOS", "涉密项目请勿使用本工具"), END)
    play(lambda t, d, n: card_frame("脱敏与还原", t, n, "放心把资料交给 AI"), CLOSE, least=3.5)
    pipe.close()
    voice.save(OUT / "voice_promo.json")
    V.mux(OUT / "promo_silent.mp4", voice.lines, OUT / "脱敏与还原-功能介绍.mp4")
    print("ok", round(pipe.t, 1), "s")


if __name__ == "__main__":
    main()
