"""方式选择用的小部件：下拉框、浮层底板、示例数据。"""
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QComboBox, QFrame, QVBoxLayout

from chameleon.i18n import kind, tr

from . import theme
from .widgets import label

# 示例均为虚构
SAMPLE = {"公司": "杭州启岳智能装备股份有限公司", "人员": "周明远", "地址": "杭州市滨江区江南大道100号", "金额": "52,631.27",
          "电话": "13800001234", "证件": "330100199001011234", "账号": "6222000011112222", "编号": "HT20250012",
          "邮箱": "zhou@example.com", "项目": "云帆项目"}


def group_name(g):
    return tr("、").join(kind(k) for k in g)


class Choice(QComboBox):
    """下拉框右侧画个箭头：界面样式去掉了系统自带的，单看像输入框。"""
    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(theme.c("text2")), 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        x, y = self.width() - 15, self.height() / 2 - 2
        p.drawPolyline([QPointF(x - 4, y), QPointF(x, y + 4), QPointF(x + 4, y)])
        p.end()


class _Popover(QFrame):
    def __init__(self, title, parent, width):
        super().__init__(parent, objectName="popover")
        self.setWindowFlags(Qt.Popup | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setFixedWidth(width)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(16, 14, 16, 14)
        self.lay.setSpacing(10)
        self.lay.addWidget(label(title, "h3"))

    def popup(self, at):
        self.adjustSize()
        if self.screen():
            r = self.screen().availableGeometry()
            at = QPoint(max(r.left() + 8, min(at.x(), r.right() - self.width() - 8)),
                        max(r.top() + 8, min(at.y(), r.bottom() - self.height() - 8)))
        self.move(at)
        self.show()
