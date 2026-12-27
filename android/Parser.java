package local.finora;

import java.util.regex.*;
import java.time.*;
import java.time.format.DateTimeFormatter;

/** 通知模块只接受指定应用、标题和完整交易模板。 */
final class Parser {
    static final String WX="com.tencent.mm", ALI="com.eg.android.AlipayGphone", BANK="cmb.pb";
    static final Pattern SECRET=Pattern.compile("验证码|校验|口令|密码|密钥|动态码|授权码|安全码|登录|验证|令牌|OTP|token|secret|key|code|https?://|[0-9]{6,}",Pattern.CASE_INSENSITIVE);
    static final Pattern TRADE=Pattern.compile(
        "^(?:您已向([\\p{IsHan}A-Za-z· ]{1,24})|您已|您)?(支付成功|成功支付|支付|消费|支出|收款到账|收款|收入|入账|退款到账|退款|转入|转出)[:： ]*[¥￥]?([0-9]{1,5}(?:\\.[0-9]{1,2})?)元?"+
        "(?:[，, \\n]+(?:商户|商家|交易对方|收款方)[:： ]*([\\p{IsHan}A-Za-z· ]{1,24}))?"+
        "(?:[，, \\n]+(?:支付方式|付款方式|账户)[:： ]*(零钱|余额宝|余额|[\\p{IsHan}]{2,10}银行(?:储蓄卡|信用卡)?[(（][0-9]{4}[)）]))?[。]?$");

    /** 先按包名判断能否访问标题，未知来源返回空。 */
    static String channel(String pkg) {
        switch(pkg) {
            case WX: return "微信";
            case ALI: return "支付宝";
            case BANK: return "招商银行";
            default: return null;
        }
    }

    /** 按来源限定系统交易标题，过滤普通会话。 */
    static boolean title(String pkg,String s) {
        return WX.equals(pkg) ? s.matches("微信支付|微信收款助手") :
            ALI.equals(pkg) ? s.matches("支付宝|支付宝支付|支付成功|收款到账") :
            BANK.equals(pkg) && s.matches("招商银行|账户变动通知|动账通知");
    }

    /** 从白名单通知返回固定顺序字段，敏感或无法识别时丢弃。 */
    static String[] parse(String pkg,String title,String body,long posted) {
        if(!title(pkg,title) || body.length()>180 || SECRET.matcher(body).find()) return null;
        Matcher m=TRADE.matcher(body.trim());
        if(!m.matches() || Double.parseDouble(m.group(3))<=0) return null;
        String op=m.group(2);
        String kind=op.startsWith("退款")?"退款":op.startsWith("转")?op:
            op.matches("收款到账|收款|收入|入账")?"收入":"支出";
        String merchant=m.group(1)!=null?m.group(1):m.group(4);
        String time=Instant.ofEpochMilli(posted).atZone(ZoneId.systemDefault()).format(DateTimeFormatter.ISO_LOCAL_DATE_TIME);
        return new String[]{time,channel(pkg),kind,m.group(3),merchant==null?"未知":merchant.trim(),m.group(5)==null?"":m.group(5)};
    }
}
