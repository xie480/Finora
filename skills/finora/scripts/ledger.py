"""人民币分账本。原始事件只追加，人工决定另存。"""

import csv
import hashlib
import io
from collections import defaultdict
import re
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

KINDS = ("支出", "收入", "退款", "转出", "转入")
RULES = {
    "餐饮": "餐厅|饭|面馆|咖啡|外卖",
    "交通": "地铁|公交|打车",
    "订阅": "会员|月费|订阅",
    "日用": "超市|便利店",
}
WINDOW = timedelta(minutes=5)
EXCLUDED_ACTIONS = ("重复", "测试")


def excluded_ids(db):
    """只按最后一次人工动作排除账目；测试可显式确认恢复。"""
    decisions = {a["id"]: a.get("action") for a in db["audit"] if "id" in a}
    return {key for key, action in decisions.items() if action in EXCLUDED_ACTIONS}


def money(value):
    """将元转换成分，拒绝隐式舍入。"""
    text = str(value).strip().removeprefix("¥").removeprefix("￥")
    if not re.fullmatch(
        r"-?(?:[0-9]{1,13}|[0-9]{1,3}(?:,[0-9]{3}){1,4})(?:[.][0-9]{1,2})?", text
    ):
        raise ValueError("金额格式错误")
    n = Decimal(text.replace(",", "")) * 100
    if not n.is_finite() or n != int(n) or abs(n) > 10**14:
        raise ValueError("金额精度或范围错误")
    return int(n)


def stamp(s):
    """统一为本地时间，拒绝混用时区。"""
    t = datetime.fromisoformat(s.replace("/", "-"))
    if t.tzinfo:
        raise ValueError("请使用本地时间")
    return t


def empty():
    """初始化无余额假设的账本。"""
    return dict(
        accounts={},
        events={},
        audit=[],
        profile={},
        plans={},
        alerts={},
        sync=None,
        device=None,
    )


def classify(db, e):
    """从同商户人工标注、金额与时段返回类别、依据和启发式分值。"""
    if e["kind"] == "收入":
        return "待分类", "收支方向明确，用途待分类", 0
    if e["kind"] != "支出":
        return e["kind"], "方向", 1
    h = stamp(e["time"]).hour
    excluded = excluded_ids(db)
    for a in reversed(db["audit"]):
        if "category" in a and "id" in a and a["id"] not in excluded and a.get("action") == "确认":
            old = db["events"][a["id"]]
            if old["merchant"] == e["merchant"] != "未知" and old["kind"] == "支出":
                close = abs(old["fen"] - e["fen"]) <= old["fen"] * 0.25
                same = abs(stamp(old["time"]).hour - h) <= 2
                if close or same:
                    return (
                        a["category"],
                        "纠错 " + a["id"],
                        0.95 if close and same else 0.78,
                    )
    for name, pattern in RULES.items():
        if re.search(pattern, e["merchant"]):
            return name, "商户关键词", 0.82
    if h in (11, 12, 13, 17, 18, 19) and 500 <= e["fen"] <= 6000:
        return "餐饮", "用餐时段与金额，待核实", 0.45
    return "未分类", "无匹配", 0


def ingest(db, r, source):
    """校验单条结构化输入，按来源编号幂等，疑似重叠保留待核。"""
    fields = ("time", "merchant", "kind", "channel", "account")
    e = {k: r[k].strip() for k in fields}
    if any(len(v) > 80 or not v and k != "account" for k, v in e.items()):
        raise ValueError("字段缺失或过长")
    t = stamp(e["time"])
    e.update(
        time=t.isoformat(timespec="seconds"), fen=money(r["amount"]), source=source
    )
    if e["fen"] <= 0 or e["kind"] not in KINDS:
        raise ValueError("方向或金额无效")
    key = hashlib.sha256(
        (source + "|" + e["channel"] + "|" + r["id"]).encode()
    ).hexdigest()[:24]
    if not r["id"].strip():
        raise ValueError("需要稳定编号")
    if key in db["events"]:
        if any(db["events"][key][k] != v for k, v in e.items()):
            raise ValueError("同编号内容冲突")
        return key
    cat, reason, score = classify(db, e)
    db["events"][key] = dict(e, category=cat, reason=reason, confidence=score)
    # 保存派生审查状态；读取仍按同一规则投影，以兼容旧版本常驻进程。
    projected = project_reviews(db)[key]
    db["events"][key].update(
        issues=projected["issues"], review_notes=projected["review_notes"]
    )
    return key


