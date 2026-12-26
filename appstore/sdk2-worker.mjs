import {canonical2,validate2,summary,validMeta,DEFAULT_BYTES,MAX_BYTES} from "./public/sdk2.mjs";
const CHUNK=500000; // D1 string/row limit is 2 MB; use separate atomic chunks.
const hashRE=/^[a-f0-9]{64}$/;
const idRE=/^[a-z][a-z0-9-]{1,31}$/;
const bytes=s=>new TextEncoder().encode(s);
const validId=id=>idRE.test(id)&&!["star-courier","crystal-maze"].includes(id)&&!id.startsWith("official-")&&!id.startsWith("dev-");
export async function route2(req,env,helpers){
 const {json,body,digest,authorized,ownerDenied,quota}=helpers;
 const u=new URL(req.url),path=u.pathname.slice("/api/v2/".length);
 if(path.startsWith("admin/")&&!await authorized(req,env))return ownerDenied(env);
 if(path==="catalog"&&req.method==="GET"){
  const after=u.searchParams.get("after")||"";
  if(after&&!idRE.test(after))return json({error:"Invalid cursor"},400);
  const {results}=await env.DB.prepare("SELECT a.*, (SELECT COUNT(*) FROM downloads d WHERE d.app_id=a.id) downloads,(SELECT COUNT(*) FROM reviews r WHERE r.app_id=a.id) ratings,(SELECT AVG(stars) FROM reviews r WHERE r.app_id=a.id) rating FROM sdk2_apps a WHERE revoked=0 AND id>? ORDER BY id LIMIT 64").bind(after).all();
  return json(results.map(r=>({package:JSON.parse(r.metadata),size:r.size,sha256:r.hash,signature:r.signature,downloads:r.downloads,ratings:r.ratings,rating:r.rating,published_at:r.published_at})));
 }
 if(path==="submissions"&&req.method==="POST"){
  if(!await quota(req,env,"submit",3,30))return json({error:"Submission limit or service unavailable"},429);
  // Read bounded body before validating source. Allocation is part of signed package.
  const b=await body(req,MAX_BYTES*2+4096),p=validate2(b.package),raw=canonical2(p),size=bytes(raw).length;
  if(!validId(p.id))return json({error:"Reserved app ID"},409);
  if(p.allocation>DEFAULT_BYTES&&(typeof b.reason!=="string"||b.reason.trim().length<10||b.reason.length>500))return json({error:"Explain why more than 5 MB is needed (10–500 characters)"},400);
  const prior=await env.DB.prepare("SELECT id FROM apps WHERE id=?").bind(p.id).first();if(prior)return json({error:"Legacy ID already reserved"},409);
  const hash=await digest(raw),existing=await env.DB.prepare("SELECT hash FROM sdk2_submissions WHERE hash=?").bind(hash).first();
  if(existing)return json({ok:true,receipt:hash,duplicate:true},202);
  // Hard queue disk budget prevents abuse of D1 free storage. Atomic batch.
  const count=await env.DB.prepare("SELECT COUNT(*) n,COALESCE(SUM(size),0) total FROM sdk2_submissions WHERE status='pending'").first();
  if(count.n>=200||count.total+size>50_000_000)return json({error:"Review queue storage full"},503);
  const statements=[env.DB.prepare("INSERT INTO sdk2_submissions(hash,app_id,metadata,size,reason) SELECT ?,?,?,?,? WHERE (SELECT COUNT(*) FROM sdk2_submissions WHERE status='pending')<200 AND (SELECT COALESCE(SUM(size),0) FROM sdk2_submissions WHERE status='pending')+?<=50000000").bind(hash,p.id,JSON.stringify(summary(p)),size,b.reason||"",size)];
  for(let i=0;i<raw.length;i+=CHUNK)statements.push(env.DB.prepare("INSERT INTO sdk2_chunks(hash,seq,data) SELECT ?,?,? WHERE EXISTS(SELECT 1 FROM sdk2_submissions WHERE hash=? AND status='pending')").bind(hash,i/CHUNK,raw.slice(i,i+CHUNK),hash));
  const result=await env.DB.batch(statements);
  if(result[0]?.meta?.changes!==1)return json({error:"Review queue storage full"},503);
  return json({ok:true,receipt:hash},202);
 }
 async function content(hash,size){
  if(!hashRE.test(hash)||!Number.isInteger(size)||size<1||size>MAX_BYTES)throw Error("Invalid package");
  const {results}=await env.DB.prepare("SELECT seq,data FROM sdk2_chunks WHERE hash=? ORDER BY seq LIMIT 21").bind(hash).all();
  if(!results.length||results.some((r,i)=>r.seq!==i||typeof r.data!=="string"||r.data.length>CHUNK))throw Error("Invalid chunks");
  const raw=results.map(x=>x.data).join("");
  if(bytes(raw).length!==size||await digest(raw)!==hash||canonical2(JSON.parse(raw))!==raw)throw Error("Corrupt package");
  return raw;
 }
 async function verify(raw,sig){
  if(typeof sig!=="string"||sig.length!==88||!env.APP_PUBLIC_KEY_BASE64)throw Error("Signature required");
  const key=await crypto.subtle.importKey("raw",Uint8Array.from(atob(env.APP_PUBLIC_KEY_BASE64),c=>c.charCodeAt(0)),{name:"Ed25519"},false,["verify"]);
  if(!await crypto.subtle.verify("Ed25519",key,Uint8Array.from(atob(sig),c=>c.charCodeAt(0)),bytes(raw)))throw Error("Invalid signature");
 }
 if(path==="admin/submissions"&&req.method==="GET"){
  const {results}=await env.DB.prepare("SELECT hash,metadata,size,reason,created FROM sdk2_submissions WHERE status='pending' ORDER BY created LIMIT 100").all();
  return json(results.map(x=>({...x,package:JSON.parse(x.metadata)})));
 }
 const review=path.match(/^admin\/review\/([a-f0-9]{64})$/);
 if(review&&req.method==="GET"){
  const r=await env.DB.prepare("SELECT size FROM sdk2_submissions WHERE hash=? AND status='pending'").bind(review[1]).first();
  if(!r)return json({error:"Review unavailable"},404);
  return new Response(await content(review[1],r.size),{headers:{"Content-Type":"application/json","Cache-Control":"no-store"}});
 }
 if(path==="admin/publish"&&req.method==="POST"){
  const b=await body(req,4096);
  if(typeof b.receipt!=="string"||!hashRE.test(b.receipt))return json({error:"Invalid receipt"},400);
  const r=await env.DB.prepare("SELECT * FROM sdk2_submissions WHERE hash=? AND status='pending'").bind(b.receipt).first();
  if(!r)return json({error:"Review unavailable"},409);
  const raw=await content(r.hash,r.size),p=validate2(JSON.parse(raw));
  await verify(raw,b.signature);
  if(p.allocation>DEFAULT_BYTES&&b.approveLarge!==true)return json({error:"Explicitly approve requested storage allocation"},400);
  if(!validId(p.id)||await env.DB.prepare("SELECT id FROM apps WHERE id=?").bind(p.id).first())return json({error:"Reserved app ID"},409);
  const prior=await env.DB.prepare("SELECT publisher,version FROM sdk2_apps WHERE id=?").bind(p.id).first();
  if(prior&&(prior.publisher!==p.publisher||prior.version>=p.version))return json({error:"Publisher must match and version must increase"},409);
  // Atomic publish and audit; check pending status both in query and transaction.
  const result=await env.DB.batch([
   env.DB.prepare("INSERT INTO sdk2_apps(id,hash,metadata,size,publisher,version,signature) SELECT ?,?,?,?,?,?,? WHERE EXISTS(SELECT 1 FROM sdk2_submissions WHERE hash=? AND status='pending') ON CONFLICT(id) DO UPDATE SET hash=excluded.hash,metadata=excluded.metadata,size=excluded.size,version=excluded.version,signature=excluded.signature,revoked=0,published_at=unixepoch() WHERE sdk2_apps.publisher=excluded.publisher AND sdk2_apps.version<excluded.version").bind(p.id,r.hash,JSON.stringify(summary(p)),r.size,p.publisher,p.version,b.signature,r.hash),
   env.DB.prepare("INSERT INTO sdk2_audit(app_id,hash,action) SELECT ?,?,'publish' WHERE EXISTS(SELECT 1 FROM sdk2_apps WHERE id=? AND hash=?)").bind(p.id,r.hash,p.id,r.hash),
   env.DB.prepare("UPDATE sdk2_submissions SET status='published' WHERE hash=? AND status='pending' AND EXISTS(SELECT 1 FROM sdk2_apps WHERE id=? AND hash=?)").bind(r.hash,p.id,r.hash)
  ]);
  if(result[0]?.meta?.changes!==1)return json({error:"Version conflict or review closed"},409);
  return json({ok:true});
 }
 if(path==="admin/reject"&&req.method==="POST"){
  const b=await body(req,1024);if(typeof b.hash!=="string"||!hashRE.test(b.hash))return json({error:"Invalid receipt"},400);
  await env.DB.batch([env.DB.prepare("UPDATE sdk2_submissions SET status='rejected' WHERE hash=? AND status='pending'").bind(b.hash),env.DB.prepare("DELETE FROM sdk2_chunks WHERE hash=? AND EXISTS(SELECT 1 FROM sdk2_submissions WHERE hash=? AND status='rejected')").bind(b.hash,b.hash)]);
  return json({ok:true});
 }
 if(path==="admin/revoke"&&req.method==="POST"){
  const b=await body(req,1024);if(typeof b.id!=="string"||!validId(b.id))return json({error:"Invalid ID"},400);
  await env.DB.batch([env.DB.prepare("UPDATE sdk2_apps SET revoked=1 WHERE id=?").bind(b.id),env.DB.prepare("INSERT INTO sdk2_audit(app_id,hash,action) SELECT id,hash,'revoke' FROM sdk2_apps WHERE id=?").bind(b.id)]);
  return json({ok:true});
 }
 const m=path.match(/^apps\/([a-z][a-z0-9-]{1,31})\/(package|download|reviews)$/);
 if(m){
  const [,id,kind]=m,r=await env.DB.prepare("SELECT * FROM sdk2_apps WHERE id=? AND revoked=0").bind(id).first();
  if(!r)return json({error:"App unavailable"},404);
  if(kind==="package"&&req.method==="GET"){
   if(u.searchParams.has("version")&&u.searchParams.get("version")!==String(r.version))return json({error:"Version changed"},409);
   const raw=await content(r.hash,r.size);await verify(raw,r.signature);
   return new Response(bytes(raw),{headers:{"Content-Type":"application/json","Content-Length":String(r.size),"X-Pi84-SHA256":r.hash,"X-Pi84-Signature":r.signature,"Content-Disposition":'attachment; filename="'+id+"-v"+r.version+'.pi84app.json"',"Cache-Control":"no-store","X-Content-Type-Options":"nosniff"}});
  }
  if(kind==="reviews"&&req.method==="GET"){const x=await env.DB.prepare("SELECT stars,body,created FROM reviews WHERE app_id=? ORDER BY created DESC LIMIT 50").bind(id).all();return json(x.results)}
  if(req.method!=="POST"||kind==="package")return json({error:"Method"},405);
  const b=await body(req,2048);
  if(typeof b.device!=="string"||!/^[A-Za-z0-9_-]{32,128}$/.test(b.device)||!env.WRITE_LIMITER||!await quota(req,env,kind,kind==="download"?50:5,kind==="download"?2000:200))return json({error:"Write limit or invalid device"},429);
  const device=await digest(env.DEVICE_SALT+"\n"+b.device);
  if(kind==="download")await env.DB.prepare("INSERT OR IGNORE INTO downloads(app_id,device,day) VALUES(?,?,date('now'))").bind(id,device).run();
  else{
   if(!Number.isInteger(b.stars)||b.stars<1||b.stars>5||typeof b.body!=="string"||b.body.length>240)return json({error:"Invalid review"},400);
   await env.DB.prepare("INSERT INTO reviews(app_id,device,stars,body) VALUES(?,?,?,?) ON CONFLICT(app_id,device) DO UPDATE SET stars=excluded.stars,body=excluded.body,created=unixepoch()").bind(id,device,b.stars,b.body).run();
  }
  return json({ok:true});
 }
 return json({error:"Not found"},404);
}
