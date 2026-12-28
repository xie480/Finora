package local.finora;

import java.util.UUID;
import static java.nio.charset.StandardCharsets.UTF_8;

/** Scope a deterministic event ID to a notification and its normalized transaction. */
final class CapturePolicy {
    static final long RECENT=48L*60*60*1000;
    static final long KEEP=7L*24*60*60*1000;

    static boolean recent(long posted,long now) {
        return posted>0 && posted<=now+60_000 && posted>=now-RECENT;
    }

    // Before this upgrade, old app-source notifications may have already used random IDs.
    static boolean backfill(String pkg,long posted,long now,long epoch) {
        return recent(posted,now) && (Parser.SMS.equals(pkg) || posted>=epoch);
    }

    static String identity(String pkg,String key,String[] fields) {
        StringBuilder input=new StringBuilder();
        for(String value:new String[]{pkg,key}) input.append(value.length()).append(':').append(value);
        for(String value:fields) input.append(value.length()).append(':').append(value);
        return UUID.nameUUIDFromBytes(input.toString().getBytes(UTF_8)).toString();
    }
}
