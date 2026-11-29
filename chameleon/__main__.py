"""程序入口。

    python -m chameleon                          打开界面
    python -m chameleon --selftest [结果文件]     安装包自检（虚构数据、临时文件夹）
    python -m chameleon new|run|release|restore|survey …   命令行（见 README.zh-CN.md）

界面代码在 chameleon/app/，用到时才导入，避免多进程脱敏的子进程重复加载 Qt。
"""
import multiprocessing
import os
import sys
from chameleon.i18n import tr


def crash_log():
    """打包后的程序没有控制台：未处理的错误写进“审计脱敏/日志/错误日志.txt”，只记程序位置，不记文件内容。"""
    import datetime
    import traceback

    def hook(kind, value, tb):
        try:
            from chameleon import tuomin as T
            d = T.base() / "日志"
            d.mkdir(parents=True, exist_ok=True)
            frames = "".join(traceback.format_tb(tb))
            with open(d / "错误日志.txt", "a", encoding="utf-8") as f:
                f.write("%s  %s\n%s\n" % (datetime.datetime.now().isoformat(timespec="seconds"), kind.__name__, frames))
        except Exception:
            pass
        sys.__excepthook__(kind, value, tb)
        try:                      # 界面里的操作出错：告诉用户怎么办，而不是什么都不发生
            from PySide6.QtWidgets import QApplication, QMessageBox
            from chameleon import errors
            if QApplication.instance() and issubclass(kind, Exception):
                QMessageBox.warning(QApplication.activeWindow(), tr("没有完成"), errors.friendly(value))
        except Exception:
            pass
    sys.excepthook = hook


CLI = ("new", "run", "release", "restore", "survey")


def main():
    multiprocessing.freeze_support()
    if "--selftest" in sys.argv:
        from chameleon import selftest
        i = sys.argv.index("--selftest")
        out = sys.argv[i + 1] if len(sys.argv) > i + 1 else None
        code = selftest.run(out)
        sys.stdout and sys.stdout.flush()
        os._exit(code)
    if len(sys.argv) > 1 and sys.argv[1] in CLI:
        from chameleon import tuomin
        return tuomin.main()
    crash_log()
    from chameleon import i18n
    i18n.startup()                  # 先定语言，再导入界面（界面文字在导入时就取好）
    from chameleon.app.shell import main as gui
    gui()


if __name__ == "__main__":
    main()
