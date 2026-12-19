import asyncio
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from client_settings import enabled_friends, friend_names, set_friend_enabled, targets, update_friends, write_json
import runner
import scheduler


class ClientSettingsTests(unittest.TestCase):
    def setUp(self):
        self.client = {"alias": "花店", "status": "active", "friends": ["小林", "小林同学", "阿宁"]}

    def test_legacy_names_and_independent_toggles(self):
        original = self.client
        self.assertEqual(targets(original), original["friends"])
        changed = set_friend_enabled(original, "小林同学", False)
        self.assertEqual(targets(changed), ["小林", "阿宁"])
        self.assertEqual(friend_names(changed), original["friends"])
        self.assertNotIn("disabled_friends", original)
        self.assertFalse(targets({**changed, "status": "inactive"}))
        self.assertEqual(enabled_friends({**changed, "status": "inactive"}), ["小林", "阿宁"])
        self.assertEqual(targets(set_friend_enabled(changed, "小林同学", True)), original["friends"])

    def test_edit_preserves_disabled_names_and_drops_removed_ones(self):
        paused = set_friend_enabled(self.client, "小林", False)
        edited = update_friends(paused, [" 阿宁 ", "小林", "阿宁", " ", "新,朋友"])
        self.assertEqual(targets(edited), ["阿宁", "新,朋友"])
        self.assertEqual(edited["alias"], "花店")
        self.assertEqual(update_friends(edited, ["阿宁"])["disabled_friends"], [])
        with self.assertRaises(ValueError):
            set_friend_enabled(self.client, "陌生人", False)
        with self.assertRaises(ValueError):
            targets({**self.client, "disabled_friends": "bad"})

    def test_skip_before_opening_browser_or_progress_window(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "clients.json"
            write_json(path, {"one": {**self.client, "disabled_friends": self.client["friends"]},
                              "two": {**self.client, "status": "inactive"}})
            with patch.object(runner, "CONFIG_FILE", path), patch.object(runner, "init_progress") as progress, \
                    patch.object(runner, "async_playwright") as playwright:
                with redirect_stdout(StringIO()) as output:
                    for cid in ("one", "two"):
                        asyncio.run(runner.main(cid))
                self.assertEqual(output.getvalue().count("跳过"), 2)
                progress.assert_not_called()
                playwright.assert_not_called()

    def test_scheduler_excludes_paused_and_empty(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "clients.json"
            write_json(path, {"one": {**self.client, "disabled_friends": self.client["friends"]},
                              "two": {**self.client, "status": "inactive"},
                              "three": set_friend_enabled(self.client, "小林", False)})
            with patch.object(scheduler, "CONFIG_FILE", path), patch.object(scheduler.time, "sleep"), \
                    patch.object(scheduler.subprocess, "run") as run:
                with redirect_stdout(StringIO()) as output:
                    scheduler.main()
                self.assertIn("three", output.getvalue())
                run.assert_called_once()
                self.assertEqual(run.call_args.args[0][-1], "three")
                self.assertEqual(run.call_args.kwargs["env"]["BATCH_TOTAL"], "1")
