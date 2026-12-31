<h1 align="center">Finora</h1>

<p align="center"><a href="README.md">简体中文</a> · <strong>English</strong></p>

<p align="center">
  <strong>Spend as usual, record automatically, and keep your finances under local control.</strong><br>
  Android · Windows · Cloudflare Workers · Codex / Dots Skill
</p>
<p align="center">
  <a href="skills/finora/SKILL.md">Skill</a> ·
  <a href="relay/README.md">Cross-network Deployment Guide</a> ·
  <a href="LICENSE">MIT License</a>
</p>

Finora is a local-first personal finance assistant. Your phone captures authorized transaction notifications, your computer maintains an encrypted ledger, and AI helps organize statements, verify funding sources, analyze spending habits, and manage budgets. The phone and computer can use different networks without exposing a port on your home broadband connection. When the computer is offline, the phone retains pending records and resumes transmission when connectivity returns.

## Core features

| Module | Features |
| --- | --- |
| Transaction capture | Extract income and expenses from supported WeChat, Alipay, and selected bank-card transaction notifications; import official statements or enter records manually |
| Cross-network sync | LAN first, encrypted relay via Cloudflare Workers + D1, offline queue, persistent retries, and authenticated receipts after posting |
| Encrypted ledger | Local encrypted storage on Windows; V2 uses an encrypted SQLite container supporting backup, restoration, and auditing |
| Financial profile | Multi-account balances, actual funding sources, historical spending habits, employment, and income profile |
| Intelligent classification | Distinguish income, expenses, transfers, refunds, and possible duplicates, with manual verification |
| Financial insights | Daily, weekly, and monthly cash flow, budget trends, fixed expenses, subscriptions, anomalies, and savings goals, presented in plain Chinese |
| Agent collaboration | Authorized Codex / Dots queries and analysis via the local Skill, without uploading the full ledger to the cloud |

Transactions with a clear cash-flow direction and account enter cash-flow totals even if their spending category remains uncertain. Distinct official transaction IDs are not considered duplicates simply because time and amount match. Refunds can be associated with original transactions after posting. Genuine verification items and unfinished categorization are tracked separately.

## How it works

```mermaid
flowchart LR
    A["Android transaction notifications"] --> Q["Local pending queue"]
    Q -->|Trusted LAN available| W["Windows FinoraSync"]
    Q -->|Encrypted HTTPS across networks| C["Cloudflare Workers / D1"]
    C --> W
    W --> B["Local encrypted ledger"]
    B --> S["Local Finora Skill"]
    S --> U["User-authorized AI analysis"]
    W -->|Authenticated posting receipt| Q
```

The relay temporarily holds only ciphertext and required protocol metadata. The ledger remains on Windows. The ledger deduplicates repeated deliveries, and the phone clears a pending entry only after receiving the computer's authenticated receipt of posting. The Windows synchronization process can run independently of Dots and may be explicitly enabled to start at sign-in by the current Windows user.

## Mobile notification listening and background recovery

- ICBC transaction SMS messages are accepted only from verified system SMS notification sources, bank sender labels, and transaction text templates. SMS alone cannot prove payment validity; anomalies should be reconciled against official statements. Verification codes, ordinary texts, and unmatched structures are discarded. The app does not request SMS-reading permissions, query SMS history, or store balances or original text.
- After notification listener connection or recovery, only eligible transaction notifications from the past 48 hours that remain in the notification panel are backfilled. Historical app notifications that may have been captured by an older version are not reimported. Stable event identifiers and an encrypted queue are used; potential duplicates between bank SMS and other channels require manual verification.
- Boot, app replacement, opening the app, and post-disconnection listener recovery use system notification-listener rebinding and persistent low-frequency tasks. The system may delay tasks; Android and manufacturer background policies may still terminate the process. Enable background operation and auto-start only for Finora. Force-stopping, revoking permission, and dismissed notifications cannot be guaranteed to recover or backfill.
- Users can enable a low-priority persistent notification in the Android app. The foreground service improves listener survival after swiping the app out of Recents; the notification displays listening status only and can be disabled at any time. Forced termination and manufacturer restrictions can still interrupt it, so perpetual operation is not guaranteed.
- On Android 14 and later, if the user has authorized access, the phone is unlocked, and the persistent service is running but the actual listener remains disconnected, Finora uses official APIs to unbind and rebind its own listener component a limited number of times. It does not toggle system notification access authorization or change pairing or the ledger.

