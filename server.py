"""Serve the joint teleoperation entry and open its Windows console."""

import argparse
from http.server import HTTPServer, SimpleHTTPRequestHandler
import json
from pathlib import Path, PurePosixPath
import subprocess
import sys
from urllib.parse import urlsplit


PAGE_DIR = Path(__file__).resolve().parent
NEW_CONSOLE = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
ASSETS = {"/", "/index.html", "/control.html", "/styles.css", "/app.js"}
START_PATH = "/api/launch/joint"


class JointLauncher:
    def __init__(self, workspace, hand_project):
        self.workspace = workspace
        self.hand_project = hand_project
        self.process = None

    def start(self):
        if self.process is not None and self.process.poll() is None:
            return False
        if sys.platform != "win32":
            raise RuntimeError("请在配有原遥操程序的 Windows 主机上启动工作台。")
        for filename in ("start_l10_collection.ps1", "tactile_ffb_remote.py"):
            if not (self.workspace / "scripts" / filename).is_file():
                raise RuntimeError(f"本机未找到 {filename}，请核对 --workspace。")
        if not self.hand_project or not PurePosixPath(self.hand_project).is_absolute():
            raise RuntimeError("请用 --hand-project 指定 Ubuntu 上原 L10 工程的绝对路径。")
        self.process = subprocess.Popen(
            [sys.executable, "-B", str(PAGE_DIR / "joint_console.py"),
             str(self.workspace), self.hand_project],
            cwd=self.workspace, creationflags=NEW_CONSOLE,
        )
        return True


class PortalServer(HTTPServer):
    def __init__(self, address, handler, *, workspace=None, hand_project=None):
        self.launcher = JointLauncher((workspace or PAGE_DIR.parent).resolve(), hand_project)
        super().__init__(address, handler)


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(PAGE_DIR), **kwargs)

    def allowed_host(self):
        port = self.server.server_port
        return self.headers.get("Host") in {f"127.0.0.1:{port}", f"localhost:{port}"}

    def end_headers(self):
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

    def send_head(self):
        if not self.allowed_host():
            self.send_error(403)
            return None
        if urlsplit(self.path).path not in ASSETS:
            self.send_error(404)
            return None
        return super().send_head()

    def send_json(self, status, message):
        body = json.dumps({"ok": status == 200, "message": message}, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if (not self.allowed_host() or self.headers.get("Origin") != f"http://{self.headers.get('Host')}"
                or self.headers.get("X-Teleop-Launch") != "1"):
            return self.send_json(403, "请在本机控制页启动。")
        if self.path != START_PATH:
            return self.send_json(404, "未配置此启动入口。")
        if self.headers.get("Transfer-Encoding") or self.headers.get("Content-Length", "0") != "0":
            return self.send_json(400, "启动请求应为空。")
        try:
            if not self.server.launcher.start():
                return self.send_json(409, "已有联合遥操终端，请在终端查看状态。")
        except RuntimeError as error:
            return self.send_json(500, str(error))
        except OSError:
            return self.send_json(500, "无法打开联合遥操终端，请检查本机 Python 和启动权限。")
        return self.send_json(200, "联合遥操启动窗口已打开。请查看终端，按原流程确认 MOVE 和 HAND。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--workspace", type=Path, help="Windows 上现有遥操工作区")
    parser.add_argument("--hand-project", help="Ubuntu 上现有 L10 工程的绝对路径")
    args = parser.parse_args()
    with PortalServer(("127.0.0.1", args.port), Handler, workspace=args.workspace,
                      hand_project=args.hand_project) as httpd:
        print(f"联合遥操工作台：http://127.0.0.1:{httpd.server_port}/", flush=True)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
