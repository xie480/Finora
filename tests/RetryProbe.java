package local.finora;

import java.util.*;

/** 无 Android 依赖的补传策略回归，时间均为虚拟秒。 */
public final class RetryProbe {
    /** 验证回执等待、真失败、恢复、退避上限和迟到任务。 */
    public static void main(String[] args) {
        assert Retry.nextJob(71)==72;
        assert Retry.nextJob(72)==73;
        assert Retry.nextJob(73)==72;
        assert Retry.delay(0)==90;
        assert Retry.delay(1)>Retry.delay(0);
        assert Retry.delay(1000)==1800;
        assert !Retry.quick(false,0);
        assert !Retry.quick(true,1);
        assert Retry.quick(true,0);

        Retry window=new Retry();
        long generation=window.reset();
        List<Integer> calls=new ArrayList<>();
        for(int seconds:Retry.CHECKS) {
            if(window.current(generation)) calls.add(seconds);
        }
        assert calls.equals(Arrays.asList(15,75));
        assert window.due(generation,15,15);
        assert !window.due(generation,15,75);
        assert window.due(generation,75,76);
        assert !window.due(generation,15,306);
        assert window.due(generation,75,306);
        window.reset();
        assert !window.current(generation);
        assert !Retry.eligible(false,true,true);
        assert !Retry.eligible(true,false,true);
        assert !Retry.eligible(true,true,false);
        assert Retry.eligible(true,true,true);
        System.out.println("PASS bounded receipt probes, stale callbacks, auth, backoff");
    }
}
