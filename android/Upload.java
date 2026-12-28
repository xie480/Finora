package local.finora;

import android.app.job.*;
import android.content.*;
import android.app.NotificationManager;

/** 离线补传模块在授权撤销后停止自动发送。 */
public class Upload extends JobService {
    /** 只允许当前组件获得授权时后台处理积压。 */
    static boolean allowed(Context c) {
        return c.getSystemService(NotificationManager.class).isNotificationListenerAccessGranted(new ComponentName(c,Capture.class));
    }

    /** 通过网络线程发送，失败通知系统稍后重试。 */
    @Override public boolean onStartJob(JobParameters params) {
        if(!allowed(this) || !getSharedPreferences(Relay.ALIAS,0).contains(Relay.CONFIG)) return false;
        Relay.NET.execute(()->{
            try {
                boolean pending=new Relay(this).sync("","");
                jobFinished(params,pending);
            } catch(Exception error) {
                getSharedPreferences(Relay.ALIAS,0).edit().putString("state","未收到回执，等待重试").apply();
                jobFinished(params,true);
            }
        });
        return true;
    }

    /** 系统中断时允许重调度，事件编号保证重放安全。 */
    @Override public boolean onStopJob(JobParameters params) {
        return allowed(this);
    }
}
