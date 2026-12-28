package local.finora;

import java.io.*;
import org.json.*;
import static java.nio.charset.StandardCharsets.UTF_8;

/** 在 JVM 执行 APK 实际使用的 HTTPS 客户端和通知解析器。 */
public class CloudProbe {
    /** 通过匿名管道接收测试参数，设备配置仅返回父进程。 */
    public static void main(String[] args) throws Exception {
        JSONObject p=new JSONObject(new BufferedReader(new InputStreamReader(System.in,UTF_8)).readLine());
        if(p.has("code")) {
            System.out.println(Cloud.claim(p.getString("url"),p.getString("code")));
            return;
        }
        JSONObject cfg=p.getJSONObject("cfg");
        String body=p.optBoolean("second")?"支付成功￥7.20元，商户：合成超市，支付方式：零钱":
            "支付成功￥12.30元，商户：合成面馆，支付方式：零钱";
        String[] fields=Parser.parse(Parser.WX,"微信支付",body,p.getLong("time"));
        String[] keys={"time","channel","kind","amount","merchant","account"};
        JSONObject event=new JSONObject().put("id",p.getString("id"));
        for(int i=0;i<keys.length;i++) event.put(keys[i],fields[i]);
        if(p.optBoolean("lan")) {
            cfg.put("host","127.0.0.1");
            System.out.println(Cloud.direct(cfg,new JSONArray().put(event)));
        } else if(p.has("age")) {
            // 用虚拟时钟驱动真实 HTTPS，模拟休眠结束后两个回调同时到期。
            Retry retry=new Retry();
            long generation=retry.reset();
            for(int seconds:Retry.CHECKS) {
                if(retry.due(generation,seconds,p.getLong("age"))) {
                    boolean confirmed=Cloud.push(cfg,event);
                    System.out.println(confirmed);
                    if(confirmed) retry.reset();
                }
            }
        } else {
            System.out.println(Cloud.push(cfg,event));
        }
    }
}
