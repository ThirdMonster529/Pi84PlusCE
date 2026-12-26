import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import worker,{valid} from "../worker.mjs";
const catalog=JSON.parse(fs.readFileSync(new URL("../public/demo-catalog.json",import.meta.url)));
test("both demo packages are valid; malformed, executable and traversal packages are rejected",()=>{
  for(const r of catalog)assert.equal(valid(r.package),r.package);
  const p=catalog[0].package;
  for(const x of [{...p,id:"../private"},{...p,script:"print(1)"},{...p,icon:["00000000"]},{...p,id:123},{...p,board:Array(8).fill("##########")}])assert.throws(()=>valid(x));
});
const request=(path,body,token)=>new Request("https://example.invalid/api/"+path,{method:"POST",headers:{"Content-Type":"application/json",...(token?{Authorization:"Bearer "+token}:{})},body:JSON.stringify(body)});
test("admin routes fail closed; no D1 calls without authentication",async()=>{
  const env={ADMIN_TOKEN:"dev-only-token",DB:{prepare(){throw Error("must not access DB")}}};
  assert.equal((await worker.fetch(request("admin/revoke",{id:"a-b"}),env)).status,401);
  assert.equal((await worker.fetch(request("admin/publish",{},"wrong"),env)).status,401);
});
test("publish requires a valid independent signature and increasing version",async()=>{
  const keys=await crypto.subtle.generateKey("Ed25519",true,["sign","verify"]);
  const publicKey=Buffer.from(await crypto.subtle.exportKey("raw",keys.publicKey)).toString("base64");
  const p={...catalog[0].package,id:"new-game"},raw=JSON.stringify(p);
  const signature=Buffer.from(await crypto.subtle.sign("Ed25519",keys.privateKey,new TextEncoder().encode(raw))).toString("base64");
  let writes=0,prior=null;
  const env={APP_PUBLIC_KEY_BASE64:publicKey,ADMIN_TOKEN:"owner",
    DB:{prepare(sql){return {bind(){return {first:async()=>prior,run:async()=>{writes++}}}}}}};
  assert.equal((await worker.fetch(request("admin/publish",{raw,signature},"owner"),env)).status,200);
  assert.equal(writes,1);
  assert.equal((await worker.fetch(request("admin/publish",{raw:raw+" ",signature},"owner"),env)).status,400);
  assert.equal(writes,1);
  prior={package:raw};assert.equal((await worker.fetch(request("admin/publish",{raw,signature},"owner"),env)).status,409);
});
test("anonymous writes unavailable without configured edge limiter",async()=>{
  const env={DEVICE_SALT:"dev",DB:{prepare(){return {bind(){return {first:async()=>({id:"star-courier"})}}}}}};
  const response=await worker.fetch(request("apps/star-courier/download",{device:"x".repeat(48)}),env);
  assert.equal(response.status,503);
});

test("review queue reports incorrect token, unconfigured owner, and a legitimate empty queue distinctly",async()=>{
 const req=token=>new Request("https://example.invalid/api/admin/submissions",{headers:token?{Authorization:"Bearer "+token}:{}});
 const blockedDB={prepare(){throw Error("unauthorized request must not access database")}};
 let r=await worker.fetch(req("wrong"),{ADMIN_TOKEN:"owner",DB:blockedDB});
 assert.equal(r.status,401);assert.equal((await r.json()).code,"invalid_admin_token");
 r=await worker.fetch(req("anything"),{DB:blockedDB});
 assert.equal(r.status,503);assert.equal((await r.json()).code,"admin_not_configured");
 r=await worker.fetch(req("owner"),{ADMIN_TOKEN:"owner",DB:{prepare(){return {all:async()=>({results:[]})}}}});
 assert.equal(r.status,200);assert.deepEqual(await r.json(),[]);
});
