package local.finora;

import android.app.Notification;
import android.service.notification.*;
import android.content.*;
import android.net.*;

/** 仅在用户授予通知访问后处理新通知，不遍历历史。 */
public class Capture extends NotificationListenerService {
    private ConnectivityManager.NetworkCallback network;

    /** 监听器恢复时核对积压，并仅在连接期间关注默认网络切换。 */
    @Override public void onListenerConnected() {
        super.onListenerConnected();
        if(network!=null) return;
        network=new ConnectivityManager.NetworkCallback() {
            /** 新默认网络可用时通知调度器，联网条件仍由系统检查。 */
            @Override public void onAvailable(Network available) {
                Relay.STORE.execute(()->Upload.wake(getApplicationContext()));
            }
        };
        getSystemService(ConnectivityManager.class).registerDefaultNetworkCallback(network);
        Relay.STORE.execute(()->Upload.wake(getApplicationContext()));
    }

    /** 解绑后停止网络监听。 */
    private void detach() {
        if(network==null) return;
        getSystemService(ConnectivityManager.class).unregisterNetworkCallback(network);
        network=null;
    }

    /** 系统断开通知监听时释放回调。 */
    @Override public void onListenerDisconnected() {
        detach();
        super.onListenerDisconnected();
    }

    /** 服务销毁时不保留对旧实例的引用。 */
    @Override public void onDestroy() {
        detach();
        super.onDestroy();
    }

    /** 先过滤包名、标题和摘要，再提取交易，原文不跨线程。 */
    @Override public void onNotificationPosted(StatusBarNotification event) {
        String pkg=event.getPackageName();
        if(Parser.channel(pkg)==null) return;
        Notification n=event.getNotification();
        if((n.flags&Notification.FLAG_GROUP_SUMMARY)!=0 || n.extras==null) return;
        String title=String.valueOf(n.extras.getCharSequence(Notification.EXTRA_TITLE));
        if(!Parser.title(pkg,title)) return;
        String[] fields=Parser.parse(pkg,title,String.valueOf(n.extras.getCharSequence(Notification.EXTRA_TEXT)),event.getPostTime());
        if(fields==null) return;
        Relay.STORE.execute(()->{
            try {
                Relay relay=new Relay(this);
                relay.enqueue(fields);
            } catch(Exception error) {
                getSharedPreferences(Relay.ALIAS,0).edit().putString("error","有通知未能保存，请人工对账").apply();
                return;
            }
            schedule(this);
        });
    }

    /** 有积压时申请一次联网任务，由系统处理离线退避。 */
    static void schedule(Context ctx) {
        Upload.wake(ctx);
    }
}
