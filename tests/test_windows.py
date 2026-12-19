import ctypes
from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QProcess, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from windows_core import read_json, schedule_due, validate_clients, validate_id, worker_command, write_json
from windows_app import MainWindow, TaskController, apply_theme
from windows_core import installed_browser


class StorageTests(unittest.TestCase):
    def test_unicode_roundtrip_and_corruption_preserved(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "clients.json"
            write_json(path, {"client_001": {"alias": "中文客户 🔥"}})
            self.assertEqual(read_json(path)["client_001"]["alias"], "中文客户 🔥")
            path.write_text("broken", encoding="utf-8")
            with self.assertRaises(ValueError):
                read_json(path)
            self.assertEqual(path.read_text(), "broken")

    def test_invalid_document_and_profile_escape_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            path = directory / "clients.json"
            path.write_text("[]")
            with self.assertRaises(ValueError):
                read_json(path)
            for profile in ("../outside", str(directory), str(directory.parent / "outside")):
                with self.assertRaises(ValueError):
                    validate_clients({"client_1": {"user_data_dir": profile}}, directory)
            with self.assertRaises(ValueError):
                validate_clients({"client_1": {"friends": "not a list"}}, directory)
            validate_clients({"client_1": {"user_data_dir": "user_data_client_1", "friends": ["好友"]}}, directory)

    def test_system_browser_discovery(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, {"ProgramFiles": root}, clear=True):
            self.assertIsNone(installed_browser())
            for browser in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe"):
                path = Path(root) / browser
                path.parent.mkdir(parents=True)
                path.touch()
                self.assertEqual(installed_browser(), str(path))

    def test_client_ids(self):
        for cid in ("../test", "a/b", "a\\b", "", "a" * 65):
            with self.assertRaises(ValueError):
                validate_id(cid)
        validate_id("client_001-A")

    def test_windows_profile_collisions_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(ValueError):
                validate_clients({"Client_A": {}, "client_a": {}}, Path(temp))
            with self.assertRaises(ValueError):
                validate_clients({"a": {"user_data_dir": "same"}, "b": {"user_data_dir": "same"}}, Path(temp))

    def test_frozen_command_does_not_start_gui_recursively(self):
        with patch.object(sys, "frozen", True, create=True), patch.object(sys, "executable", str(ROOT / "dist" / "SparkAssistant.exe")):
            command = worker_command("run", "client_001")
        self.assertEqual(Path(command[0]).name, "SparkWorker.exe")
        self.assertEqual(command[1:], ["run", "client_001"])


class ScheduleTests(unittest.TestCase):
    def test_daily_and_catchup(self):
        settings = {"schedule_enabled": True, "schedule_time": "09:30"}
        self.assertFalse(schedule_due(settings, datetime(2026, 9, 27, 9, 29)))
        self.assertTrue(schedule_due(settings, datetime(2026, 9, 27, 9, 30)))
        self.assertTrue(schedule_due(settings, datetime(2026, 9, 27, 23, 0)))
        settings["last_scheduled_date"] = "2026-09-27"
        self.assertFalse(schedule_due(settings, datetime(2026, 9, 27, 23, 0)))
        self.assertTrue(schedule_due(settings, datetime(2026, 9, 28, 10, 0)))
        settings["schedule_enabled"] = False
        self.assertFalse(schedule_due(settings, datetime(2026, 9, 28, 10, 0)))

    def test_invalid_time_does_not_fire(self):
        for invalid in ("25:00", "9:30", "09:60", None, [], ""):
            self.assertFalse(schedule_due({"schedule_enabled": True, "schedule_time": invalid}, datetime.now()))


class QtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        apply_theme(cls.app)

    def wait_until(self, condition, timeout=10):
        end = time.monotonic() + timeout
        while not condition() and time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.01)
        self.assertTrue(condition(), "Timed out waiting for Qt event")

    def test_controller_unicode_progress_and_failure(self):
        with tempfile.TemporaryDirectory() as temp:
            controller = TaskController(Path(temp))
            logs, progress, completed = [], [], []
            controller.log.connect(logs.append)
            controller.progress.connect(progress.append)
            controller.completed.connect(completed.append)
            script = "import sys; print('中文 🔥'); print('SPARK_PROGRESS:{\"percent\": 42, \"text\": \"测试\"}'); sys.exit(2)"
            with patch("windows_app.worker_command", return_value=[sys.executable, "-X", "utf8", "-c", script]):
                self.assertTrue(controller.start([("run", "client_001", "客户")]))
                self.assertFalse(controller.start([("run", "client_001", "重复")]))
                self.wait_until(lambda: not controller.busy)
            self.assertTrue(any("中文 🔥" in line for line in logs))
            self.assertTrue(any(value.get("percent") == 42 for value in progress))
            self.assertEqual(controller.failed, 1)
            self.assertIn("需要处理", completed[-1])

    def test_missing_worker_recovers_controls(self):
        with tempfile.TemporaryDirectory() as temp:
            controller = TaskController(Path(temp))
            with patch("windows_app.worker_command", return_value=[str(Path(temp) / "missing.exe")]):
                controller.start([("check", "", "check")])
                self.wait_until(lambda: not controller.busy)
            self.assertEqual(controller.failed, 1)
            self.assertIsNone(controller.process)

    def test_stop_clears_queue_during_delay(self):
        with tempfile.TemporaryDirectory() as temp:
            controller = TaskController(Path(temp))
            with patch("windows_app.worker_command", return_value=[sys.executable, "-c", "print('done')"]):
                controller.start([("check", "", "one"), ("check", "", "two")])
                self.wait_until(lambda: controller.next_timer.isActive())
                controller.stop()
            self.assertFalse(controller.busy)
            self.assertFalse(controller.queue)
            self.assertFalse(controller.next_timer.isActive())
            self.assertEqual(controller.index, 1)

    @unittest.skipUnless(sys.platform == "win32", "Windows Job Object test")
    def test_stop_kills_owned_child_process(self):
        with tempfile.TemporaryDirectory() as temp:
            script = Path(temp) / "worker.py"
            script.write_text(
                "import sys, subprocess, time\n"
                f"sys.path.insert(0, {str(ROOT)!r})\n"
                "from windows_core import contain_worker_processes\n"
                "job = contain_worker_processes()\n"
                "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
                "print('CHILD:' + str(child.pid), flush=True)\n"
                "time.sleep(60)\n", encoding="utf-8")
            controller = TaskController(Path(temp))
            logs = []
            controller.log.connect(logs.append)
            with patch("windows_app.worker_command", return_value=[sys.executable, str(script)]):
                controller.start([("check", "", "cancel")])
                self.wait_until(lambda: any(line.startswith("CHILD:") for line in logs))
                pid = int(next(line[6:] for line in logs if line.startswith("CHILD:")))
                kernel = ctypes.WinDLL("kernel32", use_last_error=True)
                kernel.OpenProcess.restype = ctypes.c_void_p
                kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
                kernel.CloseHandle.argtypes = [ctypes.c_void_p]
                handle = kernel.OpenProcess(0x100000, False, pid)
                self.assertTrue(handle)
                try:
                    controller.stop()
                    self.wait_until(lambda: not controller.busy)
                    self.assertEqual(kernel.WaitForSingleObject(handle, 5000), 0)
                finally:
                    kernel.CloseHandle(handle)
            self.assertTrue(controller.cancelled)

    def test_switches_mouse_keyboard_filter_and_reopen(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            write_json(directory / "clients.json", {
                "one": {"friends": ["小林", "阿宁"], "status": "active"},
                "two": {"friends": ["小林"], "status": "inactive"},
                "three": {"friends": ["Alice"], "status": "active"},
            })
            window = MainWindow(directory)
            window.tray.hide()
            window.timer.stop()
            window.show()
            self.app.processEvents()
            try:
                friends = window.friend_list
                row = friends.item(0)
                QTest.mouseClick(friends.viewport(), Qt.MouseButton.LeftButton,
                                 pos=friends.visualItemRect(row).center())
                self.assertEqual(row.checkState(), Qt.CheckState.Unchecked)
                self.assertIn("1/2", window.friend_summary.text())
                self.assertEqual(read_json(directory / "clients.json")["one"]["disabled_friends"], ["小林"])
                window.friend_search.setText("阿宁")
                self.assertTrue(row.isHidden())
                self.assertFalse(friends.item(1).isHidden())
                friends.setCurrentRow(1)
                QTest.keyClick(friends, Qt.Key.Key_Space)
                self.assertIn("0/2", window.friend_summary.text())
                self.assertFalse(window.run_button.isEnabled())
                self.assertEqual([job[1] for job in window.active_jobs()], ["three"])
                with patch.object(window.controller, "start") as start:
                    window.run_selected()
                    start.assert_not_called()
                QTest.keyClick(friends, Qt.Key.Key_Space)
                self.assertTrue(window.run_button.isEnabled())
                window.friend_search.clear()
                window.toggle_button.click()
                self.assertFalse(window.run_button.isEnabled())
                window.toggle_button.click()
                self.assertTrue(window.run_button.isEnabled())
                self.assertEqual(friends.item(0).checkState(), Qt.CheckState.Unchecked)
                window.list.setCurrentRow(1)
                self.assertEqual(friends.item(0).text(), "小林")
                self.assertEqual(friends.item(0).checkState(), Qt.CheckState.Checked)
            finally:
                window.hide()
                window.close_logs()
                window.deleteLater()
            reopened = MainWindow(directory)
            try:
                self.assertEqual(reopened.friend_list.item(0).checkState(), Qt.CheckState.Unchecked)
                self.assertEqual(reopened.friend_list.item(1).checkState(), Qt.CheckState.Checked)
            finally:
                reopened.timer.stop()
                reopened.tray.hide()
                reopened.close_logs()
                reopened.deleteLater()

    def test_first_run_starts_empty_and_skips_retained_profiles(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            (directory / "user_data_client_001").mkdir()
            window = MainWindow(directory)
            try:
                self.assertEqual(window.list.count(), 0)
                self.assertFalse((directory / "clients.json").exists())
                self.assertEqual(window.next_id(), "client_002")
                self.assertTrue(window.add_button.isEnabled())
                self.assertTrue(window.import_button.isEnabled())
                self.assertFalse(window.batch_button.isEnabled())
                self.assertFalse(window.run_button.isEnabled())
                self.assertTrue(window.test.isChecked())
                self.assertTrue(window.timer.isActive())
            finally:
                window.timer.stop()
                window.tray.hide()
                window.close_logs()
                window.deleteLater()

    def test_filter_clears_hidden_selection_and_preserves_batch_scope(self):
        with tempfile.TemporaryDirectory() as temp:
            window = MainWindow(Path(temp))
            window.tray.hide()
            window.timer.stop()
            self.addCleanup(window.deleteLater)
            self.assertFalse(window.controller.busy)
            self.assertTrue(window.save_clients({
                "one": {"alias": "ALICE", "friends": ["小林"], "status": "active"},
                "two": {"alias": "Bob", "status": "inactive"},
            }))
            window.refresh("one")
            for query in (" alice ", "ONE", "小林"):
                window.search.setText(query)
                self.assertEqual(window.selected_id(), "one")
                self.assertTrue(window.list.item(1).isHidden())
            window.status_filter.setCurrentIndex(2)
            self.assertIsNone(window.selected_id())
            self.assertFalse(window.run_button.isEnabled())
            self.assertIn("0/2", window.count.text())
            self.assertEqual(window.active_jobs(), [("run", "one", "ALICE")])
            window.close_logs()

    def test_ui_crud_schedule_once_and_busy_guard(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            window = MainWindow(directory)
            window.tray.hide()
            window.timer.stop()
            self.assertTrue(window.test.isChecked())
            self.assertFalse(window.run_button.isEnabled())
            self.assertTrue(window.save_clients({"client_001": {"alias": "测试客户", "friends": ["好友"], "status": "active"}}))
            window.refresh("client_001")
            self.assertTrue(window.run_button.isEnabled())
            window.toggle_client()
            self.assertEqual(read_json(directory / "clients.json")["client_001"]["status"], "inactive")
            window.toggle_client()
            window.settings.update(schedule_enabled=True, schedule_time="00:00")
            with patch.object(window.controller, "start", return_value=True) as start:
                window.controller.busy = True
                window.check_schedule()
                start.assert_not_called()
                window.controller.busy = False
                window.check_schedule()
                window.check_schedule()
                self.assertEqual(start.call_count, 1)
                self.assertEqual(start.call_args.args[1:], (True, False))
            self.assertEqual(read_json(directory / "settings.json")["last_scheduled_date"], datetime.now().date().isoformat())
            self.assertFalse(schedule_due(read_json(directory / "settings.json"), datetime.now()))
            window.hide()
            window.close_logs()
            window.deleteLater()
            self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
