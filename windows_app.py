"""Native Windows desktop application for Douyin Spark Assistant."""
from __future__ import annotations

import codecs
import hashlib
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import sys
from client_filter import STATUS_LABELS, matches_client
from client_settings import enabled_friends, friend_names, set_friend_enabled, targets, update_friends
from datetime import datetime

from PySide6.QtCore import QLockFile, QObject, QSignalBlocker, QProcess, QProcessEnvironment, QTime, QTimer, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
    QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QProgressBar,
    QSizePolicy, QSplitter, QSystemTrayIcon, QTimeEdit, QVBoxLayout, QWidget,
)

from windows_core import (
    VERSION, data_directory, is_autostart_enabled, read_json, schedule_due,
    set_autostart, validate_clients, validate_id, worker_command, write_json,
)


from fluent_ui import (
    ClientDelegate, FriendDelegate, Switch, app_icon, apply_theme, button, icon, label, panel, section,
)


class TaskController(QObject):
    log = Signal(str)
    progress = Signal(dict)
    busy_changed = Signal(bool)
    completed = Signal(str)

    def __init__(self, directory, parent=None):
        super().__init__(parent)
        self.directory = directory
        self.process = None
        self.queue = []
        self.busy = False
        self.cancelled = False
        self.failed = 0
        self.index = 0
        self.total = 0
        self.next_timer = QTimer(self)
        self.next_timer.setSingleShot(True)
        self.next_timer.timeout.connect(self._next)

    def start(self, jobs, test_mode=True, show_browser=True):
        if self.busy or not jobs:
            return False
        self.queue = list(jobs)
        self.total = len(jobs)
        self.index = self.failed = 0
        self.cancelled = False
        self.test_mode = test_mode
        self.show_browser = show_browser
        self.busy = True
        self.busy_changed.emit(True)
        self._next()
        return True

    def _next(self):
        if not self.queue or self.cancelled:
            self._finish()
            return
        mode, cid, alias = self.queue.pop(0)
        self.index += 1
        self.log.emit(f"开始：{alias}  ·  {self.index}/{self.total}")
        self.progress.emit({"percent": 0, "text": f"{alias} · 启动中"})
        process = QProcess(self)
        self.process = process
        self.decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self.buffer = ""
        environment = QProcessEnvironment.systemEnvironment()
        for key, value in {
            "SPARK_DATA_DIR": str(self.directory), "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1",
            "DOUYIN_HEADLESS": "false" if self.show_browser else "true",
            "DOUYIN_TEST_MODE": "true" if self.test_mode else "false",
            "CLIENT_ALIAS": alias,
        }.items():
            environment.insert(key, value)
        process.setProcessEnvironment(environment)
        # The worker enters SPARK_DATA_DIR after startup. Keep the executable directory independent of customer data.
        process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        process.readyReadStandardOutput.connect(self._read)
        process.finished.connect(self._ended)
        process.errorOccurred.connect(self._error)
        command = worker_command(mode, *([cid] if cid else []))
        process.start(command[0], command[1:])

    def _read(self):
        if self.process:
            self.buffer += self.decoder.decode(bytes(self.process.readAllStandardOutput()))
            while "\n" in self.buffer:
                line, self.buffer = self.buffer.split("\n", 1)
                self._line(line.rstrip("\r"))

    def _line(self, line):
        if line.startswith("SPARK_PROGRESS:"):
            try:
                self.progress.emit(json.loads(line[len("SPARK_PROGRESS:"):]))
                return
            except (ValueError, TypeError):
                pass
        if line:
            self.log.emit(line)

    def _error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.log.emit("无法启动任务：" + self.process.errorString())
            self._ended(1, QProcess.ExitStatus.CrashExit)

    def _ended(self, code, status):
        if self.process is None:
            return
        self._read()
        self.buffer += self.decoder.decode(b"", final=True)
        if self.buffer:
            self._line(self.buffer)
        process, self.process = self.process, None
        process.deleteLater()
        if not self.cancelled:
            if code == 2:
                self.failed += 1
                self.log.emit("需要重新登录或完成验证。请选择该客户，点击「登录 / 浏览器」。")
            elif code != 0 or status == QProcess.ExitStatus.CrashExit:
                self.failed += 1
                self.log.emit(f"任务未完成（退出码 {code}），请查看上方日志。")
            else:
                self.log.emit("当前任务已结束。")
        if self.queue and not self.cancelled:
            self.log.emit("等待 5 秒后处理下一位客户…")
            self.next_timer.start(5000)
        else:
            self._finish()

    def _finish(self):
        self.busy = False
        self.busy_changed.emit(False)
        result = "任务已停止" if self.cancelled else (f"任务结束，{self.failed} 项需要处理" if self.failed else "任务已完成")
        self.completed.emit(result)

    def stop(self):
        if not self.busy:
            return
        self.cancelled = True
        self.queue.clear()
        self.next_timer.stop()
        if self.process and self.process.state() != QProcess.ProcessState.NotRunning:
            # Worker Job Object closes all its Chromium descendants on exit.
            self.process.kill()
        else:
            self._finish()

    def shutdown(self):
        self.stop()
        if self.process:
            self.process.waitForFinished(5000)