## Quick start

### 1. Initialize the local ledger

From the repository root, use PowerShell 7 and Python 3.11+ to create an isolated environment:

```powershell
python -m venv D:\Codex\Finora\venv
$py = 'D:\Codex\Finora\venv\Scripts\python.exe'
& $py -m pip install -r skills/finora/requirements.txt
Set-Location skills/finora
& $py -B -X utf8 scripts/finora.py init --vault D:\Finora\book.vault
& $py -B -X utf8 scripts/finora.py account --vault D:\Finora\book.vault
```

Follow the terminal prompts to set a passphrase securely and enter accounts. Here is a synthetic example:

```json
{"name":"零钱","balance":"500.00","date":"2026-01-01","confirmed":true}
```

Existing official WeChat and Alipay statements can be imported according to the [command reference](skills/finora/references/commands.md) to initialize spending habits. Manual entries or historical statements alone are also supported, without installing the mobile app.

### 2. Connect your phone and computer

- LAN mode: run pair and listen according to the command reference; no public relay is required.
- Cross-network mode: follow the [V2 Deployment Guide](relay/README.md) to deploy your own Workers and D1, build the Windows synchronization tool and Android APK, and pair using the one-time code generated by the computer.
- Start at sign-in: use FinoraSync's enable command after personal confirmation; never put passphrases, enrollment tokens, or pairing codes in chat or repository files.
- Mobile background operation: some manufacturers' battery management freezes applications. You can allow background operation specifically for Finora, but actual scheduling remains subject to the system's power-saving policies.

### 3. Use the Skill

Install the entire [skills/finora](skills/finora) directory in an Agent environment supporting Skills. Every command must use the same ledger path. Enter the password only via a local, secure channel you approve. For example, ask:

- How much did I spend this week? Which categories are higher than usual?
- Which card actually funded a WeChat payment? Are any charges possibly duplicated?
- How much money am I likely to have left at the end of the month? How far am I from my savings goal?

## Build and test

```powershell
./build.ps1 -Sdk E:\AndroidSDK -Root D:\Codex\Finora\v2\apk
./build-windows.ps1 -Root D:\Codex\Finora\v2\windows
python -B -X utf8 -m unittest discover -s tests -v
```

See the [Cross-network Deployment Guide](relay/README.md) for relay dependencies, testing, deployment, and Windows build dependencies. Android builds currently use local debug signing, not production store signing. On Windows, keep the entire FinoraSync directory.

### V2 acceptance status

- Toolchain regression testing, real Cloudflare Workers / D1 deployment, and cross-network communication between physical Windows and Android devices passed.
- Synthetic transactions passed acceptance tests for computer offline, phone network recovery, background retries on the lock screen, delayed receipts, and repeated delivery, with no duplicate postings.
- Windows sign-in auto-start after a natural reboot remains to be tested. Phone reboot, real payment notification coverage, long-term large-ledger load testing, and independent security auditing are not complete. Tests use synthetic transactions and do not establish support for every real bank-card or payment notification format.

## Data and usage boundaries

Finora does not execute payments, transfers, or investments. It does not read payment-app databases, SMS messages, verification codes, or other private directories. Notifications may be missing, duplicated, or change format, and actual account balances still require reconciliation. Configuration and relay credentials must not be committed to GitHub. Personal financial data is processed locally by default; full records are not uploaded or displayed without authorization. The relay can still observe network metadata, and encryption does not imply anonymity or eliminate risk. Backups are encrypted files, with the passphrase kept separately.

## References and license

The design references [Actual Budget](https://github.com/actualbudget/actual), [Firefly III](https://github.com/firefly-iii/firefly-iii), [Beancount](https://github.com/beancount/beancount), and [BookKeep](https://github.com/mealcomes/BookKeep). Independently implemented; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for dependencies and third-party notices.

[MIT License](LICENSE)
