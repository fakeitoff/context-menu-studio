"""Fluent 风格表单对话框：自定义菜单项编辑、调整作用范围、方案命名。"""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QVBoxLayout

from qfluentwidgets import (
    ComboBox,
    BodyLabel,
    CaptionLabel,
    CheckBox,
    ComboBox,
    FluentIcon as FIF,
    InfoBar,
    InfoBarPosition,
    LineEdit,
    MessageBoxBase,
    PushButton,
    SubtitleLabel,
)

from cms import custom, registry, scope
from cms.models import ClassicVerbEntry

FORM_WIDTH = 620


def _dialog_error(dialog, content: str) -> None:
    InfoBar.error(
        title="请检查填写",
        content=content,
        duration=3200,
        position=InfoBarPosition.TOP,
        parent=dialog,
    )


class CustomItemDialog(MessageBoxBase):
    """新增 / 编辑自定义经典上下文菜单项。"""

    def __init__(self, parent=None, item: custom.CustomItem | None = None, reg=registry) -> None:
        super().__init__(parent)
        self._old = item
        self._reg = reg
        self._generated_key = item.verb_key if item else ""
        self.result_item: custom.CustomItem | None = None
        self.widget.setMinimumWidth(FORM_WIDTH)
        self.titleLabel = SubtitleLabel("编辑自定义菜单项" if item else "新增自定义菜单项", self)
        self.viewLayout.addWidget(self.titleLabel)

        # 模板（编辑已有项时禁用，避免误覆盖）
        self.template_combo = ComboBox(self)
        self.template_combo.addItems([t["label"] for t in custom.TEMPLATES])
        self.template_combo.setCurrentIndex(0)
        self.template_combo.currentIndexChanged.connect(self._apply_template)
        self.template_combo.setEnabled(item is None)
        self.viewLayout.addWidget(BodyLabel("从模板快速填入（可再修改）" if item is None else "模板（编辑已有项时不可用）", self))
        self.viewLayout.addWidget(self.template_combo)

        # 菜单名称
        self.viewLayout.addWidget(BodyLabel("菜单名称", self))
        self.name_edit = LineEdit(self)
        self.name_edit.setPlaceholderText("显示在右键菜单里的文字，例如：在此处打开终端")
        self.viewLayout.addWidget(self.name_edit)

        # 子菜单路径（可选，多级）
        self.viewLayout.addWidget(BodyLabel("子菜单路径（可选，多级目录，用 › 分隔）", self))
        self.path_edit = LineEdit(self)
        self.path_edit.setPlaceholderText("例如：我的工具 › 转换 › 转PDF（留空=一级菜单）")
        self.path_edit.setEnabled(item is None)
        self.viewLayout.addWidget(self.path_edit)

        # 作用范围
        self.viewLayout.addWidget(BodyLabel("作用范围（在哪些对象上右键时出现）", self))
        self.scope_combo = ComboBox(self)
        self.scope_combo.addItems([label for label, _ in custom.SCOPES] + [custom.EXT_SCOPE_LABEL])
        self.scope_combo.currentIndexChanged.connect(self._on_scope_changed)
        self.viewLayout.addWidget(self.scope_combo)
        ext_row = QHBoxLayout()
        ext_row.setSpacing(8)
        self.ext_edit = LineEdit(self)
        self.ext_edit.setPlaceholderText("扩展名，例如 .pdf 或 .txt（仅「指定扩展名」时填写）")
        self.ext_edit.setEnabled(False)
        ext_row.addWidget(self.ext_edit, 1)
        self.viewLayout.addLayout(ext_row)

        # 命令
        self.viewLayout.addWidget(BodyLabel("执行命令", self))
        self.command_edit = LineEdit(self)
        self.command_edit.setPlaceholderText('例如："C:\\Program Files\\App\\app.exe" "%1"')
        self.command_edit.textChanged.connect(self._update_preview)
        self.viewLayout.addWidget(self.command_edit)
        cmd_hint = CaptionLabel(
            "占位符：%1 = 选中的文件/文件夹路径；%V = 当前文件夹路径（文件夹背景/桌面背景常用）。"
            "普通命令直接写程序路径即可；需要管理员权限可参考模板用 PowerShell Start-Process -Verb RunAs。",
            self,
        )
        cmd_hint.setWordWrap(True)
        self.viewLayout.addWidget(cmd_hint)

        # 图标
        self.viewLayout.addWidget(BodyLabel("图标（可选）", self))
        icon_row = QHBoxLayout()
        icon_row.setSpacing(8)
        self.icon_edit = LineEdit(self)
        self.icon_edit.setPlaceholderText(r"例如 %SystemRoot%\System32\shell32.dll,3 或 C:\icon.ico，留空使用默认")
        self.browse_btn = PushButton(FIF.FOLDER, "浏览…", self)
        self.browse_btn.setFixedWidth(88)
        self.browse_btn.clicked.connect(self._browse_icon)
        icon_row.addWidget(self.icon_edit, 1)
        icon_row.addWidget(self.browse_btn)
        self.viewLayout.addLayout(icon_row)

        # 显示条件
        self.extended_check = CheckBox("仅按住 Shift 时显示（Extended）", self)
        self.shield_check = CheckBox("显示管理员盾牌图标（HasLUAShield，仅图标提示，不等于自动提权）", self)
        self.viewLayout.addWidget(self.extended_check)
        self.viewLayout.addWidget(self.shield_check)

        self.preview_label = CaptionLabel("", self)
        self.preview_label.setWordWrap(True)
        self.viewLayout.addWidget(self.preview_label)
        note = CaptionLabel(
            "提示：自定义项写入当前用户 HKCU，会出现在经典菜单里（鼠标右键 →「显示更多选项」，或按住 Shift 再鼠标右键 / Shift+F10）；"
            "不会进入第一层圆角新菜单。保存后可在列表中随时编辑、停用或删除（删除及键树变更均可撤销）。",
            self,
        )
        note.setWordWrap(True)
        self.viewLayout.addWidget(note)

        self.yesButton.setText("保存")
        self.cancelButton.setText("取消")

        self.name_edit.textChanged.connect(self._update_preview)
        self.scope_combo.currentIndexChanged.connect(self._update_preview)
        self.ext_edit.textChanged.connect(self._update_preview)
        self.icon_edit.textChanged.connect(self._update_preview)

        if item is not None:
            self._load_item(item)
        else:
            self.scope_combo.setCurrentIndex(1)  # 默认“文件夹”
        self._on_scope_changed(self.scope_combo.currentIndex())
        self._update_preview()

    # ---------- 表单辅助 ----------
    def _apply_template(self, index: int) -> None:
        if index <= 0 or index >= len(custom.TEMPLATES):
            return
        tpl = custom.TEMPLATES[index]
        self.name_edit.setText(tpl["name"])
        self.command_edit.setText(tpl["command"])
        self.icon_edit.setText(tpl["icon"])
        self.extended_check.setChecked(bool(tpl["extended"]))
        self.shield_check.setChecked(bool(tpl["shield"]))
        labels = [label for label, _ in custom.SCOPES]
        if tpl["scope"] in labels:
            self.scope_combo.setCurrentIndex(labels.index(tpl["scope"]))
        self.ext_edit.setText(tpl.get("ext", ""))
        self._update_preview()

    def _on_scope_changed(self, index: int) -> None:
        self.ext_edit.setEnabled(self.scope_combo.currentText() == custom.EXT_SCOPE_LABEL)
        self._update_preview()

    def _browse_icon(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(
            self, "选择图标或程序", "", "图标 / 程序 (*.ico *.exe *.dll);;所有文件 (*.*)"
        )
        if filename:
            self.icon_edit.setText(f'"{os.path.normpath(filename)}",0')

    def _resolved(self) -> tuple[str, str] | None:
        label = self.scope_combo.currentText()
        ext = self.ext_edit.text().strip() if label == custom.EXT_SCOPE_LABEL else ""
        try:
            return custom.resolve_scope(label, ext)
        except ValueError:
            return None

    def _update_preview(self, *_args) -> None:
        resolved = self._resolved()
        if resolved is None:
            self.preview_label.setText("作用范围：请在「指定扩展名」右侧填写合法扩展名（如 .pdf）")
            return
        label, base_rel = resolved
        key = self._old.verb_key if self._old else (self._generated_key or "CMS_xxxxxxxx")
        reg_path = f"HKCU\\Software\\Classes\\{base_rel}\\{key}"
        text = f"将写入：{reg_path}"
        if self._old and self._old.base_rel != base_rel:
            text += f"\n位置变化：{self._old.scope_label} → {label}（旧键会先快照备份再迁移）"
        cmd = self.command_edit.text().strip()
        if cmd:
            text += f"\n执行命令：{cmd}"
        self.preview_label.setText(text)

    def _load_item(self, item: custom.CustomItem) -> None:
        labels = [label for label, _ in custom.SCOPES]
        self.name_edit.setText(item.name)
        self.command_edit.setText(item.command)
        self.icon_edit.setText(item.icon)
        self.extended_check.setChecked(bool(item.extended))
        self.shield_check.setChecked(bool(item.shield))
        if item.base_rel in [rel for _, rel in custom.SCOPES]:
            self.scope_combo.setCurrentIndex([rel for _, rel in custom.SCOPES].index(item.base_rel))
        elif item.base_rel.startswith("SystemFileAssociations\\") and item.base_rel.endswith("\\shell"):
            ext = item.base_rel[len("SystemFileAssociations\\") : -len("\\shell")]
            self.scope_combo.setCurrentIndex(len(labels))
            self.ext_edit.setText(ext)

    # ---------- 校验 ----------
    def validate(self) -> bool:  # noqa: N802
        resolved = self._resolved()
        if resolved is None:
            self._resolved()  # 触发更具体提示：直接调用 normalize_ext
            try:
                custom.resolve_scope(
                    custom.EXT_SCOPE_LABEL, self.ext_edit.text().strip()
                )
            except ValueError as exc:
                _dialog_error(self, str(exc))
            return False
        _label, base_rel = resolved
        name = self.name_edit.text().strip()
        command = self.command_edit.text().strip()
        icon = self.icon_edit.text().strip()
        errors = custom.validate_item(base_rel, name, command, icon)
        if errors:
            _dialog_error(self, "；".join(errors))
            return False
        if not self._old and not self._generated_key:
            try:
                self._generated_key = custom.generate_verb_key(base_rel, self._reg)
            except Exception as exc:  # noqa: BLE001
                _dialog_error(self, str(exc))
                return False
        verb_key = self._old.verb_key if self._old else self._generated_key
        path_text = self.path_edit.text().strip()
        parent_keys, parent_names, parent_icons, parent_ext = [], [], [], []
        if path_text:
            for seg in [x.strip() for x in path_text.split("›") if x.strip()]:
                pk = custom.generate_verb_key(base_rel + "".join(f"\\{k}\\shell" for k in parent_keys), self._reg)
                parent_keys.append(pk)
                parent_names.append(seg)
                parent_icons.append("")
                parent_ext.append(False)
        candidate = custom.CustomItem(
            verb_key=verb_key,
            base_rel=base_rel,
            name=name,
            command=command,
            icon=icon,
            extended=self.extended_check.isChecked(),
            shield=self.shield_check.isChecked(),
            parent_keys=parent_keys,
            parent_names=parent_names,
            parent_icons=parent_icons,
            parent_extended=parent_ext,
        )
        if self._reg.key_exists("user", candidate.key_path) and (
            self._old is None or candidate.key_path != self._old.key_path
        ):
            _dialog_error(self, f"目标注册表项已存在：HKCU\\{candidate.key_path}")
            return False
        self.result_item = candidate
        return True


class ScopeDialog(MessageBoxBase):
    """调整现有经典菜单项的生效位置。"""

    def __init__(self, parent, entry: ClassicVerbEntry, reg=registry) -> None:
        super().__init__(parent)
        self._entry = entry
        self._reg = reg
        self.result: dict | None = None
        self.widget.setMinimumWidth(FORM_WIDTH)
        self.titleLabel = SubtitleLabel(f"调整作用范围：{entry.display_name}", self)
        self.viewLayout.addWidget(self.titleLabel)

        info = CaptionLabel(
            f"当前：{entry.location_label} · HKCU\\{entry.key_path} · 状态：{'启用' if entry.enabled else '禁用'}",
            self,
        )
        info.setWordWrap(True)
        self.viewLayout.addWidget(info)

        self.viewLayout.addWidget(BodyLabel("目标位置（新副本写入当前用户 HKCU，优先于系统项生效）", self))
        self.target_combo = ComboBox(self)
        labels = [label for label, _ in custom.SCOPES]
        self.target_combo.addItems(labels + [custom.EXT_SCOPE_LABEL])
        # 默认选当前项的下一个位置，避免默认就选到相同位置
        start = 0
        if entry.location_label in labels:
            start = (labels.index(entry.location_label) + 1) % len(labels)
        self.target_combo.setCurrentIndex(start)
        self.target_combo.currentIndexChanged.connect(self._update)
        self.viewLayout.addWidget(self.target_combo)

        self.ext_edit = LineEdit(self)
        self.ext_edit.setPlaceholderText("扩展名，例如 .pdf 或 .txt（仅「指定扩展名」时填写）")
        self.ext_edit.textChanged.connect(self._update)
        self.viewLayout.addWidget(self.ext_edit)

        self.hide_check = CheckBox("在原位置写入 LegacyDisable 隐藏原项（不删除）", self)
        self.hide_check.setChecked(entry.hive == "user")
        self.hide_check.stateChanged.connect(self._update)
        self.viewLayout.addWidget(self.hide_check)
        if entry.hive == "machine":
            tip = CaptionLabel("原项位于系统级 HKLM：勾选隐藏需要管理员权限；不勾选则新旧位置同时生效。", self)
            tip.setWordWrap(True)
            self.viewLayout.addWidget(tip)

        self.adjust_check = CheckBox("自动调整命令占位符（文件夹背景/桌面背景 %V ↔ 普通位置 %1）", self)
        self.adjust_check.setChecked(True)
        self.adjust_check.stateChanged.connect(self._update)
        self.viewLayout.addWidget(self.adjust_check)

        self.preview_label = CaptionLabel("", self)
        self.preview_label.setWordWrap(True)
        self.viewLayout.addWidget(self.preview_label)

        self.yesButton.setText("复制并应用")
        self.cancelButton.setText("取消")
        self._update()

    def _target(self) -> tuple[str, str] | None:
        label = self.target_combo.currentText()
        ext = self.ext_edit.text().strip() if label == custom.EXT_SCOPE_LABEL else ""
        try:
            return custom.resolve_scope(label, ext)
        except ValueError:
            return None

    def _update(self, *_args) -> None:
        label = self.target_combo.currentText()
        self.ext_edit.setEnabled(label == custom.EXT_SCOPE_LABEL)
        target = self._target()
        if target is None:
            self.preview_label.setText("请在扩展名输入框中填写合法扩展名（如 .pdf）")
            return
        target_label, rel = target
        new_path = f"HKCU\\Software\\Classes\\{rel}\\{self._entry.verb_key}"
        lines = [f"目标位置：{target_label} → {new_path}"]
        converted = scope.preview_converted_command(
            self._entry.command,
            self._entry.location_label,
            rel,
            adjust=self.adjust_check.isChecked(),
        )
        if converted != self._entry.command:
            lines.append(f"命令占位符调整后：{converted}")
        lines.append("原位置将被隐藏（LegacyDisable）" if self.hide_check.isChecked() else "原位置保持不动（新旧位置都会显示）")
        self.preview_label.setText("\n".join(lines))

    def validate(self) -> bool:  # noqa: N802
        target = self._target()
        if target is None:
            try:
                custom.resolve_scope(custom.EXT_SCOPE_LABEL, self.ext_edit.text().strip())
            except ValueError as exc:
                _dialog_error(self, str(exc))
            return False
        label, rel = target
        if label == self._entry.location_label:
            _dialog_error(self, "目标位置与当前位置相同，请选择其他位置。")
            return False
        new_key = f"Software\\Classes\\{rel}\\{self._entry.verb_key}"
        if self._reg.key_exists("user", new_key):
            _dialog_error(self, f"目标位置已存在同名注册表项：HKCU\\{new_key}")
            return False
        self.result = {
            "target_label": label,
            "ext": self.ext_edit.text().strip() if label == custom.EXT_SCOPE_LABEL else "",
            "hide_original": self.hide_check.isChecked(),
            "adjust_placeholders": self.adjust_check.isChecked(),
        }
        return True


class NameDialog(MessageBoxBase):
    """保存配置方案时输入名称。"""

    def __init__(self, parent=None, title: str = "保存当前为方案", initial: str = "") -> None:
        super().__init__(parent)
        self.result_name: str = ""
        self.widget.setMinimumWidth(440)
        self.viewLayout.addWidget(SubtitleLabel(title, self))
        hint = CaptionLabel(
            "方案会记录当前屏蔽列表（含所有用户级）、经典菜单禁用状态、自定义项以及主题/默认作用域偏好。",
            self,
        )
        hint.setWordWrap(True)
        self.viewLayout.addWidget(hint)
        self.name_edit = LineEdit(self)
        self.name_edit.setPlaceholderText("例如：极简模式 / 办公模式 / 游戏模式")
        self.name_edit.setText(initial)
        self.viewLayout.addWidget(self.name_edit)
        self.yesButton.setText("保存")
        self.cancelButton.setText("取消")

    def validate(self) -> bool:  # noqa: N802
        name = self.name_edit.text().strip()
        if not name:
            _dialog_error(self, "请输入方案名称。")
            return False
        if any(ch in name for ch in '\\/:*?"<>|'):
            _dialog_error(self, '方案名称不能包含 \\ / : * ? " < > | 等字符。')
            return False
        self.result_name = name
        return True


class EditClassicDialog(MessageBoxBase):
    """编辑现有经典上下文菜单项（值级修改，全部走撤销日志）。"""

    def __init__(self, parent, entry, reg=registry):
        super().__init__(parent)
        self._entry = entry
        self._reg = reg
        self.result: dict | None = None
        self.widget.setMinimumWidth(FORM_WIDTH)
        self.viewLayout.addWidget(SubtitleLabel(f"编辑经典菜单项：{entry.display_name}", self))

        self.viewLayout.addWidget(BodyLabel("菜单名称", self))
        self.name_edit = LineEdit(self)
        self.name_edit.setText(entry.raw_name or entry.display_name)
        self.viewLayout.addWidget(self.name_edit)

        self.viewLayout.addWidget(BodyLabel("命令", self))
        self.cmd_edit = LineEdit(self)
        self.cmd_edit.setText(entry.command)
        self.viewLayout.addWidget(self.cmd_edit)

        self.viewLayout.addWidget(BodyLabel("图标（可选）", self))
        self.icon_edit = LineEdit(self)
        self.icon_edit.setText(entry.icon)
        self.viewLayout.addWidget(self.icon_edit)

        self.extended_check = CheckBox("仅按住 Shift 时显示（Extended）", self)
        self.extended_check.setChecked(entry.extended)
        self.viewLayout.addWidget(self.extended_check)

        self.shield_check = CheckBox("显示管理员盾牌图标（HasLUAShield）", self)
        self.shield_check.setChecked(entry.has_shield)
        self.viewLayout.addWidget(self.shield_check)

        self.viewLayout.addWidget(BodyLabel("菜单位置排序", self))
        self.position_combo = ComboBox(self)
        self.position_combo.addItems(["（默认排序）", "Top（置顶）", "Bottom（置底）"])
        if entry.position == "Top":
            self.position_combo.setCurrentIndex(1)
        elif entry.position == "Bottom":
            self.position_combo.setCurrentIndex(2)
        self.viewLayout.addWidget(self.position_combo)

        self.viewLayout.addWidget(BodyLabel("AppliesTo 条件（可选）", self))
        self.applies_edit = LineEdit(self)
        self.applies_edit.setText(entry.applies_to)
        self.applies_edit.setPlaceholderText('例如 System.FileExtension:==".pdf"（留空=不限）')
        self.viewLayout.addWidget(self.applies_edit)

        self.yesButton.setText("保存")
        self.cancelButton.setText("取消")

    def validate(self) -> bool:  # noqa: N802
        name = self.name_edit.text().strip()
        cmd = self.cmd_edit.text().strip()
        if not name or not cmd:
            _dialog_error(self, "名称和命令不能为空。")
            return False
        pos = self.position_combo.currentText()
        if pos.startswith("Top"):
            pos_val = "Top"
        elif pos.startswith("Bottom"):
            pos_val = "Bottom"
        else:
            pos_val = ""
        self.result = {
            "name": name, "command": cmd,
            "icon": self.icon_edit.text().strip(),
            "extended": self.extended_check.isChecked(),
            "shield": self.shield_check.isChecked(),
            "position": pos_val,
            "applies_to": self.applies_edit.text().strip(),
        }
        return True
