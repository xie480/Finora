package local.finora;

import android.app.Activity;
import android.os.Bundle;
import android.widget.*;
import android.content.*;
import android.content.res.ColorStateList;
import android.graphics.Typeface;
import android.view.*;
import android.provider.Settings;
import java.util.Date;

/** 配对和同步状态页，不显示交易内容。 */
public class Main extends Activity implements SharedPreferences.OnSharedPreferenceChangeListener {
    static final int TEAL=0xff104846;
    LinearLayout body;
    EditText host,secret;
    TextView count,status;
    Button send, foreground;
    SharedPreferences prefs;

    /** 用密度无关尺寸计算实际像素。 */
    int dp(int size) {
        return Math.round(size*getResources().getDisplayMetrics().density);
    }

    /** 创建可随系统字号缩放的说明文字。 */
    TextView label(String text,int size) {
        TextView v=new TextView(this);
        v.setText(text);
        v.setTextSize(size);
        v.setTextColor(TEAL);
        v.setPadding(0,dp(10),0,dp(8));
        body.addView(v);
        return v;
    }

    /** 创建单行输入，禁止配对码进入系统保存状态。 */
    EditText field(String hint,int type) {
        EditText v=new EditText(this);
        v.setHint(hint);
        v.setInputType(type);
        v.setSingleLine(true);
        v.setSaveEnabled(false);
        v.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO_EXCLUDE_DESCENDANTS);
        v.setMinHeight(dp(52));
        body.addView(v);
        return v;
    }

    /** 构建可滚动原生表单，只有用户点击才打开授权设置。 */
    @Override public void onCreate(Bundle saved) {
        super.onCreate(saved);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        prefs=getSharedPreferences(Relay.ALIAS,0);
        ScrollView scroll=new ScrollView(this);
        scroll.setBackgroundColor(0xfffbf9ef);
        body=new LinearLayout(this);
        body.setOrientation(LinearLayout.VERTICAL);
        body.setPadding(dp(26),dp(48),dp(26),dp(48));
        scroll.addView(body);
        setContentView(scroll);
        label("Finora",38).setTypeface(Typeface.SERIF);
        label("陪你把日常收支悄悄记下来",15);
        count=label("",32);
        status=label("",16);
        status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        label("局域网或跨网配对",17);
        host=field("电脑私网 IPv4 或 HTTPS 中继地址",android.text.InputType.TYPE_CLASS_TEXT|android.text.InputType.TYPE_TEXT_VARIATION_URI);
        secret=field("首次输入电脑显示的配对码",android.text.InputType.TYPE_CLASS_TEXT|android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD);
        send=new Button(this);
        send.setBackgroundTintList(ColorStateList.valueOf(TEAL));
        send.setTextColor(0xffffffff);
        send.setMinHeight(dp(56));
        body.addView(send);
        send.setOnClickListener(v->connect());
        send.setOnLongClickListener(v->{
            if(!prefs.contains(Relay.CONFIG)) return false;
            new android.app.AlertDialog.Builder(this)
                .setMessage("断开本机并保留未传记录？请同时在电脑撤销配对以删除中继密文。")
                .setNegativeButton("取消",null)
                .setPositiveButton("断开",(dialog,which)->Relay.NET.execute(()->{
                    prefs.edit().remove(Relay.CONFIG).remove("last").remove("state").apply();
                })).show();
            return true;
        });
        label("跨网优先直连，中继只暂存密文。长按同步可断开本机。再次同步时两项留空。重新配对会把未传记录发送给新电脑。",14);
        Button grant=new Button(this);
        grant.setText("管理通知访问权限");
        grant.setOnClickListener(v->startActivity(new Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS)));
        body.addView(grant);
        foreground=new Button(this);
        foreground.setOnClickListener(v->toggleForeground());
        body.addView(foreground);
        label("常驻通知仅显示监听状态，不展示交易内容；可随时关闭。",14);
        label("系统通知权限涵盖其他通知。Finora 仅处理受支持的微信、支付宝、招商银行和工商银行交易模板，不会读取短信历史；配对后自动补传。撤销通知监听权限可停止采集。",15);
    }

    /** 前台期间订阅状态变化。 */
    @Override public void onResume() {
        super.onResume();
        prefs.registerOnSharedPreferenceChangeListener(this);
        CaptureRecovery.restore(this);
        ForegroundCapture.startIfEnabled(this);
        Relay.STORE.execute(()->Upload.wake(getApplicationContext()));
        onSharedPreferenceChanged(prefs,"");
    }

    /** 离开页面后停止界面刷新。 */
    @Override public void onPause() {
        prefs.unregisterOnSharedPreferenceChangeListener(this);
        super.onPause();
    }

    /** 更新积压、权限和上次成功时间，不暴露商户。 */
    @Override public void onSharedPreferenceChanged(SharedPreferences p,String key) {
        int n=0;
        for(String k:p.getAll().keySet()) if(k.startsWith(Relay.PREFIX)) n++;
        count.setText("等着同步的账单  "+n+" 笔");
        long last=p.getLong("last",0);
        status.setText((Upload.allowed(this)?(Capture.connected?"小账本值班中 · 监听已连接":"暂时没连上，正在恢复监听"):"还未开启通知监听")+" · "+p.getString("state","尚未配对")+"\n最近回执  "+(last==0?"暂无":new Date(last))+"\n"+p.getString("error",""));
        foreground.setText(ForegroundCapture.enabled(this)
            ?(ForegroundCapture.running?"关闭常驻通知 · 运行中":"关闭常驻通知 · 等待恢复")
            :"开启常驻通知");
        send.setText(p.contains(Relay.CONFIG)?"同步或重新配对":"配对并同步");
    }

    /** 用户主动启用或关闭常驻通知。 */
    void toggleForeground() {
        if(ForegroundCapture.enabled(this)) {
            ForegroundCapture.setEnabled(this,false);
            onSharedPreferenceChanged(prefs,"");
            return;
        }
        if(!Upload.allowed(this)) {
            Toast.makeText(this,"请先允许通知监听权限",Toast.LENGTH_LONG).show();
            return;
        }
        if(android.os.Build.VERSION.SDK_INT>=33 &&
            checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS)!=android.content.pm.PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{android.Manifest.permission.POST_NOTIFICATIONS},75);
            return;
        }
        enableForeground();
    }

    private void enableForeground() {
        if(!Upload.allowed(this) || !ForegroundCapture.visibleNotificationAllowed(this)) {
            Toast.makeText(this,"请允许 Finora 显示监听状态通知",Toast.LENGTH_LONG).show();
            return;
        }
        ForegroundCapture.setEnabled(this,true);
        onSharedPreferenceChanged(prefs,"");
    }

    @Override public void onRequestPermissionsResult(int request,String[] permissions,int[] results) {
        super.onRequestPermissionsResult(request,permissions,results);
        if(request==75 && results.length>0 && results[0]==android.content.pm.PackageManager.PERMISSION_GRANTED) enableForeground();
    }

    /** 校验配对参数并异步发送，失败时保留所有未确认记录。 */
    void connect() {
        String ip=host.getText().toString().trim();
        String code=secret.getText().toString().trim();
        if(ip.isEmpty()!=code.isEmpty() || code.isEmpty()&&!prefs.contains(Relay.CONFIG)) {
            status.setText("请同时填写电脑地址和配对码");
            return;
        }
        send.setEnabled(false);
        status.setText("正在连接电脑…");
        secret.setText("");
        host.setText("");
        Relay.NET.execute(()->{
            try {
                if(new Relay(this).sync(ip,code) && Upload.allowed(this)) Capture.schedule(this);
            } catch(Exception error) {
                prefs.edit().putString("state","同步失败，请核对地址、配对码和接收端").apply();
                if(prefs.contains(Relay.CONFIG) && Upload.allowed(this)) Capture.schedule(this);
            } finally {
                runOnUiThread(()->{
                    send.setEnabled(true);
                    onSharedPreferenceChanged(prefs,"");
                });
            }
        });
    }
}
