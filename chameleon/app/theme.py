"""设计令牌与样式。所有颜色、间距、圆角、字号只在这里定义。"""
import sys
from string import Template

from PySide6.QtGui import QColor, QFont, QPalette

LIGHT = dict(
    bg="#f4f5f7", surface="#ffffff", surface2="#f8f9fb", hover="#f1f3f6", border="#e3e6eb", border2="#cfd4dc",
    text="#111827", text2="#4b5563", text3="#9ca3af",
    primary="#3056d3", primary_hover="#2647b8", primary_soft="#eef2ff", primary_text="#2541a8", on_primary="#ffffff",
    success="#12a150", success_soft="#ecfdf3", success_text="#05603a",
    warning="#f59e0b", warning_soft="#fffaeb", warning_text="#93370d",
    danger="#e5484d", danger_soft="#fef3f2", danger_text="#b42318",
    selection="#dbe4ff", rail="#ffffff", shadow="#e9ecf1",
)
DARK = dict(
    bg="#0f1115", surface="#171a21", surface2="#1c2029", hover="#232834", border="#2a303c", border2="#3a4150",
    text="#e7e9ee", text2="#a9b0bd", text3="#6b7280",
    primary="#5b7cfa", primary_hover="#6d8bff", primary_soft="#1e2747", primary_text="#a8baff", on_primary="#ffffff",
    success="#32c26e", success_soft="#11291c", success_text="#7ee2a8",
    warning="#f5b544", warning_soft="#2d2412", warning_text="#f8cf7f",
    danger="#f2555a", danger_soft="#2f1617", danger_text="#ff9b9e",
    selection="#2b3a6b", rail="#13161c", shadow="#0b0d11",
)
# 占位符高亮：同一类型在原文和结果两侧颜色相同
ENTITY = {
    "light": {"公司": "#d6e4ff", "单位": "#d6e4ff", "人员": "#ffe1cc", "金额": "#d3f5df", "地址": "#eadcfb",
              "账号": "#fff0b3", "证件": "#fff0b3", "电话": "#fff0b3", "邮箱": "#fff0b3", "编号": "#fde2ef", "其他": "#ececec"},
    "dark": {"公司": "#24376b", "单位": "#24376b", "人员": "#5a3418", "金额": "#1b4d31", "地址": "#3f2a5e",
             "账号": "#4d4012", "证件": "#4d4012", "电话": "#4d4012", "邮箱": "#4d4012", "编号": "#552540", "其他": "#33363d"},
}

mode = "light"


def c(name):
    return (DARK if mode == "dark" else LIGHT)[name]


def entity(kind):
    m = ENTITY[mode]
    return m.get(kind, m["其他"])


def font_family():
    if sys.platform == "darwin":
        return "PingFang SC"
    if sys.platform.startswith("win"):
        return "Microsoft YaHei UI"
    return "Noto Sans CJK SC"


