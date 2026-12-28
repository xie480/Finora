package local.finora;

import android.content.*;

/** 首次解锁后的开机广播和应用更新广播只恢复已授权的积压任务。 */
public final class Recovery extends BroadcastReceiver {
    /** 根据受支持的系统广播核对队列，不直接执行网络操作。 */
    @Override public void onReceive(Context context,Intent intent) {
        String action=intent.getAction();
        if(Intent.ACTION_BOOT_COMPLETED.equals(action) || Intent.ACTION_MY_PACKAGE_REPLACED.equals(action)) {
            // 更新后旧版 71 可能仍处于系统失败退避，按新策略重新建立联网任务。
            context.getSystemService(android.app.job.JobScheduler.class).cancel(Retry.NOW);
            CaptureRecovery.restore(context);
            ForegroundCapture.startIfEnabled(context);
            Upload.wake(context);
        }
    }
}
