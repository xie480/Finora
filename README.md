<h1 align="center">Finora</h1>

<p align="center"><strong>简体中文</strong> · <a href="README.en.md">English</a></p>

<p align="center">
  <strong>随手消费，自动记账；本地掌握自己的财务状况。</strong><br>
  Android · Windows · Cloudflare Workers · Codex / Dots Skill
</p>
<p align="center">
  <a href="skills/finora/SKILL.md">Skill</a> ·
  <a href="relay/README.md">跨网部署指南</a> ·
  <a href="LICENSE">MIT License</a>
</p>

Finora 是面向个人的本地优先理财助手。手机采集授权范围内的交易通知，电脑维护加密账本，AI 协助整理账单、核对实际资金来源、分析消费习惯和预算。手机与电脑可以处于不同网络，不需要暴露家庭宽带端口；电脑离线时，手机保留待传记录，网络恢复后继续补传。

## 核心功能

| 模块 | 功能 |
| --- | --- |
| 交易采集 | 从支持的微信、支付宝及部分银行卡交易通知中提取收支；支持手工记账与官方账单导入 |
| 跨网同步 | 局域网优先、Cloudflare Workers + D1 密文中继、离线队列、持久重试、入账后认证回执 |
| 加密账本 | Windows 本机加密存储；V2 使用 SQLite 密文容器，支持备份、恢复和审计 |
| 财务档案 | 多账户余额、真实资金来源、历史消费习惯、就业与收入档案 |
| 智能分类 | 区分收入、支出、转账、退款与疑似重复，保留人工核对入口 |
| 理财洞察 | 日、周、月收支，预算趋势、固定支出、订阅、消费异常及储蓄目标；以通俗中文呈现 |
| Agent 协作 | Codex / Dots 在本人授权下通过本机 Skill 查询和分析，不需要把完整账本上传云端 |

明确资金方向、账户的交易即纳入现金流；类别尚未确定不会阻塞统计。不同官方交易编号不因同额同时间而被当作重复，退款可以在入账后另行关联原交易。真正的核对项与分类待完善项分开管理。

## 工作方式

```mermaid
flowchart LR
    A["Android 交易通知"] --> Q["本机待传队列"]
    Q -->|可信局域网可用| W["Windows FinoraSync"]
    Q -->|跨网 HTTPS 密文| C["Cloudflare Workers / D1"]
    C --> W
    W --> B["本机加密账本"]
    B --> S["本机 Finora Skill"]
    S --> U["本人授权的 AI 分析"]
    W -->|认证入账回执| Q
```

中继只暂存传输密文和必要协议元数据，账本保存在 Windows；重复投递由账本去重，手机收到电脑认证的入账回执后才清除待传项目。Windows 同步程序可独立于 Dots 运行，并可由当前 Windows 用户显式开启登录自启。

## 手机通知监听与后台恢复

- 工商银行交易短信仅接受已验证的系统短信通知来源、银行发送者标签和交易正文模板。不能仅凭短信证明付款真实性；遇到异常按官方账单核实。验证码、普通短信、未匹配结构均丢弃，不申请短信读取权限、不查询短信历史、不保存余额或原文。
- 通知监听连接或恢复后，只补采仍在通知栏中的最近 48 小时合规交易；旧版本已可能采集的历史应用通知不重复补录，使用稳定事件标识及加密队列，银行短信与其他渠道的疑似重复交由人工核实。
- 开机、应用替换、前台打开和断开后的监听恢复使用系统通知监听重绑及持久化低频任务。系统可延迟任务，Android 和厂商后台策略仍可能停止进程；建议仅为 Finora 启用允许后台运行和自启动。主动强行停止、撤销授权及已消失的通知无法保证恢复或补采。

- 可在 Android 应用内主动开启低优先级常驻通知，前台服务提升监听在划掉最近任务后的存活能力；通知只显示监听状态，可随时关闭。系统强制停止或厂商限制仍可能中断，不能保证永久运行。

