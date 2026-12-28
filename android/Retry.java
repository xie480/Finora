package local.finora;

/** 同步调度策略。持久任务负责最终补传，进程存活时额外短查两次回执。 */
final class Retry {
    static final int NOW=71;
    private static final int FIRST=72, SECOND=73;
    // 桌面端每 60 秒拉取一次，第二次检查跨过完整轮询周期。
    static final int[] CHECKS={15,75};
    private static final int[] DELAYS={90,180,600,1800};
    private long generation;

    /** 交替使用任务编号，避免 schedule 取消当前正在完成的同号任务。 */
    static int nextJob(int active) {
        return active==FIRST?SECOND:FIRST;
    }

    /** 按连续等待轮数返回秒数，电脑长期离线时保持低频。 */
    static int delay(int round) {
        return DELAYS[Math.min(round,DELAYS.length-1)];
    }

    /** 仅首轮成功暂存允许短查，网络故障不触发额外请求。 */
    static boolean quick(boolean staged,int round) {
        return staged && round==0;
    }

    /** 授权、配对及积压均有效才允许自动发送。 */
    static boolean eligible(boolean authorized,boolean paired,boolean queued) {
        return authorized && paired && queued;
    }

    /** 新一轮使旧延时回调失效，返回本轮序号。仅网络线程调用。 */
    long reset() {
        return ++generation;
    }

    /** 休眠恢复后跳过已经过时的短查，避免集中重放多次网络请求。 */
    boolean due(long value,int seconds,long age) {
        return current(value) && age>=seconds && (seconds==CHECKS[1] || age<CHECKS[1]);
    }

    /** 判断延时回调是否仍属于本轮。 */
    boolean current(long value) {
        return generation==value;
    }
}
