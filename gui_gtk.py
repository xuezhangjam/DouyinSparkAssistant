import sys
import signal
import shlex
import shutil
from client_filter import STATUS_LABELS, matches_client
from client_settings import edit_clients, enabled_friends, friend_names, read_clients, set_friend_enabled, targets, update_friends
import os
import json
import subprocess
import threading
import webbrowser
import atexit
import gi

gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Gtk, Adw, GLib, Pango, Gio

CONFIG_FILE = "clients.json"
RUNNER_SCRIPT = "runner.py"
SCHEDULER_SCRIPT = "scheduler.py"

class ClientDialog(Gtk.Window):
    def __init__(self, parent, is_edit=False, client_id="", alias="", friends=None):
        super().__init__(title="修改客户信息" if is_edit else "录入新客户", transient_for=parent, modal=True)
        self.set_default_size(400, 500)
        self.parent_win = parent
        self.is_edit = is_edit
        self.client_id = client_id
        
        main_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        main_box.set_margin_top(12)
        main_box.set_margin_bottom(12)
        main_box.set_margin_start(12)
        main_box.set_margin_end(12)
        
        # 客户ID
        id_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        id_box.append(Gtk.Label(label="客户ID:"))
        self.entry_id = Gtk.Entry(hexpand=True)
        if is_edit or client_id:
            self.entry_id.set_text(client_id)
            self.entry_id.set_sensitive(False)
        id_box.append(self.entry_id)
        main_box.append(id_box)
        
        # 备注名
        alias_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        alias_box.append(Gtk.Label(label="备注名:"))
        self.entry_alias = Gtk.Entry(hexpand=True)
        self.entry_alias.set_text(alias)
        alias_box.append(self.entry_alias)
        main_box.append(alias_box)
        
        # 好友列表
        main_box.append(Gtk.Label(label="好友名单:", xalign=0))
        
        scrolled = Gtk.ScrolledWindow(vexpand=True)
        self.friends_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        scrolled.set_child(self.friends_box)
        main_box.append(scrolled)
        
        self.friend_entries = []
        if friends:
            for f in friends:
                self.add_friend_row(f)
        else:
            self.add_friend_row("")
            
        btn_add_friend = Gtk.Button(label="➕ 添加一个好友")
        btn_add_friend.connect("clicked", lambda x: self.add_friend_row(""))
        main_box.append(btn_add_friend)
        
        # 底部按钮
        btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6, halign=Gtk.Align.END)
        btn_cancel = Gtk.Button(label="取消")
        btn_cancel.connect("clicked", lambda x: self.destroy())
        btn_save = Gtk.Button(label="保存")
        btn_save.add_css_class("suggested-action")
        btn_save.connect("clicked", self.on_save)
        btn_box.append(btn_cancel)
        btn_box.append(btn_save)
        
        main_box.append(btn_box)
        self.set_child(main_box)
        
    def add_friend_row(self, text):
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        entry = Gtk.Entry(hexpand=True)
        entry.set_text(text)
        entry.set_placeholder_text("输入好友名字")
        self.friend_entries.append(entry)
        
        btn_del = Gtk.Button(label="❌")
        btn_del.connect("clicked", self.on_del_friend_row, row, entry)
        
        row.append(entry)
        row.append(btn_del)
        self.friends_box.append(row)
        
    def on_del_friend_row(self, btn, row, entry):
        if entry in self.friend_entries:
            self.friend_entries.remove(entry)
        self.friends_box.remove(row)
        
    def on_save(self, btn):
        cid = self.entry_id.get_text().strip()
        alias = self.entry_alias.get_text().strip()
        if not cid or not alias:
            self.parent_win.append_log("⚠️ 错误：客户ID和备注名为必填项！")
            return
            
        friends = [e.get_text().strip() for e in self.friend_entries if e.get_text().strip()]
        
        if self.is_edit:
            def update(config):
                if cid not in config:
                    raise ValueError("该客户已被移除。")
                config[cid] = update_friends({**config[cid], "alias": alias}, friends)
            try:
                edit_clients(CONFIG_FILE, update, expected=self.parent_win.config)
            except (OSError, ValueError) as error:
                self.parent_win.append_log(f"保存失败：{error}")
                self.parent_win.load_clients()
                return
            self.parent_win.append_log(f"已保存客户【{alias}】。")
            self.parent_win.load_clients()
            self.destroy()
        else:
            friends_str = json.dumps(friends, ensure_ascii=False)
            self.parent_win.append_log(f"准备录入新客户: {alias}")
            self.parent_win.run_script("add_client_gui.py", [cid, alias, friends_str, "--json"])
            self.destroy()

