package local.finora;

import static local.finora.ListenerRecoveryPolicy.Action.*;

/** Deterministic tests for stale logical authorization vs actual connected listener. */
public final class ListenerRecoveryProbe {
    public static void main(String[] args) {
        ListenerRecoveryPolicy p=new ListenerRecoveryPolicy();
        assert p.next(0,false,false,true,true)==NONE;
        assert p.next(0,true,false,false,true)==NONE;
        assert p.next(1000,true,false,true,true)==REBIND;
        assert p.next(2000,true,false,true,true)==NONE;
        assert p.next(31_000,true,false,true,true)==RESET;
        assert p.next(61_000,true,false,true,true)==NONE;
        assert p.next(150_999,true,false,true,true)==NONE;
        assert p.next(151_000,true,false,true,true)==RESET;
        assert p.next(181_000,true,false,true,true)==NONE;
        assert p.next(450_999,true,false,true,true)==NONE;
        assert p.next(451_000,true,false,true,true)==REBIND;
        assert p.next(751_000,true,false,true,true)==REBIND;

        // Healthy listener and revoked permission must never be unbound/rebound.
        assert p.next(752_000,true,true,true,true)==NONE;
        assert p.next(753_000,true,false,true,true)==REBIND;
        assert p.next(783_000,false,false,true,true)==NONE;
        assert p.next(784_000,true,false,true,true)==REBIND;

        // API 27–33 or no foreground service: only normal rebind; no reset.
        p.connected();
        assert p.next(0,true,false,true,false)==REBIND;
        assert p.next(30_000,true,false,true,false)==NONE;
        assert p.next(120_000,true,false,true,false)==REBIND;
        assert p.next(150_000,true,false,true,true)==RESET;
        // A genuine connection resets the recovery budget.
        p.connected();
        assert p.next(151_000,true,false,true,true)==REBIND;
        assert p.next(181_000,true,false,true,true)==RESET;
        System.out.println("PASS listener recovery policy: unlock, authorization, liveness, bounded reset and fallback");
    }
}
