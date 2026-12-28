package local.finora;

import android.app.*;
import android.content.*;
import android.content.pm.ServiceInfo;
import android.os.*;

/** User-enabled foreground service; does not acquire wakelocks or read notification contents. */
public final class ForegroundCapture extends Service {
    static final String ENABLED = "capture-foreground-enabled";
    static final String ACTIVE = "capture-foreground-active";
    private static final String CHANNEL = "finora-listener";
    private static final String STOP = "local.finora.STOP_FOREGROUND_CAPTURE";
    private static final int NOTICE = 75;
    private static final long CHECK_MS = 30_000L;
    private final Handler handler = new Handler(Looper.getMainLooper());
    static volatile boolean running;
    private Boolean lastConnected;

    static boolean enabled(Context c) {
        return c.getSharedPreferences(Relay.ALIAS,0).getBoolean(ENABLED,false);
    }

    static boolean visibleNotificationAllowed(Context c) {
        NotificationManager nm=c.getSystemService(NotificationManager.class);
        NotificationChannel channel=nm.getNotificationChannel(CHANNEL);
        return nm.areNotificationsEnabled() &&
            (channel==null || channel.getImportance()!=NotificationManager.IMPORTANCE_NONE);
    }

    static boolean eligible(Context c) {
        return enabled(c) && Upload.allowed(c) && visibleNotificationAllowed(c);
    }

    /** Start only from a visible activity or an eligible system boot/update broadcast. */
    static void startIfEnabled(Context c) {
        if(!eligible(c) || running) return;
        try {
            c.startForegroundService(new Intent(c,ForegroundCapture.class));
        } catch(RuntimeException restricted) {
            c.getSharedPreferences(Relay.ALIAS,0).edit()
                .putBoolean(ACTIVE,false).apply();
        }
    }

    static void setEnabled(Context c,boolean enabled) {
        c.getSharedPreferences(Relay.ALIAS,0).edit().putBoolean(ENABLED,enabled).commit();
        if(enabled) startIfEnabled(c);
        else c.stopService(new Intent(c,ForegroundCapture.class));
    }

    private Notification notice() {
        Intent open=new Intent(this,Main.class);
        PendingIntent openApp=PendingIntent.getActivity(this,NOTICE,open,
            PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT);
        Intent stop=new Intent(this,ForegroundCapture.class).setAction(STOP);
        PendingIntent stopAction=PendingIntent.getService(this,NOTICE+1,stop,
            PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT);
        return new Notification.Builder(this,CHANNEL)
            .setSmallIcon(getResources().getIdentifier("finora_status","drawable",getPackageName()))
            .setContentTitle("Finora · 小账本值班中")
            .setContentText(Capture.connected?"正在帮你留意新的交易通知～":"暂时没有连上，正在恢复监听。")
            .setContentIntent(openApp)
            .setOngoing(true).setOnlyAlertOnce(true).setShowWhen(false)
            .setVisibility(Notification.VISIBILITY_SECRET)
            .addAction(new Notification.Action.Builder(null,"关闭常驻",stopAction).build())
            .build();
    }

    private final Runnable check=new Runnable() {
        @Override public void run() {
            if(!eligible(ForegroundCapture.this)) { stopSelf(); return; }
            CaptureRecovery.restore(ForegroundCapture.this);
            boolean connected=Capture.connected;
            if(lastConnected==null || lastConnected!=connected) {
                getSystemService(NotificationManager.class).notify(NOTICE,notice());
                lastConnected=connected;
            }
            handler.postDelayed(this,CHECK_MS);
        }
    };

    @Override public int onStartCommand(Intent intent,int flags,int startId) {
        if(intent!=null && STOP.equals(intent.getAction())) {
            setEnabled(this,false);
            stopSelf(startId);
            return START_NOT_STICKY;
        }
        if(!eligible(this)) {
            stopSelf(startId);
            return START_NOT_STICKY;
        }
        NotificationChannel channel=new NotificationChannel(CHANNEL,"Finora 小账本",
            NotificationManager.IMPORTANCE_LOW);
        channel.setDescription("仅显示监听状态，不包含交易信息。");
        channel.setShowBadge(false);
        getSystemService(NotificationManager.class).createNotificationChannel(channel);
        try {
            if(Build.VERSION.SDK_INT>=34) {
                startForeground(NOTICE,notice(),ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
            } else startForeground(NOTICE,notice());
        } catch(RuntimeException restricted) {
            stopSelf(startId);
            return START_NOT_STICKY;
        }
        running=true;
        getSharedPreferences(Relay.ALIAS,0).edit().putBoolean(ACTIVE,true).apply();
        handler.removeCallbacks(check);
        handler.post(check);
        return START_STICKY;
    }

    @Override public IBinder onBind(Intent intent) { return null; }

    @Override public void onDestroy() {
        handler.removeCallbacks(check);
        running=false;
        getSharedPreferences(Relay.ALIAS,0).edit().putBoolean(ACTIVE,false).apply();
        stopForeground(STOP_FOREGROUND_REMOVE);
        super.onDestroy();
    }
}
