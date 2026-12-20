"""通用界面小部件与表格工具。"""
from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QSizePolicy,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from qfluentwidgets import (
    CaptionLabel,
    FluentIcon as FIF,
    IconWidget,
    SimpleCardWidget,
    SwitchButton,
    TableWidget,
    TitleLabel,
    TransparentToolButton,
)


class SwitchCell(QWidget):
    """表格里的开关单元格：打开=启用，关闭=禁用/屏蔽。"""

    toggled = Signal(bool)

    def __init__(self, checked: bool, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        # 表格会把单元格控件左侧内缩 8px，这里用右/下边距抵消：
        # 水平方向对准列中心，垂直方向比几何中心上移 1px（视觉上更居中，不显偏下）
        layout.setContentsMargins(0, 0, 8, 2)
        layout.setAlignment(Qt.AlignCenter)
        self.switch = SwitchButton(self)
        # 去掉 SwitchButton 内部给隐藏文字预留的左侧 2px 边距，让 42px 指示器完整、精确居中
        try:
            self.switch.hBox.setContentsMargins(0, 0, 0, 0)
        except Exception:
            pass
        self.switch.setFixedSize(42, 22)
        self.switch.setOnText("")
        self.switch.setOffText("")
        self.switch.setChecked(bool(checked))
        # 初始状态直接落到最终位置，禁止从“关”滑到“开”的入场动画
        # （否则每次搜索/刷新重建单元格时，开关都会自己动一下）
        self._snap_indicator()
        layout.addWidget(self.switch, 0, Qt.AlignCenter)
        self.switch.checkedChanged.connect(self.toggled.emit)

    def _snap_indicator(self) -> None:
        try:
            indicator = self.switch.indicator
            indicator.slideAni.stop()
            indicator.setSliderX(25 if self.switch.isChecked() else 5)
        except Exception:
            pass

    def set_checked_silent(self, checked: bool) -> None:
        self.switch.blockSignals(True)
        self.switch.setChecked(bool(checked))
        self._snap_indicator()
        self.switch.blockSignals(False)


class MenuCell(QWidget):
    """表格行尾的「更多」按钮单元格。"""

    clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 8, 2)
        layout.setAlignment(Qt.AlignCenter)
        self.button = TransparentToolButton(FIF.MORE, self)
        self.button.setFixedSize(30, 30)
        self.button.setToolTip("更多操作")
        self.button.clicked.connect(self.clicked.emit)
        layout.addWidget(self.button, 0, Qt.AlignCenter)


class EmptyState(QWidget):
    """搜索/筛选无结果时的占位提示。"""

    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 32, 0, 32)
        layout.setSpacing(10)
        layout.addStretch(1)
        self.icon = IconWidget(FIF.SEARCH, self)
        self.icon.setFixedSize(32, 32)
        self.label = CaptionLabel(text, self)
        self.label.setWordWrap(True)
        self.label.setAlignment(Qt.AlignHCenter)
        layout.addWidget(self.icon, 0, Qt.AlignHCenter)
        layout.addWidget(self.label)
        layout.addStretch(1)

    def set_text(self, text: str) -> None:
        self.label.setText(text)


class StatCard(SimpleCardWidget):
    """总览页的统计卡片。"""

    def __init__(self, caption: str, unit: str = "项", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._unit = unit
        self.setMinimumHeight(118)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 14)
        layout.setSpacing(2)
        self.caption_label = CaptionLabel(caption, self)
        self.value_label = TitleLabel("—", self)
        self.sub_label = CaptionLabel("", self)
        layout.addWidget(self.caption_label)
        layout.addWidget(self.value_label)
        layout.addWidget(self.sub_label)
        layout.addStretch(1)

    def set_value(self, value: object, sub: str = "") -> None:
        self.value_label.setText(f"{value} {self._unit}".strip())
        self.sub_label.setText(sub)


def _distribute_widths(total: int, ratios: list[float], mins: list[int]) -> list[int]:
    """按比例把 total 像素分给各列，同时保证每列不小于 mins。返回整数宽度列表。"""
    n = len(ratios)
    if n == 0:
        return []
    total = max(int(total), sum(mins))
    cur = [0.0] * n
    free = list(range(n))
    remaining = float(total)
    while free:
        weight_sum = sum(max(0.0, ratios[i]) for i in free)
        over: list[int] = []
        for i in free:
            share = remaining * (
                max(0.0, ratios[i]) / weight_sum if weight_sum > 0 else 1.0 / len(free)
            )
            cur[i] = share
            if share <= mins[i] + 1e-9:
                over.append(i)
        if not over:
            break
        for i in over:
            cur[i] = float(mins[i])
            remaining -= mins[i]
            free.remove(i)

    widths = [max(mins[i], int(cur[i])) for i in range(n)]
    diff = total - sum(widths)
    if diff > 0:
        order = sorted(range(n), key=lambda i: cur[i] - int(cur[i]), reverse=True)
        for k in range(diff):
            widths[order[k % n]] += 1
    elif diff < 0:
        while diff < 0:
            candidates = [i for i in range(n) if widths[i] > mins[i]]
            if not candidates:
                break
            widest = max(candidates, key=lambda j: widths[j])
            widths[widest] -= 1
            diff += 1
    return widths


