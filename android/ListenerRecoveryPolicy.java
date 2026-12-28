package local.finora;

/** Monotonic, bounded recovery decisions; does not access Android or change user authorization. */
final class ListenerRecoveryPolicy {
    enum Action { NONE, REBIND, RESET }
    private static final long REBIND_WAIT_MS=30_000L;
    private static final long RESET_WAIT_MS=120_000L;
    private static final long LONG_WAIT_MS=300_000L;
    private static final int MAX_RESETS=2;
    private long lastAction=-1;
    private long lastReset=-1;
    private int resets;

    void connected() {
        lastAction=-1;
        lastReset=-1;
        resets=0;
    }

    Action next(long now,boolean authorized,boolean live,boolean unlocked,
                boolean canReset) {
        if(!authorized || live) {
            connected();
            return Action.NONE;
        }
        if(!unlocked) return Action.NONE;

        if(lastAction<0) {
            lastAction=now;
            return Action.REBIND;
        }
        if(now-lastAction<REBIND_WAIT_MS) return Action.NONE;

        // The normal OS rebind may be a no-op if Android already considers the
        // component enabled. Reset only our own unconnected, authorized listener.
        if(canReset && resets<MAX_RESETS &&
                (lastReset<0 || now-lastReset>=RESET_WAIT_MS)) {
            lastAction=now;
            lastReset=now;
            resets++;
            return Action.RESET;
        }

        long wait=resets>=MAX_RESETS?LONG_WAIT_MS:RESET_WAIT_MS;
        if(now-lastAction<wait) return Action.NONE;
        lastAction=now;
        return Action.REBIND;
    }
}