class ClientDialog(QDialog):
    def __init__(self, parent, cid="", client=None):
        super().__init__(parent)
        client = client or {}
        self.setWindowTitle("编辑客户" if cid else "添加客户")
        self.resize(490, 460)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(16)
        layout.addWidget(label(self.windowTitle(), "title"))
        form = QFormLayout()
        form.setSpacing(12)
        self.cid = QLineEdit(cid or parent.next_id())
        self.cid.setReadOnly(bool(cid))
        self.alias = QLineEdit(client.get("alias", ""))
        self.alias.setPlaceholderText("例如：张同学")
        self.friends = QPlainTextEdit("\n".join(client.get("friends", [])))
        self.friends.setPlaceholderText("每行一个好友昵称，与抖音聊天列表中的名称保持一致")
        self.active = QCheckBox("启用此客户（单独、批量和定时任务）")
        self.active.setChecked(not cid or client.get("status") == "active")
        form.addRow("客户 ID", self.cid)
        form.addRow("备注名", self.alias)
        form.addRow("好友名单", self.friends)
        form.addRow("", self.active)
        layout.addLayout(form)
        hint = label("每行一个完整昵称。新增昵称默认启用，保存后在工作台单独勾选或暂停好友。", "muted")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("保存")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        buttons.button(QDialogButtonBox.StandardButton.Save).setObjectName("primary")
        buttons.accepted.connect(self.validate)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def validate(self):
        try:
            validate_id(self.cid.text().strip())
            if not self.alias.text().strip():
                raise ValueError("请填写备注名。")
        except ValueError as error:
            QMessageBox.warning(self, "请检查信息", str(error))
            return
        self.accept()

    def values(self):
        cid = self.cid.text().strip()
        return cid, {"alias": self.alias.text().strip(),
                     "friends": list(dict.fromkeys(line.strip() for line in self.friends.toPlainText().splitlines() if line.strip())),
                     "status": "active" if self.active.isChecked() else "inactive"}


class SettingsDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("自动化设置")
        self.resize(480, 380)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(15)
        layout.addWidget(label(self.windowTitle(), "title"))
        self.autostart = QCheckBox("登录 Windows 后自动启动到托盘")
        self.autostart.setChecked(is_autostart_enabled())
        self.enabled = QCheckBox("每天定时执行所有已启用客户")
        self.enabled.setChecked(parent.settings.get("schedule_enabled", False))
        self.time = QTimeEdit(QTime.fromString(parent.settings.get("schedule_time", "09:30"), "HH:mm"))
        self.time.setDisplayFormat("HH:mm")
        self.test = QCheckBox("定时任务使用测试模式（不发送）")
        self.test.setChecked(parent.settings.get("schedule_test_mode", True))
        for item in (self.autostart, self.enabled, self.time, self.test):
            layout.addWidget(item)
        note = label("定时任务需要电脑开机且助手保持运行（可在托盘中）。\n当天错过时间会在启动或恢复后补跑一次；执行中则排到空闲后。", "muted")
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("保存")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        buttons.button(QDialogButtonBox.StandardButton.Save).setObjectName("primary")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class MainWindow(QMainWindow):
    def __init__(self, directory):
        super().__init__()
        self.directory = directory
        self.clients = validate_clients(read_json(directory / "clients.json"), directory)
        self.settings = read_json(directory / "settings.json")
        self.setWindowTitle(f"火花助手 · Windows {VERSION}")
        self.setWindowIcon(app_icon())
        self.resize(1140, 790)
        self.setMinimumSize(920, 640)
        self.logger = logging.Logger("spark.windows")
        self.logger.setLevel(logging.INFO)
        handler = RotatingFileHandler(directory / "douyin_playwright.log", maxBytes=5_000_000, backupCount=3, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(message)s", datefmt="%Y-%m-%d %H:%M:%S"))
        self.logger.addHandler(handler)
        self.controller = TaskController(directory, self)
        self.controller.log.connect(self.append_log)
        self.controller.progress.connect(self.update_progress)
        self.controller.busy_changed.connect(self.set_busy)
        self.controller.completed.connect(self.task_complete)
        self.build_ui()
        self.build_tray()
        self.refresh()
        self.append_log("欢迎使用火花助手 Windows 版。添加客户 → 扫码登录 → 填写好友 → 测试或执行。")
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check_schedule)
        self.timer.start(15000)

    def close_logs(self):
        for handler in self.logger.handlers[:]:
            self.logger.removeHandler(handler)
            handler.close()

    def build_ui(self):
        splitter = QSplitter()
        splitter.setChildrenCollapsible(False)
        self.setCentralWidget(splitter)
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setMinimumWidth(244)
        sidebar.setMaximumWidth(390)
        left = QVBoxLayout(sidebar)
        left.setContentsMargins(16, 22, 16, 16)
        left.setSpacing(12)
        brand = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(self.windowIcon().pixmap(36, 36))
        brand.addWidget(logo)
        brand.addWidget(label("火花助手", "brand"))
        brand.addStretch()
        left.addLayout(brand)
        left.addSpacing(5)
        self.search = QLineEdit()
        self.search.addAction(icon("search", "muted"), QLineEdit.ActionPosition.LeadingPosition)
        self.search.setPlaceholderText("搜索客户、ID 或好友")
        self.search.textChanged.connect(self.filter_clients)
        self.search.setClearButtonEnabled(True)
        left.addWidget(self.search)
        filters = QHBoxLayout()
        self.status_filter = QComboBox()
        self.status_filter.addItems(STATUS_LABELS)
        self.status_filter.currentIndexChanged.connect(self.filter_clients)
        self.status_filter.setAccessibleName("客户启用状态")
        self.count = label("客户", "muted")
        filters.addWidget(self.status_filter)
        filters.addStretch()
        filters.addWidget(self.count)
        left.addLayout(filters)
        self.list = QListWidget()
        self.list.setAccessibleName("客户列表")
        self.list.setMouseTracking(True)
        self.list.setItemDelegate(ClientDelegate(self.list))
        self.list.setUniformItemSizes(True)
        self.list.currentItemChanged.connect(self.selection_changed)
        left.addWidget(self.list, 1)
        self.add_button = button("添加客户", self.add_client, glyph="person_add")
        self.import_button = button("导入名单", self.import_clients, "flat", "arrow_import")
        left.addWidget(self.add_button)
        left.addWidget(self.import_button)
        left.addWidget(button("数据文件夹", lambda: QDesktopServices.openUrl(
            QUrl.fromLocalFile(str(self.directory))), "flat", "folder_open"))
        bottom = QHBoxLayout()
        bottom.addWidget(button("设置", self.configure, "flat", "settings"))
        bottom.addStretch()
        bottom.addWidget(button("退出", self.quit_app, "flat", "power"))
        left.addLayout(bottom)
        left.addWidget(label(f"版本 {VERSION}", "muted"))
        splitter.addWidget(sidebar)

        content = QWidget()
        right = QVBoxLayout(content)
        right.setContentsMargins(24, 21, 24, 16)
        right.setSpacing(14)
        heading = QHBoxLayout()
        identity = QVBoxLayout()
        identity.setSpacing(3)
        self.detail = label("", "title")
        self.detail.setMinimumWidth(1)
        self.detail.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.client_id = label("", "muted")
        self.client_id.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        identity.addWidget(self.detail)
        identity.addWidget(self.client_id)
        heading.addLayout(identity, 1)
        self.toggle_button = Switch()
        self.edit_button = button("编辑客户", self.edit_client, glyph="edit")
        self.delete_button = button("", self.delete_client, "danger", "delete", "移除当前客户")
        self.toggle_button.clicked.connect(self.toggle_client)
        heading.addWidget(self.toggle_button)
        heading.addSpacing(8)
        heading.addWidget(self.edit_button)
        heading.addWidget(self.delete_button)
        right.addLayout(heading)

        people = panel(right, 3)
        header = section(people, "好友名单", "people")
        self.friend_summary = label("", "muted")
        header.addWidget(self.friend_summary)
        header.addStretch()
        self.friend_search = QLineEdit()
        self.friend_search.setMaximumWidth(184)
        self.friend_search.setPlaceholderText("搜索当前好友")
        self.friend_search.setClearButtonEnabled(True)
        self.friend_search.addAction(icon("search", "muted"), QLineEdit.ActionPosition.LeadingPosition)
        self.friend_search.textChanged.connect(self.filter_friends)
        header.addWidget(self.friend_search)
        self.friend_list = QListWidget()
        self.friend_list.setAccessibleName("好友开关，按空格键切换")
        self.friend_list.setMinimumHeight(82)
        self.friend_list.setItemDelegate(FriendDelegate(self.friend_list))
        self.friend_list.setMouseTracking(True)
        self.friend_list.setUniformItemSizes(True)
        self.friend_list.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.friend_list.itemChanged.connect(self.change_friend)
        people.addWidget(self.friend_list, 1)
        self.empty_friends = label("", "muted")
        self.empty_friends.setAlignment(Qt.AlignmentFlag.AlignCenter)
        people.addWidget(self.empty_friends, 1)

        tasks = panel(right)
        options = section(tasks, "任务控制", "play_circle")
        self.state = label("准备就绪", "status")
        options.addWidget(self.state)
        options.addStretch()
        self.test = QCheckBox("测试模式（不发送）")
        self.test.setChecked(self.settings.get("test_mode", True))
        self.visible_browser = QCheckBox("显示浏览器")
        self.visible_browser.setChecked(self.settings.get("show_browser", True))
        options.addWidget(self.test)
        options.addSpacing(8)
        options.addWidget(self.visible_browser)
        actions = QHBoxLayout()
        self.run_button = button("执行当前", self.run_selected, "primary", "play_20_filled")
        self.batch_button = button("执行全部已启用客户", self.run_all, glyph="play_multiple_16_regular")
        self.browser_button = button("登录 / 浏览器", self.open_browser, glyph="globe")
        self.stop_button = button("停止", self.controller.stop, "danger", "stop")
        self.stop_button.setEnabled(False)
        for item in (self.run_button, self.batch_button, self.browser_button):
            actions.addWidget(item)
        actions.addStretch()
        actions.addWidget(self.stop_button)
        tasks.addLayout(actions)
        self.progress_text = label("等待任务", "muted")
        self.progress_text.setWordWrap(True)
        tasks.addWidget(self.progress_text)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setFixedHeight(4)
        self.progress.setTextVisible(False)
        tasks.addWidget(self.progress)

        records = panel(right, 2)
        tools = section(records, "运行记录", "document_bullet_list")
        tools.addStretch()
        self.check_button = button("浏览器自检", self.browser_check, "flat", "shield_checkmark")
        tools.addWidget(self.check_button)
        tools.addWidget(button("", self.copy_logs, "flat", "copy", "复制运行记录"))
        tools.addWidget(button("", lambda: self.logs.clear(), "flat", "broom", "清空显示"))
        self.logs = QPlainTextEdit()
        self.logs.setObjectName("logs")
        self.logs.setReadOnly(True)
        self.logs.setMaximumBlockCount(3000)
        self.logs.setMinimumHeight(55)
        self.logs.setPlaceholderText("记录已清空")
        records.addWidget(self.logs, 1)
        foot = QHBoxLayout()
        clock = QLabel()
        clock.setPixmap(icon("clock", "muted").pixmap(16, 16))
        foot.addWidget(clock)
        self.schedule_label = label("", "muted")
        self.schedule_label.setWordWrap(True)
        foot.addWidget(self.schedule_label, 1)
        right.addLayout(foot)
        splitter.addWidget(content)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([288, 850])

    def copy_logs(self):
        QApplication.clipboard().setText(self.logs.toPlainText())

    def build_tray(self):
        self.tray = QSystemTrayIcon(self.windowIcon(), self)
        self.tray.setToolTip("火花助手")
        menu = QMenu(self)
        menu.addAction("打开工作台", self.reveal)
        menu.addAction("停止当前任务", self.controller.stop)
        menu.addSeparator()
        menu.addAction("退出火花助手", self.quit_app)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda reason: self.reveal() if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick) else None)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()

    def reveal(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def selected_id(self):
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item and not item.isHidden() else None

    def next_id(self):
        number = 1
        existing = {cid.casefold() for cid in self.clients}
        while (f"client_{number:03d}" in existing or
               (self.directory / f"user_data_client_{number:03d}").exists()):
            number += 1
        return f"client_{number:03d}"

    def refresh(self, select=None):
        cid = select or self.selected_id()
        self.list.clear()
        for key, client in self.clients.items():
            status = "已启用" if client.get("status") == "active" else "已暂停"
            item = QListWidgetItem(f"{client.get('alias', key)}\n{key}  ·  {len(friend_names(client))} 位好友  ·  {status}")
            item.setData(Qt.ItemDataRole.UserRole, key)
            item.setData(Qt.ItemDataRole.UserRole + 1, (
                client.get("alias", key), f"{key}  ·  {len(friend_names(client))} 位好友", client.get("status") == "active"
            ))
            item.setToolTip(item.text())
            self.list.addItem(item)
            if cid == key:
                self.list.setCurrentItem(item)
        if self.list.currentItem() is None and self.list.count():
            self.list.setCurrentRow(0)
        self.filter_clients()
        self.selection_changed()
        self.update_schedule_label()

    def filter_clients(self):
        query = self.search.text()
        visible = 0
        for index in range(self.list.count()):
            item = self.list.item(index)
            cid = item.data(Qt.ItemDataRole.UserRole)
            match = matches_client(cid, self.clients[cid], query, self.status_filter.currentIndex())
            item.setHidden(not match)
            visible += int(match)
        active = sum(c.get("status") == "active" for c in self.clients.values())
        self.count.setText(f"客户 {visible}/{len(self.clients)}")
        self.count.setToolTip(f"共 {active} 位已启用客户")
        if self.list.currentItem() and self.list.currentItem().isHidden():
            self.list.setCurrentItem(None)
        self.selection_changed()

    def selection_changed(self, *_):
        cid = self.selected_id()
        client = self.clients.get(cid, {})
        with QSignalBlocker(self.friend_list):
            self.friend_list.clear()
            active = set(enabled_friends(client))
            for name in friend_names(client):
                item = QListWidgetItem(name)
                item.setData(Qt.ItemDataRole.UserRole, (cid, name))
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(Qt.CheckState.Checked if name in active else Qt.CheckState.Unchecked)
                self.friend_list.addItem(item)
        self.detail.setText(client.get("alias") or cid or ("选择客户" if self.clients else "添加第一位客户"))
        self.detail.setToolTip(self.detail.text())
        self.client_id.setText(f"客户 ID   {cid}" if cid else "在左侧选择或添加客户，管理好友开关。")
        self.toggle_button.setVisible(bool(cid))
        self.toggle_button.setChecked(client.get("status") == "active")
        if getattr(self, "_displayed_cid", None) != cid:
            self.friend_search.clear()
            self._displayed_cid = cid
        self.filter_friends()
        self.update_friend_summary()
        self.set_busy(self.controller.busy)

    def filter_friends(self):
        query = self.friend_search.text().strip().casefold()
        visible = 0
        for index in range(self.friend_list.count()):
            item = self.friend_list.item(index)
            match = query in item.text().casefold()
            item.setHidden(not match)
            visible += int(match)
        if self.friend_list.currentItem() and self.friend_list.currentItem().isHidden():
            self.friend_list.setCurrentItem(None)
        self.friend_list.setVisible(visible > 0)
        self.empty_friends.setVisible(not visible)
        self.empty_friends.setText("没有匹配的好友" if query else (
            "点击「编辑客户」添加好友昵称" if self.selected_id() else "选中客户后，在这里单独启用或暂停每位好友"))
        self.friend_search.setEnabled(bool(self.friend_list.count()))

    def update_friend_summary(self):
        cid = self.selected_id()
        client = self.clients.get(cid, {})
        count = len(friend_names(client))
        self.friend_summary.setVisible(bool(cid))
        if not count:
            self.friend_summary.setText("")
            return
        note = "自动保存" if client.get("status") == "active" else "客户已暂停"
        self.friend_summary.setText(f"{len(enabled_friends(client))}/{count} 已启用   ·   {note}")

    def change_friend(self, item):
        cid, name = item.data(Qt.ItemDataRole.UserRole)
        if cid != self.selected_id():
            return
        if item.isHidden() or self.controller.busy:
            with QSignalBlocker(self.friend_list):
                active = name in enabled_friends(self.clients[cid])
                item.setCheckState(Qt.CheckState.Checked if active else Qt.CheckState.Unchecked)
            return
        enabled = item.checkState() == Qt.CheckState.Checked
        value = set_friend_enabled(self.clients[cid], name, enabled)
        if not self.save_clients({**self.clients, cid: value}):
            with QSignalBlocker(self.friend_list):
                item.setCheckState(Qt.CheckState.Unchecked if enabled else Qt.CheckState.Checked)
            return
        self.update_friend_summary()
        self.set_busy(self.controller.busy)

    def set_busy(self, busy):
        selected = bool(self.selected_id())
        for item in (self.edit_button, self.toggle_button, self.delete_button, self.run_button, self.browser_button):
            item.setEnabled(selected and not busy)
        for item in (self.add_button, self.import_button, self.check_button, self.test, self.visible_browser):
            item.setEnabled(not busy)
        self.friend_list.setEnabled(not busy)
        self.run_button.setEnabled(not busy and bool(targets(self.clients.get(self.selected_id(), {}))))
        self.batch_button.setEnabled(not busy and any(targets(c) for c in self.clients.values()))
        self.stop_button.setEnabled(busy)
        self.set_status("正在运行" if busy else "准备就绪")

    def set_status(self, text, problem=False):
        self.state.setText(text)
        self.state.setProperty("problem", problem)
        self.state.style().unpolish(self.state)
        self.state.style().polish(self.state)

    def save_clients(self, clients):
        try:
            validate_clients(clients, self.directory)
            write_json(self.directory / "clients.json", clients)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "保存失败", str(error))
            return False
        self.clients = clients
        return True

    def add_client(self):
        dialog = ClientDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            cid, value = dialog.values()
            if cid in self.clients or (self.directory / f"user_data_{cid}").exists():
                QMessageBox.warning(self, "ID 已存在", "此 ID 已有客户或本机浏览器会话，请使用另一个 ID。")
                return
            value["user_data_dir"] = f"user_data_{cid}"
            if self.save_clients({**self.clients, cid: value}):
                self.refresh(cid)
                self.append_log("客户已保存。请点击「登录 / 浏览器」扫码，登录后关闭浏览器。")

    def edit_client(self):
        cid = self.selected_id()
        if not cid:
            return
        dialog = ClientDialog(self, cid, self.clients[cid])
        if dialog.exec() == QDialog.DialogCode.Accepted:
            _, value = dialog.values()
            value = update_friends({**self.clients[cid], **value}, value["friends"])
            if self.save_clients({**self.clients, cid: value}):
                self.refresh(cid)

    def toggle_client(self):
        cid = self.selected_id()
        if cid and self.save_clients({**self.clients, cid: {**self.clients[cid], "status": "inactive" if self.clients[cid].get("status") == "active" else "active"}}):
            self.refresh(cid)
        elif cid:
            self.toggle_button.setChecked(self.clients[cid].get("status") == "active")

    def delete_client(self):
        cid = self.selected_id()
        if not cid:
            return
        if QMessageBox.question(self, "移除客户", "移除此客户的名单记录？\n浏览器登录数据仍保留在数据文件夹中。") == QMessageBox.StandardButton.Yes:
            if self.save_clients({key: value for key, value in self.clients.items() if key != cid}):
                self.refresh()

    def import_clients(self):
        path, _ = QFileDialog.getOpenFileName(self, "导入 clients.json（仅名单，需要重新登录）", "", "JSON (*.json)")
        if not path:
            return
        try:
            imported = read_json(Path(path))
            if set(imported) & set(self.clients):
                raise ValueError("存在重复客户 ID。为避免覆盖，请先调整导入文件中的 ID。")
            clean = {}
            for cid, value in imported.items():
                validate_id(cid)
                if not isinstance(value, dict):
                    raise ValueError("客户记录格式错误。")
                if (self.directory / f"user_data_{cid}").exists():
                    raise ValueError(f"本机已有 {cid} 的浏览器会话，请先调整导入的 ID。")
                clean[cid] = update_friends({
                    "alias": value.get("alias", cid), "disabled_friends": value.get("disabled_friends", []),
                    "status": "inactive", "user_data_dir": f"user_data_{cid}",
                }, value.get("friends", []))
            if self.save_clients({**self.clients, **clean}):
                self.refresh()
                self.append_log(f"已导入 {len(clean)} 位客户，默认暂停。请逐一重新扫码登录后启用。")
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "无法导入", str(error))

    def start_jobs(self, jobs, scheduled=False):
        if self.controller.busy:
            return False
        if not scheduled:
            self.settings.update(test_mode=self.test.isChecked(), show_browser=self.visible_browser.isChecked())
            try:
                write_json(self.directory / "settings.json", self.settings)
            except OSError as error:
                self.append_log(f"无法保存设置：{error}")
                return False
        test = self.settings.get("schedule_test_mode", True) if scheduled else self.test.isChecked()
        visible = False if scheduled else self.visible_browser.isChecked()
        return self.controller.start(jobs, test, visible)

    def run_selected(self):
        cid = self.selected_id()
        if cid and targets(self.clients[cid]):
            self.start_jobs([("run", cid, self.clients[cid].get("alias", cid))])

    def active_jobs(self):
        return [("run", cid, c.get("alias", cid)) for cid, c in self.clients.items() if targets(c)]

    def run_all(self):
        self.start_jobs(self.active_jobs())

    def open_browser(self):
        cid = self.selected_id()
        if cid:
            self.append_log("请在浏览器中手动登录或完成验证，完成后关闭浏览器以保存登录状态。")
            self.start_jobs([("browser", cid, self.clients[cid].get("alias", cid))])

    def browser_check(self):
        self.start_jobs([("check", "", "浏览器自检")])

    def append_log(self, text):
        self.logs.appendPlainText(f"[{datetime.now():%H:%M:%S}] {text}")
        self.logger.info(text)

    def update_progress(self, value):
        self.progress.setValue(max(0, min(100, int(value.get("percent", 0)))))
        text = value.get("text", "")
        if value.get("total"):
            text += f"  ·  已处理 {value.get('processed', 0)}/{value['total']}"
        self.progress_text.setText(f"[{self.controller.index}/{self.controller.total}] {text}")

    def task_complete(self, result):
        self.append_log(result)
        self.set_status("需要处理" if self.controller.failed else result, bool(self.controller.failed))
        self.progress_text.setText(result)
        if not self.controller.failed and not self.controller.cancelled:
            self.progress.setValue(100)
        if self.tray.isVisible():
            self.tray.showMessage("火花助手", result, QSystemTrayIcon.MessageIcon.Information, 4000)

    def configure(self):
        dialog = SettingsDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        updated = {**self.settings, "schedule_enabled": dialog.enabled.isChecked(),
                   "schedule_time": dialog.time.time().toString("HH:mm"), "schedule_test_mode": dialog.test.isChecked()}
        try:
            if dialog.autostart.isChecked() != is_autostart_enabled():
                set_autostart(dialog.autostart.isChecked())
            write_json(self.directory / "settings.json", updated)
        except OSError as error:
            QMessageBox.warning(self, "设置未完整保存", str(error))
            return
        self.settings = updated
        self.update_schedule_label()
        self.append_log("自动化设置已保存。")

    def update_schedule_label(self):
        if self.settings.get("schedule_enabled"):
            mode = "测试模式" if self.settings.get("schedule_test_mode", True) else "正式执行"
            self.schedule_label.setText(f"每天 {self.settings.get('schedule_time', '09:30')}  ·  {mode}  ·  关闭窗口后继续在托盘运行")
        else:
            self.schedule_label.setText("定时任务未开启  ·  关闭窗口后可在系统托盘重新打开")

    def check_schedule(self):
        now = datetime.now()
        if self.controller.busy or not schedule_due(self.settings, now):
            return
        jobs = self.active_jobs()
        if not jobs:
            return
        updated = {**self.settings, "last_scheduled_date": now.date().isoformat()}
        try:
            # Persist before dispatch to prevent duplicate sending after a restart.
            write_json(self.directory / "settings.json", updated)
        except OSError as error:
            self.append_log(f"定时任务未启动，无法记录执行日期：{error}")
            return
        self.settings = updated
        self.append_log("开始今日定时任务。")
        self.start_jobs(jobs, scheduled=True)

    def closeEvent(self, event):
        if self.tray.isVisible():
            event.ignore()
            self.hide()
        else:
            self.controller.shutdown()
            event.accept()
            QApplication.instance().quit()

    def quit_app(self):
        if self.controller.busy:
            if QMessageBox.question(self, "退出火花助手", "退出会停止当前任务并关闭任务浏览器。确定退出？") != QMessageBox.StandardButton.Yes:
                return
        self.timer.stop()
        self.controller.shutdown()
        self.tray.hide()
        QApplication.instance().quit()


