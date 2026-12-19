# 火花助手 · Windows 与 Linux 桌面版

火花助手用独立的本机浏览器目录管理不同客户的抖音网页会话。每位客户和每位好友都有独立开关。支持扫码登录、查找名单、单独执行、批量执行和每日定时任务。

[下载 v1.4.0](https://github.com/xuezhangjam/DouyinSparkAssistant/releases/tag/v1.4.0) · [Windows 使用说明](WINDOWS.md) · [本版更新](RELEASE_NOTES.md)

## 安装

| 平台 | 文件 | 操作 |
| --- | --- | --- |
| Windows 10 / 11 x64 | `SparkAssistant-1.4.0-Windows-x64.zip` | 内置 Chromium。完整解压后双击 `SparkAssistant.exe` |
| Windows 10 / 11 x64 轻量版 | `SparkAssistant-1.4.0-Windows-x64-SystemBrowser.zip` | 需要本机 Edge 或 Chrome。完整解压后双击 `SparkAssistant.exe` |
| Debian 12+ / Ubuntu 24.04+ x64 | `sparkassistant_1.4.0_amd64.deb` | `sudo apt install ./sparkassistant_1.4.0_amd64.deb` |
| Fedora 等 RPM 系统 | `sparkassistant-1.4.0-1.noarch.rpm` | `sudo dnf install ./sparkassistant-1.4.0-1.noarch.rpm` |

Windows 端使用 Qt / PySide6 和 Fluent 风格图标，支持深浅配色、搜索、导入名单、浏览器自检和系统托盘。便携包已含 Python，保留解压出来的整个目录。

Linux 端使用 GTK 4 和 Libadwaita 1.2 以上版本。安装后在应用列表打开「火花助手」或执行 `sparkassistant`。首次启动会联网安装 Python 依赖，优先使用本机 Chromium、Chrome 或 Edge。未找到可用浏览器时会尝试下载 Playwright Chromium。也可以用环境变量 `SPARK_CHROMIUM_PATH` 指定浏览器可执行文件的绝对路径。

## 首次使用

1. 新设备首次启动时名单为空。添加客户，填写备注名和好友在聊天列表里的完整昵称。
2. Windows 用户点击「登录 / 浏览器」。Linux 桌面端在新建客户时会打开浏览器。手动扫码登录，完成后关闭浏览器窗口。
3. 选中客户，逐个调整好友开关。所有开关自动保存。Windows 也支持用方向键选中好友并按空格切换。需要修改执行中的名单时，请先停止任务。
4. 首次手动执行默认开启「测试模式」，只检查好友定位。确认昵称和范围后，再关闭测试模式执行真实任务。仅在账号及联系人的授权范围内使用，遵守平台规则。

搜索支持客户 ID、备注名和好友名。搜索与筛选仅影响列表显示。批量和定时任务遍历所有启用的客户，只处理其中已启用的好友。客户暂停后保留原有好友设置。所有好友都关闭时会跳过该客户。

好友开关按客户和完整昵称保存。旧名单和新增昵称默认启用，改名或删除后重新添加按新增处理。同一客户下的同名好友需要先设置不同备注。旧数据没有客户状态时默认暂停，请核对后再启用。

## 数据和升级

升级前退出旧程序及托盘进程，备份名单。旧版本无法识别 `disabled_friends`，请勿混用不同版本执行任务。

- Windows 使用 `%LOCALAPPDATA%\SparkAssistant`。导入名单的客户默认暂停，跨设备请重新扫码。
- Linux 安装包使用 `~/.local/share/SparkAssistant`。直接运行源码时使用当前工作目录。管理页由桌面按钮按需启动，地址为 `http://127.0.0.1:8000`，仅限本机使用。
- `clients.json` 保存客户、好友和暂停名单。`user_data_*` 包含浏览器登录会话。请勿上传或分享数据目录、日志或未脱敏的名单。
- Windows 定时任务要求助手保持运行，可驻留托盘。Linux 使用系统 cron。启用 Linux 定时或开机批量任务会按设置进行真实执行，请先核对名单。

## 从发行源码构建

使用对应版本的源代码包，或只克隆发行标签。

```bash
git clone --depth 1 --branch v1.4.0 https://github.com/xuezhangjam/DouyinSparkAssistant.git
cd DouyinSparkAssistant
```

Windows 构建步骤见 [WINDOWS.md](WINDOWS.md)。Linux 打包需要 Bash、Node.js 22.12+ 和 npm、dpkg-deb，以及可选的 rpmbuild。

```bash
bash build_packages.sh --desktop-only
```

Linux 源码开发环境需要系统 Python 3.10+、GTK 4、Libadwaita、PyGObject、Cairo 和托盘的 AppIndicator 支持。Debian 系列可执行以下命令。

```bash
sudo apt install python3-venv python3-gi python3-gi-cairo gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-ayatanaappindicator3-0.1
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m playwright install chromium
(cd web_ui && npm ci && npm run build)
python gui_gtk.py
```

## 致谢和许可

项目由作者主导研发，早期开发得到 Google Antigravity 辅助。项目沿用 MIT 许可。Windows 随附的开源组件、图标和许可见 [第三方说明](THIRD_PARTY_NOTICES.md) 和 [licenses](licenses/)。

感谢支持项目维护。

<img src="donate.png" width="240" alt="赞赏码">
