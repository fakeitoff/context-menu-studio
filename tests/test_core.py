"""核心逻辑单元测试（全部使用假注册表/临时目录，不接触真实系统）。"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import winreg

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEST_RUNTIME_DIR = os.path.join(PROJECT_ROOT, "tests", "_runtime")


def project_tempdir(prefix: str = "unit"):
    """单元测试临时目录：只创建在当前项目 tests/_runtime/ 下，用例结束自动清理，不写系统临时目录。"""
    os.makedirs(TEST_RUNTIME_DIR, exist_ok=True)
    return tempfile.TemporaryDirectory(prefix=prefix + "_", dir=TEST_RUNTIME_DIR)


from cms import (
    classic,
    custom,
    diagnostics,
    handlers,
    journal,
    models,
    modern,
    profile,
    registry,
    scope as scope_mod,
    search,
    shellutil,
)


class FakeRegistry:
    """内存注册表：值为 (hive, key, name)，并维护键集合以支持键树快照/删除/恢复。"""

    def __init__(self) -> None:
        self.values: dict[tuple[str, str, str], tuple[object, int]] = {}
        self.keys: set[tuple[str, str]] = set()
        self.fail_on_set = False

    def _ensure_key(self, hive, path):
        parts = [p for p in path.split("\\") if p]
        cur = ""
        for part in parts:
            cur = cur + "\\" + part if cur else part
            self.keys.add((hive, cur))

    def get_value(self, hive, path, name=""):
        return self.values.get((hive, path, name))

    def set_value_state(self, hive, path, name, exists, data=None, reg_type=None):
        if self.fail_on_set:
            raise PermissionError("拒绝访问")
        key = (hive, path, name)
        if exists:
            self._ensure_key(hive, path)
            self.values[key] = (data if data is not None else "", reg_type or winreg.REG_SZ)
        else:
            self.values.pop(key, None)

    def set_raw(self, hive, path, name, data, reg_type=winreg.REG_SZ):
        self._ensure_key(hive, path)
        self.values[(hive, path, name)] = (data, reg_type)

    def key_exists(self, hive, path):
        if (hive, path) in self.keys:
            return True
        return (hive, path, "") in self.values or any(
            h == hive and k == path for (h, k, _n) in self.values
        )

    def enum_subkeys(self, hive, path):
        prefix = path + "\\"
        seen = set()
        for h, key in self.keys:
            if h != hive or not key.startswith(prefix):
                continue
            seg = key[len(prefix):].split("\\", 1)[0]
            if seg:
                seen.add(seg)
        for h, key, _name in self.values:
            if h != hive or not key.startswith(prefix):
                continue
            seg = key[len(prefix):].split("\\", 1)[0]
            if seg:
                seen.add(seg)
        return sorted(seen)

    def enum_values(self, hive, path):
        out = []
        for (h, k, name), (data, typ) in self.values.items():
            if h == hive and k == path:
                out.append((name, data, typ))
        return out

    def export_key_tree(self, hive, path):
        if not self.key_exists(hive, path):
            return None
        values = [[name, typ, data] for name, data, typ in self.enum_values(hive, path)]
        subkeys = {}
        for sub in self.enum_subkeys(hive, path):
            tree = self.export_key_tree(hive, path + "\\" + sub)
            if tree is not None:
                subkeys[sub] = tree
        return {"values": values, "subkeys": subkeys}

    def delete_key_tree(self, hive, path):
        prefix = path + "\\"
        self.keys = {
            (h, k) for (h, k) in self.keys if not (h == hive and (k == path or k.startswith(prefix)))
        }
        self.values = {
            (h, k, n): v
            for (h, k, n), v in self.values.items()
            if not (h == hive and (k == path or k.startswith(prefix)))
        }

    def restore_key_tree(self, hive, path, snapshot):
        if not snapshot:
            return
        self._ensure_key(hive, path)
        for name, typ, data in snapshot.get("values", []):
            self.values[(hive, path, name)] = (data, typ)
        for sub, tree in snapshot.get("subkeys", {}).items():
            self.restore_key_tree(hive, path + "\\" + sub, tree)


MANIFEST = b"""<?xml version="1.0" encoding="utf-8"?>
<Package xmlns="http://schemas.microsoft.com/appx/manifest/foundation/windows10"
         xmlns:desktop4="http://schemas.microsoft.com/appx/manifest/desktop/windows10/4"
         xmlns:desktop5="http://schemas.microsoft.com/appx/manifest/desktop/windows10/5"
         xmlns:com="http://schemas.microsoft.com/appx/manifest/com/windows10">
  <Applications>
    <Application Id="App">
      <Extensions>
        <desktop4:Extension Category="windows.fileExplorerContextMenus">
          <desktop4:FileExplorerContextMenus>
            <desktop5:ItemType Type="Directory">
              <desktop5:Verb Id="OpenProjectInCodex" Clsid="d28d30e7-17f3-41d9-93f0-9bae6dc4884b" />
            </desktop5:ItemType>
            <desktop5:ItemType Type=".png">
              <desktop5:Verb Id="EditWith" Clsid="8AB635F8-9A67-4698-AB99-784AD929F3B4" />
            </desktop5:ItemType>
            <desktop5:ItemType Type=".jpg">
              <desktop5:Verb Id="EditWith" Clsid="8AB635F8-9A67-4698-AB99-784AD929F3B4" />
            </desktop5:ItemType>
          </desktop4:FileExplorerContextMenus>
        </desktop4:Extension>
        <com:Extension Category="windows.comServer">
          <com:ComServer>
            <com:SurrogateServer DisplayName="ChatGPT">
              <com:Class Id="d28d30e7-17f3-41d9-93f0-9bae6dc4884b" Path="app/resources/native/windows-account.node" ThreadingModel="STA" />
            </com:SurrogateServer>
            <com:SurrogateServer DisplayName="Clipchamp Shell Extension">
              <com:Class Id="8AB635F8-9A67-4698-AB99-784AD929F3B4" Path="Clipchamp.ShellExtension\Clipchamp.ShellExtension.dll" />
            </com:SurrogateServer>
          </com:ComServer>
        </com:Extension>
      </Extensions>
    </Application>
  </Applications>
