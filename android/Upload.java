package local.finora;

import android.app.job.*;
import android.content.*;
import android.app.NotificationManager;
import android.os.PersistableBundle;
import java.util.concurrent.TimeUnit;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import java.util.concurrent.ConcurrentHashMap;

/** 后台补传入口。区分未取回执和网络失败，队列始终以认证回执为准。 */
public class Upload extends JobService {
    private static final Retry WINDOW=new Retry();
    private static final String ROUND="round";
    private final ConcurrentHashMap<Integer,JobParameters> running=new ConcurrentHashMap<>();
    private final Handler main=new Handler(Looper.getMainLooper());

    /** 查询当前组件是否仍被用户授权。 */
    static boolean allowed(Context c) {
        return c.getSystemService(NotificationManager.class).isNotificationListenerAccessGranted(new ComponentName(c,Capture.class));
    }

    /** 仅检查队列索引，不读取支付内容。 */
    static boolean needed(Context c) {
        SharedPreferences p=c.getSharedPreferences(Relay.ALIAS,0);
        boolean queued=false;
        for(String name:p.getAll().keySet()) {
            if(name.startsWith(Relay.PREFIX)) {
                queued=true;
                break;
            }
        }
        return Retry.eligible(allowed(c),p.contains(Relay.CONFIG),queued);
    }

    /** 注册持久联网任务。失败时保留队列，并通知界面需要人工同步。 */
    private static boolean plan(Context c,int id,int round,int seconds) {
        PersistableBundle extras=new PersistableBundle();
        extras.putInt(ROUND,round);
        JobInfo.Builder builder=new JobInfo.Builder(id,new ComponentName(c,Upload.class))
            .setExtras(extras).setPersisted(true).setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY);
        if(seconds>0) builder.setMinimumLatency(TimeUnit.SECONDS.toMillis(seconds));
        JobScheduler scheduler=c.getSystemService(JobScheduler.class);
        if(scheduler.schedule(builder.build())==JobScheduler.RESULT_SUCCESS) return true;
        c.getSharedPreferences(Relay.ALIAS,0).edit().putString("state","系统暂未安排补传，请手动同步").apply();
        return false;
    }

    /** 新交易或生命周期恢复时合并唤醒信号，不反复替换正在运行的任务。 */
    static synchronized void wake(Context c) {
        if(!needed(c)) return;
        JobScheduler jobs=c.getSystemService(JobScheduler.class);
        if(jobs.getPendingJob(Retry.NOW)==null) plan(c,Retry.NOW,0,0);
    }

    /** 在原网络线程做有界短查，不持有唤醒锁，不唤醒休眠设备。 */
    private static void check(Context c,long generation,long start,int seconds) {
        long age=TimeUnit.MILLISECONDS.toSeconds(SystemClock.elapsedRealtime()-start);
        if(!WINDOW.due(generation,seconds,age) || !needed(c)) return;
        if(c.getSystemService(android.net.ConnectivityManager.class).getActiveNetwork()==null) return;
        try {
            if(!new Relay(c).sync("","")) WINDOW.reset();
        } catch(Exception error) {
            // 已经注册持久任务，短查失败不能提前删除记录。
            WINDOW.reset();
            c.getSharedPreferences(Relay.ALIAS,0).edit().putString("state","回执暂不可用，稍后重试").apply();
        }
    }

    /** 先安排下一次持久检查，再结束本次任务。返回是否需要系统退避兜底。 */
    private boolean deliver(JobParameters params) {
        Context c=getApplicationContext();
        int id=params.getJobId();
        if(running.get(id)!=params || !needed(c)) return false;
        long generation=WINDOW.reset();
        boolean staged=false;
        try {
            staged=new Relay(c).sync("","");
        } catch(Exception error) {
            c.getSharedPreferences(Relay.ALIAS,0).edit().putString("state","连接失败，等待联网重试").apply();
        }
        if(running.get(id)!=params || !needed(c)) return false;
        int round=params.getExtras().getInt(ROUND,0);
        boolean planned=plan(c,Retry.nextJob(id),round+1,Retry.delay(round));
        if(planned && id==Retry.NOW) {
            // 新事件重置等待窗口。旧轮次不能随后用长退避覆盖新任务。
            int obsolete=Retry.nextJob(Retry.nextJob(id));
            c.getSystemService(JobScheduler.class).cancel(obsolete);
        }
        if(Retry.quick(staged,round)) {
            long start=SystemClock.elapsedRealtime();
            for(int seconds:Retry.CHECKS) {
                Relay.NET.schedule(()->check(c,generation,start,seconds),seconds,TimeUnit.SECONDS);
            }
        }
        return !planned;
    }

    /** 仅在系统仍持有该次任务时回报结束，避免旧任务完成信号污染新一轮。 */
    @Override public boolean onStartJob(JobParameters params) {
        if(!needed(this)) return false;
        int id=params.getJobId();
        running.put(id,params);
        Relay.NET.execute(()->{
            boolean retry=deliver(params);
            main.post(()->{
                if(running.get(id)==params) {
                    running.remove(id);
                    jobFinished(params,retry);
                }
            });
        });
        return true;
    }

    /** 系统中断后由联网任务恢复，授权撤销或无积压则结束。 */
    @Override public boolean onStopJob(JobParameters params) {
        // 停止通知可能携带重新反序列化的参数，不能按对象引用删除。
        running.remove(params.getJobId());
        return needed(this);
    }
}
