import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


@unittest.skipUnless(os.name == "posix" and os.getenv("DISPLAY"), "Requires GTK and X11")
class GtkTests(unittest.TestCase):
    def test_filter_and_toggle(self):
        import gui_gtk as gui

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "clients.json"
            path.write_text(json.dumps({
                "one": {"alias": "ALICE", "friends": ["小林"], "status": "active"},
                "two": {"alias": "Bob", "status": "inactive"},
            }), encoding="utf-8")
            with patch.object(gui, "CONFIG_FILE", str(path)):
                app = gui.MyApp()
                app.register()
                window = gui.DouyinApp(app)
                self.addCleanup(window.destroy)
                window.present()
                first = window.listbox.get_row_at_index(0)
                window.listbox.select_row(first)
                self.assertTrue(window.single_button.get_sensitive())
                friend = window.friend_box.get_first_child().get_last_child()
                friend.set_active(False)
                self.assertFalse(window.single_button.get_sensitive())
                self.assertFalse(window.batch_button.get_sensitive())
                self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["one"]["disabled_friends"], ["小林"])
                window.load_clients()
                first = window.listbox.get_row_at_index(0)
                self.assertEqual(window.selected_cid, "one")
                friend = window.friend_box.get_first_child().get_last_child()
                self.assertFalse(friend.get_active())
                friend.set_active(True)
                self.assertTrue(window.single_button.get_sensitive())
                with patch.object(gui, "edit_clients", side_effect=OSError("read only")):
                    friend.set_active(False)
                self.assertTrue(friend.get_active())
                self.assertTrue(window.single_button.get_sensitive())
                window.search.set_text(" 小林 ")
                self.assertEqual(window.count.get_text(), "客户 1/2")
                self.assertEqual(window.selected_cid, "one")
                window.status_filter.set_selected(2)
                self.assertIsNone(window.selected_cid)
                self.assertFalse(first.get_visible())
                window.status_filter.set_selected(1)
                window.listbox.select_row(first)
                switch = first.get_child().get_first_child().get_next_sibling()
                switch.set_active(False)
                self.assertIsNone(window.selected_cid)
                self.assertEqual(window.count.get_text(), "客户 0/2")
                self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["one"]["status"], "inactive")

    def test_schedule_only_manages_this_apps_entry(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        import gui_gtk as gui

        own = f"30 9 * * * cd /tmp && DOUYIN_HEADLESS=true python {Path(gui.__file__).parent}/scheduler.py >> cron.log 2>&1"
        other = "0 8 * * * python /other-project/scheduler.py\n# personal notes\n\n"
        dialog = Mock()
        dialog.own_cron = gui.SettingsDialog.own_cron
        dialog.read_cron.return_value = other + own + "\n"
        dialog.switch_cron.get_active.return_value = False
        dialog.switch_autostart.get_active.return_value = False
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {"HOME": temp}), \
                patch.object(gui.shutil, "which", return_value="/usr/bin/crontab"), \
                patch.object(gui.subprocess, "run", return_value=SimpleNamespace(returncode=0)) as run:
            gui.SettingsDialog.apply_settings(dialog)
            self.assertEqual(run.call_args.kwargs["input"], other)
            run.reset_mock()
            dialog.read_cron.side_effect = OSError("permission denied")
            with self.assertRaises(OSError):
                gui.SettingsDialog.apply_settings(dialog)
            run.assert_not_called()
