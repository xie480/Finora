"""Finora 本地命令入口。"""

from zipfile import BadZipFile
import argparse
import getpass
import json
import os
import sys
import secrets
from datetime import date, datetime
from pathlib import Path
from decimal import InvalidOperation
from cryptography.exceptions import InvalidTag
from ledger import ingest, approve, rows, balances, money, official, refresh_review_policy
from report import report
from vault import transaction


def positive(n):
    """把正数元值转成分。"""
    value = money(n)
    if value <= 0:
        raise ValueError("请输入正金额")
    return value


def execute(db, op, a):
    """处理一次已授权操作，写入前检查业务字段。"""
    if op in ("pair", "revoke") and (db["device"] or {}).get("relay"):
        raise ValueError("请先使用 FinoraSync revoke 撤销中继设备")
    if op == "account":
        name = a["name"].strip()
        day = date.fromisoformat(a["date"])
        if not name or day > date.today() or a["confirmed"] is not True:
            raise ValueError("确认账户、日初余额和日期")
        value = dict(date=str(day), fen=money(a["balance"]))
        db["accounts"][name] = value
        db["audit"].append(
            dict(anchor=name, value=value, at=datetime.now().isoformat())
        )
    elif op == "entry":
        return ingest(db, a, "手工")
    elif op == "import":
        return official(db, a["path"], a["channel"])
    elif op == "confirm":
        approve(db, a)
    elif op == "profile":
        if a.pop("confirmed") is not True or not set(a) <= set(
            "identity employment salary fixed".split()
        ):
            raise ValueError("需本人确认")
        if "salary" in a and a["salary"] is not None:
            s = a["salary"]
            if (
                not 1 <= s["day"] <= 31
                or type(s["day"]) is not int
                or positive(s["min"]) > positive(s["max"])
            ):
                raise ValueError("工资日或范围错误")
            a["salary"] = dict(
                day=s["day"], min=positive(s["min"]), max=positive(s["max"])
            )
        if "fixed" in a:
            a["fixed"] = [
                dict(
                    name=x["name"],
                    fen=positive(x["amount"]),
                    next=str(date.fromisoformat(x["next"])),
                )
                for x in a["fixed"]
            ]
        db["profile"].update(a)
        db["audit"].append(dict(profile=a, at=datetime.now().isoformat()))
        return db["profile"]
    elif op == "plan":
        for k in ("budget", "goal"):
            if k in a:
                db["plans"][k] = positive(a[k]) if a[k] is not None else 0
        if "bills" in a:
            bills = []
            for x in a["bills"]:
                if type(x["paid"]) is not bool:
                    raise ValueError("确认是否已付")
                bills.append(
                    dict(
                        name=x["name"],
                        date=str(date.fromisoformat(x["date"])),
                        fen=positive(x["amount"]),
                        paid=x["paid"],
                    )
                )
            db["plans"]["bills"] = bills
        return db["plans"]
    elif op == "report":
        return report(db, a)
    elif op == "review":
        return [x for x in rows(db).values() if a.get("all") or x["issues"] or (a.get("classification") and x["review_notes"])]
    elif op == "refresh-review":
        if a.get("confirmed") is not True:
            raise ValueError("本人确认后才更新派生审查状态")
        return refresh_review_policy(db)
    elif op == "audit":
        return db["audit"]
    elif op == "reconcile":
        actual = money(a["actual"])
        computed = balances(db, rows(db).values(), str(date.today()))[a["name"]]
        return dict(账面分=computed, 差额分=actual - computed)
    elif op == "pair":
        key = secrets.token_hex(16)
        db["device"] = dict(key=key, last=0)
        db["sync"] = None
        return key
    elif op == "revoke":
        db["device"] = None
        db["sync"] = None
    elif op in ("status", "init", "restore"):
        return dict(
            账户=db["accounts"],
            档案=db["profile"],
            计划=db["plans"],
            最近同步=db["sync"],
            已生成配对码=bool(db["device"]),
            已收序号=db["device"]["last"] if db["device"] else None,
        )
    else:
        raise ValueError("未知命令")
    return "已保存"


def main():
    """从终端或标准输入取参数，口令不进入命令行。"""
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "command",
        choices="init account entry import confirm profile plan report review refresh-review audit reconcile pair revoke status backup restore listen".split(),
    )
    parser.add_argument(
        "--vault", type=Path, default=Path.home() / "Finora" / "book.vault"
    )
    parser.add_argument("--file", type=Path)
    parser.add_argument("--bind", default="127.0.0.1")
    args = parser.parse_args()
    op = args.command
    path = args.vault.resolve()
    if not sys.stdin.isatty() and not os.environ.get("FINORA_PASSWORD"):
        raise ValueError("请在本机交互终端解锁，禁止通过标准输入传口令")
    password = os.environ.get("FINORA_PASSWORD") or getpass.getpass("本机账本口令 > ")
    if (
        op == "init"
        and not os.environ.get("FINORA_PASSWORD")
        and getpass.getpass("重复口令 > ") != password
    ):
        raise ValueError("口令不一致")
    if op == "listen":
        from receiver import listen

        listen(path, password, args.bind)
        return
    if op in ("restore", "backup") and not args.file:
        raise ValueError("需要 --file")
    if op == "pair" and not sys.stdout.isatty() and not os.environ.get("FINORA_TEST"):
        raise ValueError("请在本机交互终端显示配对码")
    a = {}
    if (
        op
        in "account entry import confirm profile plan report review refresh-review reconcile".split()
    ):
        raw = (
            input("输入 JSON（可选参数留空） > ")
            if sys.stdin.isatty()
            else sys.stdin.buffer.read().decode("utf-8-sig")
        )
        a = json.loads(raw.strip() or "{}")
        if not isinstance(a, dict):
            raise ValueError("请输入 JSON 对象")
    with transaction(
        path,
        password,
        op in ("init", "restore"),
        args.file if op == "restore" else None,
    ) as db:
        if op == "backup":
            with args.file.open("xb") as f:
                f.write(path.read_bytes())
            result = "已备份"
        else:
            result = execute(db, op, a)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (
        BadZipFile,
        InvalidTag,
        OSError,
        ValueError,
        KeyError,
        InvalidOperation,
        TypeError,
        AttributeError,
    ) as error:
        sys.exit(
            str(error)
            if type(error) is ValueError
            else "操作失败，请检查口令、文件、锁或输入字段 " + type(error).__name__
        )
