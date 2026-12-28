"""编译并执行 Android 生产调度策略，使用独立临时目录。"""

import subprocess
import tempfile
import unittest
from xml.etree import ElementTree
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class TestRetry(unittest.TestCase):
    """检查后台补传调度与清单恢复入口。"""

    def test_recovery(self):
        """仅允许系统启动非导出的解锁恢复入口。"""
        manifest = ElementTree.parse(ROOT / "android/AndroidManifest.xml")
        prefix = "{http://schemas.android.com/apk/res/android}"
        receiver = next(
            r
            for r in manifest.findall("application/receiver")
            if r.get(prefix + "name") == ".Recovery"
        )
        self.assertEqual(receiver.get(prefix + "exported"), "false")
        self.assertEqual(
            {a.get(prefix + "name") for a in receiver.findall("intent-filter/action")},
            {
                "android.intent.action.BOOT_COMPLETED",
                "android.intent.action.MY_PACKAGE_REPLACED",
            },
        )

    def test_policy(self):
        """使用真实 JDK 断言重试策略，不依赖手机或墙上时间。"""
        with tempfile.TemporaryDirectory(dir=r"D:\Codex") as tmp:
            subprocess.run(
                [
                    "javac",
                    "-encoding",
                    "UTF-8",
                    "-d",
                    tmp,
                    ROOT / "android/Retry.java",
                    ROOT / "tests/RetryProbe.java",
                ],
                check=True,
            )
            subprocess.run(
                ["java", "-ea", "-cp", tmp, "local.finora.RetryProbe"], check=True
            )
