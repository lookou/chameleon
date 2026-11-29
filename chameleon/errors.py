"""把常见的系统错误翻译成用户能照着做的话。只看错误类型和错误码，不带文件内容。"""
import errno
from chameleon.i18n import tr


def friendly(e):
    if isinstance(e, PermissionError):
        return (tr("有文件正被别的程序占用，或没有写入权限。常见原因：“待复核”“可给AI”“已还原”里的文件正在 Excel / WPS 里打开。"
                "关掉这些文件后再试一次。"))
    if isinstance(e, FileNotFoundError):
        return tr("找不到文件或文件夹，可能已被移动、改名或删除。请检查原件位置，然后点“重新扫描”。")
    if isinstance(e, OSError) and e.errno == errno.ENOSPC:
        return tr("磁盘空间不够了。清理一些空间后再试一次。")
    if isinstance(e, OSError) and e.errno in (errno.ENAMETOOLONG,):
        return tr("文件路径太长。请把原件所在文件夹放到更浅的位置（例如 D:\\审计）后再试。")
    if isinstance(e, OSError):
        return tr("读写文件时出错（%s）。请确认磁盘可用、文件没有被占用后再试一次。") % type(e).__name__
    if isinstance(e, MemoryError):
        return tr("内存不够。请先关闭其他程序，或把文件分成几个项目处理。")
    return tr("程序出错（%s）。请再试一次；如果反复出现，把“审计脱敏/日志/错误日志.txt”发给维护人员（里面不含文件内容）。") % type(e).__name__
