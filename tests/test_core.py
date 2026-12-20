"""核心逻辑单元测试（全部使用假注册表/临时目录，不接触真实系统）。"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import winreg

from cms import classic, handlers, journal, models, modern, registry, search, shellutil


class FakeRegistry:
    """内存注册表：键为 (hive, key, value_name)。"""

    def __init__(self) -> None:
        self.values: dict[tuple[str, str, str], tuple[object, int]] = {}
        self.fail_on_set = False

    def get_value(self, hive, path, name=""):
        return self.values.get((hive, path, name))

    def set_value_state(self, hive, path, name, exists, data=None, reg_type=None):
        if self.fail_on_set:
            raise PermissionError("拒绝访问")
        key = (hive, path, name)
        if exists:
            self.values[key] = (data if data is not None else "", reg_type or winreg.REG_SZ)
        else:
            self.values.pop(key, None)

    def set_raw(self, hive, path, name, data, reg_type=winreg.REG_SZ):
        self.values[(hive, path, name)] = (data, reg_type)

    def enum_subkeys(self, hive, path):
        prefix = path + "\\"
        seen = []
        for (h, key, _name) in self.values:
            if h != hive or not key.startswith(prefix):
                continue
            seg = key[len(prefix):].split("\\", 1)[0]
            if seg and seg not in seen:
                seen.append(seg)
        return seen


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
        self.tmp = tempfile.TemporaryDirectory()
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
        self.tmp = tempfile.TemporaryDirectory()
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
        tmp = tempfile.TemporaryDirectory()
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
        self.tmp = tempfile.TemporaryDirectory()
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
