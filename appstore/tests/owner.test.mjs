import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import {spawnSync} from "node:child_process";
import {createPublicKey,verify} from "node:crypto";
import {fileURLToPath} from "node:url";
import {TEMPLATE,canonical} from "../public/sdk.mjs";
const script=fileURLToPath(new URL("../tools/owner.mjs",import.meta.url));
test("offline owner tool creates separate keys without printing secrets, never overwrites and signs exact review bytes",()=>{
 const temp=fs.mkdtempSync(path.join(os.tmpdir(),"pi84-owner-test-")),dir=path.join(temp,"owner");
 const run=(...args)=>spawnSync(process.execPath,[script,...args],{encoding:"utf8",env:{...process.env,PI84_OWNER_DIR:dir}});
 try{
  const init=run("init");assert.equal(init.status,0,init.stderr);
  const pub=init.stdout.trim();assert.equal(Buffer.from(pub,"base64").length,32);
  assert.equal(run("public").stdout.trim(),pub);
  const token=run("admin-token").stdout.trim();assert.match(token,/^[A-Za-z0-9_-]{43}$/);
  assert.ok(!init.stdout.includes(token));assert.ok(!init.stdout.includes("PRIVATE KEY"));
  assert.notEqual(run("init").status,0);assert.equal(run("public").stdout.trim(),pub);
  const review=path.join(temp,"review.json"),raw=canonical({...TEMPLATE,id:"owner-test"});
  fs.writeFileSync(review,raw);
  assert.notEqual(run("sign",review).status,0);
  const signed=run("sign",review,"--approve");assert.equal(signed.status,0,signed.stderr);
  const key=createPublicKey(fs.readFileSync(path.join(dir,"community-public.pem")));
  const sig=Buffer.from(signed.stdout.trim(),"base64");
  assert.equal(sig.length,64);assert.ok(verify(null,Buffer.from(raw),key,sig));
  assert.ok(!verify(null,Buffer.from(raw+" "),key,sig));
  fs.writeFileSync(review,raw+"\n");assert.notEqual(run("sign",review,"--approve").status,0);
 }finally{fs.rmSync(temp,{recursive:true,force:true})}
});
