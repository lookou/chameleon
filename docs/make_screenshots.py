"""Regenerate the screenshots used in the user guides (docs/guide.*.md) from the fictional sample project.

    python docs/make_screenshots.py            # both languages
    python docs/make_screenshots.py en         # one language

Runs off-screen in a temporary folder: it never touches your real data folder, keychain or settings.
All names, amounts and files in the pictures are fictional (chameleon/sample.py).
"""
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "images"
SIZE = (1280, 800)


def shoot(lang):
    from PySide6.QtWidgets import QApplication
    from PySide6.QtTest import QTest
    app = QApplication.instance() or QApplication([])
    from chameleon import i18n
    i18n.set_language(lang)
    from chameleon import engine as E, sample
    from chameleon.app import dialogs, project, shell, theme
    from chameleon.i18n import tr
    theme.apply(app, "light", "normal")
    out = OUT / lang
    out.mkdir(parents=True, exist_ok=True)
    who = "小王" if lang == "zh" else "Alex"
    dialogs.me = shell.me = lambda: who            # 截图里不出现这台电脑的登录名
    pretty = "~/审计/2025年报/示例项目" if lang == "zh" else "~/Audit/2025/sample-project"

    home = os.environ["TUOMIN_HOME"]
    nice = "~/审计脱敏" if lang == "zh" else "~/AuditMasking"

    def settle(w):
        """等后台处理真正结束（加词后会稍等一下才开始重新处理）。"""
        quiet = 0
        while quiet < 10:
            QTest.qWait(50)
            quiet = 0 if (w.worker or w.pending) else quiet + 1

    def save(w, name):
        from PySide6.QtWidgets import QLabel
        from chameleon.app.widgets import Toast
        QTest.qWait(120)
        for t in w.findChildren(Toast):              # 截图里不要提示气泡
            t.hide()
        for lb in w.findChildren(QLabel):            # 临时文件夹路径换成好看的
            t = lb.text()
            if home in t:
                lb.setText(t.replace(home, nice))
            elif "/var/folders/" in t or "/tmp" in t:          # 已被省略号截短的路径
                head = t[:t.index("/")] if not t.startswith("/") else ""
                tail = [x for x in t.split("/")[-2:] if not x.startswith("tmp")]
                lb.setText(head + "/".join([nice] + tail))
        w.grab().save(str(out / ("%s.png" % name)))

    # 0 第一次打开：三步上手（没有对话框）
    h0 = shell.Home()
    h0.resize(*SIZE)
    h0.show()
    save(h0, "00-get-started")
    h0.close()

    # 1 首页（有示例项目）
    p, pw = sample.make()
    h = shell.Home()
    h.resize(*SIZE)
    h.show()
    h.refresh()
    save(h, "01-home")

    # 2 打开文件夹：直接进项目，开始卡片（文件夹名就是项目名）
    src = Path(tempfile.mkdtemp()) / ("2025年报资料" if lang == "zh" else "2025-annual-report")
    shutil.copytree(p.root / "原件", src)
    h.open_source(src)
    s = h.win
    s.where.setText(tr("原件：%s") % pretty)
    s.startcard.toggle_entity()
    s.startcard.entity.full.setText(sample.FULL)
    s.startcard.entity.alias.setText("启岳智能")
    save(s, "02-start")

    # 2b 第一次放行：页内问密码（默认不设）
    s.startcard.go()
    settle(s)
    first = [f.name for f in s.files].index("审计业务约定书.pdf")
    s.list.setCurrentRow(first)
    for x in list(s.results[s.files[first]].get("suspects") or []):
        s.ignore_suspect(x)
    s.release_current()
    QTest.qWait(80)
    save(s, "05b-first-release")
    s.gate.hide()
    s.close()

    # 3 复核：有“可能漏掉”
    w = project.Window(p, pw, who, E.Vault.load(p.vault, pw))
    w.resize(*SIZE)
    w.show()
    w.where.setText(tr("原件：%s") % pretty)
    w.add(sorted(str(f) for f in (p.root / "原件").iterdir()))
    settle(w)
    names = [w.files[i].name for i in range(len(w.files))]
    w.list.setCurrentRow(names.index("管理层说明.pdf"))
    save(w, "03-review-suspect")

    # 4 加为简称（浮层）
    w.open_term("启岳")
    QTest.qWait(80)
    save(w.popover, "04-add-term")
    w.popover.close()
    w.save_term("公司", "启岳", ("公司", sample.FULL))
    settle(w)

    # 5 复核：没有问题，放行
    w.list.setCurrentRow(names.index("审计业务约定书.pdf"))
    save(w, "05-review-ready")
    w.list.setCurrentRow(names.index("销售明细.xlsx"))
    save(w, "06-review-excel")
    for i in range(len(names)):
        w.list.setCurrentRow(i)
        QTest.qWait(30)
        for s in list(w.results[w.files[i]].get("suspects") or []):
            if s in sample.FULL:                 # 真的是简称：加为简称
                w.save_term("公司", s, ("公司", sample.FULL))
            else:                                # 误报（如“销售 机械臂”里的“机械”）：点“不是”
                w.ignore_suspect(s)
            settle(w)
            w.list.setCurrentRow(i)
        w.release_current()
        settle(w)

    # 7 交给 AI
    w.tabs.setCurrentIndex(1)
    w.fill_give()
    w.check_all(True)
    save(w, "07-give-to-ai")
    w.copy_all()
    QTest.qWait(100)

    # 8 还原
    toks = sorted(w.v.by_token)
    pick = lambda kind, n=0: [t for t in toks if t.startswith("【" + kind)][n]  # noqa: E731
    if lang == "zh":
        answer = ("审阅意见：\n1. %s 2025 年营业收入增长 18.6%%，主要客户 %s 占比 23.4%%，客户集中度较高。\n"
                  "2. 建议向 %s 确认 %s 的构成，并检查与 %s 的交易是否为关联交易。\n"
                  % (pick("公司"), pick("公司", 2), pick("人员"), pick("金额"), "【公司0099】"))
    else:
        answer = ("Review notes:\n1. %s grew revenue 18.6%% in 2025; the main customer %s is 23.4%% of sales.\n"
                  "2. Ask %s to confirm what %s consists of, and check whether trades with %s are related-party.\n"
                  % (pick("公司"), pick("公司", 2), pick("人员"), pick("金额"), "【公司0099】"))
    w.tabs.setCurrentIndex(2)
    QApplication.clipboard().setText(answer)
    w.paste_answer()                          # 粘贴回答：左右对照，右边是还原后
    QTest.qWait(150)
    save(w, "08-restore")

    # 9 记录与追溯
    w.tabs.setCurrentIndex(3)
    save(w, "09-records")
    w.close()

    # 10 设置
    h.pages.setCurrentIndex(2)
    save(h, "10-settings")
    h.close()


def main():
    langs = sys.argv[1:] or ["zh", "en"]
    if len(langs) > 1:                       # 界面文字在导入时取好：每种语言单独一个进程
        import subprocess
        for lang in langs:
            subprocess.run([sys.executable, __file__, lang], check=True)
        return
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    os.environ["TUOMIN_HOME"] = tempfile.mkdtemp()
    os.environ["TUOMIN_LANG"] = langs[0]
    sys.path.insert(0, str(ROOT))
    import keyring                          # 不碰系统钥匙串：用内存里的假钥匙串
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
    shoot(langs[0])
    print("screenshots:", OUT / langs[0])


if __name__ == "__main__":
    main()
