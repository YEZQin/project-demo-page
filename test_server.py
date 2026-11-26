import http.client
import contextlib
import io
import json
from pathlib import Path
import sys
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

import server
import joint_console


class LaunchTests(unittest.TestCase):
    def test_launch_uses_fixed_visible_console_and_prevents_duplicates(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "scripts").mkdir()
            for name in ("start_l10_collection.ps1", "tactile_ffb_remote.py"):
                (root / "scripts" / name).touch()
            launcher = server.JointLauncher(root, "/srv robot/teleop")
            running = Mock()
            running.poll.return_value = None
            with patch("server.sys.platform", "win32"), patch("server.subprocess.Popen", return_value=running) as launch:
                self.assertTrue(launcher.start())
                self.assertFalse(launcher.start())
            launch.assert_called_once_with(
                [sys.executable, "-B", str(server.PAGE_DIR / "joint_console.py"),
                 str(root), "/srv robot/teleop"],
                cwd=root, creationflags=server.NEW_CONSOLE,
            )

    def test_failed_prerequisite_does_not_open_console(self):
        with tempfile.TemporaryDirectory() as directory:
            launcher = server.JointLauncher(Path(directory), "/srv/teleop")
            with patch("server.sys.platform", "win32"), patch("server.subprocess.Popen") as launch:
                with self.assertRaisesRegex(RuntimeError, "本机未找到"):
                    launcher.start()
            launch.assert_not_called()


class HttpTests(unittest.TestCase):
    def setUp(self):
        self.httpd = server.PortalServer(("127.0.0.1", 0), server.Handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.origin = f"http://127.0.0.1:{self.httpd.server_port}"

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join()

    def request(self, method, path, *, origin=None, host=None, body=None):
        headers = {"Origin": origin or self.origin, "X-Teleop-Launch": "1"}
        if host:
            headers["Host"] = host
        connection = http.client.HTTPConnection("127.0.0.1", self.httpd.server_port)
        try:
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            return response.status, response.read(), response.headers
        finally:
            connection.close()

    def test_card_and_control_page_are_separate(self):
        status, home, _ = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertEqual(home.count(b'href="./control.html"'), 1)
        self.assertNotIn(b'id="launch"', home)
        self.assertIn(b'id="robot-grid"', home)
        self.assertIn(b'B2 + Z1', home)
        self.assertIn(b'Kinova Gen3 + L10', home)
        status, control, headers = self.request("GET", "/control.html")
        self.assertEqual(status, 200)
        self.assertIn(b'id="launch"', control)
        self.assertEqual(headers["X-Frame-Options"], "DENY")

    def test_only_fixed_local_post_launches(self):
        with patch.object(self.httpd.launcher, "start", return_value=True) as launch:
            self.assertEqual(self.request("GET", "/api/launch/joint")[0], 404)
            self.assertEqual(self.request("POST", "/api/launch/b2z1")[0], 404)
            self.assertEqual(self.request("POST", "/api/launch/joint", origin="https://example.com")[0], 403)
            self.assertEqual(self.request("POST", "/api/launch/joint", host="example.com")[0], 403)
            self.assertEqual(self.request("POST", "/api/launch/joint", body=b'{"command":"test"}')[0], 400)
            self.assertEqual(self.request("GET", "/.git/config")[0], 404)
            status, body, _ = self.request("POST", "/api/launch/joint")
            self.assertEqual(status, 200)
            self.assertTrue(json.loads(body)["ok"])
            launch.assert_called_once_with()

    def test_duplicate_reports_active_workflow(self):
        with patch.object(self.httpd.launcher, "start", return_value=False):
            status, body, _ = self.request("POST", "/api/launch/joint")
            self.assertEqual(status, 409)
            self.assertIn("已有", json.loads(body)["message"])


class JointConsoleTests(unittest.TestCase):
    def test_bridge_preparation_finishes_before_child_terminals(self):
        children = [Mock(), Mock(), Mock()]
        powershell = "powershell.exe"
        with patch("joint_console.shutil.which", return_value=powershell), \
             patch("joint_console.subprocess.run") as prepare, \
             patch("joint_console.subprocess.Popen", side_effect=children) as spawn:
            with tempfile.TemporaryDirectory() as directory:
                workspace = Path(directory)
                joint_console.launch_joint(workspace, "/robot/teleop")
        self.assertEqual(prepare.call_args.args[0][-2:], ["-Step", "Prepare"])
        self.assertTrue(prepare.call_args.kwargs["check"])
        first, second, third = [call.args[0] for call in spawn.call_args_list]
        self.assertEqual(first[-1], "record")
        self.assertEqual(second[-1], "hand")
        self.assertEqual(third[-2:], ["-Step", "Arm"])
        for child in children:
            child.wait.assert_called_once_with()

    def test_bridge_failure_opens_no_other_terminal(self):
        with patch("joint_console.shutil.which", return_value="powershell.exe"), \
             patch("joint_console.subprocess.run", side_effect=subprocess.CalledProcessError(1, "prepare")), \
             patch("joint_console.subprocess.Popen") as spawn:
            with self.assertRaises(subprocess.CalledProcessError):
                joint_console.launch_joint(Path("."), "/robot/teleop")
        spawn.assert_not_called()

    def test_hand_checks_collector_and_uses_original_confirmation(self):
        command = joint_console.remote_command("/robot/teleop", "hand")
        script = "/robot/teleop/scripts/start_l10_collection.sh"
        self.assertLess(command.index(f"{script} status"), command.index(f"{script} hand"))
        self.assertNotIn("HAND", command)
        self.assertEqual(joint_console.remote_command("/robot/teleop", "record"), f"exec bash {script} record")

    def test_remote_console_uses_pty_and_forwards_ctrl_c(self):
        channel = Mock()
        channel.recv_ready.side_effect = [True, False]
        channel.recv.return_value = b"Remote prompt"
        channel.exit_status_ready.return_value = True
        channel.recv_exit_status.return_value = 130
        client = Mock()
        transport = client.get_transport.return_value
        transport.open_session.return_value = contextlib.nullcontext(channel)
        connector = Mock()
        connector.connect.return_value = contextlib.nullcontext(client)
        keyboard = Mock()
        keyboard.kbhit.return_value = True
        keyboard.getwch.side_effect = KeyboardInterrupt
        with patch.dict(sys.modules, {"msvcrt": keyboard, "tactile_ffb_remote": connector}), \
             patch.object(sys, "path", list(sys.path)), contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(joint_console.run_remote_console(Path("."), "/robot/teleop", "hand"), 130)
        self.assertIn("Remote prompt", output.getvalue())
        channel.get_pty.assert_called_once_with(term="dumb")
        channel.exec_command.assert_called_once_with(joint_console.remote_command("/robot/teleop", "hand"))
        channel.sendall.assert_called_once_with(b"\x03")


if __name__ == "__main__":
    unittest.main()
