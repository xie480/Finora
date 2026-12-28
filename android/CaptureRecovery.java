package local.finora;

import android.app.job.*;
import android.content.*;
import android.os.SystemClock;
import android.service.notification.NotificationListenerService;

/** Android owns the listener lifecycle. Recover via documented rebind and a persisted low-frequency job. */
public final class CaptureRecovery extends JobService {
    static final int WATCH=74;
    private static final String TAG="FinoraCapture";
    private static final ListenerRecoveryPolicy POLICY=new ListenerRecoveryPolicy();

    static void ensure(Context c) {
        JobScheduler jobs=c.getSystemService(JobScheduler.class);
        if(!Upload.allowed(c)) {
            jobs.cancel(WATCH);
            return;
        }
        if(jobs.getPendingJob(WATCH)==null) {
            JobInfo j=new JobInfo.Builder(WATCH,new ComponentName(c,CaptureRecovery.class))
                .setPeriodic(15*60*1000L).setPersisted(true).build();
            if(jobs.schedule(j)!=JobScheduler.RESULT_SUCCESS)
                c.getSharedPreferences(Relay.ALIAS,0).edit().putString("error","系统未安排监听恢复检查").apply();
        }
    }

    static synchronized void listenerConnected() {
        POLICY.connected();
        android.util.Log.i(TAG,"listener connected");
    }

    static synchronized void restore(Context c) {
        boolean authorized=Upload.allowed(c);
        if(authorized) {
            Capture.epoch(c);
            ensure(c);
        }
        boolean unlocked=c.getSystemService(android.os.UserManager.class).isUserUnlocked();
        ListenerRecoveryPolicy.Action action=POLICY.next(SystemClock.elapsedRealtime(),
            authorized,Capture.connected,unlocked,
            android.os.Build.VERSION.SDK_INT>=34 && ForegroundCapture.running);
        if(action==ListenerRecoveryPolicy.Action.NONE) return;
        // All entry points run on the app main thread. Re-check the actual callback
        // and authorization immediately before any reset.
        if(Capture.connected || !Upload.allowed(c)) return;
        ComponentName own=new ComponentName(c,Capture.class);
        try {
            if(action==ListenerRecoveryPolicy.Action.RESET) {
                android.util.Log.i(TAG,"authorized listener stale; reset own binding");
                try {
                    NotificationListenerService.requestUnbind(own);
                } finally {
                    // This is not a user permission toggle. Never rebind after revocation.
                    if(Upload.allowed(c)) NotificationListenerService.requestRebind(own);
                }
            } else {
                android.util.Log.i(TAG,"request listener rebind");
                NotificationListenerService.requestRebind(own);
            }
        } catch(RuntimeException unavailable) {
            android.util.Log.w(TAG,"listener recovery request unavailable",unavailable);
        }
    }

    @Override public boolean onStartJob(JobParameters params) {
        if(!Upload.allowed(this)) {
            getSystemService(JobScheduler.class).cancel(WATCH);
            return false;
        }
        restore(this);
        Relay.STORE.execute(()->{
            try {
                Relay.pruneSeen(getApplicationContext());
                Upload.wake(getApplicationContext());
            } finally {
                jobFinished(params,false);
            }
        });
        return true;
    }
    @Override public boolean onStopJob(JobParameters params) {
        return Upload.allowed(this);
    }
}
