## Windows 和 Linux 桌面版 v1.4.0

- 两端都可以单独启用或暂停每位好友，自动保存。暂停客户保留个人设置，全部关闭时跳过该客户。
- 客户列表支持按备注、客户 ID、好友昵称和启用状态筛选。单独、批量和定时任务都会检查开关，按完整昵称匹配。
- Windows 使用 Fluent 风格的 Qt 桌面界面，支持深浅色、托盘、名单导入、扫码登录、浏览器自检和定时执行。
- Linux 更新 GTK 桌面端和本机管理页，显示实际启用人数。名单有冲突或文件损坏时保留原文件。
- 新设备首次启动直接进入空白工作台。已有的数据目录继续使用。

## 选择下载包

| 系统 | 下载文件 |
| --- | --- |
| Windows 10 / 11 x64，内置 Chromium | `SparkAssistant-1.4.0-Windows-x64.zip` |
| Windows 10 / 11 x64，使用本机 Edge 或 Chrome | `SparkAssistant-1.4.0-Windows-x64-SystemBrowser.zip` |
| Debian 12+ / Ubuntu 24.04+ x64 | `sparkassistant_1.4.0_amd64.deb` |
| Fedora 等支持 Libadwaita 1.2+ 的发行版 | `sparkassistant-1.4.0-1.noarch.rpm` |

Windows 完整解压后双击 `SparkAssistant.exe`，无需安装 Python。Linux 首次启动需要联网安装依赖。安装包未签名，请对照 `SHA256SUMS.txt` 核验。

**升级前请退出旧程序并备份名单。** 旧版本不识别好友开关。首次手动执行默认勾选「测试模式（不发送）」，请核对好友名单后再关闭。搜索和筛选只影响显示，批量执行会处理全部已启用客户。同一客户下的重名好友请先设置不同备注。

[安装和升级说明](https://github.com/xuezhangjam/DouyinSparkAssistant/blob/v1.4.0/README.md) · [Windows 使用说明](https://github.com/xuezhangjam/DouyinSparkAssistant/blob/v1.4.0/WINDOWS.md)
