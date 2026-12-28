"""现金流核实与用途分类分离的回归测试（仅合成数据）。"""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import date
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/finora/scripts"))
from ledger import ingest, empty, rows, balances, approve, official, refresh_review_policy
from report import report

DAY = date.today().isoformat()

class TestReviewPolicy(unittest.TestCase):
    def setUp(self):
        self.db = empty()
        self.db["accounts"] = {name: {"date": DAY, "fen": 10000} for name in ("微信零钱", "工商银行")}

    def add(self, ident, kind="支出", account="微信零钱", merchant="合成面馆", source="官方", channel="微信", amount="10.00", time="12:00"):
        return ingest(self.db, {"id": ident, "kind": kind, "account": account, "merchant": merchant,
                                "channel": channel, "amount": amount, "time": DAY+"T"+time}, source)

    def test_income_and_refund_cashflow_without_classification(self):
        outgoing = self.add("spend")
        inc = self.add("income", kind="收入", time="12:10")
        refund = self.add("refund", kind="退款", amount="3.00", time="12:20")
        view = rows(self.db)
        self.assertFalse(view[inc]["issues"])
        self.assertEqual(view[inc]["category"], "待分类")
        self.assertIn("用途待分类", view[inc]["review_notes"])
        self.assertFalse(view[refund]["issues"])
        self.assertIn("退款待关联原支出", view[refund]["review_notes"])
        self.assertEqual(report(self.db, {})["已发生"], {"支出":1000,"收入":1000,"退款":300})
        self.assertEqual(balances(self.db, view.values(), DAY)["微信零钱"], 10300)
        approve(self.db, {"id":refund,"action":"退款","link":outgoing})
        self.assertEqual(report(self.db, {})["已发生"]["退款"], 300)
        self.assertFalse(rows(self.db)[refund]["review_notes"])
        self.assertFalse(self.db["profile"])

    def test_unique_official_ids_count_but_cross_source_duplicate_reviewed(self):
        first=self.add("first")
        second=self.add("second",time="12:01")
        self.assertFalse(rows(self.db)[second]["issues"])
        self.assertEqual(self.add("second",time="12:01"),second)
        self.assertEqual(report(self.db,{})["已发生"]["支出"],2000)
        cross=self.add("notice",source="通知",time="12:02")
        self.assertTrue(any(x.startswith("疑似重复 ") for x in rows(self.db)[cross]["issues"]))
        other=self.add("other",source="通知",time="12:02",merchant="另一个合成商户")
        self.assertFalse(rows(self.db)[other]["issues"])
        self.assertEqual(report(self.db,{})["已发生"]["支出"],3000)
        self.assertEqual(len(self.db["events"]),4)

    def test_icbc_cross_channel_duplicate_is_reviewed_not_deleted(self):
        self.db["accounts"]["工商银行"]={"date":DAY,"fen":10000}
        one=self.add("wx",account="工商银行",merchant="合成商户")
        bank=self.add("bank",account="工商银行(1234)",merchant="财付通-合成商户",channel="工商银行",source="通知",time="12:01")
        self.assertTrue(any(x.startswith("疑似重复") for x in rows(self.db)[bank]["issues"]))
        self.assertEqual(len(self.db["events"]),2)
        self.assertEqual(self.add("bank",account="工商银行(1234)",merchant="财付通-合成商户",channel="工商银行",source="通知",time="12:01"),bank)
        late=self.add("later",account="工商银行(1234)",merchant="合成商户",channel="工商银行",source="通知",time="12:20")
        self.assertFalse(rows(self.db)[late]["issues"])

    def test_real_blockers_remain(self):
        unknown=self.add("unknown",kind="收入",account="")
        transfer=self.add("transfer",kind="转出",account="工商银行")
        self.assertIn("资金账户",rows(self.db)[unknown]["issues"])
        self.assertIn("确认内部转账两侧",rows(self.db)[transfer]["issues"])
        self.assertEqual(report(self.db,{})["待确认"],2)
        self.assertEqual(report(self.db,{})["已发生"],{"支出":0,"收入":0,"退款":0})

    def test_legacy_refresh_idempotent_and_no_raw_or_manual_mutation(self):
        one=self.add("1",kind="收入")
        two=self.add("2",time="12:01")
        three=self.add("3",time="12:02")
        self.db["events"][one].update(category="收入",reason="方向",confidence=1,issues=["这笔收入来自哪里？是否固定？"])
        self.db["events"][three]["issues"]=["疑似重复 "+two]
        approve(self.db,{"id":two,"category":"手工类别"})
        before={k:{a:v for a,v in x.items() if a in ("time","merchant","account","kind","channel","fen","source")} for k,x in self.db["events"].items()}
        old_audit=dict(self.db["audit"][0])
        result=refresh_review_policy(self.db)
        self.assertEqual(result["原阻塞"],2)
        self.assertEqual(result["待核对"],0)
        self.assertEqual(rows(self.db)[two]["category"],"手工类别")
        self.assertEqual(self.db["audit"][0],old_audit)
        after={k:{a:v for a,v in x.items() if a in ("time","merchant","account","kind","channel","fen","source")} for k,x in self.db["events"].items()}
        self.assertEqual(before,after)
        self.assertEqual(refresh_review_policy(self.db)["修正"],0)

    def test_official_wechat_states_account_mapping_and_type_hints(self):
        with TemporaryDirectory(dir=r"D:\Codex") as tmp:
            csv=Path(tmp)/"synthetic.csv"
            csv.write_text("交易时间,交易类型,收/支,交易对方,金额(元),支付方式,当前状态,交易单号\n"
                +DAY+" 09:00:00,微信红包,收入,合成甲,2,,已存入零钱,A\n"
                +DAY+" 10:00:00,群收款,收入,合成乙,3,,已存入零钱,B\n"
                +DAY+" 11:00:00,转账,支出,合成丙,4,工商银行储蓄卡(1234),对方已收钱,C\n"
                +DAY+" 11:01:00,商户消费,支出,合成丙,4,工商银行储蓄卡(1234),对方已退还,D\n"
                +DAY+" 11:05:00,转账-退款,收入,合成丙,4,工商银行储蓄卡(1234),已全额退款,E",encoding="utf8")
            self.assertEqual(official(self.db,csv,"微信"),{"新增":5,"跳过":0})
            self.assertEqual(official(self.db,csv,"微信")["新增"],0)
            self.assertEqual(report(self.db,{})["已发生"],{"支出":800,"收入":500,"退款":400})
            current=list(rows(self.db).values())
            self.assertTrue(any(x["category"]=="红包收入" for x in current))
            self.assertTrue(any(x["category"]=="群收款（用途待分类）" for x in current))
            self.assertTrue(all(not x["issues"] for x in current))
            self.assertTrue(all(x["account"] in self.db["accounts"] for x in current))
            self.assertTrue(any(x["kind"]=="退款" and x["review_notes"] for x in current))

    def test_confirm_test_excluded_and_auditable(self):
        key=self.add("synthetic-payment",account="工商银行",channel="工商银行",source="通知",amount="30.00",time="12:01")
        real=self.add("real",account="工商银行",channel="微信",amount="6.00",time="13:00")
        raw=dict(self.db["events"][key])
        self.assertEqual(report(self.db, {"period":"日"})["已发生"]["支出"],3600)
        self.assertEqual(balances(self.db,rows(self.db).values(),DAY)["工商银行"],6400)
        approve(self.db,{"id":key,"action":"测试"})
        view=rows(self.db)
        self.assertEqual(view[key]["action"],"测试")
        self.assertEqual(view[key]["category"],"测试")
        self.assertEqual(self.db["events"][key],raw)
        self.assertFalse(view[key]["issues"])
        self.assertFalse(view[key]["review_notes"])
        self.assertEqual(report(self.db, {"period":"日"})["已发生"]["支出"],600)
        self.assertEqual(report(self.db, {})["本月进度"]["已花"],600)
        self.assertEqual(balances(self.db,view.values(),DAY)["工商银行"],9400)
        approve(self.db,{"id":key,"action":"测试"})
        self.assertEqual(len(self.db["audit"]),1)
        other=self.add("real-same",account="工商银行",channel="微信",amount="30.00",time="12:02")
        self.assertFalse(rows(self.db)[other]["issues"])
        self.assertEqual(self.add("synthetic-payment",account="工商银行",channel="工商银行",source="通知",amount="30.00",time="12:01"),key)
        self.assertEqual(rows(self.db)[key]["action"],"测试")

    def test_test_restoration_requires_explicit_category(self):
        k=self.add("test",account="工商银行",amount="30.00")
        approve(self.db,{"id":k,"action":"测试"})
        with self.assertRaises(ValueError):
            approve(self.db,{"id":k})
        approve(self.db,{"id":k,"action":"确认","account":"工商银行","category":"日用"})
        self.assertEqual(rows(self.db)[k]["action"],"确认")
        self.assertEqual(report(self.db,{})["已发生"]["支出"],3000)

if __name__=="__main__":
    unittest.main()
