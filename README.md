# 网络工程师工具

当前版本：v0.0.3

一款基于 Python 和 PySide6 开发的桌面运维工具集，面向网络工程师及需要进行日常网络排障的用户。应用将IPv4 子网计算、网卡 IP 配置、路由追踪与 TCP/UDP 端口测试、文本差异比较、批量连通性探测整合在统一界面中，并支持中英文界面切换。

- GitHub：https://github.com/zhuhezhang/network_engineer_tools
- Gitee：https://gitee.com/zhuhezhang/network_engineer_tools

## 功能介绍

### IP 地址计算

- 根据 IPv4 地址和掩码/前缀计算网络相关信息。
- 支持子网覆盖（汇总）计算和 VLSM 地址规划。
- 提供输入校验及结果展示，辅助地址规划和网络排障。

### 网卡 IP 地址设置

- 查看本机网络适配器及其 IP 配置信息。
- 配置 IP 地址、子网掩码、网关和 DNS，支持 DHCP/手动配置相关操作。
- 可保存常用配置方案，方便在不同网络环境间切换。
- Windows 上修改网卡配置可能需要管理员权限；请确认配置正确后再应用。

### Tracert 与端口测试

- Windows 与 macOS 使用 `icmplib` 执行 ICMP 路由追踪；Linux 优先调用系统 `traceroute`，命令不可用时通过 `pkexec` 授权后回退到 `icmplib`；可设置最大跳数、每跳探测数与超时。
- 端口测试支持本机作为**客户端**或**服务端**，协议可选 **TCP** / **UDP**。
- 客户端：探测目标端口并给出明确结果（通 / 不通）；可发送自定义内容并查看对端响应。
- 服务端：本机监听指定端口；端口已被占用时会弹窗提示；TCP/UDP 默认回显收到的数据，便于双向联调。

### 文本对比

- 并排编辑和比较两份文本，清晰查看新增、删除和修改内容。
- 提供行号和字符级差异高亮，便于定位细节。
- 支持从不同编码的文本文件导入内容。
- 支持查找、查找下一个/上一个以及替换，可使用大小写匹配、全词匹配和正则表达式。
- 支持调整文本区域比例、字体缩放以及中英文界面切换。

### 批量 Ping

- 可同时对多个 IP 地址或域名进行连通性探测，并按设定间隔持续检测；Linux 优先调用系统 `ping`，命令不可用时通过 `pkexec` 授权后回退到 `icmplib`。
- 实时查看成功/失败状态、丢包率和时延统计。
- 可调整探测并发数（默认 50，范围 1–500）。
- 失败目标使用浅红色高亮，表格列宽可根据需要调整。

### 界面与操作

- 支持简体中文和 English 界面。
- 支持全局字体缩放，并可使用 Ctrl（macOS 使用 Cmd）+ 鼠标滚轮调整。
- 主窗口侧边栏宽度可拖动调整；部分分割区域支持双击恢复默认比例。

## 环境要求

- Python 3.8 或更高版本
- pip
- Windows、Linux 或 macOS（网卡配置能力与系统平台相关）

## 安装依赖

在项目目录中运行：

```bash
python -m pip install PySide6 charset-normalizer icmplib
```

## 运行

```bash
python main.py
```

## 使用提示

- 批量 Ping 可输入多个目标，按页面提示设置探测间隔、超时和并发数后开始检测。
- 网卡 IP 配置会影响当前设备的网络连接。应用配置前建议先记录原有设置，并确保地址、掩码、网关和 DNS 参数符合当前网络环境。
- 端口测试服务端会占用本机端口；停止测试后会释放。客户端/服务端联调时建议先启动服务端再启动客户端。
- Linux 上如需创建虚拟环境，可使用 `python3 -m venv .venv`；Windows 可使用 `python -m venv .venv`。激活环境后再安装依赖。
- Linux 缺少系统 `ping` 或 `traceroute` 时，ICMP 回退需要系统已安装 `pkexec`，并运行可显示授权对话框的 Polkit 身份验证代理。

## 打包

项目可使用 PyInstaller 或 Nuitka 打包。以下为基本示例，实际参数可根据运行平台和发布方式调整：

```bash
pyinstaller -F -w main.py
```

PySide6 应用也可以使用 Nuitka 构建；Windows 下可按项目需要配置 GUI 模式和产品信息。单文件模式可能被部分安全软件误报，发布前建议在目标环境充分测试。

推送 `v*` 标签后，GitHub Actions 会自动用 PyInstaller 构建多平台产物，并发布到 [Releases](https://github.com/zhuhezhang/network_engineer_tools/releases)。发布前请走下方发版脚本，保证 tag 与 `app_version.py`、两个 README 中的版本号一致。当前不发布代码签名证书签署的安装包，也不发布 glibc228 兼容专用构建。

每个正式版本通常包含这些附件（以 `v0.0.2` 为例）：

- `network_engineer_tools-v0.0.2-windows-x86_64.zip`
- `network_engineer_tools-v0.0.2-windows-x86_64.msi`
- `network_engineer_tools-v0.0.2-linux-x86_64.tar.gz`
- `network_engineer_tools-v0.0.2-linux-x86_64.deb`
- `network_engineer_tools-v0.0.2-linux-x86_64.AppImage`
- `network_engineer_tools-v0.0.2-linux-x86_64.flatpak`
- `network_engineer_tools-v0.0.2-linux-aarch64.tar.gz`
- `network_engineer_tools-v0.0.2-linux-aarch64.deb`
- `network_engineer_tools-v0.0.2-macos-aarch64.zip`
- `network_engineer_tools-v0.0.2-macos-x86_64.zip`

其中 `.deb` / AppImage / Flatpak / MSI 为附加打包步骤，构建失败时不会阻断便携包（zip / tar.gz）发布。

## 发版

使用发布脚本，让 Git tag 指向的提交本身就已经包含匹配的版本号。远程名通过 `--remote` 传入（本仓库常用 `github`，不一定是 `origin`）。

```bash
python scripts/release.py v0.0.2 --push --remote github
```

脚本会：

- 要求已跟踪文件没有未提交改动
- 更新 `app_version.py` 以及 `README.md` / `README_EN.md` 中的版本号
- 验证 `APP_VERSION` 与 tag 一致
- 提交版本号变更
- 创建 annotated tag
- 传入 `--push` 时推送到指定远程的当前分支和 tag

如果想先在本地创建提交和 tag，不立即推送：

```bash
python scripts/release.py v0.0.2 --remote github
git push github HEAD
git push github v0.0.2
```

仅预览将要执行的操作：

```bash
python scripts/release.py v0.0.2 --remote github --dry-run
```

Release workflow 会在收到 `v*` tag 后构建上述多平台附件并创建 GitHub Release。例如 tag 为 `v0.0.2` 时，提交中的 `APP_VERSION` 与 README 版本行应为 `v0.0.2`。也可在 Actions 页手动 `workflow_dispatch` 试构建（只上传 workflow artifacts，不创建 Release）。

## 许可证

本项目源码采用 [MIT License](LICENSE)。第三方依赖的许可证说明见 [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md)。
