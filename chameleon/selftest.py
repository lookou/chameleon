"""安装包自检：确认打包后的程序缺不缺组件。全部用虚构数据，在临时文件夹里做，不碰用户的“审计脱敏”文件夹，
不往系统钥匙串写任何东西，不联网。

用法：  脱敏与还原 --selftest [结果文件]
        python -m chameleon --selftest [结果文件]
退出码 0 表示全部通过。打包后的 Windows 程序没有控制台，所以结果另写一份到文件。
"""
import os
import shutil
import sys
import tempfile
import time
import traceback
from pathlib import Path

PW = "selftest-虚构-密码-123"
COMPANY, SHORT, PERSON = "北京虚构澄明精密制造有限公司", "澄明精密", "王测试"
LINES = ["审计报告 2025年度", "被审计单位：" + COMPANY, SHORT + "本年营业收入 1,234,567.89 元",
         "法定代表人：" + PERSON + "  联系电话：13812345678", "本公司重视商业秘密保护"]
SECRETS = ["澄明", PERSON, "1,234,567", "13812345678"]


def make_pdf(path):
    """用 Qt 自己写一份带中文的 PDF（不依赖 reportlab）。"""
    from PySide6.QtGui import QFont, QPageSize, QPainter, QPdfWriter
    w = QPdfWriter(str(path))
    w.setPageSize(QPageSize(QPageSize.A4))
    w.setResolution(72)
    p = QPainter(w)
    f = QFont()
    f.setFamilies(["PingFang SC", "Microsoft YaHei", "SimSun", "Noto Sans CJK SC", "Heiti SC"])
    f.setPointSize(11)
    p.setFont(f)
    for i, s in enumerate(LINES):
        p.drawText(50, 60 + 22 * i, s)
    p.end()


def make_xlsx(path):
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["客户名称", "金额"])
    ws.append([COMPANY, 1234567.89])
    ws.append([SHORT, 88.5])
    wb.save(path)


def run(out=None):
    t0 = time.time()
    tmp = Path(tempfile.mkdtemp(prefix="tuomin-selftest-"))
    os.environ["TUOMIN_HOME"] = str(tmp / "home")      # 设置、词库都在临时文件夹
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    lines, ok = [], True

    def step(name, fn):
        nonlocal ok
        try:
            r = fn()
            lines.append("通过  %s%s" % (name, ("　" + str(r)) if r else ""))
        except BaseException:
            ok = False
            lines.append("失败  %s\n%s" % (name, traceback.format_exc()))

    try:
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication(sys.argv[:1])
        from chameleon.version import VERSION
        lines.append("脱敏与还原 %s 自检　%s　%s" % (VERSION, sys.platform, "已打包" if getattr(sys, "frozen", False) else "源码运行"))

        from chameleon import engine as E
        from chameleon import restore as R
        from chameleon import tuomin as T
        src = tmp / "原件"
        src.mkdir()
        st = {}

        def files():
            make_pdf(src / "报告.pdf")
            make_xlsx(src / "明细.xlsx")
            from chameleon import words
            words.write_docx(src / "说明.docx", [LINES[1], [["客户", "金额"], [SHORT, "88.50"]], LINES[3]])
            r = E.extract(str(src / "报告.pdf"))
            assert r["status"] == "ok", r["reason"]
            return "PDF %d 页 + Excel + Word" % r["n"]
        step("生成虚构文件", files)

        def pipeline():
            p = T.create(tmp / "项目")
            p.set_source(src)
            p.add_term("公司", COMPANY, [SHORT])
            p.add_term("人员", PERSON)
            rs, v = T.run_project(p, PW, p.source_files())     # 三份文件，会用到多进程
            bad = [(r.get("key"), r["status"], r.get("reason")) for r in rs if r["status"] != "ok"]
            assert not bad, bad
            text = "\n".join(r["masked"] for r in rs)
            assert COMPANY in "".join(LINES) and "【公司" in text, "没有替换公司名"
            leak = [s for s in SECRETS if s in text]
            assert not leak, "脱敏结果里还有原文（%d 处）" % len(leak)
            st.update(p=p, v=v, text=text)
            return "%d 份文件，%d 个占位符" % (len(rs), len(v.by_token))
        step("脱敏（PDF、Word、Excel、多进程）", pipeline)

        def vault():
            v2 = E.Vault.load(st["p"].vault, PW)
            assert v2.by_token == st["v"].by_token
            try:
                E.Vault.load(st["p"].vault, "错误密码")
                raise AssertionError("错误密码也能打开")
            except ValueError:
                pass
            return "加密映射表可用密码打开，错误密码打不开"
        step("映射表加密（Argon2id + AES-GCM）", vault)

        def back():
            out, n, unknown = R.restore_text(st["text"], st["p"].root, st["v"])
            assert COMPANY in out and PERSON in out and not unknown, "还原不完整"
            from chameleon import words
            ai = tmp / "AI回答.docx"
            words.write_docx(ai, ["结论：" + st["v"].token("公司", COMPANY, COMPANY)])
            dst, k, bad, _ = R.restore_file(ai, st["p"].root, st["v"])
            assert k == 1 and not bad and COMPANY in R.source_text(dst), "Word 还原不完整"
            cv = E.Vault()
            a = cv.token("金额", "100.50", "100.50")
            assert R.restore_text("{{= %s*2 }}" % a, st["p"].root, cv)[0] == "201.00", "本机计算不对"
            return "还原 %d 处，Word 文件 %d 处" % (n, k)
        step("还原", back)

        def excel_libs():
            import openpyxl  # noqa: F401
            import xlrd  # noqa: F401
            return "openpyxl %s，xlrd %s" % (openpyxl.__version__, xlrd.__version__)
        step("Excel 组件", excel_libs)

        def keychain():
            from chameleon.app import keychain as K
            import keyring
            name = type(keyring.get_keyring()).__module__.rsplit(".", 1)[-1]
            return ("可用（%s）" % name) if K.available() else "不可用：记住密码功能会隐藏（%s）" % name
        step("系统钥匙串（只检查，不写入）", keychain)

        def ocr_addon():
            from chameleon import ocr as O
            k = O.pubkeys()
            assert k, "没有组件签名公钥，装不了组件包"
            if getattr(sys, "frozen", False):           # 正式安装包必须自带、能识别
                return "%s；识别示例图 %d 字（%s）" % (O.status(), O.selftest_bundled(), O.platform_tag())
            return "%s；源码运行，不带组件（%s，接口 %d）" % (O.status(), O.platform_tag(), O.PROTOCOL)
        step("文字识别（中英文，本机）", ocr_addon)

        def ui():
            from chameleon.app import shell as U
            from chameleon.app import theme
            theme.apply(app, "light")
            h = U.Home()
            h.resize(1200, 800)
            h.show()
            app.processEvents()
            img = h.grab()
            assert img.width() > 100
            h.close()
            return "主窗口可以打开"
        step("界面", ui)
    except BaseException:
        ok = False
        lines.append("失败  启动\n" + traceback.format_exc())
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    lines.append(("全部通过" if ok else "有失败项") + "　用时 %.1f 秒" % (time.time() - t0))
    report = "\n".join(lines)
    try:
        print(report)
    except Exception:        # Windows 无控制台时没有 stdout
        pass
    if out:
        Path(out).write_text(report + "\n", encoding="utf-8")
    return 0 if ok else 1