- Android 14 及以上：若用户已授权、手机已解锁且常驻服务运行，但实际监听持续未连接，会有限次使用官方接口解绑并重绑 Finora 自身监听组件；不切换系统通知访问授权，也不改变配对或账本。

## 快速开始

### 1. 初始化本机账本

在仓库根目录使用 PowerShell 7 与 Python 3.11+，创建独立环境：

```powershell
python -m venv D:\Codex\Finora\venv
$py = 'D:\Codex\Finora\venv\Scripts\python.exe'
& $py -m pip install -r skills/finora/requirements.txt
Set-Location skills/finora
& $py -B -X utf8 scripts/finora.py init --vault D:\Finora\book.vault
& $py -B -X utf8 scripts/finora.py account --vault D:\Finora\book.vault
```

按终端提示安全设置口令并录入账户。以下为合成示例：

```json
{"name":"零钱","balance":"500.00","date":"2026-01-01","confirmed":true}
```

已有微信、支付宝官方账单可按 [操作表](skills/finora/references/commands.md) 导入，帮助初始化消费习惯。只用手工记账或历史账单亦可，无须安装手机端。

### 2. 连接手机与电脑

- 局域网模式：按操作表执行 pair 和 listen，无须公网中继。
- 跨网模式：按 [V2 部署指南](relay/README.md) 部署自己的 Workers 与 D1，构建 Windows 同步工具与 Android APK，使用电脑生成的一次性配对码完成配对。
- 登录自启：在本人确认后使用 FinoraSync 的 enable 命令，切勿把口令、登记令牌、配对码写进聊天或仓库。
- 手机后台：部分厂商的电池管理会冻结应用；可为 Finora 单独允许后台运行，实际调度仍受系统节电策略影响。

### 3. 使用 Skill

将整个 [skills/finora](skills/finora) 目录安装到支持 Skills 的 Agent 环境。每个命令必须使用同一账本路径，密码只在本人认可的本地安全通道输入。可以询问：

- 本周花了多少钱？哪类开销比平时偏高？
- 一笔微信支付实际从哪张卡扣款？有没有疑似重复扣费？
- 月末预计还能剩多少钱？距离储蓄目标还有多少？

## 构建与测试

```powershell
./build.ps1 -Sdk E:\AndroidSDK -Root D:\Codex\Finora\v2\apk
./build-windows.ps1 -Root D:\Codex\Finora\v2\windows
python -B -X utf8 -m unittest discover -s tests -v
```

中继依赖安装、测试、部署与 Windows 构建依赖详见 [跨网部署指南](relay/README.md)。Android 构建目前使用本机调试签名，不是正式商店签名；Windows 请保留整个 FinoraSync 目录。

### V2 验收状态

- 已通过工具链回归、真实 Cloudflare Workers / D1 部署和 Windows 与 Android 真机跨网络通信。
- 已通过合成交易在电脑离线、手机断网恢复、锁屏后台重试、回执滞后及重复投递场景的验收，确认无重复入账。
- Windows 自然重启后的登录自启尚待实测；手机重启、实际支付通知覆盖率、长期大账本压测及独立安全审计未完成。测试使用合成流水，不代表已验证所有真实银行卡或支付通知格式。

## 数据与使用边界

Finora 不执行支付、转账或投资交易；不会读取支付应用数据库、短信、验证码或其他私人目录。通知有可能遗漏、重复或格式变化，账户实际余额仍须对账。配置和中继凭据不得提交到 GitHub。个人财务数据默认只在本机处理，未经授权不上传、不展示完整流水；中继仍能观察网络元数据，且密文传输不等于匿名或无风险。备份采用加密文件并独立保管口令。

## 参考及许可

设计参考 [Actual Budget](https://github.com/actualbudget/actual)、[Firefly III](https://github.com/firefly-iii/firefly-iii)、[Beancount](https://github.com/beancount/beancount) 与 [BookKeep](https://github.com/mealcomes/BookKeep)；独立实现，依赖与第三方声明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

[MIT License](LICENSE)
