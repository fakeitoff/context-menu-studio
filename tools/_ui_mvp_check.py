# -*- coding: utf-8 -*-
"""开发自测：MVP 新功能界面/对话框/批量操作（拦截或使用假注册表，不触碰真实注册表）。"""
import os
import shutil
import sys

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

# 测试数据与截图只写入当前项目目录 tests/_runtime/ui_mvp/（不使用系统临时目录）
_RUNTIME_ROOT = os.path.join(PROJECT_ROOT, "tests", "_runtime", "ui_mvp")
shutil.rmtree(_RUNTIME_ROOT, ignore_errors=True)
os.environ["CMS_DATA_DIR"] = os.path.join(_RUNTIME_ROOT, "data")
_SHOT_DIR = os.path.join(_RUNTIME_ROOT, "shots")
os.makedirs(_SHOT_DIR, exist_ok=True)

from PySide6.QtCore import QItemSelectionModel, QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from cms import classic, custom, diagnostics, journal, models, profile
from tests.test_core import FakeRegistry
from ui.dialogs import CustomItemDialog, NameDialog, ScopeDialog
from ui.main_window import MainWindow

app = QApplication(sys.argv[:1])
w = MainWindow(enable_mica=False, remember_geometry=False)
w.show()
QTest.qWait(450)

# 1) 配置方案：在临时 data 下保存一个演示方案（只读采集真实状态，仅写临时目录）
demo = profile.capture_profile("演示方案", w.settings, verbs=classic.scan_verbs())
demo_path = os.path.join(profile.profiles_dir(), "演示方案.json")
profile.save_profile_file(demo_path, demo)

w.show_page("profiles")
QTest.qWait(650)
pp = w.profiles_page
print("profiles page issues:", len(pp._issues), "| profile files:", len(profile.list_profile_files()))
for issue in pp._issues[:4]:
    print("  diag:", issue.severity, issue.layer, issue.category, "|", issue.title)
w.grab().save(os.path.join(_SHOT_DIR, "mvp_profiles.png"))
w.resize(980, 680)
QTest.qWait(600)
w.grab().save(os.path.join(_SHOT_DIR, "mvp_profiles_narrow.png"))

# 2) 经典页：多选后显示批量按钮，点击批量禁用（拦截真实写入）
w.resize(1240, 800)
QTest.qWait(450)
w.show_page("classic")
QTest.qWait(650)
cp = w.classic_page
t = cp.table
sm = t.selectionModel()
sm.select(t.model().index(0, 0), QItemSelectionModel.Select | QItemSelectionModel.Rows)
sm.select(t.model().index(2, 0), QItemSelectionModel.Select | QItemSelectionModel.Rows)
QTest.qWait(150)
print("classic multi-select hint:", cp.hint_label.text(), "| enable visible:", cp.batch_enable_btn.isVisible(), "disable visible:", cp.batch_disable_btn.isVisible())
assert cp.batch_enable_btn.isVisible() and cp.batch_disable_btn.isVisible()
assert "已选择 2 项" in cp.hint_label.text()
assert "已选择 2 项" in cp.detail_label.text()
w.grab().save(os.path.join(_SHOT_DIR, "mvp_classic_multi.png"))

import ui.pages.classic as cp_mod
calls = []
cp_mod.classic.set_verb_enabled = lambda entry, enabled, jrn=None, reg=None: (
    calls.append((entry.verb_key, enabled)),
    None,
)[1]
QTest.mouseClick(cp.batch_disable_btn, Qt.LeftButton)
QTest.qWait(450)
print("batch classic calls:", calls)
assert len(calls) == 2 and all(en is False for _, en in calls)
assert not cp.batch_disable_btn.isVisible()

# 3) 新式右键页：多选批量屏蔽（拦截）
w.show_page("modern")
QTest.qWait(650)
mp = w.modern_page
t = mp.table
sm = t.selectionModel()
sm.select(t.model().index(0, 0), QItemSelectionModel.Select | QItemSelectionModel.Rows)
sm.select(t.model().index(1, 0), QItemSelectionModel.Select | QItemSelectionModel.Rows)
QTest.qWait(150)
print("modern multi-select hint:", mp.hint_label.text(), "| block visible:", mp.batch_block_btn.isVisible())
assert mp.batch_block_btn.isVisible()
w.grab().save(os.path.join(_SHOT_DIR, "mvp_modern_multi.png"))
import ui.pages.modern as mp_mod
mcalls = []
mp_mod.modern.set_modern_enabled = lambda entry, enabled, scope, jrn=None: (
    mcalls.append((entry.verb_id, enabled, scope)),
    None,
)[1]
QTest.mouseClick(mp.batch_block_btn, Qt.LeftButton)
QTest.qWait(450)
print("batch modern calls:", mcalls)
assert len(mcalls) == 2 and all(en is False and sc == "user" for _, en, sc in mcalls)

