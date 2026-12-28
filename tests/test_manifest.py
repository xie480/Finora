"""验证真机后台补传所依赖的系统权限。"""

import unittest
from pathlib import Path
from xml.etree import ElementTree

MANIFEST = Path(__file__).resolve().parents[1] / "android" / "AndroidManifest.xml"
ANDROID_NAME = "{http://schemas.android.com/apk/res/android}name"


class TestManifest(unittest.TestCase):
    """检查 Android 联网任务与清单的契约。"""

    def test_persisted_network_job(self):
        """联网约束在 Android 14 起需要网络状态权限，持久任务还需重启权限。"""
        manifest = ElementTree.parse(MANIFEST)
        permissions = {
            item.attrib[ANDROID_NAME] for item in manifest.findall("uses-permission")
        }
        self.assertIn("android.permission.ACCESS_NETWORK_STATE", permissions)
        self.assertIn("android.permission.RECEIVE_BOOT_COMPLETED", permissions)
        self.assertIn("android.permission.INTERNET", permissions)
