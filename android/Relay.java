package local.finora;

import android.content.*;
import android.security.keystore.*;
import android.util.Base64;
import java.security.KeyStore;
import java.util.*;
import java.util.concurrent.*;
import javax.crypto.*;
import javax.crypto.spec.GCMParameterSpec;
import org.json.*;
import static java.nio.charset.StandardCharsets.UTF_8;

/** 私有队列模块在单线程中持久化已筛选字段，密钥由系统保管。 */
final class Relay {
    static final String ALIAS="finora-v1", CONFIG="device", PREFIX="event-";
    static final ExecutorService STORE=Executors.newSingleThreadExecutor();
    static final ExecutorService NET=Executors.newSingleThreadExecutor();
    static final int BATCH=32;
    final SharedPreferences prefs;
    final SecretKey key;

    /** 打开本应用独占存储，系统密钥不可用时终止操作。 */
    Relay(Context ctx) throws Exception {
        prefs=ctx.getSharedPreferences(ALIAS,Context.MODE_PRIVATE);
        key=loadKey();
    }

    /** 首次采集与手工配对可能并发，避免重复创建密钥覆盖旧记录。 */
    private static synchronized SecretKey loadKey() throws Exception {
        KeyStore keys=KeyStore.getInstance("AndroidKeyStore");
        keys.load(null);
        if(!keys.containsAlias(ALIAS)) {
            KeyGenerator gen=KeyGenerator.getInstance("AES","AndroidKeyStore");
            gen.init(new KeyGenParameterSpec.Builder(ALIAS,KeyProperties.PURPOSE_ENCRYPT|KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes("GCM").setEncryptionPaddings("NoPadding").build());
            gen.generateKey();
        }
        return (SecretKey)keys.getKey(ALIAS,null);
    }

    /** 用记录名绑定密文，提交失败保留错误状态。 */
    void put(String name,String value) throws Exception {
        Cipher c=Cipher.getInstance("AES/GCM/NoPadding");
        c.init(Cipher.ENCRYPT_MODE,key);
        c.updateAAD(name.getBytes(UTF_8));
        String encoded=Base64.encodeToString(c.getIV(),Base64.NO_WRAP)+"."+Base64.encodeToString(c.doFinal(value.getBytes(UTF_8)),Base64.NO_WRAP);
        if(!prefs.edit().putString(name,encoded).commit()) throw new java.io.IOException();
    }

    /** 读取并认证单个字段，不输出原始密文或异常内容。 */
    String get(String name) throws Exception {
        String s=prefs.getString(name,null);
        int i=s.indexOf('.');
        Cipher c=Cipher.getInstance("AES/GCM/NoPadding");
        c.init(Cipher.DECRYPT_MODE,key,new GCMParameterSpec(128,Base64.decode(s.substring(0,i),0)));
        c.updateAAD(name.getBytes(UTF_8));
        return new String(c.doFinal(Base64.decode(s.substring(i+1),0)),UTF_8);
    }

    /** 按结构字段生成随机事件号，重试沿用相同编号。 */
    void enqueue(String[] values) throws Exception {
        String id=UUID.randomUUID().toString();
        JSONObject obj=new JSONObject().put("id",id);
        String[] fields={"time","channel","kind","amount","merchant","account"};
        for(int i=0;i<fields.length;i++) obj.put(fields[i],values[i]);
        put(PREFIX+id,obj.toString());
    }

    /** 先验证新电脑持有密钥，再切换目的地，按回执逐批删除。 */
    void sync(String host,String code) throws Exception {
        if(!code.isEmpty()) {
            // 新配对失败时暂停自动发送，避免旧目标继续收到积压。
            if(!prefs.edit().remove(CONFIG).remove("last").commit()) throw new java.io.IOException();
            Wire.send(host,code,"[]");
            put(CONFIG,host+" "+code);
        }
        if(!prefs.contains(CONFIG)) throw new java.io.IOException();
        String[] cfg=get(CONFIG).split(" ");
        while(true) {
            JSONArray batch=new JSONArray();
            SharedPreferences.Editor edit=prefs.edit();
            for(String name:prefs.getAll().keySet()) {
                if(!name.startsWith(PREFIX)) continue;
                batch.put(new JSONObject(get(name)));
                edit.remove(name);
                if(batch.length()==BATCH) break;
            }
            Wire.send(cfg[0],cfg[1],batch.toString());
            if(!edit.putLong("last",System.currentTimeMillis()).putString("state","已收到电脑回执").commit())
                throw new java.io.IOException();
            if(batch.length()<BATCH) return;
        }
    }
}
