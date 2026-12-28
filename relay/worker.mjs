// 每次请求只接收一个事件。D1 不持有配对密钥或明文令牌。
const TTL = 7 * 86400;
const PAIR = 300;
const HEX = /^[a-f0-9]{64}$/;
const ID = /^[a-f0-9]{32}$/;
const BOX = /^[A-Za-z0-9_-]{40,16384}$/;

/** 返回禁止缓存的 JSON，不回显异常或凭据。 */
function reply(data, status = 200) {
  return Response.json(data, { status, headers: { "Cache-Control": "no-store" } });
}

/** 只查询高熵随机凭据的 SHA-256 摘要。 */
async function digest(value) {
  const bytes = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value));
  return Array.from(new Uint8Array(bytes), b => b.toString(16).padStart(2, "0")).join("");
}

/** 验证调用方角色并在数据库语句中再次绑定设备。 */
async function handle(req, env) {
  const url = new URL(req.url);
  if (req.method !== "POST" || url.protocol !== "https:" || url.search) return reply({}, 400);
  const size = Number(req.headers.get("content-length"));
  if (!req.body || size > 20000) return reply({}, 413);
  const auth = req.headers.get("Authorization") || "";
  if (!/^Bearer [a-f0-9]{32,64}$/.test(auth)) return reply({}, 401);
  const hash = await digest(auth.slice(7));
  const now = Math.floor(Date.now() / 1000);
  const sql = (q, ...args) => env.DB.prepare(q).bind(...args);
  const chunks = [];
  let total = 0;
  for await (const chunk of req.body) {
    total += chunk.byteLength;
    if (total > 20000) return reply({},413);
    chunks.push(chunk);
  }
  const b = JSON.parse(await new Blob(chunks).text());
  const denied = () => reply({}, 403);
  if (url.pathname === "/register") {
    if (!env.ADMIN_HASH || hash !== env.ADMIN_HASH) return denied();
    if (typeof b.id !== 'string' || typeof b.box !== 'string' || !ID.test(b.id) || ![b.pc,b.mobile,b.ticket].every(x => typeof x === 'string' && HEX.test(x)) ||
        new Set([b.pc,b.mobile,b.ticket]).size !== 3 || !BOX.test(b.box)) return reply({},400);
    const r = await sql("INSERT OR IGNORE INTO devices VALUES(?,?,?,?,?,?)",
      b.id,b.pc,b.mobile,b.ticket,b.box,now+PAIR).run();
    return reply({},r.meta.changes ? 200 : 409);
  }
  if (url.pathname === "/claim") {
    // 同一事务内只允许一个领取者看到密钥信封，随后抹去。
    const [read, update] = await env.DB.batch([
      sql("SELECT envelope AS box FROM devices WHERE ticket=? AND deadline>?",hash,now),
      sql("UPDATE devices SET ticket=NULL,envelope=NULL WHERE ticket=? AND deadline>?",hash,now)
    ]);
    return update.meta.changes ? reply(read.results[0]) : denied();
  }
  const mobile = url.pathname === "/push";
  const role = mobile ? "mobile" : "pc";
  const d = await sql("SELECT id,ticket IS NULL AS active FROM devices WHERE "+role+"=?",hash).first();
  if (!d) return denied();
  if (url.pathname === "/revoke") {
    await sql("DELETE FROM devices WHERE id=? AND pc=?",d.id,hash).run();
    return reply({});
  }
  if (!d.active) return reply({},409);
  if (url.pathname === "/pull") {
    const r = await sql("SELECT mid,body FROM messages WHERE device=? AND receipt IS NULL AND expires>? ORDER BY expires LIMIT 32",d.id,now).all();
    return reply({items:r.results});
  }
  if (typeof b.mid !== 'string' || typeof b.box !== 'string' || !ID.test(b.mid) || !BOX.test(b.box)) return reply({},400);
  if (mobile) {
    const [_, row] = await env.DB.batch([
      sql("INSERT INTO messages VALUES(?,?,?,NULL,?) ON CONFLICT(device,mid) DO UPDATE SET body=excluded.body,receipt=NULL,expires=excluded.expires WHERE messages.expires<=?",d.id,b.mid,b.box,now+TTL,now),
      sql("SELECT receipt FROM messages WHERE device=? AND mid=?",d.id,b.mid)
    ]);
    return reply(row.results[0]);
  }
  if (url.pathname === "/ack") {
    const r = await sql("UPDATE messages SET receipt=?,body=NULL,expires=? WHERE device=? AND mid=? AND expires>? AND receipt IS NULL",b.box,now+TTL,d.id,b.mid,now).run();
    return reply({},r.meta.changes ? 200 : 409);
  }
  return reply({},404);
}

export default {
  /** 不记录请求、错误堆栈或数据。 */
  async fetch(req,env) {
    try { return await handle(req,env); }
    catch (e) { return reply({},e instanceof SyntaxError ? 400 : 503); }
  },
  /** 定时清理失效邀请、未取消息和陈旧回执。 */
  async scheduled(event,env) {
    await env.DB.batch([
      env.DB.prepare("DELETE FROM devices WHERE ticket IS NOT NULL AND deadline<=unixepoch()"),
      env.DB.prepare("DELETE FROM messages WHERE expires<=unixepoch()")
    ]);
  }
};
