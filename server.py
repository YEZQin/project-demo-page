"""Local portal for teleoperation, replay, and simulation results."""

import argparse
from http.server import HTTPServer, SimpleHTTPRequestHandler
from importlib import import_module
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import threading
from urllib.parse import urlsplit
import webbrowser


PAGE_DIR = Path(__file__).resolve().parent
ROBOT_DIR = Path.home() / "Code/Deploy/Z1/z1_control_dds"
COMMAND = ["bash", "scripts/start_teleop_tmux.sh", "--skip-service",
           "--mode", "live", "--b2-interface", "enp110s0", "--record"]
DEX_EXPERIMENTS = Path("experiments/dex_benchmark_20261103")
RESEARCH_FILES = {
    "supermimic": Path("experiments/supermimic_drift_20261102/media/supermimic_4090_tracking_overlay.mp4"),
    "wuji": DEX_EXPERIMENTS / "closed_loop_pilot_20261111/media/wuji_closed_loop_brief.mp4",
}
TELEOP_REPORTS = {
    "combined-guide": Path("teleop_capture/PASSIVE_ORIGINAL_COMMANDS.md"),
    "nova2-gen3": Path("nova2_kinova_teleop/docs/ACCEPTANCE-MATRIX.md"),
}
RESEARCH_REPORTS = {
    "l10-sim": DEX_EXPERIMENTS / "l10/object_task_20261105/README.md",
    "sharpadex": Path("reports/sharpadex-action-ablation-20261112.md"),
}


def launch_b2z1():
    if not (ROBOT_DIR / COMMAND[1]).is_file():
        raise RuntimeError(f"脚本不存在：{ROBOT_DIR / COMMAND[1]}")
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        raise RuntimeError("未检测到桌面会话，请在本机桌面终端运行 python3 server.py。")

    # Keep script errors visible after tmux exits or startup fails.
    body = shlex.join(COMMAND) + '; status=$?; printf "\\n脚本已退出（%s），按回车关闭终端。" "$status"; read -r _'
    for name, separator in [("gnome-terminal", "--"), ("konsole", "-e"),
                            ("xfce4-terminal", "-x"), ("xterm", "-e")]:
        executable = shutil.which(name)
        if executable:
            break
    else:
        raise RuntimeError("未找到终端，请安装 gnome-terminal 或 xterm。")

    # GNOME Terminal delegates the window to its desktop process and returns.
    # Other terminals stay attached: launch them without blocking the HTTP server.
    argv = [executable, separator, "bash", "-c", body]
    if name == "gnome-terminal":
        result = subprocess.run(argv, cwd=ROBOT_DIR, capture_output=True, text=True, timeout=15)
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or "终端启动失败。")
    else:
        process = subprocess.Popen(argv, cwd=ROBOT_DIR, start_new_session=True)
        # Reap the terminal when it closes without blocking subsequent requests.
        threading.Thread(target=process.wait, daemon=True).start()


class LocalWorkspace:
    def __init__(self, teleop_root, research_root):
        self.teleop_root = teleop_root
        self.research_root = research_root
        self.observatory = None
        self.observatory_thread = None

    def observatory_url(self):
        if self.observatory is None:
            if not (self.teleop_root / "research_ui/server.py").is_file():
                raise RuntimeError("本机未找到科研观测台，请用 --workspace 指定现有遥操工作区。")
            root = str(self.teleop_root)
            sys.path.insert(0, root)
            try:
                ui = import_module("research_ui.server")
            except ImportError as error:
                raise RuntimeError("无法加载科研观测台，请核对工作区与 Python 环境。") from error
            finally:
                sys.path.remove(root)
            self.observatory = ui.create_server(ui.Observatory(ui.Config()), host="127.0.0.1", port=0)
            self.observatory_thread = threading.Thread(target=self.observatory.serve_forever, daemon=True)
            self.observatory_thread.start()
        return f"http://127.0.0.1:{self.observatory.server_port}/?mode=replay"

    def asset_path(self, root, relative_path, workspace_arg):
        asset = (root / relative_path).resolve()
        if not asset.is_relative_to(root) or not asset.is_file():
            raise RuntimeError(f"本机未找到 {relative_path.name}，请核对 {workspace_arg} 工作区和已有产物。")
        return asset

    def open_file(self, root, relative_path, workspace_arg):
        asset = self.asset_path(root, relative_path, workspace_arg)
        if not webbrowser.open(asset.as_uri()):
            raise RuntimeError(f"系统未能打开 {relative_path.name}，请在本机文件管理器打开。")

    def report_file(self, action):
        if action in TELEOP_REPORTS:
            return self.asset_path(self.teleop_root, TELEOP_REPORTS[action], "--workspace")
        return self.asset_path(self.research_root, RESEARCH_REPORTS[action], "--research-workspace")

    def close(self):
        if self.observatory_thread is not None:
            self.observatory.shutdown()
            self.observatory.server_close()
            self.observatory_thread.join()


