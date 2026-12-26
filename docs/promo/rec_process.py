"""录“使用流程”视频：真正的软件窗口（离屏渲染），按用户的操作顺序走一遍，带鼠标、字幕和普通话配音。
全部虚构数据；临时数据文件夹；内存钥匙串。不碰 ~/审计脱敏、系统钥匙串。"""
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "build" / "promo"
OUT = WORK / "video"
STILLS = OUT / "stills"
SCALE = 1.4
WIN = (1280, 680)                       # 逻辑尺寸；×1.4 = 1792×952
WX, WY = 64, 14                         # 窗口在画面里的位置；下面留给字幕


def main():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    os.environ["QT_SCALE_FACTOR"] = str(SCALE)
    os.environ["TUOMIN_HOME"] = tempfile.mkdtemp(prefix="video-home-")
    os.environ["TUOMIN_LANG"] = "zh"
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(HERE))
    import keyring
    from keyring.backend import KeyringBackend

    class Memory(KeyringBackend):
        priority = 1
        store = {}

        def get_password(self, s, u):
            return self.store.get((s, u))

        def set_password(self, s, u, p):
            self.store[(s, u)] = p

        def delete_password(self, s, u):
            self.store.pop((s, u), None)
    keyring.set_keyring(Memory())

    from PySide6.QtCore import QPoint, QPointF, QRect, Qt
    from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPixmap
    from PySide6.QtWidgets import QAbstractButton, QAbstractItemView, QApplication, QLabel, QMessageBox, QWidget
    from PySide6.QtTest import QTest
    import vidlib as V

    app = QApplication(sys.argv)
    from chameleon import sample
    from chameleon.app import dialogs, shell, theme
    theme.apply(app, "light", "normal")
    who = "小王"
    dialogs.me = shell.me = lambda: who                     # 视频里不出现这台电脑的登录名
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
    QMessageBox.warning = staticmethod(lambda *a, **k: print("warning:", a[1:3]))
    QMessageBox.information = staticmethod(lambda *a, **k: None)

    if OUT.exists():
        shutil.rmtree(OUT)
    STILLS.mkdir(parents=True)
    pipe = V.Pipe(OUT / "process_silent.mp4")
    voice = V.Voice(OUT / "voice_process")

    h = shell.Home()
    h.setMinimumSize(0, 0)
    h.resize(*WIN)
    h.show()

    # ---- 鼠标、拖动的文件 ----
    class Cursor(QWidget):
        def __init__(self, parent):
            super().__init__(parent)
            self.setAttribute(Qt.WA_TransparentForMouseEvents)
            self.resize(60, 60)
            self.ring = 0

        def paintEvent(self, e):
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            if self.ring:
                c = QColor(37, 99, 235, max(0, 150 - self.ring * 14))
                p.setPen(QPen(c, 3))
                r = 6 + self.ring * 2.2
                p.drawEllipse(QPointF(12, 12), r, r)
            path = QPainterPath()
            pts = [(12, 12), (12, 34), (17.5, 28.5), (21.5, 37), (25.5, 35.2), (21.5, 27), (29, 27)]
            path.moveTo(*pts[0])
            for x, y in pts[1:]:
                path.lineTo(x, y)
            path.closeSubpath()
            p.setPen(QPen(QColor("white"), 2))
            p.setBrush(QColor(17, 24, 39))
            p.drawPath(path)

    cur = Cursor(h)
    cur.move(900, 500)
    chip = QLabel(h)
    chip.setStyleSheet("background: white; color: #111827; border: 1px solid #94a3b8; border-radius: 8px;"
                       "padding: 6px 12px; font-size: 14px;")
    chip.setAttribute(Qt.WA_TransparentForMouseEvents)
    chip.hide()

    caption = {"text": "", "tag": ""}

    def compose():
        QApplication.processEvents()
        win = h.grab().toImage().scaled(int(WIN[0] * SCALE), int(WIN[1] * SCALE), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        win.setDevicePixelRatio(1.0)
        img = QImage(V.W, V.H, QImage.Format_RGB888)
        img.fill(QColor(15, 23, 42))
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        p.drawImage(WX, WY, win)
        y0 = WY + win.height()
        if caption["tag"]:
            p.setFont(V.font(26, True))
            p.setPen(QColor(147, 197, 253))
            p.drawText(QRect(WX, y0, 300, V.H - y0), Qt.AlignVCenter | Qt.AlignLeft, caption["tag"])
        p.setFont(V.font(36))
        p.setPen(QColor("white"))
        p.drawText(QRect(WX + 200, y0, V.W - 2 * WX - 400, V.H - y0), Qt.AlignCenter | Qt.TextWordWrap, caption["text"])
        p.setFont(V.font(20))
        p.setPen(QColor(100, 116, 139))
        p.drawText(QRect(V.W - WX - 220, y0, 220, V.H - y0), Qt.AlignVCenter | Qt.AlignRight, "脱敏与还原 · 虚构数据")
        p.end()
        return img

    def frame(times=1):
        pipe.write(compose(), times)

    state = {"due": 0.0}

    def wait():
        if pipe.t < state["due"]:
            frame(max(1, round((state["due"] - pipe.t) * V.FPS)))

    def say(text, speech=None, tag=None, extra=0.5):
        """换字幕并开始配音；下一句开始前会等这句说完。"""
        wait()
        caption["text"] = text
        if tag is not None:
            caption["tag"] = tag
        pretty()
        dur = voice.say(pipe.t + 0.15, speech or text)
        state["due"] = pipe.t + 0.15 + dur + extra
        frame()

    def still(name):
        QApplication.processEvents()
        h.grab().save(str(STILLS / (name + ".png")))

    def center(w):
        return w.mapTo(h, w.rect().center())

    def move_to(pt, secs=0.6, carry=None):
        a = cur.pos() + QPoint(12, 12)
        n = max(2, round(secs * V.FPS))
        for i in range(1, n + 1):
            t = i / n
            t = t * t * (3 - 2 * t)
            x = a.x() + (pt.x() - a.x()) * t
            y = a.y() + (pt.y() - a.y()) * t
            cur.move(int(x) - 12, int(y) - 12)
            cur.raise_()
            if carry:
                chip.move(int(x) + 14, int(y) + 10)
                chip.raise_()
            frame()

    def click(w, action=None, secs=0.6):
        move_to(center(w), secs)
        for k in range(1, 6):
            cur.ring = k
            cur.update()
            frame()
        cur.ring = 0
        cur.update()
        (action or w.click)()
        QApplication.processEvents()
        cur.raise_()
        frame()

    def drag(text, target, action):
        chip.setText(text)
        chip.adjustSize()
        cur.move(h.width() - 60, h.height() // 2)
        chip.move(cur.x() + 26, cur.y() + 22)
        chip.show()
        frame(4)
        move_to(center(target), 1.0, carry=True)
        chip.hide()
        action()
        QApplication.processEvents()
        cur.raise_()
        frame()

    def btn(root, text):
        for b in root.findChildren(QAbstractButton):
            if text in b.text() and b.isVisible():
                return b
        raise LookupError(text)

    def settle(w):
        quiet = 0
        while quiet < 6:
            QTest.qWait(150)
            frame()
            quiet = 0 if (w.worker or w.pending) else quiet + 1

    home_dir = os.environ["TUOMIN_HOME"]

    def pretty():
        for lb in h.findChildren(QLabel):
            t = lb.text()
            if src_parent and src_parent in t:
                lb.setText(t.replace("/private" + src_parent, src_parent).replace(src_parent, "~/文档/2025年报"))
            elif home_dir in t:
                lb.setText(t.replace("/private" + home_dir, home_dir).replace(home_dir, "~/审计脱敏"))
            elif "/var/folders/" in t or "/tmp" in t:
                lb.setText(re.sub(r"/[^\s，。]*?(?=/2025年报资料|$)", "~/文档/2025年报", t, count=1))

    # ---- 片头 ----
    def card(title, sub, secs):
        img = QImage(V.W, V.H, QImage.Format_RGB888)
        img.fill(QColor(15, 23, 42))
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        icon = QImage(str(ROOT / "chameleon/app/assets/app.png"))
        if not icon.isNull():
            p.drawImage(QRect(V.W // 2 - 80, 300, 160, 160), icon)
        p.setPen(QColor("white"))
        p.setFont(V.font(84, True))
        p.drawText(QRect(0, 500, V.W, 130), Qt.AlignCenter, title)
        p.setPen(QColor(148, 163, 184))
        p.setFont(V.font(38))
        p.drawText(QRect(0, 640, V.W, 80), Qt.AlignCenter, sub)
        p.end()
        pipe.write(img, round(secs * V.FPS))

    # 原件：示例里的虚构文件
    p0, _ = sample.make()
    tmp = Path(tempfile.mkdtemp(prefix="video-src-"))
    src = tmp / "2025年报资料"
    shutil.copytree(p0.root / "原件", src)
    shutil.rmtree(p0.root)
    src_parent = str(tmp)
    h.refresh()

    start = pipe.t
    d = voice.say(start + 0.3, "脱敏与还原，使用流程演示。")
    card("脱敏与还原", "使用流程演示　·　打开文件夹 → 复核 → 交给 AI → 还原", max(4.0, d + 1.2))

    # 1 首页
    say("第一次打开：没有对话框，首页就是“三步上手”", "第一次打开软件，没有任何对话框，首页就是三步上手，不用填任何东西。", tag="开始")
    still("01_home")
    wait()
    say("点“打开文件夹…”，或者把放原件的文件夹直接拖进来", "点打开文件夹，选放原件的文件夹，或者直接把文件夹拖进窗口。")
    move_to(center(h.new_btn), 0.8)
    frame(6)
    drag("文件夹　2025年报资料", h.pages, lambda: h.open_source(src))
    w = h.win
    cur.setParent(h)
    pretty()
    say("马上进入项目：文件夹名就是项目名。文件列出来了，但还没读取内容",
        "马上进入项目，文件夹的名字就是项目名。文件已经列出来，但还没有读取内容。", tag="① 打开")
    still("02_start")
    say("被审计单位可以不填。确认不含涉密文件，开始脱敏",
        "被审计单位可以先不填。确认没有涉密文件，点开始脱敏。")
    click(w.startcard.go_btn)
    settle(w)

    names = [f.name for f in w.files]
    first = names.index("审计业务约定书.pdf")
    w.list.setCurrentRow(first)
    say("公司、人名、金额、电话、邮箱、地址都换成编号：左边原件，右边是给 AI 的样子",
        "处理完了。公司名、人名、金额、电话、邮箱、地址，都换成了编号。左边是原件，右边是交给 AI 的样子。", tag="② 复核")
    frame(2)
    still("03_review")
    tree = w.inspector.tree
    say("右边“会遮住的内容”：整个项目一起生效，按类型勾，也能单个勾",
        "右边是会遮住的内容，整个项目一起生效。可以按类型整组勾选，也可以一个一个勾。", tag="② 复核")
    move_to(center(tree.tree), 0.7)
    frame(6)
    still("03b_tree")
    firm = next((t for t, n in w.v.by_token.items() if t.startswith("【公司") and "会计师事务所" in n), None)
    if firm and firm in tree.items:
        it = tree.items[firm]
        r = tree.tree.visualItemRect(it)
        move_to(tree.tree.viewport().mapTo(h, r.center()), 0.6)
        say("不用遮的，去掉勾：比如会计师事务所自己的名字",
            "不需要遮的，去掉勾就行，比如会计师事务所自己的名字。")
        it.setCheckState(0, Qt.Unchecked)
        tree.flush()
        settle(w)
        w.list.setCurrentRow(first)
        frame(4)
        still("03c_untick")
    say("每一类还能选遮法：编号、部分遮住、约数、隐藏，或者不遮",
        "每一类还能选遮法：换成编号、部分遮住、改成约数、整个隐藏，或者不遮。比如金额改成约数，AI 能看出量级，看不到准确数字。")
    tree.kind_method.emit("金额", "approx")
    settle(w)
    w.list.setCurrentRow(first)
    if "金额" in tree.tops:
        tree.tree.scrollToItem(tree.tops["金额"], QAbstractItemView.PositionAtTop)
        move_to(tree.tree.viewport().mapTo(h, tree.tree.visualItemRect(tree.tops["金额"]).center()), 0.6)
    frame(6)
    still("03d_methods")
    tree.kind_method.emit("金额", "token")          # 演示完改回编号：后面还原要算金额
    settle(w)
    w.list.setCurrentRow(first)
    say("只看 AI 版、只看原文、左右对照，还能放大缩小",
        "可以只看 AI 版、只看原文，或者左右对照，还能放大缩小，看得更清楚。")
    click(w.side_btns["mask"], secs=0.5)
    frame(4)
    w.zoom_step(1)
    frame(6)
    still("03e_ai_only")
    w.set_zoom(1.0)
    click(w.side_btns["both"], secs=0.5)
    frame(2)
    if w.b_entity.isVisible():
        say("没填被审计单位？软件把文件里找到的公司名列出来，点一下就行",
            "没有填被审计单位，软件会把文件里找到的公司名列出来，点一下就行。")
        still("04_entity_banner")
    say("看一眼没问题，点右下角“放行”", "看一眼没有问题，点右下角的放行。")
    click(w.ok_btn)
    if w.gate.isVisible():
        say("第一次放行时，只在页面里问还差的东西", "第一次放行的时候，软件只在页面里问还差的东西，只问这一次。")
        still("05_gate")
        if w.gate.need_entity:
            target = next((b for b in w.gate.findChildren(QAbstractButton) if b.text() == sample.FULL), None)
            if target:
                click(target)
            say("点一个找到的公司名，就是被审计单位", "点一下文件里找到的公司名，就是被审计单位。")
        say("还原时怎么开锁？默认“不设密码”，什么都不用记",
            "还原时怎么开锁？默认不设密码，什么都不用记，只能在这台电脑上还原。要换电脑还原，就设一个密码。")
        click(w.gate.ok)
        settle(w)
        say("记下被审计单位后重新处理一遍，漏掉的简称会被找出来",
            "记下被审计单位以后，软件重新处理一遍，漏掉的简称会被找出来。")

    def handle(i):
        for s in list(w.results[w.files[i]].get("suspects") or []):
            if s in sample.FULL and any(k == "公司" for k, _, _ in w.p.own_terms()):
                w.save_term("公司", s, ("公司", sample.FULL))
            else:
                w.ignore_suspect(s)
            settle(w)
            w.list.setCurrentRow(i)

    shown_sus = shown_xlsx = False
    for i in range(len(names)):
        w.list.setCurrentRow(i)
        frame(2)
        for _ in range(4):
            if w.state(w.files[i]) != "wait":
                break
            if w.results[w.files[i]].get("suspects") and not shown_sus:
                say("“可能漏掉”的词会标出来：是简称就“加为简称”，不是就点“不是”",
                    "可能漏掉的地方会标出来。是简称，就点加为简称；不是，就点不是。")
                still("06_suspect")
                move_to(center(w.inspector), 0.6)
                frame(8)
                shown_sus = True
            if names[i].endswith(".xlsx") and not shown_xlsx:
                say("Excel 也一样：表格里的公司名、金额换成编号，公式保留",
                    "Excel 表格也一样，公司名和金额换成编号，公式保留。")
                still("07_excel")
                shown_xlsx = True
            handle(i)
            click(w.ok_btn, secs=0.4)
            if w.gate.isVisible():
                click(w.gate.ok)
            settle(w)
    say("4 份文件全部复核放行", "四份文件全部复核放行。")

    # 交给 AI
    click(w.step_btns[1])
    w.check_all(True)
    say("第二步，交给 AI：中间就是 AI 会收到的全部内容，和复制出去的一模一样",
        "第二步，交给 AI。中间显示的，就是 AI 会收到的全部内容，和复制出去的一模一样，只有编号。", tag="③ 交给 AI")
    move_to(center(w.give_preview), 0.6)
    frame(6)
    still("08_give")
    say("右边是给 AI 的说明，可以改；要计算的金额，让 AI 写成算式",
        "右边是附给 AI 的说明，可以自己改。它会告诉 AI：需要计算的金额写成算式，交给软件在本机计算。")
    move_to(center(w.prompt), 0.6)
    frame(4)
    say("点右下角“复制，去粘贴给 AI”", "点右下角的复制，去粘贴给 AI。")
    click(w.copyall_btn)

    # 还原
    import re as _re
    toks = sorted(t for t in w.v.by_token if t != firm and (not t.startswith("【金额") or _re.search(r"\d", w.v.by_token[t])))

    def tok(kind, n=0):
        xs = [t for t in toks if t.startswith("【" + kind)]
        return xs[min(n, len(xs) - 1)] if xs else "【%s0001】" % kind
    answer = ("审阅意见：\n"
              "1. %s 2025 年主要客户为 %s，客户集中度较高。\n"
              "2. 两笔金额合计：{{= %s + %s }}，建议向 %s 确认构成。\n"
              % (tok("公司"), tok("公司", 2), tok("金额"), tok("金额", 1), tok("人员")))
    click(w.step_btns[2])
    say("第三步，把 AI 的回答粘贴回来", "第三步，把 AI 的回答粘贴回来。", tag="④ 还原")
    QApplication.clipboard().setText(answer)
    click(w.paste_btn)
    frame()
    say("编号换回真实名称；算式里的金额在本机算好", "左边是 AI 的回答，右边编号已经换回真实名称，算式里的金额也在本机算好了。")
    still("09_restore_text")
    rt = w.rtree
    say("右边勾选还原哪些：去掉勾的，保持编号", "右边可以选还原哪些。去掉勾的，保持编号不还原，方便把结果给别人看。")
    keep = next((t for t in rt.items if t.startswith("【人员")), None)
    if keep:
        r = rt.tree.visualItemRect(rt.items[keep])
        move_to(rt.tree.viewport().mapTo(h, r.center()), 0.6)
        rt.items[keep].setCheckState(0, Qt.Unchecked)
        rt.flush()
        QTest.qWait(100)
        frame(8)
        still("09b_rtree")
        rt.items[keep].setCheckState(0, Qt.Checked)
        rt.flush()
        QTest.qWait(100)
        frame(2)

    from openpyxl import Workbook
    from chameleon import words
    ai_dir = Path(tempfile.mkdtemp(prefix="video-ai-"))
    wb = Workbook()
    ws = wb.active
    ws.title = "应收测试"
    ws.append(["客户", "联系人", "账面金额", "函证金额", "差异"])
    ws.append([tok("公司"), tok("人员"), tok("金额"), tok("金额", 1), "=C2-D2"])
    ws.append([tok("公司", 2), tok("人员", 1), tok("金额", 1), tok("金额", 1), "=C3-D3"])
    ws.append(["合计", "", "=C2+C3", "=D2+D3", "=C4-D4"])
    xlsx = ai_dir / "AI生成_应收函证底稿.xlsx"
    wb.save(xlsx)
    docx = ai_dir / "AI生成_审计报告初稿.docx"
    words.write_docx(docx, ["致 %s 管理层：" % tok("公司"),
                            "我们审计了 %s 2025 年度财务报表。审计费用 %s，与约定一致。" % (tok("公司"), tok("金额", 1)),
                            "两笔金额合计 {{= %s + %s }}。" % (tok("金额"), tok("金额", 1)),
                            "联系人：%s" % tok("人员")])
    say("AI 生成的 Excel 底稿，拖进来就能还原", "AI 生成的 Excel 底稿，拖进来就能还原。")
    drag("AI生成_应收函证底稿.xlsx", w.rdrop,
         lambda: w.restore_files([str(xlsx)]))
    say("名称和金额换回原文，=C2-D2 这样的公式照样能算", "名称和金额换回原文，表格里的公式照样能算。")
    still("10_restore_xlsx")
    say("Word 报告也一样，结果都存进这个项目的“已还原”文件夹", "Word 报告也一样。还原结果都存进这个项目的已还原文件夹，AI 给的原文件不改。")
    drag("AI生成_审计报告初稿.docx", w.rdrop,
         lambda: w.restore_files([str(docx)]))
    still("11_restore_docx")

    # 记录
    click(w.trace_btn)
    say("记录与追溯：谁、什么时候放行了哪份文件，都有记录和文件指纹",
        "记录与追溯。谁在什么时候放行了哪份文件，都有记录和文件指纹。记的是电脑登录名，不用填名字。", tag="留痕")
    still("12_records")

    # 回到首页、再打开
    click(btn(w, "项目"))
    QTest.qWait(200)
    h.refresh()
    say("回到首页：项目就是刚才的文件夹", "回到首页，项目就是刚才那个文件夹。", tag="再次打开")
    still("13_home_project")
    drag("文件夹　2025年报资料", h.pages, lambda: h.open_source(src))
    say("再打开同一个文件夹：回到同一个项目，点一下就打开", "再打开同一个文件夹，会回到同一个项目。没设密码，点一下就打开。")
    still("14_unlock")
    if h.unlock:
        click(btn(h.unlock, "打开"), action=h.unlock.go)
    frame(10)
    if h.win:
        click(btn(h.win, "项目"))
    h.go(1)
    h.rail.select(1)
    say("内置央企、军工、银行、监管机构词库，也能导入自己的客户名单",
        "软件内置央企、军工集团、银行和监管机构词库，也可以导入自己的客户名单。", tag="词库")
    still("15_library")
    wait()

    d = voice.say(pipe.t + 0.3, "全程离线，原件只读。涉密项目不能使用本工具。")
    card("全程离线　·　原件只读", "涉密项目不能使用本工具　·　所有画面均为虚构数据", max(4.5, d + 1.5))
    pipe.close()
    voice.save(OUT / "voice_process.json")
    V.mux(OUT / "process_silent.mp4", voice.lines, OUT / "脱敏与还原-使用流程.mp4")
    print("ok", round(pipe.t, 1), "s", OUT / "脱敏与还原-使用流程.mp4")
    h.close()


if __name__ == "__main__":
    main()
