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
    static final ScheduledExecutorService NET=Executors.newSingleThreadScheduledExecutor();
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
        if(!prefs.edit().putString(name,seal(name,value)).commit()) throw new java.io.IOException();
    }

    private String seal(String name,String value) throws Exception {
        Cipher c=Cipher.getInstance("AES/GCM/NoPadding");
        c.init(Cipher.ENCRYPT_MODE,key);
        c.updateAAD(name.getBytes(UTF_8));
        return Base64.encodeToString(c.getIV(),Base64.NO_WRAP)+"."+Base64.encodeToString(c.doFinal(value.getBytes(UTF_8)),Base64.NO_WRAP);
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
    private static final String SEEN="seen-";

    void enqueue(String[] values) throws Exception { enqueue(values,UUID.randomUUID().toString()); }

    /** Keep only a bounded-lived opaque receipt; write it atomically with the encrypted event. */
    void enqueue(String[] values,String id) throws Exception {
        String receipt=SEEN+id;
        if(prefs.contains(receipt)) return;
        JSONObject obj=new JSONObject().put("id",id);
        String[] fields={"time","channel","kind","amount","merchant","account"};
        for(int i=0;i<fields.length;i++) obj.put(fields[i],values[i]);
        String name=PREFIX+id;
        String encoded=seal(name,obj.toString());
        if(!prefs.edit().putString(name,encoded).putLong(receipt,System.currentTimeMillis()).commit())
            throw new java.io.IOException();
    }

    static void pruneSeen(Context ctx) {
        SharedPreferences p=ctx.getSharedPreferences(ALIAS,Context.MODE_PRIVATE);
        SharedPreferences.Editor edit=p.edit();
        long cutoff=System.currentTimeMillis()-CapturePolicy.KEEP;
        for(Map.Entry<String,?> item:p.getAll().entrySet()) {
            String name=item.getKey();
            if(name.startsWith(SEEN) && item.getValue() instanceof Long &&
                (Long)item.getValue()<cutoff && !p.contains(PREFIX+name.substring(SEEN.length())))
                edit.remove(name);
        }
        edit.commit();
    }

    /** 每次快照只遍历一次，电脑离线时后续事件仍能上送。返回是否仍待确认。 */
    boolean transmit(JSONObject cfg) throws Exception {
        List<String> names=new ArrayList<>();
        for(String name:prefs.getAll().keySet()) if(name.startsWith(PREFIX)) names.add(name);
        boolean pending=false;
        boolean lan=true;
        for(int start=0;start<names.size();start+=BATCH) {
            int end=Math.min(names.size(),start+BATCH);
            JSONArray batch=new JSONArray();
            for(int i=start;i<end;i++) batch.put(new JSONObject(get(names.get(i))));
            lan=lan && Cloud.direct(cfg,batch);
            for(int i=start;i<end;i++) {
                if(lan || Cloud.push(cfg,batch.getJSONObject(i-start))) {
                    if(!prefs.edit().remove(names.get(i)).putLong("last",System.currentTimeMillis()).commit())
                        throw new java.io.IOException();
                } else {
                    pending=true;
                }
            }
        }
        String state=pending?"密文已暂存，等待电脑确认":names.isEmpty()?"已配对，无待传记录":"已收到电脑回执";
        prefs.edit().putString("state",state).apply();
        return pending;
    }

    /** 先验证新电脑持有密钥，再切换目的地，按回执逐批删除。 */
    boolean sync(String host,String code) throws Exception {
        if(!code.isEmpty()) {
            // 新配对失败时暂停自动发送，避免旧目标继续收到积压。
            if(!prefs.edit().remove(CONFIG).remove("last").commit()) throw new java.io.IOException();
            if(host.startsWith("https://")) {
                put(CONFIG,Cloud.claim(host,code).toString());
            } else {
                Wire.send(host,code,"[]");
                put(CONFIG,host+" "+code);
            }
        }
        if(!prefs.contains(CONFIG)) throw new java.io.IOException();
        String saved=get(CONFIG);
        if(saved.startsWith("{")) return transmit(new JSONObject(saved));
        String[] cfg=saved.split(" ");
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
            if(batch.length()<BATCH) return false;
        }
    }
}