def resolve_account(db, label, state=""):
    """只映射唯一、明确的已建账户，不因来源不明而猜测资金渠道。"""
    label = (label or "").strip()
    if label in ("/", "-", "--", "无"):
        label = ""
    if label in db["accounts"]:
        return label
    if label in ("零钱", "微信零钱") or (not label and state in ("已存入零钱", "已转入零钱")):
        names = [x for x in ("零钱", "微信零钱") if x in db["accounts"]]
        return names[0] if len(names) == 1 else label
    if label in ("余额", "支付宝余额"):
        names = [x for x in ("余额", "支付宝余额") if x in db["accounts"]]
        return names[0] if len(names) == 1 else label
    # 只去除明确的借记/储蓄卡掩码。不同尾号的已建卡不能被合并猜测。
    matched = re.fullmatch(r"(.+?)(?:储蓄卡|借记卡)?[（(][*＊0-9]{2,}[)）]", label)
    if matched:
        bank = matched.group(1).strip()
        candidates = [x for x in db["accounts"] if x == bank or x.startswith(bank + "（") or x.startswith(bank + "(")]
        if len(candidates) == 1 and candidates[0] == bank:
            return bank
    return label


def duplicate_candidate(current, previous):
    """同额同时间不足以判重复；不同官方交易编号属于独立已记流水。"""
    if current["source"] == previous["source"] == "官方" and current["channel"] == previous["channel"]:
        return False
    if current["source"] == previous["source"] == "手工" and current["channel"] == previous["channel"]:
        return False
    # ICBC notification names often include a payment-processor prefix.
    # Across channels, matching amount/account/time is only a review candidate,
    # never automatic deletion or a confirmed duplicate.
    bank_notice = (
        current["channel"] == "工商银行" and current["source"] == "通知"
        or previous["channel"] == "工商银行" and previous["source"] == "通知"
    ) and current["channel"] != previous["channel"]
    same_merchant = (
        current["merchant"] not in ("未知", "", "/", "-")
        and current["merchant"] == previous["merchant"]
    )
    return (
        current["account"] and current["account"] == previous["account"]
        and (same_merchant or bank_notice)
        and current["kind"] == previous["kind"]
        and current["fen"] == previous["fen"]
        and abs(stamp(current["time"]) - stamp(previous["time"])) <= WINDOW
    )


def project_reviews(db):
    """将资金核实阻塞和可选分类/退款关联分开，不改原始事件。"""
    index = defaultdict(list)
    suppressed = excluded_ids(db)
    out = {}
    for key, event in db["events"].items():
        x = dict(event, id=key)
        x["account"] = resolve_account(db, x["account"])
        x["issues"] = []
        x["review_notes"] = []
        if x["account"] not in db["accounts"]:
            x["issues"].append("资金账户")
        if x["kind"] == "收入" and x["category"] == "收入":
            x.update(category="待分类", reason="收支方向明确，用途待分类", confidence=0)
        if x["category"] in ("待分类", "未分类") or "用途待分类" in x["category"]:
            x["review_notes"].append("用途待分类")
        if x["kind"] == "退款":
            x["review_notes"].append("退款待关联原支出")
        if x["kind"] in ("转入", "转出"):
            x["issues"].append("确认内部转账两侧")
        fingerprint = (x["kind"], x["account"], x["fen"])
        for old in reversed(index[fingerprint]):
            if duplicate_candidate(x, old):
                x["issues"].append("疑似重复 " + old["id"])
                break
        if key not in suppressed:
            index[fingerprint].append(x)
        out[key] = x
    return out


def rows(db):
    """按审计顺序投影有效账目，保留原始事件及人工确认结果。"""
    out = project_reviews(db)
    for a in db["audit"]:
        if "id" in a:
            x = out[a["id"]]
            x.update(a, issues=[], review_notes=[], reason="人工确认", confidence=1)
    return out


