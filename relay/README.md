# Finora V2 跨网同步

一台 Windows 电脑与一部 Android 手机共用一个加密账本。Windows 只需主动访问 HTTPS 中继，可选同时监听指定私网地址。手机与电脑位于不同网络时，电脑关机也能暂存密文。Dots 无须常驻，只负责应用户要求查询和分析本机账本。

只用局域网时，继续按 [原操作表](../skills/finora/references/commands.md) 输入私网 IP 和 32 位十六进制密钥，无须部署中继。跨网模式需要独立的 Cloudflare Workers 与 D1 账户资源，与 ChatGPT Sites 无关。

## 本机准备

从仓库根目录使用 PowerShell 7、Node 24、Python 3.13、JDK 25、Android Platform 35 与 Build Tools 36.1.0。建议使用独立 Python 环境和只用于该项目的空输出目录。Windows 构建会替换输出目录中的同名程序。Windows 同步程序不含 Excel 导入库，导入功能继续由 Skill 执行。

```powershell
$base = 'D:\Codex\Finora\v2'
New-Item -ItemType Directory -Force $base
$env:TEMP = $base
$env:TMP = $base
$env:npm_config_cache = "$base\cache"
$env:WRANGLER_SEND_METRICS = 'false'
$env:WRANGLER_LOG_PATH = "$base\logs"
$env:XDG_CONFIG_HOME = "$base\config"
python -m pip install -r skills/finora/requirements.txt pywin32==311 pyinstaller==6.21.0
./build-windows.ps1 -Root "$base\windows"
./build.ps1 -Root "$base\apk"
Set-Location relay
npm ci
node test.mjs
npx wrangler deploy --dry-run --outdir "$base\bundle"
```

Windows 需保留 dist/FinoraSync 整个文件夹，包含 _internal。APK 使用本机调试签名，不保证可覆盖其他签名的同包安装。不要为升级删除未传队列。

## 在自己授权的账户部署