QSS = Template("""
* { font-family: "$font"; }
QMainWindow, QDialog, QWidget#page { background: $bg; }
QWidget { font-size: 14px; color: $text; }
QLabel { background: transparent; }
QToolTip { background: $text; color: $surface; border: none; padding: 6px 8px; border-radius: 6px; }

/* 版式 */
QLabel#h1 { font-size: 24px; font-weight: bold; }
QLabel#h2 { font-size: 16px; font-weight: bold; }
QLabel#h3 { font-size: 14px; font-weight: bold; }
QLabel#muted, QLabel#info { color: $text2; }
QLabel#guide { background: $primary_soft; color: $primary_text; border-radius: 8px; padding: 8px 12px; font-size: 14px; font-weight: bold; }
QLabel#faint { color: $text3; font-size: 12px; }
QLabel#paneTitle { color: $text2; font-size: 12px; font-weight: bold; padding: 2px 2px 4px 2px; }
QLabel#error { color: $danger_text; }
QLabel#count { color: $text3; font-size: 12px; }

/* 容器 */
QFrame#card { background: $surface; border: 1px solid $border; border-radius: 12px; }
QFrame#topbar { background: $surface; border-bottom: 1px solid $border; }
QFrame#rail { background: $rail; border-right: 1px solid $border; }
QFrame#segment { background: $surface2; border: 1px solid $border; border-radius: 10px; }
QFrame#divider { background: $border; max-height: 1px; min-height: 1px; border: none; }
QFrame#projectCard { background: $surface; border: 1px solid $border; border-radius: 12px; }
QFrame#projectCard:hover { border-color: $border2; }
QFrame#toast { background: $text; border-radius: 10px; }
QFrame#toast QLabel { color: $surface; }
QFrame#toast QPushButton { background: transparent; border: none; color: $primary_soft; font-weight: bold; padding: 4px 8px; }

/* 提示条 */
QFrame#banner_info { background: $primary_soft; border: 1px solid $primary_soft; border-radius: 10px; }
QFrame#banner_warning { background: $warning_soft; border: 1px solid $warning; border-radius: 10px; }
QFrame#banner_danger { background: $danger_soft; border: 1px solid $danger; border-radius: 10px; }
QFrame#banner_success { background: $success_soft; border: 1px solid $success; border-radius: 10px; }
QFrame#banner_info QLabel { color: $primary_text; }
QFrame#banner_warning QLabel { color: $warning_text; }
QFrame#banner_danger QLabel { color: $danger_text; }
QFrame#banner_success QLabel { color: $success_text; }
QLabel#note, QLabel#warnbox { background: $warning_soft; color: $warning_text; border: 1px solid $warning; border-radius: 8px; padding: 8px 12px; }
QLabel#okbox { background: $success_soft; color: $success_text; border: 1px solid $success; border-radius: 8px; padding: 8px 12px; }
QLabel#stepno { background: $primary_soft; color: $primary_text; border-radius: 14px; font-weight: bold; font-size: 14px; }
QLabel#banner { background: $danger; color: white; font-size: 15px; font-weight: bold; padding: 12px 16px; border-radius: 10px; }

/* 标签 */
QLabel[tone] { border-radius: 9px; padding: 2px 9px; font-size: 12px; }
QLabel[tone="success"] { background: $success_soft; color: $success_text; }
QLabel[tone="warning"] { background: $warning_soft; color: $warning_text; }
QLabel[tone="danger"] { background: $danger_soft; color: $danger_text; }
QLabel[tone="info"] { background: $primary_soft; color: $primary_text; }
QLabel[tone="neutral"] { background: $hover; color: $text2; }
QLabel#chipOk { background: $success_soft; color: $success_text; border-radius: 9px; padding: 2px 9px; font-size: 12px; }
QLabel#chipBlue { background: $primary_soft; color: $primary_text; border-radius: 9px; padding: 2px 9px; font-size: 12px; }

/* 拖放区 */
QLabel#drop, QLabel#bigdrop { border: 1.5px dashed $border2; border-radius: 12px; background: $surface2; color: $text2; padding: 14px; }
QLabel#bigdrop { padding: 30px; font-size: 15px; }
QLabel#drop:hover, QLabel#bigdrop:hover { border-color: $primary; color: $primary_text; }
QLabel#drop[hot="true"], QLabel#bigdrop[hot="true"] { border-color: $primary; background: $primary_soft; color: $primary_text; }

/* 输入 */
QPlainTextEdit, QListWidget, QLineEdit, QComboBox, QTableView, QTableWidget {
    background: $surface; border: 1px solid $border; border-radius: 8px; padding: 6px;
    selection-background-color: $selection; selection-color: $text; }
QLineEdit { padding: 7px 10px; }
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus { border: 1px solid $primary; }
QLineEdit#search { border-radius: 9px; padding-left: 10px; background: $surface; }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox QAbstractItemView { background: $surface; border: 1px solid $border; selection-background-color: $selection; }
QHeaderView::section { background: $surface2; color: $text2; border: none; border-right: 1px solid $border; border-bottom: 1px solid $border; padding: 4px 6px; }
QTableView { gridline-color: $border; alternate-background-color: $surface2; }
QTableWidget QComboBox { border: none; background: transparent; padding: 2px 6px; }
QTableCornerButton::section { background: $surface2; border: none; }

/* 列表 */
QListWidget#files { border: none; padding: 0; background: transparent; }
QListWidget#files::item { padding: 8px 10px; border-radius: 8px; margin: 1px 0; }
QListWidget#files::item:hover { background: $hover; }
QListWidget#files::item:selected { background: $selection; }
QListWidget::indicator { width: 16px; height: 16px; border: 1.5px solid $border2; border-radius: 4px; background: $surface; margin-right: 6px; }
QListWidget::indicator:checked { background: $primary; border-color: $primary; image: url($check); }
QListWidget#projects { border: none; background: transparent; padding: 0; }
QListWidget#projects::item, QListWidget#projects::item:selected, QListWidget#projects::item:hover { background: transparent; border: none; }

/* 按钮 */
QPushButton { background: $surface; color: $text; border: 1px solid $border2; border-radius: 8px; padding: 7px 14px; }
QPushButton:hover { background: $hover; }
QPushButton:pressed { background: $border; }
QPushButton:disabled { color: $text3; background: $surface2; border-color: $border; }
QPushButton#primary { background: $primary; color: $on_primary; border: 1px solid $primary; font-weight: bold; padding: 8px 18px; }
QPushButton#primary:hover { background: $primary_hover; border-color: $primary_hover; }
QPushButton#primary:disabled { background: $primary_soft; color: $text3; border-color: $primary_soft; }
QPushButton#danger { background: $surface; color: $danger_text; border: 1px solid $danger; }
QPushButton#danger:hover { background: $danger_soft; }
QPushButton#ghost { background: transparent; border: 1px solid transparent; color: $primary_text; padding: 6px 10px; }
QPushButton#ghost:hover { background: $primary_soft; }
QPushButton#ghost:disabled { color: $text3; }
QPushButton#ghost[active="true"] { background: $primary_soft; border: 1px solid $border2; }
QListWidget#groups { border: none; background: transparent; padding: 0; }
QListWidget#groups::item { padding: 7px 8px; border-radius: 8px; margin: 1px 0; }
QListWidget#groups::item:hover { background: $hover; }
QListWidget#groups::item:selected { background: $selection; color: $text; }
QPushButton#step { background: transparent; border: none; border-radius: 8px; padding: 7px 16px; color: $text2; font-weight: bold; }
QPushButton#step:hover { background: $hover; color: $text; }
QPushButton#step:checked { background: $primary; color: $on_primary; }
QPushButton#seg { background: transparent; border: none; border-radius: 7px; padding: 5px 4px; color: $text2; font-size: 12px; }
QPushButton#seg:hover { color: $text; }
QPushButton#seg:checked { background: $surface; color: $text; font-weight: bold; border: 1px solid $border; }
QPushButton#hint { background: $primary; color: $on_primary; border: none; border-radius: 11px; padding: 4px 10px; font-size: 12px; font-weight: bold; }
QPushButton#hint:hover { background: $primary_hover; }
QToolButton#nav { background: transparent; border: 1px solid $border2; border-radius: 8px; padding: 6px; }
QToolButton#nav:hover { background: $hover; }
QToolButton#nav:disabled { border-color: $border; }
QFrame#popover { background: $surface; border: 1px solid $border2; border-radius: 12px; }
QTreeWidget#inspector { border: none; background: transparent; outline: 0; }
QTreeWidget#inspector::item { padding: 3px 2px; }
QTreeWidget#inspector::item:hover { background: $hover; }
QTreeWidget#inspector::item:selected { background: $selection; color: $text; }
QToolButton#rail { background: transparent; border: none; border-radius: 10px; padding: 8px 2px; color: $text2; font-size: 12px; min-width: 60px; }
QToolButton#rail:hover { background: $hover; color: $text; }
QToolButton#rail:checked { background: $primary_soft; color: $primary_text; font-weight: bold; }

/* 其他 */
QCheckBox { spacing: 8px; color: $text; }
QProgressBar { border: none; background: $border; border-radius: 3px; max-height: 6px; min-height: 6px; }
QProgressBar::chunk { background: $success; border-radius: 3px; }
QProgressBar#busy::chunk { background: $primary; }
QSplitter::handle { background: transparent; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: $border2; border-radius: 4px; min-height: 30px; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: $border2; border-radius: 4px; min-width: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QMenu { background: $surface; border: 1px solid $border; border-radius: 8px; padding: 4px; }
QMenu::item { padding: 6px 18px; border-radius: 6px; }
QMenu::item:selected { background: $selection; color: $text; }
QTabBar::tab { padding: 8px 18px; }
""")


