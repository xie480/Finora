package local.finora;

import android.app.Notification;
import android.service.notification.*;
import android.content.*;
import android.app.job.*;

/** 仅在用户授予通知访问后处理新通知，不遍历历史。 */
public class Capture extends NotificationListenerService {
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
                if(relay.prefs.contains(Relay.CONFIG)) schedule(this);
            } catch(Exception error) {
                getSharedPreferences(Relay.ALIAS,0).edit().putString("error","有通知未能保存，请人工对账").apply();
            }
        });
    }

    /** 有积压时申请一次联网任务，由系统处理离线退避。 */
    static void schedule(Context ctx) {
        JobScheduler scheduler=ctx.getSystemService(JobScheduler.class);
        scheduler.schedule(new JobInfo.Builder(71,new ComponentName(ctx,Upload.class))
            .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY).setPersisted(true).build());
    }
}