以下步骤会操作远端资源，仅供后续部署。先确认账户为 Free，并核实 [Workers 限额](https://developers.cloudflare.com/workers/platform/limits/) 与 [D1 限额](https://developers.cloudflare.com/d1/platform/limits/)。每台常驻电脑空闲时约 1440 次请求/日，每条手机事件还会产生投递、重试及确认请求。免费额度与其他 Worker 共享，超额服务可能中断。无需开通付费服务。不要公开登记令牌、配对码或任何账本内容。

1. 在 relay 目录执行下面的命令，记录 D1 返回的 database_id。

```powershell
Copy-Item wrangler.toml wrangler.local.toml
npx wrangler login
npx wrangler d1 create finora --config wrangler.local.toml
```

2. 在 wrangler.local.toml 把占位 UUID 换成实际数据库 ID，保留唯一的 DB 绑定，确认 Worker 名称和数据库名称在该账户中可用。不要提交本地配置。先检查目标，再执行 [D1 迁移](https://developers.cloudflare.com/d1/wrangler-commands/) 和发布。

```powershell
npx wrangler d1 migrations apply finora --remote --config wrangler.local.toml
npx wrangler deploy --config wrangler.local.toml
```

3. 用密码管理器生成 64 位小写十六进制随机登记令牌，妥善保管原值。通过下面的隐藏输入计算其文本 SHA-256。将输出的 64 位摘要输入 Wrangler 的 [Secret](https://developers.cloudflare.com/workers/configuration/secrets/) 提示框。未设置摘要时 Worker 拒绝登记。原值只在受信电脑配对时输入，禁止写到配置文件。

```powershell
python -c "import getpass,hashlib; print(hashlib.sha256(getpass.getpass().encode()).hexdigest())"
npx wrangler secret put ADMIN_HASH --config wrangler.local.toml
```

4. 记录自己的 HTTPS 根地址，例如 https://finora-relay.example.workers.dev 。不要在 Worker 前挂会记录请求体或 Authorization 的代理。建议按来源限制异常请求频率。默认关闭 Worker 可观测性，不开启请求调试。Cron 每小时第 17 分钟执行清理，[触发器说明](https://developers.cloudflare.com/workers/configuration/cron-triggers/)。

## 配对与日常运行

先使用同一版本的 Skill 初始化本机账本。旧账本先 backup，停止旧 listen，确认旧队列已清空后用原 CLI revoke。没有实际迁移需要时，建议先用合成账本试用。以下示例需将路径、网址和局域网地址换成实际值，所有命令指向同一个 --vault。

```powershell
$sync = 'D:\Codex\Finora\v2\windows\dist\FinoraSync\FinoraSync.exe'
$book = 'D:\Finora\book.vault'
& $sync pair --vault $book --relay https://finora-relay.example.workers.dev --lan 192.168.1.8
```

- 电脑提示输入账本口令和登记令牌。手机在原地址栏填写完全相同的 HTTPS 根地址，密码栏输入电脑显示的 **43 位一次性配对码**，五分钟内点配对。区分大小写。过期、领取中断或输错后如无法重试，先执行 revoke 再申请新码。勿向聊天或工单发送配对码。
- 指定 --lan 可在同网段时优先使用原 TCP 38471，连接不可用时转 HTTPS。省略时仅用中继。不要向公网转发该端口。电脑私网地址改变时需重新配对更新地址。
- 手机显示“密文已暂存”时，数据仍保留在手机。只有收到电脑认证回执才出队。Android 调度有退避，关机、节电和后台限制可能延迟数分钟或更久。再次手动同步时两栏留空。没有待传记录时不会向中继发送心跳。
- Windows 用 run 运行独立进程，Ctrl+C 停止。once 立即拉取一批，最多 32 条。status 查看本次配对已新增条数与账本同步时间。联网失败从 60 秒指数退避到 15 分钟。不要同时开启两个 run 或额外开启同地址 listen。

```powershell
& $sync status --vault $book
& $sync once --vault $book
& $sync run --vault $book
```

如需**当前用户登录后自启**，本人确认后执行 enable。程序为当前用户登记任务 `FinoraSync-<SID>`，登录后延迟 45 秒启动，失败后每分钟重试一次，最多 3 次。任务忽略重复触发，程序也按账本限制单实例。程序使用 Windows DPAPI 保护旁边的 .dpapi 口令文件。同一登录用户运行的其他程序也可能调用 DPAPI，公用电脑不宜启用。支持一个自启账本。disable 取消下次启动并清除对应口令文件，已运行进程需另行停止。未登录时不会启动系统服务。

升级时先将整个 FinoraSync 目录放到固定位置，确认旧版接收端已退出。原用户、原账本路径且已有可用 DPAPI 文件时，可用 `enable --vault $book --background` 代替交互登记。新任务登记并读回后才移除匹配的旧 HKCU Run 项。遇到冲突请核对任务和旧项，避免直接覆盖。登记后检查任务执行路径、工作目录和参数，再通过登录验证。

查看账本旁的 `.startup.log`，`ready` 表示已加载同步配置，网络收取结果须另外验证。`duplicate` 表示已有实例。启动遇到账本锁会分次等待共 7.75 秒，仍失败则记录异常类型与错误码并退出。日志不记录口令、流水或异常原文。

```powershell
& $sync check-task --vault $book  # 仅验证任务 XML
& $sync enable --vault $book      # 输入账本口令，登记任务
# & $sync disable --vault $book   # 仅取消自启时执行
& $sync revoke --vault $book
```

解绑前先核对积压，停止常驻程序。电脑 revoke 删除设备及关联中继消息，手机长按同步按钮断开，手机仍保留未传记录。若中继已不可用，先恢复网络或从加密备份恢复到新路径。HTTP 403 只表示该凭据不可用，不能据此断言服务端数据已删除。手机换绑前核对新电脑归属。恢复备份会清除本机设备关联，不会自动删除原中继记录。需要回退 V1 时使用迁移前备份并人工核对新增流水，旧程序无法读取 V2 SQLite 容器。

## 协议与信任边界

- 传输采用平台 HTTPS 校验，客户端拒绝重定向。登记、手机和电脑使用独立随机 Bearer 凭据，数据库保存摘要。中继运行时会处理鉴权头，泄漏令牌须立即撤销。使用一次性带外随机密钥传输，无需用户创建短密码。配对码由独立的 128 位领取票据与 128 位密钥封装密钥组成，后半段不出端点。D1 事务只允许领取一次。AES-GCM 认证加密信封绑定来源和票据，包含随机数据密钥、设备号、手机令牌及 LAN 配置。该方案依赖配对码保密，不提供前向保密，尚未独立安全审计。
- 每笔事件使用随机 IV、AES-256-GCM 和包含用途、设备号及事件号的关联数据。电脑先提交账本再签发独立用途的 GCM 回执。重试使用相同事件编号，LAN 和中继共用入账去重。相似但编号不同的通知仍按账本规则待核。D1 只暂存事件密文或回执七天，确认时清空事件密文，未领取邀请五分钟后失效。逻辑删除不等于清除平台历史备份。中继可见 IP、请求时序、设备和事件标识、大小，能延迟或丢弃消息。
- 原始 V1 为加密文件。首次 V2 登记成功后同路径原子切换为 SQLite，单行存放原有 scrypt + AES-GCM 密文，保留账本审计与 Skill 接口。SQLite 表结构可见，未存明文流水。仍为整账本读写。过多坏密文占满一批可能影响后续同步，应撤销并排查。长期大账本与高并发未做压测。
- 更换 Worker 实现时保留 POST /register、/claim、/push、/pull、/ack、/revoke 契约。以 worker.mjs 和 test.mjs 为准。迁移到新域名需重新配对。

## 复现验收

在仓库根目录使用前面的构建产物。JVM 测试单独使用 org.json 兼容库，APK 使用 Android 原生实现。整个测试只监听回环地址，临时证书只供测试子进程信任。

```powershell
curl.exe -fsSL https://repo.maven.apache.org/maven2/org/json/json/20250517/json-20250517.jar -o "$base\json.jar"
if ((Get-FileHash "$base\json.jar").Hash -ne '3EA61B2A06E31EDF1C91134FE9106B0EBB16628BE169F3DB75BC7A2B06B45796') { throw '测试依赖校验失败' }
$env:FINORA_BUILD = $base
python -B -m unittest discover -s tests -v
python -B tests/relay_flow.py
```

仅本机构建验收。Windows workerd 可能输出 WSARecv #64，须同时核对进程退出码、最终 PASS 和完整断言。不能据本机结果认定移动网络、运营商 NAT、实际 Cloudflare 额度或 Android 系统调度已通过。
