package local.finora;

import android.app.Notification;
import android.content.*;
import android.net.*;
import android.service.notification.*;

/** Only authorized current transaction notifications enter the encrypted queue. */
public class Capture extends NotificationListenerService {
    private ConnectivityManager.NetworkCallback network;
    static volatile boolean connected;
    private static final String EPOCH="capture-epoch-v2";

    /** Set once, so upgrading cannot re-import legacy notifications with old random IDs. */
    static long epoch(Context ctx) {
        android.content.SharedPreferences p=ctx.getSharedPreferences(Relay.ALIAS,0);
        if(!p.contains(EPOCH)) p.edit().putLong(EPOCH,System.currentTimeMillis()).commit();
        return p.getLong(EPOCH,System.currentTimeMillis());
    }

    @Override public void onListenerConnected() {
        super.onListenerConnected();
        connected=true;
        CaptureRecovery.listenerConnected();
        getSharedPreferences(Relay.ALIAS,0).edit().putLong("listener-change",System.currentTimeMillis()).apply();
        CaptureRecovery.ensure(this);
        long since=epoch(this);
        if(network==null) {
            network=new ConnectivityManager.NetworkCallback() {
                @Override public void onAvailable(Network available) {
                    Relay.STORE.execute(()->Upload.wake(getApplicationContext()));
                }
            };
            getSystemService(ConnectivityManager.class).registerDefaultNetworkCallback(network);
        }
        if(Upload.allowed(this)) {
            try {
                StatusBarNotification[] events=getActiveNotifications();
                if(events!=null) for(StatusBarNotification event:events) {
                    if(CapturePolicy.backfill(event.getPackageName(),event.getPostTime(),
                            System.currentTimeMillis(),since)) capture(event);
                }
            } catch(RuntimeException unavailable) {
                getSharedPreferences(Relay.ALIAS,0).edit().putString("error","当前通知暂不可读取").apply();
            }
        }
        Relay.STORE.execute(()->Upload.wake(getApplicationContext()));
    }

    private void detach() {
        connected=false;
        getSharedPreferences(Relay.ALIAS,0).edit().putLong("listener-change",System.currentTimeMillis()).apply();
        if(network==null) return;
        getSystemService(ConnectivityManager.class).unregisterNetworkCallback(network);
        network=null;
    }

    @Override public void onListenerDisconnected() {
        detach();
        super.onListenerDisconnected();
        CaptureRecovery.restore(this);
    }

    @Override public void onDestroy() {
        detach();
        super.onDestroy();
    }

    @Override public void onNotificationPosted(StatusBarNotification event) {
        capture(event);
    }

    /** Check the trusted package and sender before touching the notification body. */
    private void capture(StatusBarNotification event) {
        if(!Upload.allowed(this)) return;
        String pkg=event.getPackageName();
        if(Parser.channel(pkg)==null) return;
        Notification n=event.getNotification();
        if((n.flags&Notification.FLAG_GROUP_SUMMARY)!=0 || n.extras==null) return;
        String title=String.valueOf(n.extras.getCharSequence(Notification.EXTRA_TITLE));
        if(!Parser.title(pkg,title)) return;
        String[] fields=Parser.parse(pkg,title,String.valueOf(n.extras.getCharSequence(Notification.EXTRA_TEXT)),event.getPostTime());
        if(fields==null) return;
        String id=CapturePolicy.identity(pkg,event.getKey(),fields);
        Context ctx=getApplicationContext();
        Relay.STORE.execute(()->{
            if(!Upload.allowed(ctx)) return;
            try {
                new Relay(ctx).enqueue(fields,id);
            } catch(Exception error) {
                ctx.getSharedPreferences(Relay.ALIAS,0).edit().putString("error","通知未能保存，请人工核对").apply();
                return;
            }
            schedule(ctx);
        });
    }

    static void schedule(Context ctx) {
        Upload.wake(ctx);
    }
}
