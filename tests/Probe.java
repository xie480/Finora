package local.finora;

/** 在标准 JVM 运行与 APK 相同的解析及传输代码。 */
public class Probe {
    /** 合成通知覆盖过滤、错误配对、重复发送与增量补传。 */
    public static void main(String[] args) throws Exception {
        String body="支付成功￥12.30元，商户：测试面馆，支付方式：零钱";
        String title="微信支付";
        assert Parser.parse("unknown",title,body,0)==null;
        assert Parser.parse(Parser.WX,"聊天",body,0)==null;
        assert Parser.parse(Parser.WX,title,"支付成功10元，商户：密钥",0)==null;
        assert Parser.parse(Parser.WX,title,"支付成功10元，商户：验证码",0)==null;
        assert Parser.parse(Parser.WX,title,"明日支付10元",0)==null;
        assert Parser.parse(Parser.BANK,"招商银行","收入100元",0)[2].equals("收入");
        assert Parser.parse(Parser.ALI,"支付宝","退款到账10元",0)[2].equals("退款");
        String[] fields=Parser.parse(Parser.WX,title,body,System.currentTimeMillis());
        assert fields[5].equals("零钱") && fields[4].equals("测试面馆");
        String key=System.getenv("PROBE_KEY");
        String host="127.0.0.1";
        try {
            Wire.send(host,"00000000000000000000000000000000","[]");
            throw new AssertionError();
        } catch(java.io.EOFException expected) {
            // 接收端对错误密钥断开连接，不能返回成功。
        }
        Wire.send(host,key,"[]");
        String batch=String.format("[{\"id\":\"one\",\"time\":\"%s\",\"channel\":\"%s\",\"kind\":\"%s\",\"amount\":\"%s\",\"merchant\":\"%s\",\"account\":\"%s\"}]",(Object[])fields);
        Wire.send(host,key,batch);
        Wire.send(host,key,batch);
        Wire.send(host,key,batch.replace("one","two").replace("12.30","20.30"));
    }
}
