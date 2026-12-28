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

    def test_opt_in_foreground_capture(self):
        manifest = ElementTree.parse(MANIFEST)
        permissions = {item.attrib[ANDROID_NAME] for item in manifest.findall("uses-permission")}
        self.assertTrue({"android.permission.FOREGROUND_SERVICE",
                         "android.permission.FOREGROUND_SERVICE_SPECIAL_USE",
                         "android.permission.POST_NOTIFICATIONS"} <= permissions)
        ns = "{http://schemas.android.com/apk/res/android}"
        svc = next(s for s in manifest.findall("./application/service")
                   if s.attrib[ANDROID_NAME] == ".ForegroundCapture")
        self.assertEqual(svc.attrib[ns + "exported"], "false")
        self.assertEqual(svc.attrib[ns + "stopWithTask"], "false")
        self.assertEqual(svc.attrib[ns + "foregroundServiceType"], "specialUse")
        self.assertEqual(svc.find("property").attrib[ANDROID_NAME],
                         "android.app.PROPERTY_SPECIAL_USE_FGS_SUBTYPE")
        self.assertNotIn("android.permission.READ_SMS", permissions)
        self.assertNotIn("android.permission.WAKE_LOCK", permissions)

    def test_adaptive_launcher_icon(self):
        manifest = ElementTree.parse(MANIFEST)
        ns = "{http://schemas.android.com/apk/res/android}"
        self.assertEqual(manifest.find("application").attrib[ns + "icon"], "@mipmap/ic_launcher")
        icon = MANIFEST.parent / "res" / "mipmap-anydpi-v26" / "ic_launcher.xml"
        root = ElementTree.parse(icon).getroot()
        self.assertEqual(root.tag, "adaptive-icon")
        self.assertEqual(root.find("foreground").attrib[ns + "drawable"], "@drawable/finora_mark")
        self.assertEqual(root.find("monochrome").attrib[ns + "drawable"], "@drawable/finora_status")