def refresh_review_policy(db):
    """持久化未人工确认的派生审查字段，不修改原始事件或已有人工审计。"""
    projected = project_reviews(db)
    approved = {a["id"] for a in db["audit"] if "id" in a}
    before = sum(bool(x.get("issues")) for k, x in db["events"].items() if k not in approved)
    changed = 0
    fields = ("category", "reason", "confidence", "issues", "review_notes")
    for key, x in db["events"].items():
        if key in approved:
            continue
        adjusted = {field: projected[key][field] for field in fields}
        if any(x.get(field) != value for field, value in adjusted.items()):
            x.update(adjusted)
            changed += 1
    final = rows(db)
    result = dict(
        修正=changed, 原阻塞=before,
        待核对=sum(bool(x["issues"]) for x in final.values()),
        待分类或关联=sum(bool(x["review_notes"]) for x in final.values()),
    )
    if changed:
        db["audit"].append(dict(review_policy="cashflow-v2", summary=result, at=datetime.now().isoformat()))
    return result


def approve(db, a):
    """人工确认来源、纠错、重复、部分退款和内部转账，限制重复冲账。"""
    items = rows(db)
    if a.get("id") not in items or ("link" in a and a["link"] not in items):
        raise ValueError("请使用 entry 返回或 review 显示的账内编号")
    x = items[a["id"]]
    if not set(a) <= set("id account category link action to".split()):
        raise ValueError("未知确认字段")
    action = a.get("action", "确认")
    if action == "测试":
        if set(a) != {"id", "action"}:
            raise ValueError("测试排除仅接受明确的交易编号")
        if x.get("action") == "测试":
            return
        if x.get("action") in ("重复", "转账", "退款") or any(z.get("link") == x["id"] for z in items.values()):
            raise ValueError("已关联，请先核对")
        db["audit"].append(dict(id=x["id"], action="测试", category="测试", account=x["account"], at=datetime.now().isoformat()))
        return
    if x.get("action") == "测试" and (action != "确认" or not a.get("category") or a["category"] == "测试"):
        raise ValueError("恢复测试交易须明确确认真实用途")
    link = a.get("link")
    acc = a.get("account", x["account"])
    if (
        action not in ("确认", "重复", "转账", "退款")
        or not a.get("category", x["category"]).strip()
    ):
        raise ValueError("确认参数无效")
    if x.get("action") in ("重复", "转账", "退款") or any(
        z.get("link") == x["id"] for z in items.values()
    ):
        raise ValueError("已关联，请先核对")
    if action != "重复" and acc not in db["accounts"]:
        raise ValueError("请指定已建账户")
    if action == "确认" and (
        link
        or x["kind"] in ("转入", "转出", "退款")
    ):
        raise ValueError("请确认退款或转账关系")
    if action == "重复" or action == "退款" or link:
        y = items[link]
        if y is x or y["issues"] or y.get("action") in EXCLUDED_ACTIONS:
            raise ValueError("先确认关联对象")
        if action != "退款" and y["fen"] != x["fen"]:
            raise ValueError("金额不一致")
        if action == "重复" and x["kind"] != y["kind"]:
            raise ValueError("方向不符")
        if action == "退款":
            used = sum(
                z["fen"]
                for z in items.values()
                if z.get("link") == link and z["action"] == "退款"
            )
            if (
                x["kind"] not in ("收入", "退款")
                or y["kind"] != "支出"
                or y.get("action") == "转账"
                or used + x["fen"] > y["fen"]
            ):
                raise ValueError("退款超过原支出或方向错误")
        if action == "转账":
            if (
                y.get("action") != "转账"
                or y["to"] != acc
                or x["kind"] not in ("收入", "转入")
            ):
                raise ValueError("收款侧必须关联已确认转出")
            action = "重复"
    elif action == "转账":
        if (
            x["kind"] not in ("转出", "支出")
            or a["to"] == acc
            or a["to"] not in db["accounts"]
        ):
            raise ValueError("需要不同的收款账户")
    db["audit"].append(
        dict(a, action=action, account=acc, at=datetime.now().isoformat())
    )


