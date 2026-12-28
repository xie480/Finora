import subprocess
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree

ROOT=Path(__file__).resolve().parents[1]
NS="{http://schemas.android.com/apk/res/android}"

class TestCapture(unittest.TestCase):
    def test_parser_and_replay(self):
        with tempfile.TemporaryDirectory(dir=r"D:\Codex") as tmp:
            subprocess.run(["javac","-encoding","UTF-8","-d",tmp,
                ROOT/"android/Parser.java",ROOT/"android/CapturePolicy.java",ROOT/"tests/CaptureProbe.java"],check=True)
            subprocess.run(["java","-ea","-cp",tmp,"local.finora.CaptureProbe"],check=True)

    def test_manifest(self):
        root=ElementTree.parse(ROOT/"android/AndroidManifest.xml")
        names={item.get(NS+"name") for item in root.findall("uses-permission")}
        self.assertFalse({"android.permission.READ_SMS","android.permission.RECEIVE_SMS","android.permission.READ_CONTACTS"} & names)
        job=next(s for s in root.findall("application/service") if s.get(NS+"name")==".CaptureRecovery")
        self.assertEqual(job.get(NS+"permission"),"android.permission.BIND_JOB_SERVICE")

    def test_listener_recovery_policy(self):
        with tempfile.TemporaryDirectory(dir=r"D:\Codex") as tmp:
            subprocess.run(["javac","-encoding","UTF-8","-d",tmp,
                ROOT/"android/ListenerRecoveryPolicy.java",ROOT/"tests/ListenerRecoveryProbe.java"],check=True)
            subprocess.run(["java","-ea","-cp",tmp,"local.finora.ListenerRecoveryProbe"],check=True)
