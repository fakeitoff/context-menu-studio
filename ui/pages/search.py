"""全局搜索页：跨 Win11 新式上下文菜单 / 经典上下文菜单 / Shell 扩展处理器统一检索。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QSizePolicy,
    QStackedWidget,
)

from qfluentwidgets import (
    CaptionLabel,
    ComboBox,
    FluentIcon as FIF,
    SearchLineEdit,
    TransparentToolButton,
)

from cms import classic, handlers, modern
from cms.search import (
    KIND_LABELS,
    KIND_ORDER,
    KIND_TIPS,
    SearchResult,
    build_results,
    count_kinds,
    search_results,
)
from ui.pages.base import BasePage
from ui.widgets import EmptyState, FlexTableWidget, SwitchCell, make_item, setup_table

KIND_FILTER = {0: None, 1: "modern", 2: "classic", 3: "handler"}


class GlobalSearchPage(BasePage):
    page_key = "search"

    def __init__(self, signals=None, settings=None, parent=None) -> None:
        super().__init__(
            "全局搜索",
            "不用先分辨它在 Win11 新式还是经典菜单：输入右键菜单中看到的文字、应用名、命令、DLL 或 CLSID，"
            "一次搜索三层并直接开关。随时按 Ctrl+F 聚焦搜索框。",
            signals,
            settings,
            parent,
        )
        self.all_results: list[SearchResult] = []
        self.filtered: list[SearchResult] = []
        self._populating = False

        # 工具栏：搜索框 + 来源筛选 + 作用域 + 刷新
        toolbar = QHBoxLayout()
        toolbar.setSpacing(10)
        self.search = SearchLineEdit(self)
        self.search.setPlaceholderText("搜索菜单文字 / 应用名 / 命令 / DLL / CLSID，例如 ChatGPT、打开项目、WorkBuddy、7-Zip…")
        self.search.setMinimumWidth(190)
        self.search.setMaximumWidth(520)
        self.search.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.search.setClearButtonEnabled(True)
        toolbar.addWidget(self.search, 1)

        self.type_combo = ComboBox(self)
        self.type_combo.addItems(["全部来源", "Win11 新式", "经典菜单", "Shell 扩展"])
        self.type_combo.setFixedWidth(122)
        toolbar.addWidget(self.type_combo)

        self.scope_combo = ComboBox(self)
        self.scope_combo.addItems(["作用域：当前用户", "作用域：所有用户（需管理员）"])
        self.scope_combo.setFixedWidth(196)
        toolbar.addWidget(self.scope_combo)

        self.refresh_btn = TransparentToolButton(FIF.SYNC, self)
        self.refresh_btn.setToolTip("重新扫描三层上下文菜单")
        toolbar.addWidget(self.refresh_btn)
        toolbar.addStretch(1)
        self.root_layout.addLayout(toolbar)

        self.hint_label = CaptionLabel(
            "来源说明：Win11 新式 = 右键直接显示的圆角菜单；经典菜单 = 右键「显示更多选项」/ Shift+F10；"
            "Shell 扩展 = 由 shellex 扩展提供的菜单项。",
            self,
        )
        self.hint_label.setWordWrap(True)
        self.root_layout.addWidget(self.hint_label)

        self.count_label = CaptionLabel("正在扫描…", self)
        self.count_label.setWordWrap(True)
        self.root_layout.addWidget(self.count_label)

        # 结果表格 + 空状态
        self.stack = QStackedWidget(self)
        self.table = FlexTableWidget(self.stack)
        setup_table(
            self.table,
            ["启用", "来源层级", "名称 / 菜单项", "出现位置", "说明 / 标识"],
            [58, 126, 230, 180, 210],
            [58, 112, 130, 110, 120],
        )
        self.empty = EmptyState(
            "输入关键词开始全局搜索：可搜索菜单项文字、应用名、命令、DLL、CLSID。\n"
            "例如：ChatGPT、打开项目、WorkBuddy、打开 Git、7-Zip。",
            self.stack,
        )
        self.stack.addWidget(self.table)
        self.stack.addWidget(self.empty)
        self.root_layout.addWidget(self.stack, 1)

        self.detail_label = CaptionLabel(
            "选择一条结果查看它属于哪一层、注册位置与打开方式。", self
        )
        self.detail_label.setWordWrap(True)
        self.detail_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.root_layout.addWidget(self.detail_label)

        self.search.textChanged.connect(self._apply_filter)
        self.type_combo.currentIndexChanged.connect(self._apply_filter)
        self.refresh_btn.clicked.connect(self._manual_refresh)
        self.table.itemSelectionChanged.connect(self._on_selection)

        scope = self.settings.get("scope", "user")
        self._populating = True
        self.scope_combo.setCurrentIndex(1 if scope == "machine" else 0)
        self._populating = False
        self.scope_combo.currentIndexChanged.connect(self._on_scope_changed)

    # ---------- 聚焦 ----------
    def focus_search(self) -> None:
        self.search.setFocus()
        self.search.selectAll()

    # ---------- 数据 ----------
    def refresh(self) -> None:
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            modern_entries = modern.scan_modern()
            verbs = classic.scan_verbs()
            handler_entries = handlers.scan_handlers()
        finally:
            QApplication.restoreOverrideCursor()
        self.all_results = build_results(modern_entries, verbs, handler_entries)
        self._apply_filter()

    def _manual_refresh(self) -> None:
        if self.signals is not None:
            self.signals.data_changed.emit()
        else:
            self.refresh()

    def _on_scope_changed(self, index: int) -> None:
        if self._populating:
            return
        self.settings.set("scope", "machine" if index == 1 else "user")

    def _write_scope(self) -> str:
        return "machine" if self.scope_combo.currentIndex() == 1 else "user"

    # ---------- 过滤与展示 ----------
    def _count_text(self, results: list[SearchResult], prefix: str) -> str:
        counts = count_kinds(results)
        return (
            f"{prefix} {len(results)} 项："
            + " · ".join(f"{KIND_LABELS[k]} {counts[k]}" for k in KIND_ORDER)
        )

    def _apply_filter(self) -> None:
        query = self.search.text().strip()
        kind = KIND_FILTER.get(self.type_combo.currentIndex())
        pool = [r for r in self.all_results if kind is None or r.kind == kind]

        if not query:
            self.filtered = []
            self.count_label.setText(self._count_text(pool, "共可搜索"))
            self.stack.setCurrentWidget(self.empty)
            self.empty.set_text(
                "输入关键词开始全局搜索：可搜索菜单项文字、应用名、命令、DLL、CLSID。\n"
                "例如：ChatGPT、打开项目、WorkBuddy、打开 Git、7-Zip（按 Ctrl+F 可随时聚焦这里）。"
            )
            self.detail_label.setText("选择一条结果查看它属于哪一层、注册位置与打开方式。")
            return

        self.filtered = search_results(self.all_results, query, kind)
        self.count_label.setText(self._count_text(self.filtered, "命中"))
        self._populate()

    def _populate(self) -> None:
        self._populating = True
        try:
            self.table.setRowCount(0)
            self.table.setRowCount(len(self.filtered))
            self.table.doItemsLayout()
            for row, res in enumerate(self.filtered):
                cell = SwitchCell(res.enabled, self.table)
                cell.toggled.connect(
                    lambda checked, item=res, c=cell: self._on_toggle(item, checked, c)
                )
                self.table.setCellWidget(row, 0, cell)
                self.table.setItem(
                    row, 1, make_item(res.kind_label, KIND_TIPS.get(res.kind, res.kind_label))
                )
                self.table.setItem(row, 2, make_item(res.title, res.detail))
                self.table.setItem(row, 3, make_item(res.where, res.where))
                self.table.setItem(row, 4, make_item(res.info, res.detail))

            self.schedule_table_relayout()
            self.stack.setCurrentWidget(self.table if self.filtered else self.empty)
            if not self.filtered:
                query = self.search.text().strip()
                self.empty.set_text(
                    f"没有找到与「{query}」匹配的项。\n"
                    "可尝试更短的关键词、应用名或功能词；Win11 新式菜单的显示文字由应用运行时生成，"
                    "搜不到原文时可改用应用名 / 动词标识（如 ChatGPT、OpenProject）搜索。"
                )
            self.detail_label.setText(
                "选择一条结果查看它属于哪一层、注册位置与打开方式。"
                if self.filtered
                else " "
            )
        finally:
            self._populating = False

    def _on_selection(self) -> None:
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        if not rows:
            return
        row = rows[0].row()
        if not (0 <= row < len(self.filtered)):
            return
        res = self.filtered[row]
        self.detail_label.setText(res.detail)

    # ---------- 开关 ----------
    def _on_toggle(self, res: SearchResult, checked: bool, cell: SwitchCell) -> None:
        scope = self._write_scope()
        try:
            if res.kind == "modern":
                op = modern.set_modern_enabled(res.entry, checked, scope)
                action = "启用" if checked else "屏蔽"
            elif res.kind == "classic":
                op = classic.set_verb_enabled(res.entry, checked)
                action = "启用" if checked else "禁用"
            else:
                op = handlers.set_handler_enabled(res.entry, checked, scope)
                action = "启用" if checked else "屏蔽"
        except PermissionError:
            cell.set_checked_silent(not checked)
            self.notify_error(
                "权限不足",
                "修改「所有用户」作用域或系统级（HKLM）经典菜单需要管理员权限。"
                "请在总览或设置页点击「以管理员身份重启」后再试。",
            )
            return
        except Exception as exc:  # noqa: BLE001
            cell.set_checked_silent(not checked)
            self.notify_error("操作失败", str(exc))
            return

        if op is None:
            self.notify_info("状态未变化", f"「{res.title}」无需修改。")
        else:
            self.notify_success(
                f"已{action}",
                f"「{res.title}」已{action}，已记录原值；重启资源管理器后生效。",
            )
        if self.signals is not None:
            self.signals.data_changed.emit()
        else:
            self.refresh()
