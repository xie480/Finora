"""仅用隔离合成账本和回环地址验收 Windows 登录入口。"""

import msvcrt
import os
import secrets
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, call, patch

import win32crypt

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/finora/scripts"))
import logon  # noqa: E402
from vault import transaction  # noqa: E402


class TestTask(unittest.TestCase):
    """只调用系统 XML 验证接口，不登记任务。"""

    def test_migration(self):
        """模拟任务登记失败和成功，核对合成凭据回滚与旧项移除顺序。"""
        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(sys, "frozen", True, create=True),
            patch.object(logon, "definition") as define,
            patch.object(logon, "existing") as existing,
            patch.object(logon, "legacy") as legacy,
        ):
            path = Path(root) / "fake.vault"
            secret = path.with_suffix(".vault.dpapi")
            secret.write_bytes(b"previous")
            folder = MagicMock()
            define.return_value = folder, "fake", MagicMock(), "test"
            existing.side_effect = [None, None, MagicMock()]
            folder.RegisterTaskDefinition.side_effect = [PermissionError(), None]
            with self.assertRaises(PermissionError):
                logon.startup(path, "synthetic", True)
            self.assertEqual(secret.read_bytes(), b"previous")
            legacy.assert_called_once_with(path)
            logon.startup(path, "synthetic", True)
            self.assertNotEqual(secret.read_bytes(), b"previous")
            self.assertEqual(
                legacy.call_args_list, [call(path), call(path), call(path, True)]
            )

    def test_xml(self):
        """校验普通用户、登录延迟、重试、单实例和路径转义。"""
        p = Path(r"D:\Codex\test & space\fake.vault")
        exe = p.parent / "FinoraSync.exe"
        xml = logon.validate(p, exe)
        for value in (
            "PT45S",
            "IgnoreNew",
            "PT1M",
            "<Count>3</Count>",
            "InteractiveToken",
            "LeastPrivilege",
            "PT0S",
            "--background",
        ):
            self.assertIn(value, xml)
        task = logon.definition(p, exe)[2]
        action = task.Actions.Item(1)
        self.assertEqual(action.Path, str(exe))
        self.assertEqual(action.WorkingDirectory, str(exe.parent))
        self.assertEqual(
            action.Arguments,
            subprocess.list2cmdline(["run", "--vault", str(p), "--background"]),
        )


@unittest.skipUnless(os.getenv("FINORA_TEST_EXE"), "需要指定本次隔离构建的 EXE")
class TestBackground(unittest.TestCase):
    """运行已打包程序，不读取正式数据或注册启动任务。"""

    def setUp(self):
        """独立 DPAPI、随机锁与未监听回环端口。"""
        tmp = tempfile.TemporaryDirectory(dir=r"D:\Codex")
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "sensitive sample.vault"
        self.log = self.path.with_name(self.path.name + ".startup.log")
        self.pw = secrets.token_hex(32)
        self.token = secrets.token_hex(32)
        with transaction(self.path, self.pw, True) as db:
            db.update(
                storage="sqlite",
                device=dict(
                    last=0,
                    key=secrets.token_hex(16),
                    relay=dict(
                        host="",
                        url="https://127.0.0.1:1",
                        id=secrets.token_hex(16),
                        token=self.token,
                        key=secrets.token_hex(32),
                    ),
                ),
            )
        self.secret = self.path.with_name(self.path.name + ".dpapi")
        self.secret.write_bytes(
            win32crypt.CryptProtectData(
                self.pw.encode(), "Finora", str(self.path).encode(), None, None, 1
            )
        )

    def launch(self):
        """脱离控制台、模拟系统工作目录，只清理本次启动的子进程。"""
        proc = subprocess.Popen(
            [
                os.environ["FINORA_TEST_EXE"],
                "run",
                "--vault",
                self.path,
                "--background",
            ],
            creationflags=subprocess.DETACHED_PROCESS,
            cwd=Path(os.environ["SystemRoot"]) / "System32",
        )

        def stop():
            """退出时释放隔离程序和锁。"""
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=8)

        self.addCleanup(stop)
        return proc

    def wait_stage(self, stage):
        """等待明确的阶段证据，限制等待时间。"""
        for _ in range(100):
            if self.log.exists() and stage in self.log.read_text(encoding="utf8"):
                return
            time.sleep(0.05)
        self.fail("未见预期阶段 " + stage)

    def lock(self):
        """占用同一合成账本的首字节模拟并发写入。"""
        f = self.path.with_suffix(".lock").open("a+b")
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        return f

    def test_recovery(self):
        """锁短占后正常启动，竞争实例退出，日志无凭据和路径。"""
        with self.lock():
            first = self.launch()
            self.wait_stage(" open")
            time.sleep(0.55)
            self.assertIsNone(first.poll())
        self.wait_stage(" ready")
        self.assertEqual(self.launch().wait(timeout=8), 0)
        self.wait_stage("duplicate")
        self.assertIsNone(first.poll())
        text = self.log.read_text(encoding="utf8")
        for private in (self.pw, self.token, self.path.name, "127.0.0.1"):
            self.assertNotIn(private, text)

    def test_busy(self):
        """持续占锁必须有限退出，让调度器收到非零退出码。"""
        with self.lock():
            self.assertEqual(self.launch().wait(timeout=18), 1)
        self.wait_stage("failed type=PermissionError")

    def test_bad_dpapi(self):
        """DPAPI 损坏时不得进入账本或输出密文。"""
        self.secret.write_bytes(b"invalid synthetic input")
        self.assertEqual(self.launch().wait(timeout=5), 1)
        self.wait_stage("failed type=")
        self.assertNotIn(" open", self.log.read_text(encoding="utf8"))
