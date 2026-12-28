package local.finora;

import java.io.*;
import java.net.*;
import java.util.*;
import javax.crypto.Cipher;
import javax.crypto.spec.*;
import javax.net.ssl.HttpsURLConnection;
import org.json.*;
import static java.nio.charset.StandardCharsets.UTF_8;

/** HTTPS 中继客户端。密钥信封、账目和回执在端点加解密。 */
final class Cloud {
    private static final int TIMEOUT=12000;
    private static final Base64.Decoder DEC=Base64.getUrlDecoder();
    private static final Base64.Encoder ENC=Base64.getUrlEncoder().withoutPadding();

    /** 转为跨平台一致的小写十六进制。 */
    private static String hex(byte[] value) {
        StringBuilder out=new StringBuilder();
        for(byte b:value) out.append(String.format(Locale.ROOT,"%02x",b & 255));
        return out.toString();
    }

    /** 解析已认证信封内的 AES 密钥。 */
    private static byte[] key(JSONObject cfg) throws JSONException {
        String s=cfg.getString("key");
        byte[] value=new byte[32];
        for(int i=0;i<value.length;i++) value[i]=(byte)Integer.parseInt(s.substring(2*i,2*i+2),16);
        return value;
    }

    /** 校验服务来源，拒绝非 HTTPS 路径及内嵌用户凭据。 */
    static String origin(String input) throws Exception {
        URI u=new URI(input);
        if(!"https".equals(u.getScheme()) || u.getHost()==null || u.getUserInfo()!=null ||
            u.getQuery()!=null || u.getFragment()!=null || !u.getRawPath().matches("/?")) throw new IOException();
        return "https://"+u.getRawAuthority().toLowerCase(Locale.ROOT);
    }

    /** 使用平台证书验证发送一次请求，禁止重定向泄漏凭据。 */
    private static JSONObject post(String url,String path,String token,JSONObject input) throws Exception {
        HttpsURLConnection c=(HttpsURLConnection)URI.create(origin(url)+"/"+path).toURL().openConnection();
        try {
            c.setConnectTimeout(TIMEOUT);
            c.setReadTimeout(TIMEOUT);
            c.setInstanceFollowRedirects(false);
            c.setRequestMethod("POST");
            c.setRequestProperty("Connection","close");
            c.setRequestProperty("Authorization","Bearer "+token);
            c.setRequestProperty("Content-Type","application/json");
            c.setDoOutput(true);
            byte[] data=input.toString().getBytes(UTF_8);
            c.setFixedLengthStreamingMode(data.length);
            try(OutputStream stream=c.getOutputStream()) {
                stream.write(data);
            }
            if(c.getResponseCode()!=200) throw new IOException("中继拒绝请求");
            try(InputStream in=c.getInputStream()) {
                ByteArrayOutputStream buffer=new ByteArrayOutputStream();
                byte[] block=new byte[1024];
                int size;
                while((size=in.read(block))!=-1) {
                    if(buffer.size()+size>20000) throw new IOException();
                    buffer.write(block,0,size);
                }
                return new JSONObject(buffer.toString("UTF-8"));
            }
        } finally {
            c.disconnect();
        }
    }

    /** 解封带设备和用途关联数据的 GCM 密文，认证失败不继续。 */
    static String open(byte[] key,String aad,String box) throws Exception {
        byte[] frame=DEC.decode(box);
        Cipher cipher=Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.DECRYPT_MODE,new SecretKeySpec(key,"AES"),new GCMParameterSpec(128,frame,0,12));
        cipher.updateAAD(aad.getBytes(UTF_8));
        return new String(cipher.doFinal(frame,12,frame.length-12),UTF_8);
    }

    /** 领取一次性信封。码的后半段只在手机本地用于认证解密。 */
    static JSONObject claim(String input,String code) throws Exception {
        String url=origin(input);
        byte[] raw=DEC.decode(code);
        if(raw.length!=32 || !ENC.encodeToString(raw).equals(code)) throw new IOException();
        String ticket=hex(Arrays.copyOf(raw,16));
        String box=post(url,"claim",ticket,new JSONObject()).getString("box");
        String data=open(Arrays.copyOfRange(raw,16,32),"pair:"+url+":"+ticket,box);
        return new JSONObject(data).put("url",url);
    }

    /** 按稳定事件号幂等投递，仅电脑提交后产生的有效回执允许出队。 */
    static boolean push(JSONObject cfg,JSONObject event) throws Exception {
        String mid=event.getString("id").replace("-","");
        String tag=cfg.getString("id")+":"+mid;
        byte[] secret=key(cfg);
        Cipher cipher=Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.ENCRYPT_MODE,new SecretKeySpec(secret,"AES"));
        cipher.updateAAD(("event:"+tag).getBytes(UTF_8));
        ByteArrayOutputStream frame=new ByteArrayOutputStream();
        frame.write(cipher.getIV());
        frame.write(cipher.doFinal(event.toString().getBytes(UTF_8)));
        JSONObject payload=new JSONObject().put("mid",mid).put("box",ENC.encodeToString(frame.toByteArray()));
        JSONObject result=post(cfg.getString("url"),"push",cfg.getString("token"),payload);
        if(!result.has("receipt")) throw new IOException();
        if(result.isNull("receipt")) return false;
        return "OK".equals(open(secret,"ack:"+tag,result.getString("receipt")));
    }

    /** 只在本机存在匹配的 IPv4 子网时尝试直连，避免移动网络反复等待超时。 */
    static boolean nearby(InetAddress target) throws SocketException {
        int dest=java.nio.ByteBuffer.wrap(target.getAddress()).getInt();
        for(NetworkInterface iface:Collections.list(NetworkInterface.getNetworkInterfaces())) {
            if(!iface.isUp()) continue;
            for(InterfaceAddress entry:iface.getInterfaceAddresses()) {
                if(!(entry.getAddress() instanceof Inet4Address)) continue;
                int bits=entry.getNetworkPrefixLength();
                if(bits<1 || bits>32) continue;
                int src=java.nio.ByteBuffer.wrap(entry.getAddress().getAddress()).getInt();
                if(((src^dest) & (-1 << (32-bits)))==0) return true;
            }
        }
        return false;
    }

    /** 已配置局域网地址时先尝试直连，不向非私网建立明文套接字。 */
    static boolean direct(JSONObject cfg,JSONArray batch) throws Exception {
        if(cfg.getString("host").isEmpty()) return false;
        try {
            if(!nearby(Wire.address(cfg.getString("host")))) return false;
            Wire.send(cfg.getString("host"),cfg.getString("lan"),batch.toString());
            return true;
        } catch(IOException unavailable) {
            return false;
        }
    }
}
