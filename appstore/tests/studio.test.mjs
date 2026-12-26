import test from "node:test";
import assert from "node:assert/strict";
import {DatabaseSync} from "node:sqlite";
import fs from "node:fs";
import worker from "../worker.mjs";
import {TEMPLATE,canonical,valid} from "../public/sdk.mjs";
function fixture(){
 const db=new DatabaseSync(":memory:");
 for(const name of ["0001_catalog.sql","0002_studio.sql","0003_sdk2.sql"])db.exec(fs.readFileSync(new URL("../migrations/"+name,import.meta.url),"utf8"));
 const DB={prepare(sql){const statement=db.prepare(sql);const wrapped=(args=[])=>({bind(...args){return wrapped(args)},first:async()=>statement.get(...args)||null,all:async()=>({results:statement.all(...args)}),run:async()=>({meta:{changes:statement.run(...args).changes}})});return wrapped()}};
 return {db,env:{DB,DEVICE_SALT:"test-salt",ADMIN_TOKEN:"test-admin",WRITE_LIMITER:{limit:async()=>({success:true})}}};
}
const call=(env,path,body,admin=false,ip="203.0.113.10")=>worker.fetch(new Request("https://test.invalid/api/"+path,{method:body===undefined?"GET":"POST",headers:{"CF-Connecting-IP":ip,...(admin?{Authorization:"Bearer test-admin"}:{}),...(body===undefined?{}:{"Content-Type":"application/json"})},...(body===undefined?{}:{body:JSON.stringify(body)})}),env);
async function key(env){const k=await crypto.subtle.generateKey("Ed25519",true,["sign","verify"]);env.APP_PUBLIC_KEY_BASE64=Buffer.from(await crypto.subtle.exportKey("raw",k.publicKey)).toString("base64");return async raw=>Buffer.from(await crypto.subtle.sign("Ed25519",k.privateKey,new TextEncoder().encode(raw))).toString("base64")}
test("studio prompt has fixed SDK context, output checked, individual and global limits enforced",async()=>{
 const {env}=fixture();let calls=0;env.AI_ENABLED="true";env.AI_PER_IP="1";env.AI_DAILY="2";
 env.AI={run:async(model,input)=>{calls++;assert.equal(model,"@cf/openai/gpt-oss-20b");assert.match(input.messages[0].content,/declarative, data-only/);assert.match(input.messages[0].content,/No scripts/);assert.ok(input.max_tokens<=1000);assert.equal(input.response_format.type,"json_schema");assert.equal(input.response_format.json_schema.additionalProperties,false);return {response:{...TEMPLATE,id:"space-maze"}}}};
 assert.equal((await call(env,"studio/ai",{prompt:"make a maze"})).status,200);
 assert.equal((await call(env,"studio/ai",{prompt:"again"})).status,429);
 assert.equal((await call(env,"studio/ai",{prompt:"again"},false,"203.0.113.11")).status,200);
 assert.equal((await call(env,"studio/ai",{prompt:"again"},false,"203.0.113.12")).status,429);
 assert.equal(calls,2);
});
test("AI disabled or unsafe output never becomes a package",async()=>{
 const {env}=fixture();env.AI={run:async()=>({response:{...TEMPLATE,script:"evil"}})};
 assert.equal((await call(env,"studio/ai",{prompt:"generate"})).status,503);env.AI_ENABLED="true";
 assert.equal((await call(env,"studio/ai",{prompt:"generate"})).status,422);
 assert.equal((await call(env,"studio/ai",{prompt:"x",current:{...TEMPLATE,board:[]}})).status,400);
});
test("submission does not publish, owner verifies exact receipt and detached signature before publish",async()=>{
 const {db,env}=fixture(),sign=await key(env);
 const p={...TEMPLATE,id:"test-game"};let r=await call(env,"submissions",{package:p});assert.equal(r.status,202);const {receipt}=await r.json();
 assert.equal(db.prepare("SELECT COUNT(*) n FROM apps WHERE id=?").get(p.id).n,0);
 assert.equal((await call(env,"admin/submissions")).status,401);
 const queue=await (await call(env,"admin/submissions",undefined,true)).json();assert.equal(queue[0].hash,receipt);assert.equal(queue[0].package,canonical(p));
 assert.equal((await call(env,"admin/publish",{raw:queue[0].package,signature:"bad",receipt},true)).status,400);
 const raw=queue[0].package,signature=await sign(raw);
 assert.equal((await call(env,"admin/publish",{raw,signature,receipt:"0".repeat(64)},true)).status,400);
 assert.equal((await call(env,"admin/publish",{raw,signature,receipt},true)).status,200);
 assert.equal(db.prepare("SELECT status FROM submissions WHERE hash=?").get(receipt).status,"published");
 const download=await call(env,"apps/test-game/package?version=1");assert.equal(download.status,200);assert.equal(await download.text(),raw);assert.equal(download.headers.get("x-pi84-signature"),signature);
 assert.equal((await call(env,"apps/test-game/package?version=2")).status,409);
 db.prepare("UPDATE apps SET package=? WHERE id=?").run(canonical({...p,name:"Tamper"}),p.id);
 assert.equal((await call(env,"apps/test-game/package")).status,400);
});
test("built-in package downloads exact stored bytes and global device-deduplicated counts",async()=>{
 const {env,db}=fixture();
 const r=await call(env,"apps/star-courier/package?version=1");assert.equal(r.status,200);const raw=await r.text();valid(JSON.parse(raw));assert.equal(Number(r.headers.get("content-length")),Buffer.byteLength(raw));
 for(let i=0;i<2;i++)assert.equal((await call(env,"apps/star-courier/download",{device:"x".repeat(48)})).status,200);
 assert.equal(db.prepare("SELECT COUNT(*) n FROM downloads").get().n,1);
 assert.equal((await call(env,"submissions",{package:{...TEMPLATE,id:"star-courier"}})).status,409);
});
test("rejected submission cannot be published using its receipt",async()=>{
 const {env}=fixture(),sign=await key(env),p={...TEMPLATE,id:"reject-game"};
 const {receipt}=await (await call(env,"submissions",{package:p})).json();
 assert.equal((await call(env,"admin/reject",{hash:receipt},true)).status,200);
 const raw=canonical(p);assert.equal((await call(env,"admin/publish",{raw,signature:await sign(raw),receipt},true)).status,409);
});

