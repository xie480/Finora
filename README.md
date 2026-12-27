# Finora

在 Windows 上记账、核对余额和查看收支，手机只负责采集可识别的交易通知。可以先手工记账或导入历史明细，手机端按需启用。首版适用人民币、单台 Windows 电脑和一部 Android 8.1 以上手机。

## 从一笔合成消费开始

在 PowerShell 7 打开仓库根目录，使用 Python 3.11 以上版本。以下命令在 D 盘新建独立环境和示例账本。已有同名账本时 init 会拒绝覆盖。

```powershell
python -m venv D:\Codex\Finora\venv
$py = 'D:\Codex\Finora\venv\Scripts\python.exe'
& $py -m pip install -r skills/finora/requirements.txt
Set-Location skills/finora
& $py -B -X utf8 scripts/finora.py init --vault D:\Codex\Finora\demo.vault
& $py -B -X utf8 scripts/finora.py account --vault D:\Codex\Finora\demo.vault
```

按提示在终端输入独立口令。account 要求一行 JSON，可用下方合成数据。

```json
{"name":"零钱","balance":"500.00","date":"2026-01-01","confirmed":true}
```

继续运行同一条命令，把 account 换成 entry。下面这笔饭钱通过微信付，从零钱扣。

```json
{"id":"meal-1","time":"2026-01-02T12:00","merchant":"合成面馆","channel":"微信","account":"零钱","kind":"支出","amount":"15.20"}
```

用 reconcile 输入 `{"name":"零钱","actual":"484.80"}`，预期差额为 0 分。日、周、月报告仅统计当前期间。其他操作见 [命令和配对指南](skills/finora/references/commands.md)。[Skill 入口](skills/finora/SKILL.md) 可随整个 skills/finora 目录一起使用。没有自动安装或注册 Dots 任务。

## 本机构建与测试

从仓库根目录在 PowerShell 7 运行。build.ps1 使用本机 JDK 25、Android Platform 35 和 Build Tools 36.1.0。只生成本机测试签名，输出路径见命令末尾。签名密钥仅用于调试，不用于发布。

```powershell
./build.ps1 -Sdk E:\AndroidSDK -Root D:\Codex\Finora
$env:TMP = 'D:\Codex\Finora'
$env:TEMP = $env:TMP
& D:\Codex\Finora\venv\Scripts\python.exe -B -X utf8 -m unittest discover -s tests -v
```

## 数据边界

通知访问属于系统级广泛授权。应用先检查包名，只有微信、支付宝和招商银行的指定标题和完整交易格式才会进入解析。无法验证推送的真实性，聊天同名、厂商限制、通知折叠、脱敏或格式变化都可能导致误记或漏记。以账单和实际余额核对。手机离线时请勿清除应用数据。

电脑仅在 listen 运行期间接收，手机与电脑共享随机密钥。仅在可信私网使用。配对码长期有效，泄漏后停止监听、revoke 并重新配对。备份与主账本同等敏感，口令遗失无法恢复。不要将明细、口令或配对码传给云端助手。没有支付、转账或投资接口。

## 参考

独立实现，仅参考 [Actual Budget 的本地优先模式](https://github.com/actualbudget/actual)、[Firefly III 的分类规则](https://github.com/firefly-iii/docs/blob/main/docs/docs/how-to/firefly-iii/features/rules.md)、[Beancount 的账户记账思路](https://github.com/beancount/beancount) 和 [BookKeep 的导入及通知核对流程](https://github.com/mealcomes/BookKeep)。未复制上述项目代码、素材或分发其二进制文件。Android 接口依据 [NotificationListenerService](https://developer.android.com/reference/android/service/notification/NotificationListenerService)、[Keystore](https://developer.android.com/privacy-and-security/keystore) 与 [JobScheduler](https://developer.android.com/reference/android/app/job/JobScheduler)。
