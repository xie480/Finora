import {Miniflare} from "miniflare";
import {readFileSync} from "node:fs";
import {randomBytes,createHash} from "node:crypto";
import assert from "node:assert/strict";

/** 生成仅供本次测试的随机凭据。 */
const token = (n=32) => randomBytes(n).toString("hex");
/** 生成与客户端一致的摘要。 */
const hash = s => createHash("sha256").update(s).digest("hex");
const admin=process.env.TEST_ADMIN || token();
const network=process.env.TEST_CERT;
const mf=new Miniflare({
  modules:true,scriptPath:"worker.mjs",compatibilityDate:"2026-01-01",
  bindings:{ADMIN_HASH:hash(admin)},d1Databases:["DB"],host:"127.0.0.1",port:0,
  ...(network ? {httpsCertPath:network,httpsKeyPath:process.env.TEST_KEY} : {})
});
/** 直接经过 workerd 的真实请求和 D1 绑定。 */
async function post(op,key,body={},status=200) {
  const r=await mf.dispatchFetch("https://example.test/"+op,{method:"POST",
    headers:{Authorization:"Bearer "+key},body:JSON.stringify(body)});
  assert.equal(r.status,status,op);
  return r.json();
}
try {
  const db=await mf.getD1Database("DB");
  await db.exec(readFileSync("migrations/0001.sql","utf8").replaceAll("\n"," ").replaceAll(";",";\n").trim());
  const pc=token(), mobile=token(), ticket=token(16),mid=token(16);
  const reg={id:token(16),pc:hash(pc),mobile:hash(mobile),ticket:hash(ticket),box:token()};
  await post("register",pc,reg,403);
  await post("register",admin,reg);
  await post("register",admin,reg,409);
  await post("claim",token(16),{},403);
  await post("pull",pc,{},409);
  assert.equal((await post("claim",ticket)).box,reg.box);
  await post("claim",ticket,{},403);
  const message={mid,box:token()};
  await post("push",pc,message,403);
  await post("push",mobile,message);
  await post("push",mobile,message);
  await post("pull",mobile,{},403);
  assert.deepEqual((await post("pull",pc)).items,[{mid,body:message.box}]);
  const receipt={mid,box:token()};
  await post("ack",mobile,receipt,403);
  await post("ack",pc,receipt);
  assert.equal((await post("push",mobile,message)).receipt,receipt.box);
  assert.equal((await post("pull",pc)).items.length,0);
  await db.exec("UPDATE messages SET expires=0");
  assert.equal((await post("push",mobile,message)).receipt,null);
  await post("revoke",pc);
  await post("push",mobile,message,403);
  assert.equal(await db.prepare("SELECT count(*) n FROM messages").first("n"),0);
  await post("register",admin,reg);
  await db.exec("UPDATE devices SET deadline=0");
  await post("claim",ticket,{},403);
  const worker=await mf.getWorker();
  await worker.scheduled();
  assert.equal(await db.prepare("SELECT count(*) n FROM devices").first("n"),0);
  console.log("D1 PASS",String(await mf.ready));
  if(network) await new Promise(resolve=>process.stdin.once("data",resolve));
} finally {
  await mf.dispose();
}