def balances(db, items, day):
    """从各自日初锚点计算余额，历史导入不重复影响余额。"""
    result = {}
    for k, a in db["accounts"].items():
        if a["date"] > day:
            continue
        n = a["fen"]
        for x in items:
            if (
                not a["date"] <= x["time"][:10] <= day
                or x["issues"]
                or x.get("action") in EXCLUDED_ACTIONS
            ):
                continue
            if x["account"] == k:
                n += x["fen"] * (-1 if x["kind"] in ("支出", "转出") else 1)
            if x.get("action") == "转账" and x["to"] == k:
                n += x["fen"]
        result[k] = n
    return result


def official(db, path, channel):
    """读取官方明细表头后的有效行，未知格式整批报错。"""
    p = Path(path)
    if p.suffix.lower() == ".xlsx":
        from openpyxl import load_workbook
        from openpyxl.xml import DEFUSEDXML

        if not DEFUSEDXML:
            raise ValueError("请先安装 defusedxml")

        book = load_workbook(p, read_only=True, data_only=True)
        data = list(book.active.values)
        book.close()
    else:
        raw = p.read_bytes()
        try:
            s = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            s = raw.decode("gb18030")
        data = list(csv.reader(io.StringIO(s)))
    header = None
    before = len(db["events"])
    skipped = 0
    for line in data:
        vals = [str(v if v is not None else "").strip() for v in line]
        if "交易时间" in vals and "收/支" in vals:
            header = vals
            continue
        if not header or not any(vals):
            continue
        d = dict(zip(header, vals))
        state = d.get("当前状态", d.get("交易状态", ""))
        if state in ("已关闭", "交易关闭", "支付失败", "等待付款", "交易失败"):
            skipped += 1
            continue
        if not re.fullmatch(
            r"交易成功|支付成功|转账成功|退款成功|收款成功|已收款|已转账|已支付|已到账|已转入零钱|已存入零钱|已退款.*|已全额退款.*|已部分退款.*|对方已收钱|对方已退还",
            state,
        ):
            raise ValueError("未识别交易状态，请核对文件")
        kind = d["收/支"]
        if "退款" in (d.get("交易类型", "") + d.get("交易分类", "")) and kind != "支出":
            kind = "退款"
        if kind not in KINDS:
            skipped += 1
            continue
        raw_account = d.get("支付方式", d.get("收/付款方式", ""))
        account = resolve_account(db, raw_account, state)
        typ = d.get("交易类型", d.get("交易分类", ""))
        if kind in ("收入", "支出") and typ in ("零钱充值", "零钱提现", "余额充值", "余额提现"):
            kind = "转入" if kind == "收入" else "转出"
        ident = d.get("交易单号", d.get("交易订单号"))
        key = hashlib.sha256(("官方|" + channel + "|" + ident).encode()).hexdigest()[:24]
        previous = db["events"].get(key)
        # 旧版本存储的是原始付款方式；兼容其重复导入，不改已存在的原始字段。
        if previous and (previous["account"] == raw_account or resolve_account(db, previous["account"], state) == account):
            account = previous["account"]
        key = ingest(
            db,
            dict(
                time=d["交易时间"],
                merchant=d["交易对方"],
                amount=d.get("金额(元)", d.get("金额")),
                kind=kind,
                account=account,
                channel=channel,
                id=ident,
            ),
            "官方",
        )
        event = db["events"][key]
        # 账单类型是原始凭据，不猜测工资或具体收入用途。
        if kind == "收入" and event["category"] in ("收入", "待分类", "未分类"):
            if typ == "微信红包":
                event.update(category="红包收入", reason="官方交易类型", confidence=1)
            elif typ == "群收款":
                event.update(category="群收款（用途待分类）", reason="官方交易类型", confidence=1)
            elif typ == "转账":
                event.update(category="转账收入（用途待分类）", reason="官方交易类型", confidence=1)
    if not header:
        raise ValueError("未识别官方表头")
    return dict(新增=len(db["events"]) - before, 跳过=skipped)