class FlexTableWidget(TableWidget):
    """所有列都可拖动调整宽度的表格；窗口缩放时按当前比例自适应填满。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._base_widths: list[int] = []
        self._mins: list[int] = []
        self._allocation: list[int] = []
        self._last_viewport_width = 0
        self._user_touched = False
        self._applying = False
        self._adjusting = False
        self._pending_fit = False

        header = self.horizontalHeader()
        header.setStretchLastSection(False)
        header.setMinimumSectionSize(40)
        header.setSectionResizeMode(QHeaderView.Interactive)
        header.sectionResized.connect(self._on_section_resized)
        self.viewport().installEventFilter(self)

    def set_base_widths(self, widths: list[int], mins: list[int] | None = None) -> None:
        count = len(widths)
        self._mins = [
            max(40, int((mins or widths)[i])) for i in range(count)
        ]
        self._base_widths = [max(self._mins[i], int(widths[i])) for i in range(count)]
        self._allocation = list(self._base_widths)
        self._last_viewport_width = 0
        self._user_touched = False
        self._apply_widths(self._base_widths)

    def _apply_widths(self, widths: list[int]) -> None:
        self._applying = True
        try:
            for i, width in enumerate(widths):
                if i < self.columnCount():
                    self.setColumnWidth(i, max(self._mins[i], int(width)))
        finally:
            self._applying = False
        self._allocation = [self.columnWidth(i) for i in range(self.columnCount())]

    def _on_section_resized(self, index: int, old: int, new: int) -> None:
        if self._applying:
            return
        # 用户拖动列边界：记住当前各列宽度，后续窗口缩放按这个比例分配
        self._user_touched = True
        if len(self._base_widths) == self.columnCount():
            self._allocation = [self.columnWidth(i) for i in range(self.columnCount())]

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if obj is self.viewport() and event.type() == QEvent.Resize:
            if not self._pending_fit and len(self._base_widths) == self.columnCount():
                self._pending_fit = True
                QTimer.singleShot(0, self._fit_to_viewport)
        return super().eventFilter(obj, event)

    def _fit_to_viewport(self) -> None:
        self._pending_fit = False
        if self._adjusting or not self._base_widths:
            return
        if len(self._base_widths) != self.columnCount():
            return
        vw = self.viewport().width()
        if vw <= 0 or vw == self._last_viewport_width:
            return
        prev = self._last_viewport_width
        # 用户刚手动调过列宽时，搜索导致滚动条出现/消失（≤24px 的视口变化）不改变用户设定
        if self._user_touched and prev > 0 and abs(vw - prev) <= 24:
            return
        ratios = self._allocation if (self._user_touched and prev > 0) else self._base_widths
        self._adjusting = True
        try:
            self._apply_widths(_distribute_widths(vw, ratios, self._mins))
            self._last_viewport_width = vw
        finally:
            self._adjusting = False


def setup_table(
    table: TableWidget,
    headers: list[str],
    specs: list,
    min_widths: list[int] | None = None,
) -> None:
    """统一配置表格列头。

    FlexTableWidget：specs 为各列基准宽度（数字），所有列均为 Interactive 可拖动，
    窗口缩放时按比例重新分配；min_widths 为各列最小宽度。
    普通 TableWidget：兼容旧的 int / "stretch" / "content" 语义。
    """
    table.setColumnCount(len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(50)
    table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    table.setSelectionBehavior(QAbstractItemView.SelectRows)
    table.setSelectionMode(QAbstractItemView.ExtendedSelection)
    table.setAlternatingRowColors(True)
    try:
        from qfluentwidgets import isDarkTheme
        from PySide6.QtGui import QPalette, QColor
        pal = table.palette()
        if isDarkTheme():
            pal.setColor(QPalette.ColorRole.Base, QColor("#1f1f1f"))
            pal.setColor(QPalette.ColorRole.AlternateBase, QColor("#2b2b2b"))
        else:
            pal.setColor(QPalette.ColorRole.Base, QColor("#ffffff"))
            pal.setColor(QPalette.ColorRole.AlternateBase, QColor("#f5f5f5"))
        table.setPalette(pal)
    except Exception:
        pass
    table.setWordWrap(False)
    table.setTextElideMode(Qt.ElideRight)
    table.setShowGrid(False)
    table.setBorderVisible(True)
    table.setBorderRadius(8)

    header = table.horizontalHeader()
    header.setFixedHeight(42)
    header.setHighlightSections(False)
    header.setStretchLastSection(False)
    header.setSectionsClickable(True)

    if isinstance(table, FlexTableWidget):
        base: list[int] = []
        for spec in specs:
            if spec == "stretch":
                base.append(180)
            elif spec == "content":
                base.append(130)
            else:
                base.append(int(spec))
        header.setSectionResizeMode(QHeaderView.Interactive)
        table.set_base_widths(base, min_widths)
        return

    for index, spec in enumerate(specs):
        if spec == "stretch":
            header.setSectionResizeMode(index, QHeaderView.Stretch)
        elif spec == "content":
            header.setSectionResizeMode(index, QHeaderView.ResizeToContents)
        else:
            header.setSectionResizeMode(index, QHeaderView.Interactive)
            table.setColumnWidth(index, int(spec))


def make_item(text: str, tooltip: str | None = None, center: bool = False) -> QTableWidgetItem:
    item = QTableWidgetItem(text)
    if tooltip:
        item.setToolTip(tooltip)
    if center:
        item.setTextAlignment(Qt.AlignCenter)
    return item


def clear_layout(layout) -> None:
    """清空布局里的所有子项（递归删除部件）。"""
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.setParent(None)
            widget.deleteLater()
        else:
            child = item.layout()
            if child is not None:
                clear_layout(child)
