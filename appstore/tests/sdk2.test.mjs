import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import {DatabaseSync} from "node:sqlite";
import worker from "../worker.mjs";
import {canonical2,validate2,TEMPLATE2} from "../public/sdk2.mjs";
const fixture=()=>{
 const db=new DatabaseSync(":memory:");
 for(const n of ["0001_catalog.sql","0002_studio.sql","0003_sdk2.sql"])db.exec(fs.readFileSync(new URL("../migrations/"+n,import.meta.url),"utf8"));
 const prepare=sql=>{const stmt=db.prepare(sql);const wrap=(args=[])=>({bind(...args){return wrap(args)},first:async()=>stmt.get(...args)||null,all:async()=>({results:stmt.all(...args)}),run:()=>({meta:{changes:stmt.run(...args).changes}})});return wrap()};
 const DB={prepare,batch:async statements=>{db.exec("BEGIN");try{const results=statements.map(x=>x.run());db.exec("COMMIT");return results}catch(e){db.exec("ROLLBACK");throw e}}};
 return {db,env:{DB,ADMIN_TOKEN:"test",DEVICE_SALT:"test-salt",WRITE_LIMITER:{limit:async()=>({success:true})}}}
};
const req=(env,path,b,admin=false)=>worker.fetch(new Request("https://example.invalid/api/v2/"+path,{method:b===undefined?"GET":"POST",headers:{"CF-Connecting-IP":"203.0.113.7",...(admin?{Authorization:"Bearer test"}:{})},...(b===undefined?{}:{body:JSON.stringify(b)})}),env);
async function signer(env){
 const k=await crypto.subtle.generateKey("Ed25519",true,["verify","sign"]);env.APP_PUBLIC_KEY_BASE64=Buffer.from(await crypto.subtle.exportKey("raw",k.publicKey)).toString("base64");
 return async raw=>Buffer.from(await crypto.subtle.sign("Ed25519",k.privateKey,new TextEncoder().encode(raw))).toString("base64");
}
test("SDK2 schema rejects executable, secret and official capabilities",()=>{
 for(const p of [{...TEMPLATE2,id:"official-messages"},{...TEMPLATE2,permissions:["shell"]},{...TEMPLATE2,allocation:4999999},{...TEMPLATE2,script:"exec"},{...TEMPLATE2,publisher:"pi84-official"}])assert.throws(()=>validate2(p));
});
test("requested storage above 5 MB requires reason and explicit signed approval; chunks roundtrip",async()=>{
 const {env,db}=fixture(),sign=await signer(env);
 const pkg={...TEMPLATE2,allocation:6000000,assets:{text:"x".repeat(5000000)}},raw=canonical2(pkg);
 assert.throws(()=>canonical2({...pkg,allocation:5000000}));
 assert.equal((await req(env,"submissions",{package:pkg})).status,400);
 const res=await req(env,"submissions",{package:pkg,reason:"Large offline text reference"});assert.equal(res.status,202);const {receipt}=await res.json();
 assert.ok(db.prepare("SELECT COUNT(*) n FROM sdk2_chunks").get().n>10);
 assert.equal((await req(env,"admin/review/"+receipt)).status,401);
 assert.equal(await (await req(env,"admin/review/"+receipt,undefined,true)).text(),raw);
 const signature=await sign(raw);
 assert.equal((await req(env,"admin/publish",{receipt,signature},true)).status,400);
 assert.equal((await req(env,"admin/publish",{receipt,signature:"x".repeat(88),approveLarge:true},true)).status,400);
 assert.equal((await req(env,"admin/publish",{receipt,signature,approveLarge:true},true)).status,200);
 const rows=await (await req(env,"catalog")).json();assert.equal(rows[0].size,raw.length);assert.ok(!("assets" in rows[0].package));
 const download=await req(env,"apps/"+pkg.id+"/package?version=1");assert.equal(await download.text(),raw);
 assert.equal(download.headers.get("X-Pi84-Signature"),signature);
 assert.equal((await req(env,"apps/"+pkg.id+"/package?version=2")).status,409);
 db.prepare("UPDATE sdk2_chunks SET data='corrupt' WHERE hash=? AND seq=0").run(receipt);
 assert.equal((await req(env,"apps/"+pkg.id+"/package")).status,400);
});
test("signed publisher continuity, developer key rejection, and unlisting",async()=>{
 const {env}=fixture(),sign=await signer(env);
 let r=await req(env,"submissions",{package:TEMPLATE2});let {receipt}=await r.json();
 assert.equal((await req(env,"admin/publish",{receipt,signature:await sign(canonical2(TEMPLATE2))},true)).status,200);
 const other={...TEMPLATE2,version:2,publisher:"other-publisher"};
 r=await req(env,"submissions",{package:other});({receipt}=await r.json());
 assert.equal((await req(env,"admin/publish",{receipt,signature:await sign(canonical2(other))},true)).status,409);
 assert.equal((await req(env,"admin/revoke",{id:TEMPLATE2.id},true)).status,200);
 assert.equal((await req(env,"apps/"+TEMPLATE2.id+"/package")).status,404);
});
