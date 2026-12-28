package local.finora;

import android.app.job.*;
import android.content.*;
import android.os.SystemClock;
import android.service.notification.NotificationListenerService;

/** Android owns the listener lifecycle. Recover via documented rebind and a persisted low-frequency job. */
public final class CaptureRecovery extends JobService {
    static final int WATCH=74;
    private static long lastRequest=-60_000;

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

    static synchronized void restore(Context c) {
        if(!Upload.allowed(c)) return;
        Capture.epoch(c);
        ensure(c);
        long now=SystemClock.elapsedRealtime();
        if(!Capture.connected && now-lastRequest>=30_000) {
            lastRequest=now;
            try {
                NotificationListenerService.requestRebind(new ComponentName(c,Capture.class));
            } catch(RuntimeException unavailable) {
                c.getSharedPreferences(Relay.ALIAS,0).edit().putString("error","监听暂未恢复，请检查系统后台权限").apply();
            }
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