# 4) Handler 页：检查更多列存在 + 批量（拦截）
w.show_page("handlers")
QTest.qWait(650)
hp = w.handlers_page
print("handlers rows:", hp.table.rowCount(), "cols:", hp.table.columnCount())
assert hp.table.columnCount() == 7
assert hp.table.cellWidget(0, 6) is not None
t = hp.table
sm = t.selectionModel()
sm.select(t.model().index(0, 0), QItemSelectionModel.Select | QItemSelectionModel.Rows)
sm.select(t.model().index(1, 0), QItemSelectionModel.Select | QItemSelectionModel.Rows)
QTest.qWait(150)
assert hp.batch_enable_btn.isVisible()
import ui.pages.handlers as hp_mod
hcalls = []
hp_mod.handlers.set_handler_enabled = lambda entry, enabled, scope, jrn=None: (
    hcalls.append((entry.handler_name, enabled, scope)),
    None,
)[1]
QTest.mouseClick(hp.batch_enable_btn, Qt.LeftButton)
QTest.qWait(450)
print("batch handlers calls:", len(hcalls), hcalls[:2])
assert len(hcalls) == 2 and all(en is True for _, en, _ in hcalls)
w.grab().save(os.path.join(_SHOT_DIR, "mvp_handlers_multi.png"))

# 5) 对话框测试
fake = FakeRegistry()
_dialog_tmp = os.path.join(_RUNTIME_ROOT, "dialog_journal")
os.makedirs(_dialog_tmp, exist_ok=True)
jrn = journal.Journal(os.path.join(_dialog_tmp, "h.json"), reg=fake)
dlg = CustomItemDialog(w, item=None, reg=fake)
dlg.template_combo.setCurrentIndex(1)
QTest.qWait(80)
print("template1:", dlg.name_edit.text(), "|", dlg.scope_combo.currentText(), "|", dlg.command_edit.text()[:50])
assert dlg.name_edit.text() == "在此处打开管理员命令提示符"
assert dlg.scope_combo.currentText() == "文件夹背景"
assert "%V" in dlg.command_edit.text()
dlg.name_edit.setText("")
assert dlg.validate() is False
dlg.name_edit.setText("管理员 CMD")
assert dlg.validate() is True
item = dlg.result_item
assert item is not None and item.base_rel == r"Directory\Background\shell"
assert custom.CUSTOM_VERB_RE.match(item.verb_key)
print("dialog new item:", item.verb_key, item.scope_label)
dlg.close()

# 编辑已有自定义项 + 改范围
edit = CustomItemDialog(w, item=item, reg=fake)
assert edit.name_edit.text() == "管理员 CMD"
assert edit.template_combo.isEnabled() is False
labels = [label for label, _ in custom.SCOPES]
edit.scope_combo.setCurrentIndex(labels.index("所有文件"))
assert edit.validate() is True
assert edit.result_item.base_rel == r"*\shell"
edit.close()

# 指定扩展名
ext = CustomItemDialog(w, item=None, reg=fake)
ext.name_edit.setText("PDF 工具")
ext.scope_combo.setCurrentIndex(ext.scope_combo.count() - 1)
ext.ext_edit.setText("pdf")
ext.command_edit.setText('tool.exe "%1"')
assert ext.validate() is True
assert ext.result_item.base_rel == r"SystemFileAssociations\.pdf\shell"
ext.close()

# 作用域调整对话框
src = next((e for e in classic.scan_verbs() if e.depth == 0 and e.location_label == "文件夹背景" and "%V" in e.command), None)
assert src is not None
sd = ScopeDialog(w, src, reg=fake)
targets = [sd.target_combo.itemText(i) for i in range(sd.target_combo.count())]
sd.target_combo.setCurrentIndex(targets.index("所有文件"))
sd.hide_check.setChecked(False)
assert sd.validate() is True
print("scope dialog result:", sd.result)
assert sd.result["target_label"] == "所有文件" and sd.result["hide_original"] is False
assert "%1" in sd.preview_label.text()
sd.close()

nd = NameDialog(w)
nd.name_edit.setText("")
assert nd.validate() is False
nd.name_edit.setText("极简模式")
assert nd.validate() is True and nd.result_name == "极简模式"
nd.close()

# 6) 诊断函数
issues = diagnostics.diagnose([], classic.scan_verbs(), [])
print("real classic diagnostic issues:", len(issues), [(i.layer, i.category, i.title[:20]) for i in issues[:5]])
w.close()
print("MVP UI CHECK DONE; outputs in", _RUNTIME_ROOT)
