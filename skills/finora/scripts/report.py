"""已发生收支与未来预算分开核算。"""

from calendar import monthrange
from datetime import date, timedelta, datetime
from ledger import EXCLUDED_ACTIONS, balances, rows, money

HISTORY = 28
SMALL = 2000
GRACE = 2


def report(db, params):
    """按本地日期汇总分值，只有显式通知模式才消耗提醒。"""
    today = date.today()
    day = today.isoformat()
    month = today.replace(day=1)
    length = monthrange(today.year, today.month)[1]
    start = {"日": today, "周": today - timedelta(days=today.weekday()), "月": month}[
        params.get("period", "月")
    ]
    allrows = list(rows(db).values())
    done = [
        x
        for x in allrows
        if not x["issues"]
        and x.get("action") not in (*EXCLUDED_ACTIONS, "转账")
        and x["time"][:10] <= day
    ]
    recent = [x for x in done if x["time"][:10] >= start.isoformat()]
    costs = [x for x in done if x["kind"] == "支出"]
    monthly = [x for x in costs if x["time"][:10] >= month.isoformat()]
    past = [
        x
        for x in costs
        if (today - timedelta(days=HISTORY)).isoformat() <= x["time"][:10] < day
    ]
    avg = (
        round(sum(x["fen"] for x in past) / HISTORY)
        if len({x["time"][:10] for x in past}) >= 7
        and any(
            x["time"][:10] <= (today - timedelta(days=HISTORY)).isoformat()
            for x in costs
        )
        else None
    )
    spent = sum(x["fen"] for x in monthly)
    daily = sum(x["fen"] for x in monthly if x["time"][:10] == day)
    small = sum(x["fen"] for x in monthly if x["fen"] <= SMALL)
    bal = balances(db, allrows, day)
    plans = db["plans"]
    budget = plans.get("budget")
    bills = [x for x in plans.get("bills", []) if not x["paid"]]
    due = sum(x["fen"] for x in bills)
    free = sum(bal.values()) - due
    goal = plans.get("goal", 0)
    alerts = {}
    if avg and daily > max(avg * 1.8, avg + 3000):
        alerts["今天明显多花了"] = (
            f"今天 {daily / 100:.2f} 元，过去四周日均 {avg / 100:.2f} 元"
        )
    if budget and spent > budget * (today.day / length + 0.1):
        alerts["本月花得偏快"] = (
            f"已用 {spent / budget:.0%}，本月已过 {today.day / length:.0%}"
        )
    if small >= 10000 and sum(x["fen"] <= SMALL for x in monthly) >= 5:
        alerts["小钱累计"] = f"本月单笔不超过 20 元的支出共 {small / 100:.2f} 元"
    if bills and free < 0:
        alerts["待付余额不足"] = f"还差 {-free / 100:.2f} 元"
    if goal and free < goal:
        alerts["储蓄目标"] = f"扣除待付后还差 {(goal - free) / 100:.2f} 元"
    if "purchase" in params:
        price = money(params["purchase"])
        if price <= 0:
            raise ValueError("购买金额须为正")
        left = free - goal - price
        alerts["购买时机"] = f"预留待付和目标后，购买后余 {left / 100:.2f} 元。" + (
            "建议等等"
            if left < 0 or budget and price + spent > budget
            else "在已知余额范围内"
        )
    salary = db["profile"].get("salary")
    fresh = db["sync"] and datetime.now() - datetime.fromisoformat(
        db["sync"]
    ) < timedelta(hours=24)
    if salary:
        expected = month.replace(day=min(length, salary["day"]))
        if (
            today > expected + timedelta(days=GRACE)
            and fresh
            and not any(
                x["kind"] == "收入"
                and x.get("action") != "测试"
                and month.isoformat() <= x["time"][:10] <= day
                and (
                    x["issues"]
                    or x["review_notes"]
                    or x["category"] == "工资"
                    or salary["min"] <= x["fen"] <= salary["max"]
                )
                for x in allrows
            )
        ):
            alerts["工资可能迟到"] = "超过约定日两天仍未见匹配入账，请先核对银行记录"
    subs = [
        x["merchant"]
        for x in monthly
        if x["category"] == "订阅" and x["merchant"] != "未知"
    ]
    repeated = {m for m in subs if subs.count(m) > 1}
    if repeated:
        alerts["疑似重复订阅"] = "本月多次扣款，请核对 " + "、".join(sorted(repeated))
    if params.get("notify"):
        new = {}
        for k, v in alerts.items():
            token = (day if k == "今天明显多花了" else day[:7]) + k
            if token not in db["alerts"] or k == "购买时机":
                new[k] = v
                db["alerts"][token] = day
        alerts = new
    totals = {"支出": 0, "收入": 0, "退款": 0}
    cats = {}
    for x in recent:
        kind = "退款" if x.get("action") == "退款" else x["kind"]
        totals[kind] += x["fen"]
        if kind == "支出":
            cats[x["category"]] = cats.get(x["category"], 0) + x["fen"]
    return dict(
        单位="分",
        起始=str(start),
        截至=day,
        已发生=totals,
        支出分类=cats,
        账户余额=bal,
        待确认=sum(bool(x["issues"]) for x in allrows),
        待分类或关联=sum(bool(x["review_notes"]) for x in allrows),
        最近同步=db["sync"],
        提示="手机可能离线，先补传再核对"
        if not fresh
        else "通知可能遗漏，余额以实际对账为准",
        过去四周日均=avg,
        本月小额=small,
        本月进度=dict(已花=spent, 预算=budget, 已过天数=today.day, 总天数=length),
        储蓄差额=goal - free if goal else None,
        预测=dict(
            月末支出=round(spent * length / today.day),
            待付=bills,
            扣待付后=free,
            储蓄目标=goal,
            固定收入=db["profile"].get("fixed", []),
            工资=salary,
        ),
        观察=alerts,
    )