class SettingsDialog(Adw.Window):
    def __init__(self, parent):
        super().__init__(title="自动化配置", transient_for=parent, modal=True)
        self.set_default_size(400, 300)
        self.parent_win = parent
        
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        header = Gtk.HeaderBar()
        box.append(header)
        
        btn_save = Gtk.Button(label="保存并应用")
        btn_save.add_css_class("suggested-action")
        btn_save.connect("clicked", self.on_save)
        header.pack_end(btn_save)
        
        page = Adw.PreferencesPage()
        group = Adw.PreferencesGroup(title="系统级无人值守")
        page.add(group)
        
        # 开机自启
        self.row_autostart = Adw.ActionRow(title="登录后批量执行", subtitle="登录桌面时向已启用的好友执行真实任务")
        self.switch_autostart = Gtk.Switch(valign=Gtk.Align.CENTER)
        self.switch_autostart.set_active(self.check_autostart())
        self.row_autostart.add_suffix(self.switch_autostart)
        self.row_autostart.set_activatable_widget(self.switch_autostart)
        group.add(self.row_autostart)
        
        # 定时执行
        cron_status, cron_time = self.check_cron()
        self.row_cron = Adw.ActionRow(title="每日定时执行", subtitle="每天向已启用的好友执行真实任务，独立于手动测试模式")
        self.switch_cron = Gtk.Switch(valign=Gtk.Align.CENTER)
        self.switch_cron.set_active(cron_status)
        if not shutil.which("crontab"):
            self.row_cron.set_sensitive(False)
            self.row_cron.set_subtitle("请安装并启动 cron 或 cronie 后再配置定时任务。")
        self.row_cron.add_suffix(self.switch_cron)
        self.row_cron.set_activatable_widget(self.switch_cron)
        group.add(self.row_cron)
        
        # 炫酷时间选择器
        self.time_row = Adw.ActionRow(title="触发时间 (24小时制)")
        self.time_row.set_visible(cron_status)
        
        time_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6, valign=Gtk.Align.CENTER)
        time_box.set_margin_top(6)
        time_box.set_margin_bottom(6)
        
        # 解析已有的 cron_time (例如 "09:30")
        try:
            h_str, m_str = cron_time.split(":")
            h, m = int(h_str), int(m_str)
        except:
            h, m = 9, 30
            
        def format_spin(spin):
            val = spin.get_adjustment().get_value()
            spin.set_text(f"{int(val):02d}")
            return True
            
        # 小时拨轮
        adj_h = Gtk.Adjustment(value=h, lower=0, upper=23, step_increment=1)
        self.spin_h = Gtk.SpinButton(adjustment=adj_h, orientation=Gtk.Orientation.VERTICAL, numeric=True, width_chars=2)
        self.spin_h.add_css_class("title-1")
        self.spin_h.connect("output", format_spin)
        
        # 冒号分隔符
        lbl_colon = Gtk.Label(label=":")
        lbl_colon.add_css_class("title-1")
        
        # 分钟拨轮
        adj_m = Gtk.Adjustment(value=m, lower=0, upper=59, step_increment=1)
        self.spin_m = Gtk.SpinButton(adjustment=adj_m, orientation=Gtk.Orientation.VERTICAL, numeric=True, width_chars=2)
        self.spin_m.add_css_class("title-1")
        self.spin_m.connect("output", format_spin)
        
        time_box.append(self.spin_h)
        time_box.append(lbl_colon)
        time_box.append(self.spin_m)
        
        self.time_row.add_suffix(time_box)
        
        # 当开关变化时，显示/隐藏时间拨轮
        self.switch_cron.connect("notify::active", lambda *args: self.time_row.set_visible(self.switch_cron.get_active()))
        group.add(self.time_row)
        
        box.append(page)
        self.set_content(box)
        
    def check_autostart(self):
        autostart_path = os.path.expanduser("~/.config/autostart/douyin_auto.desktop")
        return os.path.exists(autostart_path)
        
    @staticmethod
    def own_cron(line):
        script = os.path.join(os.path.dirname(os.path.abspath(__file__)), SCHEDULER_SCRIPT)
        if line.lstrip().startswith("#"):
            return False
        return (line.endswith(" # SparkAssistant") or
                ("DOUYIN_HEADLESS=true" in line and f" {script} >> " in line))

    @staticmethod
    def read_cron():
        result = subprocess.run(["crontab", "-l"], capture_output=True, text=True,
                                env=dict(os.environ, LC_ALL="C"))
        if result.returncode == 0:
            return result.stdout
        if result.returncode == 1 and "no crontab for" in result.stderr.lower():
            return ""
        raise OSError(result.stderr.strip() or "无法读取已有定时任务。")

    def check_cron(self):
        try:
            for line in self.read_cron().splitlines():
                if self.own_cron(line):
                    minute, hour = line.split()[:2]
                    return True, f"{int(hour):02d}:{int(minute):02d}"
        except (ValueError, OSError):
            pass
        return False, "09:30"

    def on_save(self, btn):
        try:
            self.apply_settings()
        except OSError as error:
            self.parent_win.append_log(f"设置未完整保存：{error}")
            return
        self.destroy()

    def apply_settings(self):
        script = os.path.join(os.path.dirname(os.path.abspath(__file__)), SCHEDULER_SCRIPT)
        directory = os.getcwd()
        if shutil.which("crontab"):
            old = self.read_cron()
            lines = [line for line in old.splitlines() if not self.own_cron(line)]
            if self.switch_cron.get_active():
                hour = int(self.spin_h.get_value())
                minute = int(self.spin_m.get_value())
                command = shlex.join([sys.executable, script])
                log = shlex.quote(os.path.join(directory, "cron.log"))
                command = f"cd {shlex.quote(directory)} && DOUYIN_HEADLESS=true {command} >> {log} 2>&1"
                lines.append(f"{minute} {hour} * * * " + command.replace("%", r"\%") + " # SparkAssistant")
            new = "".join(line + "\n" for line in lines)
            if new != old:
                result = subprocess.run(["crontab", "-"], input=new, text=True, capture_output=True)
                if result.returncode:
                    raise OSError(result.stderr.strip() or "无法写入定时任务。")
        elif self.switch_cron.get_active():
            raise OSError("未安装 crontab。")

        autostart_dir = os.path.expanduser("~/.config/autostart")
        autostart_path = os.path.join(autostart_dir, "douyin_auto.desktop")
        if self.switch_autostart.get_active():
            os.makedirs(autostart_dir, exist_ok=True)
            def quote_arg(arg):
                escaped = "".join("\\" + c if c in '\\"$`' else c for c in arg)
                return '"' + escaped.replace("\\", "\\\\").replace("%", "%%") + '"'
            command = f"/usr/bin/env DOUYIN_HEADLESS=true {quote_arg(sys.executable)} {quote_arg(script)}"
            with open(autostart_path, "w", encoding="utf-8") as stream:
                stream.write("[Desktop Entry]\nType=Application\nName=Spark Assistant\n"
                             f"Path={directory}\nExec={command}\nHidden=false\nNoDisplay=false\n"
                             "X-GNOME-Autostart-enabled=true\n")
        elif os.path.exists(autostart_path):
            os.remove(autostart_path)
        self.parent_win.append_log("登录执行与每日定时设置已保存。")