def main():
    directory = data_directory()
    app = QApplication(sys.argv)
    app.setApplicationName("SparkAssistant")
    apply_theme(app, "dark" if "--dark" in sys.argv else "light" if "--light" in sys.argv else "system")
    app.setQuitOnLastWindowClosed(False)
    name = "SparkAssistant-" + hashlib.sha256(str(directory).casefold().encode()).hexdigest()[:20]
    lock = QLockFile(str(directory / "windows-app.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(100):
        socket = QLocalSocket()
        socket.connectToServer(name)
        if socket.waitForConnected(2000):
            socket.write(b"show")
            socket.waitForBytesWritten(1000)
            socket.disconnectFromServer()
        else:
            QMessageBox.information(None, "火花助手", "助手已经在运行，请从系统托盘打开。")
        return 0
    server = QLocalServer()
    QLocalServer.removeServer(name)
    if not server.listen(name):
        QMessageBox.critical(None, "无法启动", server.errorString())
        return 1
    try:
        window = MainWindow(directory)
    except (OSError, ValueError) as error:
        QMessageBox.critical(None, "无法读取本地配置", f"{error}\n\n数据文件未改动。请检查：{directory}")
        return 1

    def activate():
        while server.hasPendingConnections():
            socket = server.nextPendingConnection()
            socket.disconnectFromServer()
            socket.deleteLater()
        window.reveal()

    server.newConnection.connect(activate)
    smoke_report = os.environ.get("SPARK_SMOKE_REPORT")
    if smoke_report:
        window.timer.stop()
        window.tray.hide()
        def finish_smoke():
            write_json(Path(smoke_report), {"status": "ok", "version": VERSION,
                                          "title": window.windowTitle(), "test_mode": window.test.isChecked(),
                                          "client_count": window.list.count(), "can_add_client": window.add_button.isEnabled()})
            app.quit()
        QTimer.singleShot(500, finish_smoke)
    if "--background" not in sys.argv or not window.tray.isVisible():
        window.show()
    app.aboutToQuit.connect(window.controller.shutdown)
    result = app.exec()
    window.close_logs()
    server.close()
    lock.unlock()
    return result


if __name__ == "__main__":
    sys.exit(main())