def check_image():
    """列表勾选框里的对勾。QSS 只能引用文件，写一个白色对勾 SVG 到临时目录。"""
    import tempfile
    from pathlib import Path
    f = Path(tempfile.gettempdir()) / "tuomin_check.svg"
    if not f.exists():
        from . import icons
        f.write_text(icons.svg("check", "#ffffff", 3), encoding="utf-8")
    return f.as_posix()


SCALES = {"normal": 1.0, "large": 1.2}       # 字号：标准 / 大
scale = 1.0


def qss(m=None):
    tokens = dict(DARK if (m or mode) == "dark" else LIGHT)
    tokens["font"] = font_family()
    tokens["check"] = check_image()
    out = QSS.substitute(tokens)
    if scale != 1.0:
        import re
        out = re.sub(r"font-size: (\d+)px", lambda m: "font-size: %dpx" % round(int(m.group(1)) * scale), out)
    return out


def resolve(pref):
    """pref: light / dark / system"""
    if pref in ("light", "dark"):
        return pref
    try:
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtCore import Qt
        return "dark" if QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark else "light"
    except Exception:
        return "light"


def apply(app, pref="light", size=None):
    """pref：light / dark / system；size：normal / large（None 表示不改）。"""
    global mode, scale
    mode = resolve(pref)
    if size is not None:
        scale = SCALES.get(size, 1.0)
    app.setStyle("Fusion")
    pal = QPalette()
    for role, key in ((QPalette.Window, "bg"), (QPalette.Base, "surface"), (QPalette.AlternateBase, "surface2"),
                      (QPalette.Text, "text"), (QPalette.WindowText, "text"), (QPalette.Button, "surface"),
                      (QPalette.ButtonText, "text"), (QPalette.Highlight, "selection"), (QPalette.HighlightedText, "text"),
                      (QPalette.PlaceholderText, "text3"), (QPalette.ToolTipBase, "text"), (QPalette.ToolTipText, "surface")):
        pal.setColor(role, QColor(c(key)))
    app.setPalette(pal)
    f = QFont(font_family())
    f.setPixelSize(round(14 * scale))
    app.setFont(f)
    app.setStyleSheet(qss())
