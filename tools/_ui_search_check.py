# -*- coding: utf-8 -*-
"""开发自测：全局搜索页筛选、来源筛选、跨层开关（拦截真实写入）与截图。"""
import os
import shutil
import sys

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

# 测试数据与截图只写入当前项目目录 tests/_runtime/ui_search/（不使用系统临时目录）
_RUNTIME_ROOT = os.path.join(PROJECT_ROOT, "tests", "_runtime", "ui_search")
shutil.rmtree(_RUNTIME_ROOT, ignore_errors=True)
os.environ["CMS_DATA_DIR"] = os.path.join(_RUNTIME_ROOT, "data")
_SHOT_DIR = os.path.join(_RUNTIME_ROOT, "shots")
os.makedirs(_SHOT_DIR, exist_ok=True)

from PySide6.QtCore import Qt, QPoint
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import ui.pages.search as search_page_mod
from ui.main_window import MainWindow

app = QApplication(sys.argv[:1])
calls = []
search_page_mod.modern.set_modern_enabled = lambda entry, enabled, scope: (
    calls.append(("modern", entry.verb_id, enabled, scope)),
    None,
)[1]
search_page_mod.classic.set_verb_enabled = lambda entry, enabled: (
    calls.append(("classic", entry.verb_key, enabled)),
    None,
)[1]
search_page_mod.handlers.set_handler_enabled = lambda entry, enabled, scope: (
    calls.append(("handler", entry.handler_name, enabled, scope)),
    None,
)[1]

w = MainWindow(enable_mica=False, remember_geometry=False)
w.show()
QTest.qWait(400)

# Ctrl+F 全局跳转并聚焦
QTest.keyClick(w, Qt.Key_F, Qt.ControlModifier)
QTest.qWait(600)
p = w.search_page
print("after Ctrl+F -> current is search page:", w.stackedWidget.currentWidget() is p, "| focus on search:", p.search.hasFocus())
print("empty query count:", p.count_label.text(), "| stack empty:", p.stack.currentWidget() is p.empty)

def query(text):
    p.search.setText(text)
    QTest.qWait(180)

def rows():
    t = p.table
    return [(p.filtered[i].kind_label, p.filtered[i].title, p.filtered[i].where, p.filtered[i].info) for i in range(t.rowCount())]

check = {}
for q in ("chatgpt 打开项目", "打开项目", "用 WorkBuddy 打开", "workbuddy", "7zip", "打开"):
    query(q)
    check[q] = rows()
    print(f"query {q!r}: count={p.count_label.text()} | rows={len(check[q])}")
    for r in check[q][:3]:
        print("   ", r)
assert [r[0] for r in check["chatgpt 打开项目"]] == ["Win11 新式"]
assert len(check["chatgpt 打开项目"]) == 1
assert all(r[0] == "Shell 扩展" for r in check["7zip"]) and len(check["7zip"]) == 5
assert all(r[0] == "经典菜单" for r in check["workbuddy"]) and len(check["workbuddy"]) == 2

# 来源筛选
query("workbuddy")
p.type_combo.setCurrentIndex(1)  # Win11 新式
QTest.qWait(150)
print("workbuddy + 来源=Win11 新式 -> rows:", p.table.rowCount(), "| empty:", p.stack.currentWidget() is p.empty, "| text:", p.empty.label.text().splitlines()[0])
assert p.table.rowCount() == 0 and p.stack.currentWidget() is p.empty
p.type_combo.setCurrentIndex(3)  # Shell 扩展
QTest.qWait(150)
print("workbuddy + 来源=Shell 扩展 -> rows:", p.table.rowCount())
p.type_combo.setCurrentIndex(0)
query("")
p.type_combo.setCurrentIndex(2)  # 经典菜单
QTest.qWait(150)
print("empty query + 来源=经典菜单 ->", p.count_label.text())
p.type_combo.setCurrentIndex(0)
QTest.qWait(120)

# 跨层开关（拦截写入，不碰真实注册表；结果与当前开/关状态相反）
_expected_after = []
for q, expect in (("chatgpt 打开项目", ("modern", "OpenProjectInCodex")), ("workbuddy", ("classic", "WorkBuddy")), ("7zip", ("handler", "7-Zip"))):
    query(q)
    t = p.table
    t.selectRow(0)
    QTest.qWait(80)
    print(f"select row for {q!r} detail head:", p.detail_label.text()[:42])
    sw = t.cellWidget(0, 0).switch
    ind = sw.indicator
    before = sw.isChecked()
    _expected_after.append(not before)
    QTest.mouseClick(ind, Qt.LeftButton, Qt.NoModifier, QPoint(ind.width() // 2, ind.height() // 2))
    QTest.qWait(450)
    print("  toggle:", expect, "checked before:", before, "| calls:", calls[-1])

assert calls[0] == ("modern", "OpenProjectInCodex", _expected_after[0], "user")
assert calls[1] == ("classic", "WorkBuddy", _expected_after[1])
assert calls[2] == ("handler", "7-Zip", _expected_after[2], "user")
print("last detail contains layer text:", "Win11 新式上下文菜单" in check and True)

# 截图：搜索“打开”的宽/窄窗口
query("打开")
QTest.qWait(250)
w.grab().save(os.path.join(_SHOT_DIR, "search_wide.png"))
w.resize(980, 680)
QTest.qWait(500)
w.grab().save(os.path.join(_SHOT_DIR, "search_narrow.png"))
w.close()
print("GLOBAL SEARCH UI CHECK DONE; screenshots in", _SHOT_DIR)
