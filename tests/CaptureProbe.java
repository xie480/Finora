package local.finora;

import java.time.*;
import java.util.Arrays;

/** Pure JVM regression fixtures; no real payment or SMS content. */
public final class CaptureProbe {
    static final String TITLE="工商银行";
    static final String BODY="尾号1234卡12月28日17:35支出(财付通-微信测试商户)12.30元，余额1,234.56元。【工商银行】";
    public static void main(String[] args) throws Exception {
        if(args.length==1 && args[0].equals("--local-check")) {
            java.io.BufferedReader reader=new java.io.BufferedReader(new java.io.InputStreamReader(System.in,java.nio.charset.StandardCharsets.UTF_8));
            String[] result=Parser.parse(Parser.SMS,reader.readLine(),reader.readLine(),Long.parseLong(reader.readLine()));
            System.out.println(result==null?"REJECTED":"MATCHED");
            return;
        }
        long time=LocalDateTime.of(2026,12,28,17,36).atZone(ZoneId.systemDefault()).toInstant().toEpochMilli();
        String[] v=Parser.parse(Parser.SMS,TITLE,BODY,time);
        assert v!=null;
        assert Arrays.equals(v,new String[]{"2026-12-28T17:35:00","工商银行","支出","12.30","财付通-微信测试商户","工商银行(1234)"});
        assert Parser.parse(Parser.SMS,"普通联系人",BODY,time)==null;
        assert Parser.parse("com.example.fake",TITLE,BODY,time)==null;
        assert Parser.parse(Parser.SMS,TITLE,"验证码123456，请勿泄露",time)==null;
        assert Parser.parse(Parser.SMS,TITLE,BODY.replace("测试商户","验证码"),time)==null;
        assert Parser.parse(Parser.SMS,TITLE,BODY.replace("12.30元","0.00元"),time)==null;
        assert Parser.parse(Parser.SMS,TITLE,BODY.replace("【工商银行】","【未知银行】"),time)==null;
        assert Parser.parse(Parser.SMS,TITLE,BODY+" https://example.org",time)==null;
        assert Parser.parse(Parser.SMS,TITLE,BODY.replace("12月28日","13月28日"),time)==null;
        long newYear=LocalDateTime.of(2027,1,1,0,1).atZone(ZoneId.systemDefault()).toInstant().toEpochMilli();
        String past=BODY.replace("12月28日17:35","12月31日23:59");
        assert Parser.parse(Parser.SMS,TITLE,past,newYear)[0].startsWith("2026-12-31T23:59");
        String id=CapturePolicy.identity(Parser.SMS,"same-notice",v);
        assert id.equals(CapturePolicy.identity(Parser.SMS,"same-notice",v.clone()));
        assert !id.equals(CapturePolicy.identity(Parser.SMS,"another-notice",v));
        String[] changed=v.clone();changed[3]="12.31";
        assert !id.equals(CapturePolicy.identity(Parser.SMS,"same-notice",changed));
        assert CapturePolicy.backfill(Parser.SMS,time,time+1000,time+500);
        assert !CapturePolicy.backfill(Parser.WX,time,time+1000,time+500);
        assert CapturePolicy.backfill(Parser.WX,time,time+1000,time-500);
        assert !CapturePolicy.backfill(Parser.SMS,time,time+CapturePolicy.RECENT+1,0);
        assert !CapturePolicy.recent(time+120000,time);
        System.out.println("Capture parser / dedupe / recovery window passed");
    }
}