class PortalServer(HTTPServer):
    def __init__(self, address, handler, *, workspace=None, research_workspace=None):
        root = (workspace or PAGE_DIR.parent).resolve()
        research = (research_workspace or root.parent / "261023_SharpaDex_hand").resolve()
        self.workspace = LocalWorkspace(root, research)
        super().__init__(address, handler)

    def server_close(self):
        self.workspace.close()
        super().server_close()


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(PAGE_DIR), **kwargs)

    def allowed_host(self):
        port = self.server.server_port
        return self.headers.get("Host") in {f"127.0.0.1:{port}", f"localhost:{port}"}

    def send_json(self, status, message, **fields):
        body = json.dumps({"ok": status == 200, "message": message, **fields}, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if not self.allowed_host() or self.headers.get("Origin") != f"http://{self.headers.get('Host')}" or self.headers.get("X-Teleop-Launch") != "1":
            self.send_json(403, "请从本地启动服务的页面操作。")
            return
        prefix = "/api/launch/"
        if not self.path.startswith(prefix):
            return self.send_json(404, "未配置此启动入口。")
        action = self.path.removeprefix(prefix)
        try:
            if action == "b2z1":
                launch_b2z1()
                return self.send_json(200, "已请求打开 B2 + Z1 遥操终端，请在终端查看启动结果。")
            if action == "observatory":
                return self.send_json(200, "科研观测台已启动。", url=self.server.workspace.observatory_url())
            if action == "replay":
                workspace = self.server.workspace
                workspace.open_file(workspace.teleop_root, Path("exports/saved-data.html"), "--workspace")
                return self.send_json(200, "已请求打开本机 LeRobot 数据回放。")
            if action in RESEARCH_FILES:
                workspace = self.server.workspace
                workspace.open_file(workspace.research_root, RESEARCH_FILES[action], "--research-workspace")
                return self.send_json(200, "已请求打开本机实验产物。")
            if action in TELEOP_REPORTS or action in RESEARCH_REPORTS:
                self.server.workspace.report_file(action)
                return self.send_json(200, "本机文档可用。", url=f"/local-report/{action}")
            return self.send_json(404, "未配置此启动入口。")
        except (RuntimeError, OSError, subprocess.SubprocessError, webbrowser.Error) as error:
            self.send_json(500, str(error))

    def send_head(self):
        if not self.allowed_host():
            self.send_error(403)
            return None
        path = urlsplit(self.path).path
        if path.startswith("/local-report/"):
            action = path.removeprefix("/local-report/")
            if action in TELEOP_REPORTS or action in RESEARCH_REPORTS:
                try:
                    report = self.server.workspace.report_file(action).open("rb")
                except (OSError, RuntimeError):
                    self.send_error(404)
                    return None
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(os.fstat(report.fileno()).st_size))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
                self.end_headers()
                return report
        if path not in {"/", "/index.html", "/app.js", "/styles.css"}:
            self.send_error(404)
            return None
        return super().send_head()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--workspace", type=Path, help="已有科研观测台和 LeRobot 本机副本所在目录")
    parser.add_argument("--research-workspace", type=Path, help="已有仿真视频和实验记录所在目录")
    args = parser.parse_args()
    with PortalServer(("127.0.0.1", args.port), Handler, workspace=args.workspace,
                      research_workspace=args.research_workspace) as httpd:
        print(f"遥操入口：http://127.0.0.1:{httpd.server_port}", flush=True)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
