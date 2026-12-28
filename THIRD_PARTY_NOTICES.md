# Third-party references and dependencies

本仓库原创代码与文档采用 MIT。Python 运行时依赖 cryptography、openpyxl、defusedxml，依赖由用户在自己的环境从合法来源安装，Release 不捆绑这些第三方 Python 包。依赖及其传递依赖按其各自的 LICENSE、NOTICE 和分发条件使用。

Android APK 使用系统 API 和 Android SDK/JDK 工具构建，未再分发 SDK、JDK、签名私钥或第三方应用代码。APK 为测试签名构建；正式发布需要由使用者自行配置独立签名和验证。

Actual Budget、Firefly III、Beancount 与 BookKeep 仅作为设计参考，均未复制其源码、素材或二进制文件；其许可证独立有效。

V2 的 Windows 本地开发构建通过 PyInstaller 收集 Python 运行时、pywin32、cryptography 等依赖。当前产物仅用于本机验收，若后续分发，需依据实际打包清单复核许可并随包附上相应 notices。Wrangler、Miniflare、org.json 测试 JAR 仅用于开发和测试，未将它们打入 Android 应用。
