"""Open the existing joint workflow in separate, interactive Windows consoles."""

import argparse
import codecs
from pathlib import Path, PurePosixPath
import shlex
import shutil
import subprocess
import sys
import time


CONSOLE_SCRIPT = Path(__file__).resolve()
NEW_CONSOLE = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)


def remote_command(project, role):
    launcher = shlex.join(["bash", str(PurePosixPath(project) / "scripts/start_l10_collection.sh")])
    if role == "record":
        return f"exec {launcher} record"
    wait_then_launch = (
        "for attempt in {1..30}; do "
        f"if {launcher} status >/dev/null 2>&1; then exec {launcher} hand; fi; "
        "sleep 1; done; "
        "echo 'Collector not ready. Check the Ubuntu recording console.' >&2; exit 1"
    )
    return f"bash -c {shlex.quote(wait_then_launch)}"


def run_remote_console(workspace, project, role):
    import msvcrt

    # Reuse the user's existing pinned SSH connector.
    sys.path.insert(0, str(workspace / "scripts"))
    from tactile_ffb_remote import connect

    if role == "hand":
        print("L10 终端正在等原采集器就绪，随后会显示现场 HAND 确认。", flush=True)
    else:
        print("正在打开 Ubuntu 只读采集终端。", flush=True)
    with connect() as client:
        transport = client.get_transport()
        transport.set_keepalive(10)
        with transport.open_session(timeout=10) as channel:
            channel.get_pty(term="dumb")
            channel.exec_command(remote_command(project, role))
            channel.settimeout(2)
            decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
            while True:
                try:
                    if channel.recv_ready():
                        print(decoder.decode(channel.recv(32768)), end="", flush=True)
                    elif channel.exit_status_ready():
                        print(decoder.decode(b"", final=True), end="", flush=True)
                        return channel.recv_exit_status()
                    if msvcrt.kbhit():
                        key = msvcrt.getwch()
                        if key in ("\x00", "\xe0"):
                            msvcrt.getwch()
                        else:
                            channel.sendall(key.encode("utf-8"))
                    time.sleep(0.03)
                except KeyboardInterrupt:
                    # Let the original remote program handle SIGINT through its PTY.
                    channel.sendall(b"\x03")


def launch_joint(workspace, project):
    powershell = shutil.which("powershell.exe")
    if powershell is None:
        raise RuntimeError("未找到 Windows PowerShell。")
    arm = str(workspace / "scripts/start_l10_collection.ps1")
    print("准备 Windows 上的 PICO 服务和只读数据桥。", flush=True)
    subprocess.run([powershell, "-NoProfile", "-File", arm, "-Step", "Prepare"],
                   cwd=workspace, check=True)

    remote = [sys.executable, "-B", str(CONSOLE_SCRIPT), str(workspace), project]
    commands = (
        [*remote, "record"],
        [*remote, "hand"],
        [powershell, "-NoProfile", "-NoExit", "-File", arm, "-Step", "Arm"],
    )
    children = []
    try:
        for command in commands:
            children.append(subprocess.Popen(command, cwd=workspace, creationflags=NEW_CONSOLE))
    except OSError:
        print("部分终端未能打开。请查看已打开的终端，并在对应终端按原流程处理。", flush=True)
    else:
        print("采集、L10 和 Kinova 窗口已打开。请按原流程确认 HAND 和 MOVE。", flush=True)

    for child in children:
        while True:
            try:
                child.wait()
                break
            except KeyboardInterrupt:
                print("请在对应操作终端处理暂停或退出。", flush=True)
    return 0 if len(children) == len(commands) else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    parser.add_argument("hand_project")
    parser.add_argument("role", nargs="?", default="joint", choices=("joint", "record", "hand"))
    args = parser.parse_args()
    try:
        if args.role == "joint":
            result = launch_joint(args.workspace, args.hand_project)
        else:
            result = run_remote_console(args.workspace, args.hand_project, args.role)
    except Exception as error:
        print(f"工作流终端中断（{type(error).__name__}）。请检查原程序提示和现场设备。", flush=True)
        result = 1
    if result:
        try:
            input(f"此终端退出状态为 {result}。按回车关闭。")
        except (EOFError, KeyboardInterrupt):
            pass
    return result


if __name__ == "__main__":
    raise SystemExit(main())
