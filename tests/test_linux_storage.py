import asyncio
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from client_settings import edit_clients, read_clients, write_json


@unittest.skipUnless(os.name == "posix", "Linux desktop and local web server")
class StorageTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "clients.json"
        self.clients = {"one": {"alias": "一", "friends": ["同名", "另一位"], "status": "active"},
                        "two": {"alias": "二", "friends": ["同名"], "status": "active"}}
        write_json(self.path, self.clients)

    def test_concurrent_edit_preserves_newer_switch_and_damaged_file(self):
        edit_clients(self.path, lambda data: data["one"].update(disabled_friends=["同名"]))
        with self.assertRaises(ValueError):
            edit_clients(self.path, lambda data: data.clear(), expected=self.clients)
        self.assertEqual(read_clients(self.path)["one"]["disabled_friends"], ["同名"])
        for malformed in ('{', '[]', '{"one":{"friends":false}}'):
            self.path.write_text(malformed, encoding="utf-8")
            with self.assertRaises(ValueError):
                edit_clients(self.path, lambda data: data.clear())
            self.assertEqual(self.path.read_text(encoding="utf-8"), malformed)

    def test_web_updates_one_friend_and_preserves_desktop_changes(self):
        import web_server as web
        from fastapi import HTTPException

        with patch.object(web, "CONFIG_FILE", self.path), patch.object(web, "job", None), \
                patch.object(web, "LOG_FILE", self.path.with_suffix(".log")), \
                patch.object(web.subprocess, "Popen") as start:
            edit_clients(self.path, lambda data: data["two"].update(alias="新备注"))
            asyncio.run(web.toggle("one", {"friend": "同名", "enabled": False}))
            saved = read_clients(self.path)
            self.assertEqual(saved["one"]["disabled_friends"], ["同名"])
            self.assertEqual(saved["two"]["alias"], "新备注")
            self.assertNotIn("disabled_friends", saved["two"])
            asyncio.run(web.toggle("one", {"enabled": False}))
            with self.assertRaises(HTTPException):
                asyncio.run(web.run_client({"cid": "one"}))
            with self.assertRaises(HTTPException):
                asyncio.run(web.run_client({"cid": ""}))
            with self.assertRaises(HTTPException):
                asyncio.run(web.create_client({"cid": "two", "alias": "重复"}))
            start.assert_not_called()
            asyncio.run(web.toggle("one", {"enabled": True}))
            self.assertEqual(read_clients(self.path)["one"]["disabled_friends"], ["同名"])
            asyncio.run(web.run_client({"cid": "one"}))
            self.assertEqual(start.call_args.kwargs["env"]["DOUYIN_TEST_MODE"], "true")
            self.assertEqual(start.call_args.args[0][-1], "one")
            asyncio.run(web.create_client({"cid": "new_01", "alias": "新用户", "friends": ["一", "一", "二"]}))
            new = json.loads(self.path.read_text(encoding="utf-8"))["new_01"]
            self.assertEqual(new["friends"], ["一", "二"])
            self.assertEqual(new["status"], "inactive")
            asyncio.run(web.remove_client("new_01"))
            self.assertNotIn("new_01", read_clients(self.path))
