# Kinova Gen3 + LinkerHand L10 联合遥操工作台

[公开工作台](https://yezqin.github.io/project-demo-page/)保留 G1 和 B2 + Z1 卡片，供查看和选择。点击新增的 Kinova Gen3 + L10 卡片进入联合遥操控制台。网页在运行原程序的 Windows 主机上请求启动，L10 和只读采集器仍运行在原 Ubuntu 从机。

## 本机启动

在 Windows 上用现有遥操环境运行。需要 Python 3.10 或更新版本、Windows PowerShell、原 Windows 启动脚本和可用的原 SSH 连接器。请在仓库目录运行，将参数换成原 L10 工程在 Ubuntu 上的绝对目录。

```powershell
python server.py --hand-project '/path/to/nova2_l10_teleop'
```

默认从仓库的上一级加载 `scripts/start_l10_collection.ps1` 和 `scripts/tactile_ffb_remote.py`。仓库在其他位置时，加 `--workspace <Windows 遥操工作区>`。打开[本机首页](http://127.0.0.1:8080/)，点击 Kinova Gen3 + L10 卡片，再点击「一键启动遥操」。如修改了 `--port`，请使用实际的本机地址。

### 启动窗口

1. Windows 启动窗口运行原 `-Step Prepare`，准备或复用 PICO 和只读数据桥。
2. Ubuntu 采集窗口运行原 `record`。L10 窗口等采集器可用后运行原 `hand`，现场确认输入 `HAND`。
3. Windows Kinova 窗口运行原 `-Step Arm`。按提示采集方向并检查输入，完成现场检查后输入 `MOVE`。

网页上的状态表示终端是否已经打开。跟随状态、停机与故障看相应的原终端。在各操作终端按原流程暂停或退出，关闭相关终端后可重新启动。

HTTP 服务绑定 Windows 本机回环地址，启动请求限于同源、固定路径和空请求体。实验数据和视频保存在现有工作区。

## 验证

```powershell
python -B -m unittest -v
node --check app.js
```

服务测试用模拟进程验证入口、重复启动限制和原工作流调用顺序。实机操作沿用原项目现场流程。