class DouyinApp(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="火花助手 (GTK4)")
        self.set_default_size(1000, 700)
        
        self.process = None
        self.selected_cid = None
        
        # 主分割面板
        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        paned.set_position(300)
        self.set_content(paned)
        
        self.connect("close-request", self.on_close_request)
        
        # --- 左侧布局 ---
        left_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        left_box.set_size_request(250, -1)
        
        header = Adw.HeaderBar()
        header.set_show_end_title_buttons(False)
        header.set_show_start_title_buttons(False)
        left_box.append(header)
        
        title_label = Gtk.Label(label="<b>客户列表</b>", use_markup=True)
        title_label.set_margin_top(6)
        title_label.set_margin_bottom(6)
        left_box.append(title_label)
        
        self.search = Gtk.SearchEntry(placeholder_text="搜索备注名、ID 或好友")
        self.status_filter = Gtk.DropDown.new_from_strings(STATUS_LABELS)
        self.count = title_label
        for widget in (self.search, self.status_filter):
            widget.set_margin_start(12)
            widget.set_margin_end(12)
            widget.set_margin_bottom(6)
            left_box.append(widget)
        self.search.connect("changed", self.filter_clients)
        self.status_filter.connect("notify::selected", self.filter_clients)
        self.listbox = Gtk.ListBox()
        self.listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.listbox.connect("row-selected", self.on_row_selected)
        self.listbox.add_css_class("boxed-list")
        self.listbox.set_margin_start(12)
        self.listbox.set_margin_end(12)
        
        scroll = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        scroll.set_child(self.listbox)
        left_box.append(scroll)
        
        btn_add = Gtk.Button(label="➕ 扫码录入新客户")
        btn_add.set_margin_top(12)
        btn_add.set_margin_bottom(12)
        btn_add.set_margin_start(12)
        btn_add.set_margin_end(12)
        btn_add.add_css_class("suggested-action")
        btn_add.connect("clicked", self.on_add_client)
        left_box.append(btn_add)
        
        paned.set_start_child(left_box)
        
        # --- 右侧布局 ---
        right_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        right_box.set_size_request(450, -1)
        right_header = Adw.HeaderBar()
        
        btn_exit = Gtk.Button(icon_name="application-exit-symbolic")
        btn_exit.add_css_class("flat")
        btn_exit.add_css_class("error")
        btn_exit.set_tooltip_text("完全退出系统")
        btn_exit.connect("clicked", self.on_exit_app)
        right_header.pack_end(btn_exit)
        
        btn_settings = Gtk.Button(icon_name="emblem-system-symbolic")
        btn_settings.add_css_class("flat")
        btn_settings.set_tooltip_text("自动化设置")
        btn_settings.connect("clicked", self.on_settings)
        right_header.pack_end(btn_settings)
        
        btn_sponsor = Gtk.Button(icon_name="help-about-symbolic")
        btn_sponsor.add_css_class("flat")
        btn_sponsor.set_tooltip_text("关于火花助手")
        btn_sponsor.connect("clicked", self.on_sponsor)
        right_header.pack_end(btn_sponsor)
        
        btn_web = Gtk.Button(icon_name="applications-internet-symbolic")
        btn_web.add_css_class("flat")
        btn_web.set_tooltip_text("启动 Web 管理大屏")
        btn_web.connect("clicked", self.on_web_ui)
        right_header.pack_end(btn_web)
        
        right_box.append(right_header)

        self.friend_summary = Gtk.Label(xalign=0, wrap=True)
        self.friend_summary.add_css_class("heading")
        self.friend_summary.set_margin_top(8)
        self.friend_summary.set_margin_bottom(8)
        self.friend_summary.set_margin_start(14)
        right_box.append(self.friend_summary)
        self.friend_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.friend_scroll = Gtk.ScrolledWindow()
        self.friend_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.friend_scroll.set_propagate_natural_height(True)
        self.friend_scroll.set_max_content_height(150)
        self.friend_scroll.set_margin_start(14)
        self.friend_scroll.set_margin_end(14)
        self.friend_scroll.set_child(self.friend_box)
        right_box.append(self.friend_scroll)
        
        # 操作按钮区
        control_box = Gtk.FlowBox()
        control_box.set_selection_mode(Gtk.SelectionMode.NONE)
        control_box.set_max_children_per_line(10)
        control_box.set_column_spacing(6)
        control_box.set_row_spacing(6)
        control_box.set_margin_top(6)
        control_box.set_margin_bottom(6)
        control_box.set_margin_start(6)
        control_box.set_margin_end(6)
        
        btn_single = Gtk.Button(label="▶ 单独续火花")
        btn_single.add_css_class("pill")
        btn_single.connect("clicked", self.on_run_single)
        control_box.append(btn_single)
        self.single_button = btn_single
        
        btn_all = Gtk.Button(label="执行所有已启用客户")
        btn_all.add_css_class("pill")
        btn_all.add_css_class("destructive-action")
        btn_all.connect("clicked", self.on_run_all)
        control_box.append(btn_all)
        self.batch_button = btn_all
        
        btn_browser = Gtk.Button(label="🌐 调试浏览器")
        btn_browser.add_css_class("pill")
        btn_browser.connect("clicked", self.on_run_browser)
        control_box.append(btn_browser)
        
        btn_stop = Gtk.Button(label="🛑 停止任务")
        btn_stop.add_css_class("pill")
        btn_stop.connect("clicked", self.on_stop)
        control_box.append(btn_stop)
        
        btn_clear = Gtk.Button(label="🗑️ 清空日志")
        btn_clear.add_css_class("pill")
        btn_clear.connect("clicked", self.on_clear_log)
        control_box.append(btn_clear)
        
        btn_cron_log = Gtk.Button(label="📄 定时日志")
        btn_cron_log.add_css_class("pill")
        btn_cron_log.connect("clicked", self.on_view_cron_log)
        control_box.append(btn_cron_log)
        
        self.chk_browser = Gtk.CheckButton(label="显示浏览器(测试)")
        self.chk_browser.set_active(True)
        control_box.append(self.chk_browser)
        
        self.chk_test = Gtk.CheckButton(label="🧪 测试模式(只定位不发送)")
        self.chk_test.set_active(True)
        control_box.append(self.chk_test)
        
        right_box.append(control_box)
        
        # 日志区
        self.textview = Gtk.TextView(vexpand=True, editable=False)
        # 黑色背景，绿色字体
        css_provider = Gtk.CssProvider()
        css_provider.load_from_data(b"textview { background-color: #1e1e1e; color: #00ff00; font-family: monospace; font-size: 13px; }")
        self.textview.get_style_context().add_provider(css_provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        
        self.textbuffer = self.textview.get_buffer()
        log_scroll = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        log_scroll.set_child(self.textview)
        right_box.append(log_scroll)
        
        paned.set_end_child(right_box)
        
        self.load_clients()
        self.connect("notify::is-active", self.on_focus)

    def on_focus(self, *_):
        if self.is_active() and getattr(self, "web_process", None) is not None:
            self.load_clients()

    def get_next_client_id(self):
        config = self.config
        
        max_num = 0
        for cid in config.keys():
            if cid.startswith("client_"):
                try:
                    num = int(cid.split("_")[1])
                    if num > max_num: max_num = num
                except: pass
        while os.path.lexists(f"user_data_client_{max_num + 1:03d}"):
            max_num += 1
        return f"client_{max_num + 1:03d}"

    def load_clients(self):
        previous = self.selected_cid
        self.config = {}
        self.selected_cid = None
        self.count.set_text("客户 0/0")
        while child := self.listbox.get_first_child():
            self.listbox.remove(child)
            
        self.show_friends()
        if not os.path.exists(CONFIG_FILE):
            return
        try:
            self.config = read_clients(CONFIG_FILE)
        except (AttributeError, OSError, ValueError) as error:
            self.append_log(f"无法加载客户名单，原文件保留：{error}")
            return
        
        for cid, data in self.config.items():
            alias = data.get("alias", cid)
            row = Gtk.ListBoxRow()
            row.cid = cid # 保存引用
            
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            box.set_margin_top(6)
            box.set_margin_bottom(6)
            box.set_margin_start(6)
            box.set_margin_end(6)
            
            escaped_alias = GLib.markup_escape_text(str(alias))
            escaped_cid = GLib.markup_escape_text(cid)
            lbl = Gtk.Label(label=f"<b>{escaped_alias}</b>\n<small>{escaped_cid}</small>",
                            use_markup=True, hexpand=True, xalign=0, ellipsize=Pango.EllipsizeMode.END)
            box.append(lbl)
            
            # 状态切换开关
            switch_status = Gtk.Switch(valign=Gtk.Align.CENTER)
            switch_status.set_active(data.get("status") == "active")
            switch_status.connect("notify::active", self.on_client_status_changed, cid)
            switch_status.set_tooltip_text("开启或跳过该客户")
            box.append(switch_status)
            
            btn_edit = Gtk.Button(icon_name="document-edit-symbolic")
            btn_edit.add_css_class("flat")
            btn_edit.connect("clicked", self.on_edit_client, cid)
            box.append(btn_edit)
            
            btn_del = Gtk.Button(icon_name="user-trash-symbolic")
            btn_del.add_css_class("flat")
            btn_del.add_css_class("error")
            btn_del.connect("clicked", self.on_del_client, cid)
            box.append(btn_del)
            
            row.set_child(box)
            self.listbox.append(row)
        self.filter_clients()
        row = self.listbox.get_first_child()
        while row:
            if row.get_visible() and row.cid == previous:
                self.listbox.select_row(row)
                break
            row = row.get_next_sibling()
        self.update_friend_summary()

    def filter_clients(self, *_):
        visible = 0
        query = self.search.get_text()
        status = self.status_filter.get_selected()
        row = self.listbox.get_first_child()
        while row:
            match = matches_client(row.cid, self.config[row.cid], query, status)
            if not match and row.is_selected():
                self.listbox.unselect_row(row)
            row.set_visible(match)
            visible += int(match)
            row = row.get_next_sibling()
        self.count.set_text(f"客户 {visible}/{len(self.config)}")

    def on_row_selected(self, listbox, row):
        self.selected_cid = row.cid if row else None
        self.show_friends()

    def show_friends(self):
        while child := self.friend_box.get_first_child():
            self.friend_box.remove(child)
        client = self.config.get(self.selected_cid, {})
        active = set(enabled_friends(client))
        for name in friend_names(client):
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            label = Gtk.Label(label=name, xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END)
            label.set_tooltip_text(name)
            switch = Gtk.Switch(active=name in active, valign=Gtk.Align.CENTER)
            switch.set_tooltip_text(f"启用或暂停 {name}")
            switch.connect("notify::active", self.on_friend_changed, self.selected_cid, name)
            row.append(label)
            row.append(switch)
            self.friend_box.append(row)
        self.friend_scroll.get_vadjustment().set_value(0)
        self.update_friend_summary()

    def update_friend_summary(self):
        client = self.config.get(self.selected_cid, {})
        count = len(friend_names(client))
        self.friend_scroll.set_visible(bool(count))
        if not self.selected_cid:
            text = "选择左侧客户，单独启用或暂停好友"
        elif not count:
            text = "暂无好友，请点击客户旁的编辑按钮添加昵称"
        else:
            note = "自动保存" if client.get("status") == "active" else "客户已暂停，保留个人设置"
            text = f"好友开关   {len(enabled_friends(client))}/{count} 已启用   ·   {note}"
        self.friend_summary.set_text(text)
        self.single_button.set_sensitive(bool(targets(client)))
        self.batch_button.set_sensitive(any(targets(c) for c in self.config.values()))

    def save_switch(self, cid, client, switch):
        try:
            self.config = edit_clients(CONFIG_FILE, lambda clients: clients.update({cid: client}),
                                       expected=self.config)
        except (OSError, ValueError) as error:
            self.append_log(f"保存失败，已恢复原设置：{error}")
            switch.set_active(not switch.get_active())
            if isinstance(error, ValueError):
                GLib.idle_add(self.load_clients)
            return False
        self.update_friend_summary()
        return True

    def on_friend_changed(self, switch, gparam, cid, name):
        if self.selected_cid != cid:
            return
        client = self.config[cid]
        enabled = switch.get_active()
        if enabled == (name in enabled_friends(client)):
            return
        self.save_switch(cid, set_friend_enabled(client, name, enabled), switch)

    def on_client_status_changed(self, switch, gparam, cid):
        if cid not in self.config:
            return
        client = self.config[cid]
        if switch.get_active() == (client.get("status") == "active"):
            return
        new_status = "active" if switch.get_active() else "inactive"
        if self.save_switch(cid, {**client, "status": new_status}, switch):
            self.filter_clients()
            status_text = "🟢 已启用" if switch.get_active() else "⚪ 已暂停"
            self.append_log(f"更新状态: 客户 {cid} {status_text}")

    def on_close_request(self, win):
        self.set_visible(False)
        self.append_log("ℹ️ 窗口已最小化到托盘运行。")
        return True # 取消默认关闭行为

    def append_log(self, text):
        def _append():
            end_iter = self.textbuffer.get_end_iter()
            self.textbuffer.insert(end_iter, text + "\n")
            # 自动滚动
            mark = self.textbuffer.create_mark(None, self.textbuffer.get_end_iter(), False)
            self.textview.scroll_to_mark(mark, 0.0, True, 0.0, 1.0)
            
            # 同时将日志写入文件，供 Web 端同步读取
            try:
                with open("douyin_playwright.log", "a", encoding="utf-8") as f:
                    # 剥离一些纯 UI 的特殊不可见字符，如果有的话，但通常没有。
                    # 为了美观，可以加个简单的时间戳
                    import datetime
                    ts = datetime.datetime.now().strftime("%H:%M:%S")
                    f.write(f"[{ts}] {text}\n")
            except Exception as e:
                pass
                
        GLib.idle_add(_append)

    # --- 按钮事件 ---
    def on_exit_app(self, btn):
        dialog = Adw.MessageDialog(
            heading="确认完全退出？",
            body="您确定要彻底退出火花助手吗？\n所有正在后台运行的代挂任务和浏览器均会被强制终止！",
            transient_for=self
        )
        dialog.add_response("cancel", "取消")
        dialog.add_response("quit", "退出")
        dialog.set_response_appearance("quit", Adw.ResponseAppearance.DESTRUCTIVE)
        
        def on_response(dlg, response):
            if response == "quit":
                self.get_application().quit()

        dialog.connect("response", on_response)
        dialog.present()

    def on_settings(self, btn):
        dialog = SettingsDialog(self)
        dialog.present()
        
    def on_web_ui(self, btn):
        if getattr(self, "web_process", None) is None or self.web_process.poll() is not None:
            self.append_log("🚀 正在拉起 FastAPI Web 管理端...")
            base_dir = os.path.dirname(os.path.abspath(__file__))
            venv_python = os.path.join(base_dir, ".venv", "bin", "python")
            global_venv = os.path.expanduser("~/.local/share/SparkAssistant/venv/bin/python")
            python_exe = venv_python if os.path.exists(venv_python) else (global_venv if os.path.exists(global_venv) else sys.executable)
            self.web_process = subprocess.Popen([python_exe, os.path.join(base_dir, "web_server.py")])
            atexit.register(self.web_process.terminate)
            
            def open_browser():
                webbrowser.open("http://127.0.0.1:8000")
                return False  # 返回 False 确保只执行一次
                
            # 等待 1 秒后启动浏览器
            GLib.timeout_add_seconds(1, open_browser)
        else:
            self.append_log("🌐 Web 管理端已在运行中，正在为您打开浏览器...")
            webbrowser.open("http://127.0.0.1:8000")

    def on_add_client(self, btn):
        dialog = ClientDialog(self, is_edit=False, client_id=self.get_next_client_id())
        dialog.present()

    def on_edit_client(self, btn, cid):
        if cid not in self.config: return
        c = self.config[cid]
        dialog = ClientDialog(self, is_edit=True, client_id=cid, alias=c.get("alias",""), friends=c.get("friends",[]))
        dialog.present()

    def on_del_client(self, btn, cid):
        if cid not in self.config: return
        
        dialog = Adw.MessageDialog(
            heading="确认删除客户？",
            body=f"您确定要彻底删除客户【{self.config[cid].get('alias', cid)}】吗？\n此操作不可撤销，且会清除关联的浏览器登录数据。",
            transient_for=self
        )
        dialog.add_response("cancel", "取消")
        dialog.add_response("delete", "删除")
        dialog.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)
        
        def on_response(dlg, response):
            if response == "delete":
                c = self.config[cid]
                user_data_dir = c.get("user_data_dir", f"user_data_{cid}")
                full_dir = os.path.abspath(user_data_dir)
                owned_profile = (os.path.dirname(full_dir) == os.getcwd()
                                 and os.path.basename(full_dir) == f"user_data_{cid}"
                                 and not os.path.islink(full_dir))
                try:
                    edit_clients(CONFIG_FILE, lambda clients: clients.pop(cid), expected=self.config)
                except (OSError, ValueError) as error:
                    self.append_log(f"删除失败：{error}")
                    self.load_clients()
                    return
                if owned_profile and os.path.isdir(full_dir):
                    shutil.rmtree(full_dir, ignore_errors=True)
                self.append_log(f"🗑️ 客户 {cid} 已被彻底删除！")
                self.load_clients()
                
        dialog.connect("response", on_response)
        dialog.present()

    def on_run_single(self, btn):
        if not self.selected_cid:
            self.append_log("⚠️ 请先在左侧选择一个客户！")
            return
        if not targets(self.config[self.selected_cid]):
            self.append_log("此客户已暂停或没有启用的好友。")
            return
        self.append_log(f"准备单独运行客户: {self.selected_cid}")
        os.environ["BATCH_INDEX"] = "1"
        os.environ["BATCH_TOTAL"] = "1"
        self.run_script(RUNNER_SCRIPT, [self.selected_cid], not self.chk_browser.get_active())

    def on_run_all(self, btn):
        self.append_log("准备执行批量任务调度...")
        self.run_script(SCHEDULER_SCRIPT, [], not self.chk_browser.get_active())

    def on_run_browser(self, btn):
        if not self.selected_cid:
            self.append_log("⚠️ 请先在左侧选择一个客户！")
            return
        self.append_log(f"准备调试浏览器: {self.selected_cid}")
        self.run_script("open_browser.py", [self.selected_cid], headless=False)

    def on_stop(self, btn):
        if self.process and self.process.poll() is None:
            try:
                os.killpg(self.process.pid, signal.SIGTERM)
            except ProcessLookupError:
                return
            self.append_log("\n🛑 已发送终止信号！")

    def on_clear_log(self, btn):
        self.textbuffer.set_text("")

    def on_view_cron_log(self, btn):
        log_path = os.path.expanduser("~/.local/share/SparkAssistant/cron.log")
        self.textbuffer.set_text("")
        self.append_log("="*50 + "\n")
        self.append_log("📄 定时任务执行日志\n")
        self.append_log("="*50 + "\n")
        if os.path.exists(log_path):
            with open(log_path, "r", encoding="utf-8") as f:
                lines = f.readlines()
                for line in lines[-100:]:
                    self.append_log(line)
            self.append_log("\n" + "="*50 + "\n✅ 以上是最近 100 行定时日志。\n")
        else:
            self.append_log("ℹ️ 目前没有任何定时任务日志。等下一次定时任务触发后，这里会显示执行记录。\n")

    def run_script(self, script_name, args, headless=True):
        if self.process and self.process.poll() is None:
            self.append_log("⚠️ 当前有任务正在运行，请先停止！")
            return
            
        self.textbuffer.set_text("") # 清空日志
        base_dir = os.path.dirname(os.path.abspath(__file__))
        venv_python = os.path.join(base_dir, ".venv", "bin", "python")
        global_venv = os.path.expanduser("~/.local/share/SparkAssistant/venv/bin/python")
        python_exe = venv_python if os.path.exists(venv_python) else (global_venv if os.path.exists(global_venv) else sys.executable)
        cmd = [python_exe, os.path.join(base_dir, script_name)] + args
        self.append_log(f"🚀 开始执行: {' '.join(cmd)}\n" + "="*50)
        
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        env["DOUYIN_HEADLESS"] = "true" if headless else "false"
        env["DOUYIN_TEST_MODE"] = "true" if self.chk_test.get_active() else "false"
        
        self.process = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env, bufsize=1, start_new_session=True
        )
        
        self.friend_box.set_sensitive(False)
        self.listbox.set_sensitive(False)
        # 启动读线程
        threading.Thread(target=self._read_output, args=(self.process,), daemon=True).start()
        
    def _read_output(self, proc):
        for line in iter(proc.stdout.readline, ''):
            self.append_log(line.strip('\n'))
        proc.stdout.close()
        proc.wait()
        self.append_log("="*50 + f"\n✅ 任务结束，退出码: {proc.returncode}")
        GLib.idle_add(self.friend_box.set_sensitive, True)
        GLib.idle_add(self.listbox.set_sensitive, True)
        GLib.idle_add(self.load_clients) # 刷新列表
        
        # 发送系统通知
        def _notify():
            notification = Gio.Notification.new("代挂任务已完成")
            notification.set_body("所有后台续火花任务执行完毕。")
            notification.set_default_action("app.activate")
            try:
                self.get_application().send_notification("task-complete", notification)
            except:
                pass
        GLib.idle_add(_notify)
        
    def on_sponsor(self, btn):
        dialog = AboutDialog(self)
        dialog.present()
        