test("AI accepts structured JSON string and distinguishes provider failures",async()=>{
 const {env}=fixture();env.AI_ENABLED="true";env.AI={run:async()=>({response:JSON.stringify({...TEMPLATE,name:"Space Courier"})})};
 const r=await call(env,"studio/ai",{prompt:"rename",current:TEMPLATE});assert.equal(r.status,200);assert.equal((await r.json()).package.name,"Space Courier");
 env.AI.run=async()=>{throw Error("private provider details")};const unavailable=await call(env,"studio/ai",{prompt:"rename",current:TEMPLATE});assert.equal(unavailable.status,503);assert.doesNotMatch(await unavailable.text(),/private provider details/);
});

test("daily allowance defaults to 20 per network and 100 shared; status is read-only; only dispatched calls consume both counters",async()=>{
 const {env,db}=fixture();env.AI_ENABLED="true";let calls=0;
 env.AI={run:async()=>{calls++;return {response:TEMPLATE}}};
 const status=async(ip="203.0.113.10")=>(await (await call(env,"status",undefined,false,ip)).json()).aiQuota;
 let q=await status();assert.equal(q.perIpRemaining,20);assert.equal(q.globalRemaining,100);
 assert.equal(q.remaining,20);assert.match(q.resetAt,/T00:00:00.000Z$/);
 assert.equal(db.prepare("SELECT COUNT(*) n FROM daily_limits").get().n,0);
 await call(env,"studio/ai",{prompt:""});assert.equal((await status()).perIpRemaining,20);
 for(let i=0;i<20;i++){const res=await call(env,"studio/ai",{prompt:"test"});assert.equal(res.status,200);const {quota}=await res.json();assert.equal(quota.perIpRemaining,19-i);assert.equal(quota.globalRemaining,99-i);}
 let denied=await call(env,"studio/ai",{prompt:"another"});assert.equal(denied.status,429);assert.equal((await denied.json()).code,"studio_ip_limit");
 assert.equal((await status()).globalRemaining,80);
 for(let i=1;i<=4;i++)for(let j=0;j<20;j++)assert.equal((await call(env,"studio/ai",{prompt:"test"},false,"203.0.113."+(10+i))).status,200);
 denied=await call(env,"studio/ai",{prompt:"another"},false,"203.0.113.99");assert.equal(denied.status,429);assert.equal((await denied.json()).code,"studio_global_limit");
 q=await status("203.0.113.99");assert.equal(q.perIpRemaining,20);assert.equal(q.globalRemaining,0);assert.equal(q.remaining,0);
 assert.equal(calls,100);assert.equal(db.prepare("SELECT SUM(used) n FROM daily_limits WHERE kind='ai'").get().n,200);
});

test("short-term limit, Cloudflare quota, provider capacity and generic errors are distinct",async()=>{
 const {env}=fixture();env.AI_ENABLED="true";env.AI={run:async()=>{throw Object.assign(Error("private details"),{code:3036})}};
 env.WRITE_LIMITER.limit=async()=>({success:false});
 let r=await call(env,"studio/ai",{prompt:"test"});let x=await r.json();assert.equal(x.code,"edge_rate_limit");assert.equal(x.quota.perIpRemaining,20);
 env.WRITE_LIMITER.limit=async()=>({success:true});
 r=await call(env,"studio/ai",{prompt:"test"});x=await r.json();assert.equal(r.status,429);assert.equal(x.code,"cloudflare_quota");assert.equal(x.quota.perIpRemaining,19);assert.doesNotMatch(x.error,/private details/);
 env.AI.run=async()=>{throw Error("3040: Capacity temporarily exceeded")};
 r=await call(env,"studio/ai",{prompt:"test"});x=await r.json();assert.equal(r.status,503);assert.equal(x.code,"cloudflare_capacity");
 env.AI.run=async()=>{throw Object.assign(Error("rate limited"),{status:429})};
 r=await call(env,"studio/ai",{prompt:"test"});assert.equal((await r.json()).code,"cloudflare_rate_limit");
 env.AI.run=async()=>{throw Error("private details")};
 r=await call(env,"studio/ai",{prompt:"test"});assert.equal((await r.json()).code,"cloudflare_unavailable");
});