</Package>
"""


class ModernParseTests(unittest.TestCase):
    def test_parse_groups_item_types_and_servers(self):
        verbs, servers = modern.parse_manifest(MANIFEST)
        self.assertEqual(len(verbs), 2)
        by_key = {(v.clsid, v.verb_id): v for v in verbs}
        codex = by_key[("{D28D30E7-17F3-41D9-93F0-9BAE6DC4884B}", "OpenProjectInCodex")]
        self.assertEqual(codex.item_types, ["Directory"])
        clip = by_key[("{8AB635F8-9A67-4698-AB99-784AD929F3B4}", "EditWith")]
        self.assertEqual(clip.item_types, [".png", ".jpg"])
        self.assertEqual(servers[codex.clsid].display_name, "ChatGPT")
        self.assertEqual(servers[codex.clsid].kind, "SurrogateServer")
        self.assertIn("windows-account.node", servers[codex.clsid].path)

    def test_normalize_guid(self):
        self.assertEqual(
            modern.braced_guid("d28d30e7-17f3-41d9-93f0-9bae6dc4884b"),
            "{D28D30E7-17F3-41D9-93F0-9BAE6DC4884B}",
        )
        self.assertIsNone(modern.braced_guid("not-a-guid"))
        self.assertIsNone(modern.braced_guid(""))

    def test_summarize_types(self):
        self.assertEqual(models.summarize_types(["Directory", "Directory\\Background"]), "文件夹、文件夹背景")
        self.assertEqual(models.summarize_types([".png"]), ".png")
        self.assertEqual(
            models.summarize_types([".png", ".jpg", ".gif", ".bmp"]), ".png 等 4 种格式"
        )

    def test_friendly_app_name_filters_generic(self):
        self.assertEqual(modern._friendly_app_name("Context menu verb handler", "Baidu.X"), "Baidu")
        self.assertEqual(modern._friendly_app_name("Context menu verb handler", "BaiduNetdisk.DesktopSyncClient"), "BaiduNetdisk")
        self.assertEqual(modern._friendly_app_name("Visual Studio Code", "Microsoft.VisualStudioCode"), "Visual Studio Code")
        self.assertEqual(modern._friendly_app_name("Clipchamp Shell Extension", "Clipchamp.Clipchamp"), "Clipchamp")
        self.assertEqual(modern._friendly_app_name("Microsoft 365 Copilot Context Menu", "Microsoft.MicrosoftOfficeHub"), "Microsoft 365 Copilot")


class ModernToggleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = project_tempdir("case")
        self.reg = FakeRegistry()
        self.jrn = journal.Journal(os.path.join(self.tmp.name, "history.json"), reg=self.reg)
        self.entry = models.ModernEntry(
            clsid="{D28D30E7-17F3-41D9-93F0-9BAE6DC4884B}",
            verb_id="OpenProjectInCodex",
            item_types=["Directory"],
            app_name="ChatGPT",
            package_family="OpenAI.Codex",
            package_full_name="OpenAI.Codex_1.0_x64__abc",
            version="1.0",
            provider="ChatGPT",
            server_kind="SurrogateServer",
            server_path="x.node",
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_block_then_unblock_roundtrip(self):
        op = modern.set_modern_enabled(self.entry, False, "user", jrn=self.jrn, reg=self.reg)
        self.assertIsNotNone(op)
        self.assertEqual(
            self.reg.get_value("user", registry.BLOCKED_KEY, self.entry.clsid), ("", winreg.REG_SZ)
        )
        # 重复屏蔽不应产生新操作
        self.assertIsNone(modern.set_modern_enabled(self.entry, False, "user", jrn=self.jrn, reg=self.reg))
        # 启用会移除 HKCU 的屏蔽值
        modern.set_modern_enabled(self.entry, True, "user", jrn=self.jrn, reg=self.reg)
        self.assertIsNone(self.reg.get_value("user", registry.BLOCKED_KEY, self.entry.clsid))

    def test_undo_restores_previous_state(self):
        op = modern.set_modern_enabled(self.entry, False, "user", jrn=self.jrn, reg=self.reg)
        self.jrn.undo(op.id)
        self.assertIsNone(self.reg.get_value("user", registry.BLOCKED_KEY, self.entry.clsid))
        self.assertTrue(self.jrn.ops[0].undone)
        # 撤销后再次屏蔽
        op2 = modern.set_modern_enabled(self.entry, False, "user", jrn=self.jrn, reg=self.reg)
        count, errors = self.jrn.restore_all()
        self.assertEqual((count, errors), (1, []))
        self.assertIsNone(self.reg.get_value("user", registry.BLOCKED_KEY, self.entry.clsid))

    def test_enable_removes_both_scopes(self):
        self.reg.set_raw("user", registry.BLOCKED_KEY, self.entry.clsid, "")
        self.reg.set_raw("machine", registry.BLOCKED_KEY, self.entry.clsid, "")
        modern.set_modern_enabled(self.entry, True, "user", jrn=self.jrn, reg=self.reg)
        self.assertIsNone(self.reg.get_value("user", registry.BLOCKED_KEY, self.entry.clsid))
        self.assertIsNone(self.reg.get_value("machine", registry.BLOCKED_KEY, self.entry.clsid))

    def test_journal_persists_and_reloads(self):
        modern.set_modern_enabled(self.entry, False, "machine", jrn=self.jrn, reg=self.reg)
        reloaded = journal.Journal(os.path.join(self.tmp.name, "history.json"), reg=self.reg)
        self.assertEqual(len(reloaded.ops), 1)
        self.assertEqual(reloaded.ops[0].changes[0].hive, "machine")
        self.assertFalse(reloaded.ops[0].undone)

    def test_failed_write_rolls_back(self):
        self.reg.fail_on_set = True
        with self.assertRaises(PermissionError):
            modern.set_modern_enabled(self.entry, False, "machine", jrn=self.jrn, reg=self.reg)
        self.assertEqual(len(self.jrn.ops), 0)


class ClassicToggleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = project_tempdir("case")
        self.reg = FakeRegistry()
        self.jrn = journal.Journal(os.path.join(self.tmp.name, "h.json"), reg=self.reg)
        verb = r"Software\Classes\Directory\shell\WorkBuddy"
        self.reg.set_raw("machine", verb, "", "用 WorkBuddy 打开")
        self.reg.set_raw("machine", verb + r"\command", "", "WorkBuddy.exe %V")

    def tearDown(self):
        self.tmp.cleanup()

    def test_disable_writes_legacy_disable_and_undo(self):
        out: list[models.ClassicVerbEntry] = []
        classic._walk_verb("machine", "文件夹", r"Software\Classes\Directory\shell\WorkBuddy", "WorkBuddy", "", 0, out, self.reg)
        entry = out[0]
        self.assertTrue(entry.enabled)
        self.assertEqual(entry.display_name, "用 WorkBuddy 打开")
        op = classic.set_verb_enabled(entry, False, jrn=self.jrn, reg=self.reg)
        self.assertIsNotNone(op)
        self.assertIsNotNone(self.reg.get_value("machine", entry.key_path, "LegacyDisable"))
        self.assertIsNone(classic.set_verb_enabled(entry, False, jrn=self.jrn, reg=self.reg))
        self.jrn.undo(op.id)
        self.assertIsNone(self.reg.get_value("machine", entry.key_path, "LegacyDisable"))

    def test_enable_clears_pao_and_legacy(self):
        out: list[models.ClassicVerbEntry] = []
        classic._walk_verb("machine", "文件夹", r"Software\Classes\Directory\shell\WorkBuddy", "WorkBuddy", "", 0, out, self.reg)
        entry = out[0]
        self.reg.set_raw("machine", entry.key_path, "LegacyDisable", "")
        self.reg.set_raw("machine", entry.key_path, "ProgrammaticAccessOnly", "")
        classic.set_verb_enabled(entry, True, jrn=self.jrn, reg=self.reg)
        self.assertIsNone(self.reg.get_value("machine", entry.key_path, "LegacyDisable"))
        self.assertIsNone(self.reg.get_value("machine", entry.key_path, "ProgrammaticAccessOnly"))

    def test_child_submenu_naming(self):
        base = r"Software\Classes\Directory\shell\Enc"
        self.reg.set_raw("machine", base, "MUIVerb", "文件所有权")
        self.reg.set_raw("machine", base + r"\shell\Decrypt", "", "个人")
        out: list[models.ClassicVerbEntry] = []
        classic._walk_verb("machine", "文件夹", base, "Enc", "", 0, out, self.reg)
        self.assertEqual([e.display_name for e in out], ["文件所有权", "文件所有权 › 个人"])
        self.assertEqual([e.depth for e in out], [0, 1])


class HandlerToggleTests(unittest.TestCase):
    def test_block_handler_records_and_undo(self):
        tmp = project_tempdir("case")
        try:
            reg = FakeRegistry()
            jrn = journal.Journal(os.path.join(tmp.name, "h.json"), reg=reg)
            entry = models.HandlerEntry(
                hive="machine",
                base_label="文件夹",
                base_class="Directory",
                handler_type="ContextMenuHandlers",
                handler_type_label="上下文菜单扩展",
                handler_name="7-Zip",
                raw_key_name="7-Zip",
                key_path=r"Software\Classes\Directory\shellex\ContextMenuHandlers\7-Zip",
                clsid="{23170F69-40C1-278A-1000-000100020000}",
            )
            op = handlers.set_handler_enabled(entry, False, "user", jrn=jrn, reg=reg)
            self.assertIsNotNone(op)
            self.assertIsNotNone(reg.get_value("user", registry.BLOCKED_KEY, entry.clsid))
            jrn.undo(op.id)
            self.assertIsNone(reg.get_value("user", registry.BLOCKED_KEY, entry.clsid))
        finally:
            tmp.cleanup()


class GlobalSearchTests(unittest.TestCase):
    """全局搜索：跨三层匹配、忽略大小写与分隔符、中文功能词。"""

    def _results(self):
        m = models.ModernEntry(
            clsid="{D28D30E7-17F3-41D9-93F0-9BAE6DC4884B}",
            verb_id="OpenProjectInCodex",
            item_types=["Directory"],
            app_name="ChatGPT",
            package_family="OpenAI.Codex",
            package_full_name="OpenAI.Codex_1.0_x64__abc",
            version="1.0",
            provider="ChatGPT",
            server_kind="SurrogateServer",
            server_path="app/resources/native/windows-account.node",
        )
        v = models.ClassicVerbEntry(
            hive="machine",
            location_label="文件夹",
            key_path=r"Software\Classes\Directory\shell\WorkBuddy",
            verb_key="WorkBuddy",
            display_name="用 WorkBuddy 打开",
            raw_name="用 WorkBuddy 打开",
            command='"WorkBuddy.exe" "%V"',
            legacy_disable=False,
            programmatic_only=False,
            extended=False,
            applies_to="",
            has_shield=False,
            has_subverbs=False,
        )
        h = models.HandlerEntry(
            hive="machine",
            base_label="文件夹",
            base_class="Directory",
            handler_type="ContextMenuHandlers",
            handler_type_label="上下文菜单扩展",
            handler_name="7-Zip",
            raw_key_name="7-Zip",
            key_path=r"Software\Classes\Directory\shellex\ContextMenuHandlers\7-Zip",
            clsid="{23170F69-40C1-278A-1000-000100020000}",
            clsid_name="7-Zip Shell Extension",
            component=r"D:\ProgramFiles\7-Zip\7-zip.dll",
        )
        return search.build_results([m], [v], [h])

    def test_build_results_three_layers(self):
        results = self._results()
        self.assertEqual([r.kind for r in results], ["modern", "classic", "handler"])
        self.assertEqual(results[0].title, "ChatGPT · OpenProjectInCodex")
        self.assertIn("打开项目", results[0].info)
        self.assertIn("Win11 新式上下文菜单", results[0].detail)
        self.assertIn("显示更多选项", results[1].detail)
        self.assertEqual(search.count_kinds(results), {"modern": 1, "classic": 1, "handler": 1})

    def test_search_three_layers_and_synonyms(self):
        results = self._results()
        # 中文功能词 + 应用名 跨字段匹配新式菜单
        hits = search.search_results(results, "chatgpt 打开项目")
        self.assertEqual([(r.kind, r.title) for r in hits], [("modern", "ChatGPT · OpenProjectInCodex")])
        hits = search.search_results(results, "打开项目")
        self.assertEqual([r.kind for r in hits], ["modern"])
        # 中文原文（带空格）匹配经典菜单
        hits = search.search_results(results, "用 WorkBuddy 打开")
        self.assertEqual([r.kind for r in hits], ["classic"])
        hits = search.search_results(results, "workbuddy")
        self.assertEqual([r.kind for r in hits], ["classic"])
        # 去掉连字符后 7zip 匹配 7-Zip 扩展
        hits = search.search_results(results, "7zip")
        self.assertEqual([(r.kind, r.title) for r in hits], [("handler", "7-Zip")])
        # 按来源筛选与空查询
        self.assertEqual(search.search_results(results, "workbuddy", kind="modern"), [])
        self.assertEqual(search.search_results(results, ""), [])
        self.assertEqual(search.search_results(results, "不存在xyz"), [])

    def test_verb_hint(self):
        self.assertEqual(models.verb_hint("OpenProjectInCodex"), "打开项目")
        self.assertEqual(models.verb_hint("unknown-verb"), "")


class JournalMaintenanceTests(unittest.TestCase):
    """删除单条日志 / 清空全部日志（仅操作日志，不触碰真实注册表）。"""

    def setUp(self):
        self.tmp = project_tempdir("case")
        self.path = os.path.join(self.tmp.name, "history.json")
        self.reg = FakeRegistry()
        self.jrn = journal.Journal(self.path, reg=self.reg)

    def tearDown(self):
        self.tmp.cleanup()

    def _add(self, clsid: str):
        change = journal.make_change(
            "user", registry.BLOCKED_KEY, clsid, True, "", winreg.REG_SZ, reg=self.reg
        )
        op = self.jrn.apply(f"记录 {clsid}", "detail", [change])
        self.assertIsNotNone(op)
        return op

    def test_remove_single_record_persists(self):
        op1 = self._add("{AAAAAAAA-0000-0000-0000-000000000001}")
        op2 = self._add("{AAAAAAAA-0000-0000-0000-000000000002}")
        self.assertTrue(self.jrn.remove(op1.id))
        self.assertEqual([o.id for o in self.jrn.ops], [op2.id])
        # 仅删日志：注册表里的 Blocked 值仍在
        self.assertIsNotNone(
            self.reg.get_value("user", registry.BLOCKED_KEY, "{AAAAAAAA-0000-0000-0000-000000000001}")
        )
        reloaded = journal.Journal(self.path, reg=self.reg)
        self.assertEqual([o.id for o in reloaded.ops], [op2.id])
        self.assertFalse(self.jrn.remove("not-exist"))

    def test_clear_all_records(self):
        self._add("{BBBBBBBB-0000-0000-0000-000000000001}")
        self._add("{BBBBBBBB-0000-0000-0000-000000000002}")
        count = self.jrn.clear()
        self.assertEqual(count, 2)
        self.assertEqual(self.jrn.ops, [])
        self.assertEqual(journal.Journal(self.path, reg=self.reg).ops, [])
        # 清空只删日志，不改注册表
        self.assertIsNotNone(
            self.reg.get_value("user", registry.BLOCKED_KEY, "{BBBBBBBB-0000-0000-0000-000000000001}")
        )
        self.assertEqual(self.jrn.clear(), 0)


class FakeSettings:
    def __init__(self, **kwargs):
        self.data = {"theme": "light", "scope": "user"}
        self.data.update(kwargs)

    def get(self, key, default=None):
        return self.data.get(key, default)

    def set(self, key, value):
        self.data[key] = value


class CustomItemTests(unittest.TestCase):
    """自定义经典上下文菜单项：新增 / 编辑 / 改范围 / 删除与完整撤销（内存假注册表）。"""

    def setUp(self):
        self.tmp = project_tempdir("case")
        self.reg = FakeRegistry()
        self.jrn = journal.Journal(os.path.join(self.tmp.name, "history.json"), reg=self.reg)
        self.item = custom.CustomItem(
            verb_key="CMS_1234abcd",
            base_rel=r"Directory\Background\shell",
            name="测试打开",
            command='cmd.exe /k echo "%V"',
            icon="shell32.dll,3",
            extended=True,
            shield=True,
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_create_edit_move_delete_roundtrip(self):
        op = custom.create_item(self.item, self.jrn, self.reg)
        key = self.item.key_path
        self.assertEqual(self.reg.get_value("user", key, "")[0], "测试打开")
        self.assertEqual(self.reg.get_value("user", key, "MUIVerb")[0], "测试打开")
        self.assertEqual(self.reg.get_value("user", key, "Icon")[0], "shell32.dll,3")
        self.assertIsNotNone(self.reg.get_value("user", key, "Extended"))
        self.assertIsNotNone(self.reg.get_value("user", key, "HasLUAShield"))
        self.assertEqual(self.reg.get_value("user", key + "\\command", "")[0], 'cmd.exe /k echo "%V"')
        # 键树变更已持久化到日志
        self.assertEqual(len(journal.Journal(os.path.join(self.tmp.name, "history.json"), reg=self.reg).ops[0].key_changes), 1)

        # 撤销新增：整个键树被清除
        self.jrn.undo(op.id)
        self.assertFalse(self.reg.key_exists("user", key))

        # 重新创建并编辑（同范围）
        op = custom.create_item(self.item, self.jrn, self.reg)
        edited = custom.CustomItem(
            verb_key=self.item.verb_key,
            base_rel=self.item.base_rel,
            name="新名字",
            command='notepad.exe "%1"',
            icon="",
            extended=False,
            shield=False,
        )
        op_edit = custom.update_item(self.item, edited, self.jrn, self.reg)
        self.assertEqual(self.reg.get_value("user", key, "")[0], "新名字")
        self.assertEqual(self.reg.get_value("user", key + "\\command", "")[0], 'notepad.exe "%1"')
        self.assertIsNone(self.reg.get_value("user", key, "Icon"))
        self.assertIsNone(self.reg.get_value("user", key, "Extended"))
        self.assertIsNone(self.reg.get_value("user", key, "HasLUAShield"))

        # 修改作用范围：旧键完整快照删除，新键建立
        moved = custom.CustomItem(
            verb_key=edited.verb_key,
            base_rel=r"*\shell",
            name=edited.name,
            command=edited.command,
            icon=edited.icon,
            extended=edited.extended,
            shield=edited.shield,
        )
        op_move = custom.update_item(edited, moved, self.jrn, self.reg)
        self.assertFalse(self.reg.key_exists("user", key))
        self.assertTrue(self.reg.key_exists("user", moved.key_path))
        self.assertEqual(self.reg.get_value("user", moved.key_path + "\\command", "")[0], 'notepad.exe "%1"')
        self.jrn.undo(op_move.id)
        self.assertTrue(self.reg.key_exists("user", key))
        self.assertFalse(self.reg.key_exists("user", moved.key_path))

        # 删除：键树消失，撤销完整恢复（包括 command 子键与所有值）
        op_del = custom.delete_item(edited, self.jrn, self.reg)
        self.assertFalse(self.reg.key_exists("user", key))
        self.jrn.undo(op_del.id)
        self.assertTrue(self.reg.key_exists("user", key))
        self.assertEqual(self.reg.get_value("user", key + "\\command", "")[0], 'notepad.exe "%1"')
        self.assertEqual(self.reg.get_value("user", key, "MUIVerb")[0], "新名字")

    def test_validation_and_scope_helpers(self):
        self.assertEqual(custom.normalize_ext("PDF"), ".pdf")
        self.assertEqual(custom.resolve_scope(custom.EXT_SCOPE_LABEL, ".tar.gz")[1], r"SystemFileAssociations\.tar.gz\shell")
        with self.assertRaises(ValueError):
            custom.normalize_ext("")
        with self.assertRaises(ValueError):
            custom.normalize_ext("bad ext!")
        self.assertTrue(custom.validate_item("", "", ""))
        self.assertEqual(custom.validate_item(r"*\shell", "名称", 'app.exe "%1"'), [])
        # 键名冲突由 create_item 拒绝
        custom.create_item(self.item, self.jrn, self.reg)
        with self.assertRaises(ValueError):
            custom.create_item(self.item, self.jrn, self.reg)


class ScopeCopyTests(unittest.TestCase):
    """调整经典项作用范围：复制键树、占位符转换、可选隐藏原项、撤销。"""

    def setUp(self):
        self.tmp = project_tempdir("case")
        self.reg = FakeRegistry()
        self.jrn = journal.Journal(os.path.join(self.tmp.name, "history.json"), reg=self.reg)
        self.entry = models.ClassicVerbEntry(
            hive="machine",
            location_label="文件夹背景",
            key_path=r"Software\Classes\Directory\Background\shell\DemoTool",
            verb_key="DemoTool",
            display_name="Demo 工具",
            raw_name="Demo 工具",
            command='tool.exe "%V"',
            legacy_disable=False,
            programmatic_only=False,
            extended=False,
            applies_to="",
            has_shield=False,
            has_subverbs=False,
        )
        self.reg.set_raw("machine", self.entry.key_path, "MUIVerb", "Demo 工具")
        self.reg.set_raw("machine", self.entry.key_path, "Icon", "demo.exe,0")
        self.reg.set_raw("machine", self.entry.key_path + "\\command", "", 'tool.exe "%V"')

    def tearDown(self):
        self.tmp.cleanup()

    def test_copy_convert_hide_and_undo(self):
        op = scope_mod.copy_verb_to_scope(
            self.entry, "所有文件", self.jrn, adjust_placeholders=True, hide_original=True, reg=self.reg
        )
        new_key = r"Software\Classes\*\shell\DemoTool"
        self.assertEqual(self.reg.get_value("user", new_key + "\\command", "")[0], 'tool.exe "%1"')
        self.assertEqual(self.reg.get_value("user", new_key, "MUIVerb")[0], "Demo 工具")
        self.assertIsNotNone(self.reg.get_value("machine", self.entry.key_path, "LegacyDisable"))
        self.assertIn("%V ↔ %1", op.detail)
        self.jrn.undo(op.id)
        self.assertFalse(self.reg.key_exists("user", new_key))
        self.assertIsNone(self.reg.get_value("machine", self.entry.key_path, "LegacyDisable"))
        self.assertTrue(self.reg.key_exists("machine", self.entry.key_path))

    def test_copy_keep_original_and_conflict(self):
        op = scope_mod.copy_verb_to_scope(
            self.entry, "所有文件", self.jrn, hide_original=False, reg=self.reg
        )
        self.assertIsNone(self.reg.get_value("machine", self.entry.key_path, "LegacyDisable"))
        with self.assertRaises(ValueError):
            scope_mod.copy_verb_to_scope(self.entry, "所有文件", self.jrn, hide_original=False, reg=self.reg)
        self.assertEqual(op.title, "调整作用范围：Demo 工具")
        self.assertEqual(self.entry.depth, 0)


class ProfileTests(unittest.TestCase):
    """配置方案：采集、校验、保存加载与同步应用（内存假注册表）。"""

    def setUp(self):
        self.tmp = project_tempdir("case")
        self.reg = FakeRegistry()
        self.jrn = journal.Journal(os.path.join(self.tmp.name, "history.json"), reg=self.reg)
        blocked = registry.BLOCKED_KEY
        self.reg.set_raw("user", blocked, "{11111111-1111-1111-1111-111111111111}", "")
        self.reg.set_raw("machine", blocked, "{22222222-2222-2222-2222-222222222222}", "")
        off_key = r"Software\Classes\Directory\shell\OffVerb"
        on_key = r"Software\Classes\Directory\shell\OnVerb"
        self.reg.set_raw("machine", off_key, "", "已禁用项")
        self.reg.set_raw("machine", off_key, "LegacyDisable", "")
        self.reg.set_raw("machine", off_key + "\\command", "", "off.exe")
        self.reg.set_raw("machine", on_key, "", "启用项")
        self.reg.set_raw("machine", on_key + "\\command", "", "on.exe")
        custom.create_item(
            custom.CustomItem("CMS_aaaaaaaa", r"*\shell", "自定义A", 'notepad.exe "%1"'),
            self.jrn,
            self.reg,
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_capture_validate_and_apply_roundtrip(self):
        settings = FakeSettings(theme="dark", scope="machine")
        data = profile.capture_profile("极简模式", settings, self.reg)
        self.assertEqual(profile.validate_profile(data), [])
        self.assertEqual(data["name"], "极简模式")
        self.assertIn("{11111111-1111-1111-1111-111111111111}", data["blocked_user"])
        self.assertIn("{22222222-2222-2222-2222-222222222222}", data["blocked_machine"])
        self.assertEqual([x["key"] for x in data["disabled_verbs"]], [r"Software\Classes\Directory\shell\OffVerb"])
        self.assertEqual([x["verb_key"] for x in data["custom_items"]], ["CMS_aaaaaaaa"])
        self.assertEqual(data["preferences"], {"theme": "dark", "scope": "machine"})

        # 保存 / 读取
        path = os.path.join(self.tmp.name, "profiles", "极简模式.json")
        profile.save_profile_file(path, data)
        loaded = profile.load_profile_file(path)
        self.assertEqual(loaded["name"], "极简模式")

        # 改动当前状态：换屏蔽、反转禁用、增删自定义项
        blocked = registry.BLOCKED_KEY
        self.reg.set_value_state("user", blocked, "{11111111-1111-1111-1111-111111111111}", False)
        self.reg.set_raw("user", blocked, "{33333333-3333-3333-3333-333333333333}", "")
        self.reg.set_value_state("machine", r"Software\Classes\Directory\shell\OffVerb", "LegacyDisable", False)
        self.reg.set_raw("machine", r"Software\Classes\Directory\shell\OnVerb", "LegacyDisable", "")
        custom.delete_item(
            custom.CustomItem("CMS_aaaaaaaa", r"*\shell", "自定义A", 'notepad.exe "%1"'),
            self.jrn,
            self.reg,
        )
        custom.create_item(
            custom.CustomItem("CMS_bbbbbbbb", r"*\shell", "方案外自定义", "calc.exe"),
            self.jrn,
            self.reg,
        )
        settings2 = FakeSettings(theme="light", scope="user")

        jrn2 = journal.Journal(os.path.join(self.tmp.name, "history2.json"), reg=self.reg)
        report = profile.apply_profile(loaded, settings2, jrn2, self.reg)
        self.assertEqual(report.errors, [])
        self.assertIsNotNone(self.reg.get_value("user", blocked, "{11111111-1111-1111-1111-111111111111}"))
        self.assertIsNone(self.reg.get_value("user", blocked, "{33333333-3333-3333-3333-333333333333}"))
        self.assertIsNotNone(self.reg.get_value("machine", r"Software\Classes\Directory\shell\OffVerb", "LegacyDisable"))
        self.assertIsNone(self.reg.get_value("machine", r"Software\Classes\Directory\shell\OnVerb", "LegacyDisable"))
        self.assertTrue(self.reg.key_exists("user", r"Software\Classes\*\shell\CMS_aaaaaaaa"))
        self.assertFalse(self.reg.key_exists("user", r"Software\Classes\*\shell\CMS_bbbbbbbb"))
        self.assertEqual(settings2.data, {"theme": "dark", "scope": "machine"})
        self.assertEqual(report.preferences_changed, {"theme": "dark", "scope": "machine"})
        self.assertGreaterEqual(report.blocked_added, 1)
        self.assertGreaterEqual(report.blocked_removed, 1)
        self.assertEqual(report.custom_created, 1)
        self.assertEqual(report.custom_deleted, 1)
        self.assertEqual(report.verbs_disabled, 1)
        self.assertEqual(report.verbs_enabled, 1)

        # 再次应用：幂等，无任何变更
        report2 = profile.apply_profile(loaded, settings2, jrn2, self.reg)
        self.assertEqual(report2.errors, [])
        self.assertEqual(
            (
                report2.blocked_added,
                report2.blocked_removed,
                report2.verbs_enabled,
                report2.verbs_disabled,
                report2.custom_created,
                report2.custom_updated,
                report2.custom_deleted,
                report2.preferences_changed,
            ),
            (0, 0, 0, 0, 0, 0, 0, {}),
        )

    def test_invalid_profiles_rejected(self):
        self.assertEqual(profile.validate_profile({}) != [], True)
        self.assertTrue(profile.validate_profile({"format": "bad"}))
        bad = {
            "format": profile.PROFILE_FORMAT,
            "version": 1,
            "name": "坏方案",
            "blocked_user": "not-list",
            "disabled_verbs": [{"hive": "bad", "key": "x"}],
            "custom_items": [{"verb_key": "BADKEY", "base_rel": "bad", "name": "", "command": ""}],
            "preferences": {"theme": "blue"},
        }
        errs = profile.validate_profile(bad)
        self.assertTrue(any("blocked_user" in e for e in errs))
        self.assertTrue(any("disabled_verbs" in e for e in errs))
        self.assertTrue(any("verb_key" in e for e in errs))
        self.assertTrue(any("theme" in e for e in errs))


class DiagnosticsTests(unittest.TestCase):
    def test_extract_executable_and_missing_targets(self):
        self.assertEqual(diagnostics.extract_executable('"C:\\Program Files\\App\\a.exe" "%1"'), r"C:\Program Files\App\a.exe")
        self.assertEqual(diagnostics.extract_executable("notepad.exe %1"), "notepad.exe")
        self.assertIsNone(diagnostics.extract_executable(""))
        v = models.ClassicVerbEntry(
            hive="machine",
            location_label="文件夹",
            key_path=r"Software\Classes\Directory\shell\Broken",
            verb_key="Broken",
            display_name="坏命令",
            raw_name="坏命令",
            command='"C:\\NoSuchDir_CMS_Test\\missing.exe" "%1"',
            legacy_disable=False,
            programmatic_only=False,
            extended=False,
            applies_to="",
            has_shield=False,
            has_subverbs=False,
        )
        h = models.HandlerEntry(
            hive="machine",
            base_label="文件夹",
            base_class="Directory",
            handler_type="ContextMenuHandlers",
            handler_type_label="上下文菜单扩展",
            handler_name="BrokenExt",
            raw_key_name="BrokenExt",
            key_path=r"Software\Classes\Directory\shellex\ContextMenuHandlers\BrokenExt",
            clsid="{44444444-4444-4444-4444-444444444444}",
            component=r"C:\NoSuchDir_CMS_Test\missing.dll",
        )
        issues = diagnostics.diagnose([], [v], [h])
        cats = [(i.severity, i.category) for i in issues]
        self.assertIn((diagnostics.SEV_ERROR, "命令路径异常"), cats)
        self.assertIn((diagnostics.SEV_ERROR, "扩展组件缺失"), cats)
        self.assertEqual(issues[0].severity, diagnostics.SEV_ERROR)


class RegeditOpenTests(unittest.TestCase):
    """打开注册表编辑器必须走 ShellExecuteW('runas')（regedit 清单要求提权，普通 Popen 会 WinError 740）。"""

    def test_open_regedit_uses_runas_and_sets_lastkey(self):
        class FakeShell:
            def __init__(self):
                self.calls = []

            def ShellExecuteW(self, *args):
                self.calls.append(args)
                return 42

        fake = FakeShell()
        with mock.patch.object(shellutil.registry, "set_value") as set_value, \
                mock.patch.object(shellutil, "_shell32", fake):
            ok = shellutil.open_regedit_at("user", r"Software\Classes\*\shell\Test")
        self.assertTrue(ok)
        set_value.assert_called_once_with(
            "user",
            r"Software\Microsoft\Windows\CurrentVersion\Applets\Regedit",
            "LastKey",
            r"HKEY_CURRENT_USER\Software\Classes\*\shell\Test",
        )
        _hwnd, verb, exe, params, workdir, show = fake.calls[0]
        self.assertEqual(verb, "runas")
        self.assertTrue(exe.lower().endswith("regedit.exe"))
        self.assertIsNone(params)
        self.assertEqual(show, 1)
        self.assertEqual(shellutil.get_last_regedit_error(), "")

    def test_open_regedit_failure_reports_reason(self):
        class FakeShell:
            def ShellExecuteW(self, *args):
                return 5  # 用户取消 UAC 或策略拒绝

        with mock.patch.object(shellutil.registry, "set_value"), \
                mock.patch.object(shellutil, "_shell32", FakeShell()):
            ok = shellutil.open_regedit_at("user", r"Software\Classes\*\shell\Test")
        self.assertFalse(ok)
        self.assertIn("ShellExecuteW", shellutil.get_last_regedit_error())


class RelaunchTests(unittest.TestCase):
    """验证「以管理员身份重启」的参数拼装（不真正触发 UAC）。"""

    def test_params_do_not_repeat_executable(self):
        with mock.patch.object(shellutil.sys, "argv", [r"E:\demo\app.py"]), \
                mock.patch.object(shellutil.sys, "frozen", False, create=True):
            params = shellutil.construct_launch_params(["--page", "modern"])
        self.assertEqual(params, r"E:\demo\app.py --page modern")
        # 关键回归：参数里不能再次出现 python/pythonw.exe 本身
        self.assertNotIn("python", params.lower())

    def test_frozen_params_only_extra_args(self):
        with mock.patch.object(shellutil.sys, "frozen", True, create=True):
            params = shellutil.construct_launch_params(["--page", "backup"])
        self.assertEqual(params, "--page backup")

    def test_relaunch_calls_shellexecute_with_expected_arguments(self):
        class FakeShell:
            def __init__(self, ret):
                self.ret = ret
                self.calls = []

            def ShellExecuteW(self, *args):
                self.calls.append(args)
                return self.ret

        fake = FakeShell(42)
        with mock.patch.object(shellutil, "_shell32", fake), \
                mock.patch.object(shellutil.sys, "argv", [r"E:\demo\app.py"]):
            ok = shellutil.relaunch_as_admin(["--page", "overview"])
        self.assertTrue(ok)
        _hwnd, verb, exe, params, workdir, show = fake.calls[0]
        self.assertEqual(verb, "runas")
        self.assertEqual(exe, shellutil.sys.executable)
        self.assertEqual(params, r"E:\demo\app.py --page overview")
        self.assertEqual(workdir, r"E:\demo")
        self.assertEqual(show, 1)
        self.assertEqual(shellutil.get_last_relaunch_error(), "")

    def test_relaunch_failure_returns_false_with_message(self):
        class FakeShell:
            def ShellExecuteW(self, *args):
                return 5  # 用户取消 UAC 或权限被拒

        with mock.patch.object(shellutil, "_shell32", FakeShell()):
            ok = shellutil.relaunch_as_admin()
        self.assertFalse(ok)
        self.assertIn("ShellExecuteW", shellutil.get_last_relaunch_error())


if __name__ == "__main__":
    unittest.main(verbosity=2)