class AboutDialog(Adw.Window):
    def __init__(self, parent):
        super().__init__(title="关于", transient_for=parent, modal=True)
        self.set_default_size(420, 650)
        
        main_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        
        header = Gtk.HeaderBar()
        main_box.append(header)
        
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_vexpand(True)
        main_box.append(scroll)
        
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        scroll.set_child(content)
        
        top_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        top_box.set_margin_top(48)
        top_box.set_margin_bottom(32)
        top_box.set_halign(Gtk.Align.CENTER)
        content.append(top_box)
        
        icon = Gtk.Image.new_from_icon_name("application-x-executable")
        icon.set_pixel_size(128)
        top_box.append(icon)
        
        lbl_title = Gtk.Label(label="<b>火花助手</b>", use_markup=True)
        lbl_title.add_css_class("title-1")
        top_box.append(lbl_title)
        
        lbl_sub = Gtk.Label(label="Zhaozikai110812 倾力打造")
        lbl_sub.add_css_class("dim-label")
        top_box.append(lbl_sub)
        
        btn_ver = Gtk.Button(label="1.4.0")
        btn_ver.add_css_class("pill")
        btn_ver.set_sensitive(False)
        btn_ver.set_halign(Gtk.Align.CENTER)
        top_box.append(btn_ver)
        
        list_box = Gtk.ListBox()
        list_box.set_selection_mode(Gtk.SelectionMode.NONE)
        list_box.add_css_class("boxed-list")
        list_box.set_margin_start(32)
        list_box.set_margin_end(32)
        content.append(list_box)
        
        def add_link(title, url):
            row = Adw.ActionRow(title=title)
            icon_img = Gtk.Image(icon_name="external-link-symbolic")
            row.add_suffix(icon_img)
            row.set_activatable(True)
            row.connect("activated", lambda *_: webbrowser.open(url))
            list_box.append(row)
            
        add_link("项目首页 (W)", "https://github.com/xuezhangjam/DouyinSparkAssistant")
        add_link("获取更新 (U)", "https://github.com/xuezhangjam/DouyinSparkAssistant/releases")
        add_link("报告问题 (R)", "https://github.com/xuezhangjam/DouyinSparkAssistant/issues")
        
        donate_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        donate_box.set_halign(Gtk.Align.CENTER)
        donate_box.set_margin_top(24)
        donate_box.set_margin_bottom(32)
        content.append(donate_box)
        
        lbl_donate = Gtk.Label(label="<b>☕ 支持作者</b>", use_markup=True)
        donate_box.append(lbl_donate)
        
        pic = Gtk.Picture.new_for_filename(os.path.join(os.path.dirname(os.path.abspath(__file__)), "donate.png"))
        pic.set_size_request(250, 250)
        donate_box.append(pic)
        
        self.set_content(main_box)
class MyApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id="com.douyin.commercial")
        self.connect("shutdown", self.on_shutdown)
        self.connect("activate", self.on_activate)
        self.tray_process = None
        
        # 定义唤醒动作
        action = Gio.SimpleAction.new("activate", None)
        action.connect("activate", lambda a, v: self.on_activate(self))
        self.add_action(action)
        
    def on_shutdown(self, app):
        for window in self.get_windows():
            if isinstance(window, DouyinApp):
                window.on_stop(None)
                web = getattr(window, "web_process", None)
                if web and web.poll() is None:
                    web.terminate()
        if self.tray_process is not None and self.tray_process.poll() is None:
            self.tray_process.terminate()

    def on_activate(self, app):
        windows = self.get_windows()
        if windows:
            win = windows[0]
        else:
            win = DouyinApp(self)
            # 尝试启动托盘
            if self.tray_process is None or self.tray_process.poll() is not None:
                base_dir = os.path.dirname(os.path.abspath(__file__))
                self.tray_process = subprocess.Popen(
                    [sys.executable, os.path.join(base_dir, "tray_runner.py"), str(os.getpid())],
                )
        win.present()

if __name__ == "__main__":
    app = MyApp()
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, app.quit)
    sys.exit(app.run(sys.argv))
