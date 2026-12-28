"""隔离合成账本的跨进程验收。"""

import os
import json
import sys
import subprocess
import tempfile
import unittest
import secrets
from pathlib import Path
from datetime import date, timedelta, datetime

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills/finora/scripts"
sys.path.insert(0, str(SCRIPTS))
from finora import execute  # noqa: E402
from ledger import empty, rows, balances, official  # noqa: E402
from report import report  # noqa: E402

TODAY = date.today()
DAY = str(TODAY)
BASE = dict(
    channel="微信",
    merchant="合成便利店",
    time=DAY + "T12:00",
    kind="支出",
    amount="12.30",
    account="零钱",
)


def book():
    """生成两个已确认日初余额的测试账户。"""
    db = empty()
    for name in ["零钱", "卡"]:
        execute(db, "account", dict(name=name, confirmed=True, date=DAY, balance=100))
    return db


class TestFlow(unittest.TestCase):
    """通过用户命令和纯函数验证加密及核算。"""

    def test_wire(self):
        """真实监听回环地址，验证 Java 认证、重复和恢复。"""
        with tempfile.TemporaryDirectory(dir=r"D:\Codex") as tmp:
            p = Path(tmp)
            env = dict(
                os.environ,
                FINORA_PASSWORD=secrets.token_hex(16),
                FINORA_TEST="1",
                PYTHONUTF8="1",
                TMP=tmp,
                TEMP=tmp,
            )
            cmd = [
                sys.executable,
                "-B",
                str(SCRIPTS / "finora.py"),
                "--vault",
                str(p / "book.vault"),
            ]

            def call(op, a=None, *args, fail=False):
                """运行 CLI 并断言预期退出码。"""
                proc = subprocess.run(
                    [*cmd, op, *args],
                    input=json.dumps(a or {}),
                    capture_output=True,
                    encoding="utf8",
                    env=env,
                    timeout=15,
                )
                self.assertEqual(proc.returncode != 0, fail, proc.stderr)
                if not fail:
                    return json.loads(proc.stdout)

            call("init")
            call("account", dict(name="零钱", confirmed=True, date=DAY, balance=100))
            env["PROBE_KEY"] = call("pair")
            java = [str(ROOT / "android" / (s + ".java")) for s in ("Wire", "Parser")]
            subprocess.run(
                [
                    "javac",
                    "-encoding",
                    "UTF-8",
                    "-d",
                    tmp,
                    *java,
                    str(ROOT / "tests/Probe.java"),
                ],
                check=True,
                env=env,
            )
            with subprocess.Popen(
                [*cmd, "listen"], env=env, stdout=subprocess.PIPE
            ) as server:
                try:
                    self.assertIn(b"38471", server.stdout.readline())
                    subprocess.run(
                        ["java", "-ea", "-cp", tmp, "local.finora.Probe"],
                        check=True,
                        env=env,
                        timeout=25,
                    )
                finally:
                    server.terminate()
            self.assertEqual(call("status")["已收序号"], 2)
            for period in "日周月":
                self.assertEqual(
                    call("report", dict(period=period))["账户余额"]["零钱"], 6740
                )
            backup = p / "save.bak"
            call("backup", {}, "--file", str(backup))
            self.assertNotIn(b"merchant", backup.read_bytes())
            cmd[-1] = str(p / "restored.vault")
            self.assertFalse(call("restore", {}, "--file", str(backup))["已生成配对码"])
            self.assertEqual(len(call("review", dict(all=True))), 2)
            backup.write_bytes(backup.read_bytes()[:-1])
            cmd[-1] = str(p / "bad.vault")
            call("restore", {}, "--file", str(backup), fail=True)
            self.assertFalse(Path(cmd[-1]).exists())

    def test_xlsx(self):
        """支付宝明细按精确账户导入，重复明细不重复计算。"""
        from openpyxl import Workbook

        db = book()
        with tempfile.TemporaryDirectory(dir=r"D:\Codex") as tmp:
            p = Path(tmp) / "test.xlsx"
            wb = Workbook()
            wb.active.append(
                [
                    "交易时间",
                    "收/支",
                    "交易对方",
                    "金额",
                    "收/付款方式",
                    "交易状态",
                    "交易订单号",
                ]
            )
            wb.active.append(
                [DAY + " 10:00:00", "支出", "合成餐厅", 10.5, "卡", "交易成功", "1001"]
            )
            wb.active.append(
                [DAY + " 11:00:00", "支出", "合成餐厅", 10, "卡", "交易关闭", "1002"]
            )
            wb.save(p)
            wb.close()
            self.assertEqual(official(db, p, "支付宝"), dict(新增=1, 跳过=1))
            self.assertEqual(official(db, p, "支付宝")["新增"], 0)
            self.assertEqual(report(db, {})["账户余额"]["卡"], 8950)

    def test_rollback(self):
        """第二行错误时不保存第一行，错误密码无法读取账本。"""
        from vault import transaction
        from cryptography.exceptions import InvalidTag

        with tempfile.TemporaryDirectory(dir=r"D:\Codex") as tmp:
            p = Path(tmp) / "book.vault"
            pw = secrets.token_hex(16)
            with transaction(p, pw, True) as db:
                db.update(book())
            with self.assertRaises(InvalidTag), transaction(p, pw + "x"):
                self.fail("不应读取成功")
            csv = Path(tmp) / "bad.csv"
            csv.write_text(
                "交易时间,收/支,交易对方,金额(元),支付方式,当前状态,交易单号\n"
                + DAY
                + ",支出,合成,10,零钱,支付成功,abc\n"
                + DAY
                + ",支出,合成,1.234,零钱,支付成功,def",
                encoding="utf8",
            )
            with self.assertRaises(ValueError), transaction(p, pw) as db:
                official(db, csv, "微信")
            with transaction(p, pw) as db:
                self.assertFalse(db["events"])

    def test_links(self):
        """转账、退款、重复和未分类但资金明确的收入正确核算。"""
        db = book()

        def add(i, **kw):
            """按编号添加合成交易并返回账本编号。"""
            return execute(db, "entry", dict(BASE, id=i, **kw))

        orig = add("a")
        with self.assertRaisesRegex(ValueError, "账内编号"):
            execute(db, "confirm", dict(id="a", category="文具"))
        execute(db, "confirm", dict(id=orig, category="文具"))
        duplicate = add("b", channel="招商银行")
        self.assertTrue(rows(db)[duplicate]["issues"])
        execute(db, "confirm", dict(id=duplicate, action="重复", link=orig))
        refund = add("c", kind="退款", amount=2)
        execute(db, "confirm", dict(id=refund, action="退款", link=orig))
        outgoing = add("d", kind="转出")
        execute(db, "confirm", dict(id=outgoing, action="转账", to="卡"))
        incoming = add("e", kind="转入", account="卡")
        execute(db, "confirm", dict(id=incoming, action="转账", link=outgoing))
        add("f", kind="收入")
        add("g", account="未知")
        self.assertEqual(
            balances(db, rows(db).values(), DAY), {"零钱": 8970, "卡": 11230}
        )
        self.assertEqual(
            report(db, {})["已发生"], {"支出": 1230, "收入": 1230, "退款": 200}
        )
        self.assertFalse(db["profile"])
        learned = add("h", amount=11)
        self.assertEqual(rows(db)[learned]["category"], "文具")

    def test_history(self):
        """官方表头导入不重复，锚点以前只影响习惯。"""
        db = book()
        with tempfile.TemporaryDirectory(dir=r"D:\Codex") as tmp:
            p = Path(tmp) / "test.csv"
            p.write_text(
                "账单明细\n交易时间,收/支,交易对方,金额(元),支付方式,当前状态,交易单号\n2020-01-01 12:11:10,支出,合成,10,零钱,支付成功,abc",
                encoding="gb18030",
            )
            self.assertEqual(official(db, p, "微信")["新增"], 1)
            self.assertEqual(official(db, p, "微信")["新增"], 0)
            self.assertEqual(report(db, {})["账户余额"]["零钱"], 10000)

    def test_alerts(self):
        """以固定日期验证八类观察、去重和同步滞后。"""
        from unittest.mock import patch

        with patch("report.date") as clock:
            clock.today.return_value = date(2026, 5, 20)
            db = empty()
            db["accounts"]["零钱"] = dict(date="2026-01-01", fen=100000)
            for i in range(29):
                execute(
                    db,
                    "entry",
                    dict(
                        BASE,
                        id=str(i),
                        time=str(clock.today() - timedelta(days=i)),
                        amount=20,
                        merchant="合成会员",
                    ),
                )
            execute(
                db, "entry", dict(BASE, id="big", time="2026-05-20T14:00", amount=300)
            )
            execute(
                db,
                "profile",
                dict(confirmed=True, salary=dict(day=10, min=200, max=500)),
            )
            execute(
                db,
                "plan",
                dict(
                    goal=500,
                    budget=200,
                    bills=[
                        dict(name="测试", date="2026-05-22", amount=500, paid=False)
                    ],
                ),
            )
            self.assertEqual(len(report(db, dict(purchase=100))["观察"]), 7)
            db["sync"] = datetime.now().isoformat()
            self.assertEqual(
                len(report(db, dict(purchase=100, notify=True))["观察"]), 8
            )
            self.assertFalse(report(db, dict(notify=True))["观察"])
