"""经典上下文菜单管理页：开关、自定义菜单项、调整作用范围、批量操作与行更多菜单。"""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QTreeWidget, QTreeWidgetItem,
    QApplication,
    QHBoxLayout,
    QSizePolicy,
    QStackedWidget,
)

from qfluentwidgets import (
    Action,
    CaptionLabel,
    ComboBox,
    FluentIcon as FIF,
    PushButton,
    RoundMenu,
    SearchLineEdit,
    TransparentToolButton,
)

from cms import classic, custom, journal, scope
from cms.models import ClassicVerbEntry
from ui import actions
from ui.dialogs import CustomItemDialog, EditClassicDialog, ScopeDialog
from ui.pages.base import BasePage
from ui.widgets import (
    EmptyState,
    FlexTableWidget,
    MenuCell,
    SwitchCell,
    make_item,
    setup_table,
)


class ClassicPage(BasePage):
    page_key = "classic"

    def __init__(self, signals=None, settings=None, parent=None) -> None:
        super().__init__(
            "经典上下文菜单",
            "这一页是 Win11 的旧版「经典上下文菜单」项（注册表 shell\\verb）。Win11 默认不会直接显示它们：需要 鼠标右键 →「显示更多选项」，"
            "或按住 Shift 再鼠标右键 / 按 Shift+F10 直接打开经典菜单（如 Git、WorkBuddy、在此处打开命令窗口等都在这一层）。"
            "支持启用/禁用、新增自定义菜单项、调整生效范围与批量操作；禁用写入 LegacyDisable，不删除注册表键。",
            signals,
            settings,
            parent,
        )
        self.entries: list[ClassicVerbEntry] = []
        self.filtered: list[ClassicVerbEntry] = []
        self._populating = False

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        self.search = SearchLineEdit(self)
        self.search.setPlaceholderText("搜索菜单名称、注册表项、命令…")
        self.search.setMinimumWidth(140)
        self.search.setMaximumWidth(320)
        self.search.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.search.setClearButtonEnabled(True)
        toolbar.addWidget(self.search, 1)

        # 位置下拉：显示用短标签（如“所有对象”），筛选仍按完整位置标签
        self._loc_items = ["全部位置"] + [label for label, _ in classic.CLASSIC_LOCATIONS]
        short_loc = {"所有文件系统对象": "所有对象", "文件夹(通用)": "通用文件夹"}
        self.loc_combo = ComboBox(self)
        self.loc_combo.addItems(
            ["全部位置"] + [short_loc.get(label, label) for label, _ in classic.CLASSIC_LOCATIONS]
        )
        self.loc_combo.setFixedWidth(122)
        toolbar.addWidget(self.loc_combo)

        self.state_combo = ComboBox(self)
        self.state_combo.addItems(["全部状态", "仅已启用", "仅已禁用"])
        self.state_combo.setFixedWidth(122)
        toolbar.addWidget(self.state_combo)

        self.add_btn = PushButton(FIF.ADD, "新增", self)
        self.add_btn.setToolTip("新增自定义经典上下文菜单项（出现在「显示更多选项」/ Shift+F10）")
        self.add_btn.setFixedWidth(82)
        toolbar.addWidget(self.add_btn)

        self.view_btn = TransparentToolButton(FIF.TILES, self)
        self.view_btn.setToolTip("切换 列表 / 树状 视图")
        toolbar.addWidget(self.view_btn)

        self.export_btn = PushButton(FIF.SAVE, "导出 .reg", self)
        self.export_btn.setToolTip("将所选经典菜单项导出为 .reg 文件")
        self.export_btn.clicked.connect(self._export_selected_reg)
        toolbar.addWidget(self.export_btn)

        self.refresh_btn = TransparentToolButton(FIF.SYNC, self)
        self.refresh_btn.setToolTip("重新扫描经典上下文菜单项")
        toolbar.addWidget(self.refresh_btn)
        self.root_layout.addLayout(toolbar)

        self._hint_default = "禁用通过写入 LegacyDisable 实现；按 Ctrl / Shift 可多选后批量操作。"
        meta_row = QHBoxLayout()
        meta_row.setSpacing(8)
        self.hint_label = CaptionLabel(self._hint_default, self)
        meta_row.addWidget(self.hint_label, 1)
        self.batch_enable_btn = PushButton(FIF.ACCEPT, "启用所选", self)
        self.batch_disable_btn = PushButton(FIF.CANCEL, "禁用所选", self)
        for btn in (self.batch_enable_btn, self.batch_disable_btn):
            btn.setFixedHeight(28)
            btn.hide()
            meta_row.addWidget(btn, 0, Qt.AlignVCenter)
        self.count_label = CaptionLabel("扫描中…", self)
        meta_row.addWidget(self.count_label, 0, Qt.AlignRight | Qt.AlignVCenter)
        self.root_layout.addLayout(meta_row)

        self.stack = QStackedWidget(self)
        self.table = FlexTableWidget(self.stack)
        setup_table(
            self.table,
            ["启用", "菜单名称", "位置", "来源", "标记", "注册表项", "更多"],
            [58, 250, 112, 102, 150, 180, 52],
            [58, 112, 86, 92, 98, 112, 46],
        )
        self.empty = EmptyState("没有匹配的经典上下文菜单项", self.stack)
        from PySide6.QtWidgets import QTreeWidget, QTreeWidgetItem
        from qfluentwidgets import TreeWidget, isDarkTheme
        self.tree = TreeWidget(self.stack)
        self.tree.setHeaderLabels(["菜单项", "状态"])
        self.tree.setColumnWidth(0, 500)
        self.tree.setColumnWidth(1, 80)
        self.tree.setAlternatingRowColors(False)  # 树用层级底色而非交替行
        self.tree.itemDoubleClicked.connect(self._on_tree_double_click)
        # 层级底色（区分 L0/L1/L2）——用 QPalette 设底色，不用 stylesheet 避免覆盖 Fluent 主题
        from PySide6.QtGui import QPalette, QColor
        pal = self.tree.palette()
        if isDarkTheme():
            lvl_colors = {0: "#2d2d2d", 1: "#272727", 2: "#222222"}
            group_bg = QColor("#3a3a3a")
            pal.setColor(QPalette.ColorRole.Base, QColor("#1f1f1f"))
        else:
            lvl_colors = {0: "#ffffff", 1: "#f0f4f8", 2: "#e8eef4"}
            group_bg = QColor("#dde4ec")
            pal.setColor(QPalette.ColorRole.Base, QColor("#ffffff"))
        self.tree.setPalette(pal)
        self._tree_bg_colors = lvl_colors
        self._tree_group_bg = group_bg
        self.stack.addWidget(self.tree)
        self.stack.addWidget(self.table)
        self.stack.addWidget(self.empty)
        self.root_layout.addWidget(self.stack, 1)
        self._tree_mode = False
        self.view_btn.clicked.connect(self._toggle_view)

        # 表格交替行颜色
        self.table.setAlternatingRowColors(True)

        self.detail_label = CaptionLabel("选择一行查看完整注册表路径、原始名称与执行命令。", self)
        self.detail_label.setWordWrap(True)
        self.detail_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.root_layout.addWidget(self.detail_label)

        self.search.textChanged.connect(self._apply_filter)
        self.loc_combo.currentIndexChanged.connect(self._apply_filter)
        self.state_combo.currentIndexChanged.connect(self._apply_filter)
        self.refresh_btn.clicked.connect(self._manual_refresh)
        self.add_btn.clicked.connect(self._add_custom)
        self.batch_enable_btn.clicked.connect(lambda: self._batch_set(True))
        self.batch_disable_btn.clicked.connect(lambda: self._batch_set(False))
        self.table.itemSelectionChanged.connect(self._on_selection)

    # ---------- 数据 ----------
    def refresh(self) -> None:
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.entries = classic.scan_verbs()
        finally:
            QApplication.restoreOverrideCursor()
        self._apply_filter()

    def _manual_refresh(self) -> None:
        if self.signals is not None:
            self.signals.data_changed.emit()
        else:
            self.refresh()

    def _apply_filter(self) -> None:
        tokens = self.search.text().strip().lower().split()
        loc_index = self.loc_combo.currentIndex()
        loc_target = self._loc_items[loc_index] if loc_index > 0 else None
        state_index = self.state_combo.currentIndex()

        result = []
        for e in self.entries:
            if all(tok in e.search_text for tok in tokens):
                if loc_target is not None and e.location_label != loc_target:
                    continue
                if state_index == 1 and not e.enabled:
                    continue
                if state_index == 2 and e.enabled:
                    continue
                result.append(e)
        self.filtered = result

        total = len(self.entries)
        disabled = sum(1 for e in self.entries if not e.enabled)
        custom_count = sum(1 for e in self.entries if e.is_custom)
        suffix = f" · 自定义 {custom_count} 项" if custom_count else ""
        if len(self.filtered) == total:
            self.count_label.setText(f"共 {total} 项 · 已禁用 {disabled} 项{suffix}")
        else:
            self.count_label.setText(f"显示 {len(self.filtered)} / {total} 项 · 已禁用 {disabled} 项{suffix}")
        self._populate()

    def _populate(self) -> None:
        self._populating = True
        try:
            self.table.setRowCount(0)
            self.table.setRowCount(len(self.filtered))
            # 先按最终行数/行高完成一次布局，后续 setCellWidget 直接落在正确行位置
            self.table.doItemsLayout()
            for row, entry in enumerate(self.filtered):
                cell = SwitchCell(entry.enabled, self.table)
                cell.toggled.connect(
                    lambda checked, ent=entry, c=cell: self._on_toggle(ent, checked, c)
                )
                self.table.setCellWidget(row, 0, cell)

                name_text = ("　└ " if entry.depth > 0 else "") + entry.display_name
                tip_prefix = "自定义菜单项" if entry.is_custom else "注册表项"
                self.table.setItem(
                    row,
                    1,
                    make_item(
                        name_text,
                        f"{tip_prefix}：{entry.verb_key}\n原始名称：{entry.raw_name or '（无）'}\n"
                        f"命令：{entry.command or '（无 command 值）'}",
                    ),
                )
                self.table.setItem(row, 2, make_item(entry.location_label))
                source = (
                    "自定义"
                    if entry.is_custom
                    else ("当前用户" if entry.hive == "user" else "所有用户")
                )
                self.table.setItem(
                    row,
                    3,
                    make_item(source, "自定义菜单项（HKCU，可编辑/删除）" if entry.is_custom else ""),
                )
                self.table.setItem(
                    row,
                    4,
                    make_item(entry.flags_summary, f"Enabled={entry.enabled}  {entry.flags_summary}"),
                )
                short_key = entry.key_path.replace("Software\\Classes\\", "", 1)
                self.table.setItem(row, 5, make_item(short_key, self._full_key(entry)))
                menu_cell = MenuCell(self.table)
                menu_cell.clicked.connect(
                    lambda ent=entry, btn=menu_cell.button: self._show_more_menu(ent, btn)
                )
                self.table.setCellWidget(row, 6, menu_cell)

            # 新建单元格控件后重排（立即 + 下一事件循环各一次）
            self.schedule_table_relayout()
            if self._tree_mode:
                self._build_tree()
                self.stack.setCurrentWidget(self.tree)
            else:
                self.stack.setCurrentWidget(self.table if self.filtered else self.empty)
            if not self.filtered:
                self.empty.set_text(
                    "没有匹配当前筛选条件的经典上下文菜单项"
                    if (self.search.text().strip() or self.loc_combo.currentIndex() > 0 or self.state_combo.currentIndex() > 0)
                    else "没有扫描到任何经典上下文菜单项"
                )
            self._hide_batch_buttons()
            self._reset_detail()
        finally:
            self._populating = False

    @staticmethod
    def _full_key(entry: ClassicVerbEntry) -> str:
        root = "HKEY_CURRENT_USER" if entry.hive == "user" else "HKEY_LOCAL_MACHINE"
        return f"{root}\\{entry.key_path}"

    def _reset_detail(self) -> None:
        self.detail_label.setText(
            "选择一行查看完整注册表路径、原始名称与执行命令；点击行尾「更多」可编辑、调整范围、复制或导出。"
            if self.filtered
            else " "
        )

    def _selected_entries(self) -> list[ClassicVerbEntry]:
        rows = sorted(
            {idx.row() for idx in self.table.selectionModel().selectedRows()}
        ) if self.table.selectionModel() else []
        return [self.filtered[r] for r in rows if 0 <= r < len(self.filtered)]

    def _hide_batch_buttons(self) -> None:
        self.batch_enable_btn.hide()
        self.batch_disable_btn.hide()
        if hasattr(self, "hint_label"):
            self.hint_label.setText(self._hint_default)

    def _on_selection(self) -> None:
        selected = self._selected_entries()
        if not selected:
            self._hide_batch_buttons()
            self._reset_detail()
            return
        if len(selected) > 1:
            self.hint_label.setText(f"已选择 {len(selected)} 项：")
            self.batch_enable_btn.show()
            self.batch_disable_btn.show()
            self.detail_label.setText(
                f"已选择 {len(selected)} 项：点击「启用所选 / 禁用所选」批量操作；只选一行可查看详情。"
            )
            return
        self.batch_enable_btn.hide()
        self.batch_disable_btn.hide()
        self.hint_label.setText(self._hint_default)
        e = selected[0]
        command = e.command if e.command else "（无 command 值，可能由 DropTarget / COM 处理器实现）"
        extra = f" · AppliesTo：{e.applies_to}" if e.applies_to else ""
        tag = "自定义菜单项 · " if e.is_custom else ""
        self.detail_label.setText(
            f"{tag}{self._full_key(e)} · 来源：{'当前用户' if e.hive == 'user' else '所有用户（需管理员）'} · "
            f"原始名称：{e.raw_name or '（无）'} · 状态：{'启用' if e.enabled else '禁用'} · "
            f"命令：{command}{extra}"
        )

    # ---------- 行尾「更多」菜单 ----------
    def _show_more_menu(self, entry: ClassicVerbEntry, button) -> None:
        menu = RoundMenu(parent=self)
        item = custom.item_from_entry(entry)
        if item is not None:
            act = Action(FIF.EDIT, "编辑自定义项…", menu)
            act.triggered.connect(lambda: self._edit_custom(entry))
            menu.addAction(act)
            act = Action(FIF.DELETE, "删除自定义项…", menu)
            act.triggered.connect(lambda: self._delete_custom(entry))
            menu.addAction(act)
            menu.addSeparator()
        elif entry.depth == 0:
            if entry.hive == "user":
                act = Action(FIF.EDIT, "编辑经典菜单项…", menu)
                act.triggered.connect(lambda: self._edit_existing(entry))
                menu.addAction(act)
            act = Action(FIF.SHARE, "调整作用范围…", menu)
            act.triggered.connect(lambda: self._adjust_scope(entry))
            menu.addAction(act)
            menu.addSeparator()

        act = Action(FIF.SETTING, "打开注册表位置", menu)
        act.triggered.connect(lambda: actions.open_reg_key(self, entry.hive, entry.key_path))
        menu.addAction(act)
        act = Action(FIF.COPY, "复制注册表路径", menu)
        act.triggered.connect(lambda: actions.copy_text(self, self._full_key(entry), "注册表路径"))
        menu.addAction(act)
        act = Action(FIF.DOCUMENT, "复制菜单名称", menu)
        act.triggered.connect(lambda: actions.copy_text(self, entry.display_name, "菜单名称"))
        menu.addAction(act)
        act = Action(FIF.COPY, "复制命令", menu)
        act.triggered.connect(
            lambda: actions.copy_text(self, entry.command, "执行命令")
        )
        menu.addAction(act)
        act = Action(FIF.SAVE, "导出注册表项 (.reg)…", menu)
        act.triggered.connect(
            lambda: actions.export_reg(
                self,
                entry.hive,
                entry.key_path,
                f"{entry.location_label}_{entry.verb_key}",
            )
        )
        menu.addAction(act)
        menu.exec(button.mapToGlobal(button.rect().bottomLeft()))

    # ---------- 视图切换 ----------
    def _toggle_view(self) -> None:
        self._tree_mode = not self._tree_mode
        if self._tree_mode:
            self.stack.setCurrentWidget(self.tree)
            self.view_btn.setToolTip("切换到列表视图")
            self._build_tree()
        else:
            self.stack.setCurrentWidget(self.table)
            self.view_btn.setToolTip("切换到树状视图")
            self._populate()

    def _build_tree(self) -> None:
        self.tree.clear()
        from PySide6.QtGui import QColor
        from cms.models import ClassicVerbEntry
        # 按 location 分组
        locations = {}
        for e in self.filtered:
            locations.setdefault(e.location_label, []).append(e)
        for loc_label, entries in sorted(locations.items()):
            loc_item = QTreeWidgetItem([loc_label, f"{len(entries)} 项"])
            loc_item.setFlags(loc_item.flags() | Qt.ItemIsAutoTristate)
            loc_item.setBackground(0, QColor(self._tree_group_bg))
            loc_item.setBackground(1, QColor(self._tree_group_bg))
            added = {}
            for e in entries:
                depth = e.depth
                lvl_bg = QColor(self._tree_bg_colors.get(depth, "#ffffff"))
                if e.depth == 0:
                    it = QTreeWidgetItem([e.display_name, "启用" if e.enabled else "禁用"])
                    it.setData(0, Qt.UserRole, e)
                    it.setBackground(0, lvl_bg)
                    it.setBackground(1, lvl_bg)
                    loc_item.addChild(it)
                    added[e.key_path] = it
                else:
                    parent = added.get(e.parent_key_path)
                    if parent:
                        it = QTreeWidgetItem([("　└ " if e.depth > 0 else "") + e.display_name.split("› ")[-1] if "›" in e.display_name else e.display_name, "启用" if e.enabled else "禁用"])
                        it.setData(0, Qt.UserRole, e)
                        it.setBackground(0, lvl_bg)
                        it.setBackground(1, lvl_bg)
                        parent.addChild(it)
                        added[e.key_path] = it
            self.tree.addTopLevelItem(loc_item)
            loc_item.setExpanded(True)

    def _on_tree_double_click(self, item: QTreeWidgetItem, col: int) -> None:
        entry = item.data(0, Qt.UserRole)
        if entry and entry.is_custom:
            self._edit_custom(entry)
        elif entry and not entry.is_custom and entry.depth == 0:
            self._adjust_scope(entry)

    # ---------- 编辑现有经典菜单项 ----------
    def _edit_existing(self, entry) -> None:
        dlg = EditClassicDialog(self.window(), entry)
        if not dlg.exec() or not dlg.result:
            return
        jrn = journal.Journal()
        res = dlg.result
        from cms import registry as reg_mod
        import winreg
        changes = []
        for value_name, old_val, new_val in [
            ("", entry.raw_name or entry.display_name, res["name"]),
            ("Icon", entry.icon, res["icon"]),
            ("command", entry.command, res["command"]),
        ]:
            if old_val != new_val:
                cur = reg_mod.get_value(entry.hive, entry.key_path, value_name)
                changes.append(journal.make_change(entry.hive, entry.key_path, value_name, True, new_val, winreg.REG_SZ, reg=reg_mod))
        # Extended / HasLUAShield / 删除旧 Icon
        for vn, had, want in [
            ("Extended", entry.extended, res["extended"]),
            ("HasLUAShield", entry.has_shield, res["shield"]),
            ("Position", entry.position, res["position"]),
            ("AppliesTo", entry.applies_to, res["applies_to"]),
        ]:
            cur = reg_mod.get_value(entry.hive, entry.key_path, vn)
            if vn in ("Position", "AppliesTo"):
                if want and cur is None:
                    changes.append(journal.make_change(entry.hive, entry.key_path, vn, True, want, winreg.REG_SZ, reg=reg_mod))
                elif not want and cur is not None:
                    changes.append(journal.make_change(entry.hive, entry.key_path, vn, False, reg=reg_mod))
                elif want and cur is not None and cur[0] != want:
                    changes.append(journal.make_change(entry.hive, entry.key_path, vn, True, want, winreg.REG_SZ, reg=reg_mod))
            else:
                if had != want:
                    changes.append(journal.make_change(entry.hive, entry.key_path, vn, want, "", winreg.REG_SZ, reg=reg_mod))
        if not changes:
            self.notify_info("未做修改", "内容与原值相同。")
            return
        try:
            jrn.apply(f"编辑经典菜单项：{res['name']}", f"HKCU\\{entry.key_path}", changes)
        except Exception as exc:
            self.notify_error("保存失败", str(exc))
            return
        self.notify_success("已保存", f"「{res['name']}」已更新，可在备份与恢复中撤销。")
        self._emit_changed()

    # ---------- 自定义菜单项 ----------
    def _add_custom(self) -> None:
        dlg = CustomItemDialog(self.window(), item=None)
        if not dlg.exec() or dlg.result_item is None:
            return
        jrn = journal.Journal()
        try:
            custom.create_tree(dlg.result_item, jrn)
        except Exception as exc:  # noqa: BLE001
            self.notify_error("新增失败", str(exc))
            return
        self.notify_success(
            "已新增自定义菜单项",
            f"「{dlg.result_item.name}」已创建（位置：{dlg.result_item.scope_label}），"
            "右键 →「显示更多选项」/ Shift+F10 可见；已记录，可随时编辑或撤销。",
        )
        self._emit_changed()

    def _edit_custom(self, entry: ClassicVerbEntry) -> None:
        item = custom.item_from_entry(entry)
        if item is None:
            self.notify_error("无法编辑", "该项不是本工具创建的自定义菜单项。")
            return
        dlg = CustomItemDialog(self.window(), item=item)
        if not dlg.exec() or dlg.result_item is None:
            return
        jrn = journal.Journal()
        try:
            op = custom.update_item(item, dlg.result_item, jrn)
        except Exception as exc:  # noqa: BLE001
            self.notify_error("保存失败", str(exc))
            return
        if op is None:
            self.notify_info("未做修改", "自定义项内容与原值相同。")
            return
        self.notify_success(
            "已保存自定义菜单项",
            f"「{dlg.result_item.name}」已更新（{dlg.result_item.scope_label}），变更已记录可撤销。",
        )
        self._emit_changed()

    def _delete_custom(self, entry: ClassicVerbEntry) -> None:
        item = custom.item_from_entry(entry)
        if item is None:
            self.notify_error("无法删除", "只允许删除本工具创建的自定义菜单项，系统原有菜单项不会被删除。")
            return
        if not self.confirm(
            f"删除自定义菜单项：{item.name}",
            f"将删除自定义项「{item.name}」（位置：{item.scope_label}）。\n\n"
            "只删除本工具创建的自定义键；完整键树会先写入撤销快照，可在「备份与恢复」中撤销恢复；"
            "不会触碰任何系统原有的上下文菜单项。",
            "删除",
        ):
            return
        jrn = journal.Journal()
        try:
            custom.delete_item(item, jrn)
        except Exception as exc:  # noqa: BLE001
            self.notify_error("删除失败", str(exc))
            return
        self.notify_success("已删除自定义菜单项", f"「{item.name}」已移除，可在备份与恢复中撤销还原。")
        self._emit_changed()

    # ---------- 调整作用范围 ----------
    def _adjust_scope(self, entry: ClassicVerbEntry) -> None:
        if entry.is_custom:
            self._edit_custom(entry)
            return
        if entry.depth > 0:
            self.notify_info("不支持", "子菜单项不支持单独调整作用范围，请对其一级菜单项操作。")
            return
        dlg = ScopeDialog(self.window(), entry)
        if not dlg.exec() or not dlg.result:
            return
        res = dlg.result
        jrn = journal.Journal()
        try:
            scope.copy_verb_to_scope(
                entry,
                res["target_label"],
                jrn,
                ext=res["ext"],
                hide_original=res["hide_original"],
                adjust_placeholders=res["adjust_placeholders"],
            )
        except PermissionError:
            self.notify_error(
                "权限不足",
                "隐藏系统级（HKLM）原项需要管理员权限。可取消勾选「隐藏原项」只复制到用户级，"
                "或在总览 / 设置页点击「以管理员身份重启」后再试。",
            )
            return
        except Exception as exc:  # noqa: BLE001
            self.notify_error("调整失败", str(exc))
            return
        self.notify_success(
            "已调整作用范围",
            f"「{entry.display_name}」已复制到「{res['target_label']}」"
            + ("，原位置已隐藏" if res["hide_original"] else "，原位置保留")
            + "；重启资源管理器后生效，可在备份与恢复中撤销。",
        )
        self._emit_changed()

    # ---------- 开关 ----------
    def _on_toggle(self, entry: ClassicVerbEntry, checked: bool, cell: SwitchCell) -> None:
        try:
            op = classic.set_verb_enabled(entry, checked)
        except PermissionError:
            cell.set_checked_silent(not checked)
            if entry.hive == "machine":
                self.notify_error(
                    "权限不足",
                    "该项目注册在系统级（HKEY_LOCAL_MACHINE），修改需要管理员权限。"
                    "请在总览或设置页点击「以管理员身份重启」后再试。",
                )
            else:
                self.notify_error("权限不足", "当前用户配置项也被系统保护，无法写入该注册表值。")
            return
        except Exception as exc:  # noqa: BLE001
            cell.set_checked_silent(not checked)
            self.notify_error("操作失败", str(exc))
            return

        action = "启用" if checked else "禁用"
        if op is None:
            self.notify_info("状态未变化", f"「{entry.display_name}」无需修改。")
        else:
            self.notify_success(
                f"已{action}",
                f"「{entry.display_name}」已{action}，已记录原值；重启资源管理器后生效。",
            )
        self._emit_changed()

    # ---------- 批量操作 ----------
    def _batch_set(self, enabled: bool) -> None:
        selected = self._selected_entries()
        if not selected:
            self.notify_info("未选择项目", "请按住 Ctrl 或 Shift 选择多项后再批量操作。")
            return
        jrn = journal.Journal()
        ok = 0
        fail = 0
        first_error = ""
        for entry in selected:
            try:
                classic.set_verb_enabled(entry, enabled, jrn=jrn)
                ok += 1
            except PermissionError:
                fail += 1
                first_error = first_error or "系统级 HKLM 项需要管理员权限"
            except Exception as exc:  # noqa: BLE001
                fail += 1
                first_error = first_error or str(exc)
        action = "启用" if enabled else "禁用"
        if fail:
            self.notify_error(
                f"批量{action}部分完成",
                f"成功 {ok} 项，失败 {fail} 项（{first_error}）。成功项已记录原值，可撤销。",
            )
        elif ok:
            self.notify_success(
                f"已批量{action}",
                f"已{action} {ok} 项经典菜单项，均已记录原值；重启资源管理器后生效。",
            )
        else:
            self.notify_info("未发生变化", "没有需要修改的项。")
        self._emit_changed()

    def _export_selected_reg(self) -> None:
        """批量导出所选经典菜单项为 .reg 文件。"""
        selected = self._selected_entries()
        if not selected:
            self.notify_info("未选择项目", "请选择要导出的项目。")
            return
        from PySide6.QtWidgets import QFileDialog
        from cms import paths, registry
        default = os.path.join(paths.data_dir(), "exports", f"经典菜单_{len(selected)}项.reg")
        filename, _ = QFileDialog.getSaveFileName(self, "导出经典菜单 .reg", default, "注册表文件 (*.reg)")
        if not filename:
            return
        if not filename.lower().endswith(".reg"):
            filename += ".reg"
        lines = ["Windows Registry Editor Version 5.00", ""]
        for e in selected:
            root = "HKEY_CURRENT_USER" if e.hive == "user" else "HKEY_LOCAL_MACHINE"
            tree = registry.export_key_tree(e.hive, e.key_path)
            if tree:
                lines.append(f"[{root}\\{e.key_path}]")
                for name, typ, data in tree.get("values", []):
                    if typ == 1:
                        safe = str(data).replace("\\", "\\\\")
                        lines.append(f'"{name}"="{safe}"')
                    elif typ == 4:
                        lines.append(f'"{name}"=dword:{data:08x}')
                lines.append("")
                _export_reg_subkeys(registry, e.hive, e.key_path, root, tree.get("subkeys", {}), lines)
            lines.append("")
        try:
            with open(filename, "w", encoding="utf-8-sig") as fh:
                fh.write("\n".join(lines))
        except Exception as exc:
            self.notify_error("导出失败", str(exc))
            return
        self.notify_success("已导出", f"已导出 {len(selected)} 项到 {filename}")

    def _emit_changed(self) -> None:
        if self.signals is not None:
            self.signals.data_changed.emit()
        else:
            self.refresh()


def _export_reg_subkeys(reg, hive, parent_rel, root, subkeys, lines):
    for name, tree in subkeys.items():
        full_key = f"{root}\\{parent_rel}\\{name}"
        lines.append(f"[{full_key}]")
        for vname, vtyp, vdata in tree.get("values", []):
            if vtyp == 1:
                safe = str(vdata).replace("\\", "\\\\")
                lines.append(f'"{vname}"="{safe}"')
            elif vtyp == 4:
                lines.append(f'"{vname}"=dword:{vdata:08x}')
        lines.append("")
        _export_reg_subkeys(reg, hive, parent_rel + "\\" + name, root, tree.get("subkeys", {}), lines)
