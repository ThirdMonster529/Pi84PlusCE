// Cloudflare Worker candidate. All community packages must be detached-signed
// by the owner's separate app key. No server executes app source.
const json=(data,status=200)=>new Response(JSON.stringify(data),{status,headers:{"Content-Type":"application/json","Cache-Control":"no-store","X-Content-Type-Options":"nosniff"}});
const ID=/^[a-z][a-z0-9-]{1,31}$/;
const token=/^[A-Za-z0-9_-]{32,128}$/;
const bytes=s=>new TextEncoder().encode(s);
async function digest(s){return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes(s))),x=>x.toString(16).padStart(2,"0")).join("")}
async function body(request,max=12000){const reader=request.body?.getReader();if(!reader)throw Error("Missing body");let size=0;const chunks=[];try{for(;;){const {done,value}=await reader.read();if(done)break;size+=value.byteLength;if(size>max){await reader.cancel();throw Error("Body too large")}chunks.push(value)}}finally{reader.releaseLock()}const raw=new Uint8Array(size);let at=0;for(const part of chunks){raw.set(part,at);at+=part.length}return JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(raw))}
function valid(p){
  if(!p||Object.keys(p).sort().join(",")!=="author,board,description,icon,id,name,sdk,version"||typeof p.id!=="string"||!ID.test(p.id)||p.sdk!==1||!Number.isInteger(p.version)||p.version<1||p.version>65535)throw Error("Invalid package");
  for(const [key,max] of [["name",40],["description",78],["author",32]])if(typeof p[key]!=="string"||p[key].length<1||p[key].length>max||/[^ -~]/.test(p[key]))throw Error("Invalid label");
  if(!Array.isArray(p.icon)||p.icon.length!==8||p.icon.some(r=>typeof r!=="string"||!/^[0-7]{8}$/.test(r))||!Array.isArray(p.board)||p.board.length!==8||p.board.some(r=>typeof r!=="string"||!/^[#.SG*]{10}$/.test(r)))throw Error("Invalid grid");
  const grid=p.board.join("");if([...grid].filter(x=>x==="S").length!==1||[...grid].filter(x=>x==="G").length!==1||[...grid].filter(x=>x==="*").length>12)throw Error("Invalid objectives");
  const seen=new Set([grid.indexOf("S")]),q=[...seen];while(q.length){const i=q.pop(),x=i%10,y=Math.floor(i/10);for(const [a,b] of [[x+1,y],[x-1,y],[x,y+1],[x,y-1]]){const j=b*10+a;if(a>=0&&a<10&&b>=0&&b<8&&grid[j]!=="#"&&!seen.has(j)){seen.add(j);q.push(j)}}}
  if([...grid].some((t,i)=>(t==="G"||t==="*")&&!seen.has(i)))throw Error("Unreachable objective");
  return p;
}
async function authorized(req,env){
  const supplied=req.headers.get("Authorization")||"";
  if(!env.ADMIN_TOKEN||supplied.length>256)return false;
  const a=await digest(supplied),b=await digest("Bearer "+env.ADMIN_TOKEN);let dif=0;
  for(let i=0;i<a.length;i++)dif|=a.charCodeAt(i)^b.charCodeAt(i);
  return dif===0;
}
async function appSignature(raw,signature,env){
  if(typeof raw!=="string"||raw.length>8192||typeof signature!=="string"||signature.length>100||!env.APP_PUBLIC_KEY_BASE64)throw Error("Signature missing");
  const key=await crypto.subtle.importKey("raw",Uint8Array.from(atob(env.APP_PUBLIC_KEY_BASE64),c=>c.charCodeAt(0)),{name:"Ed25519"},false,["verify"]);
  if(!await crypto.subtle.verify("Ed25519",key,Uint8Array.from(atob(signature),c=>c.charCodeAt(0)),bytes(raw)))throw Error("Invalid signature");
  return valid(JSON.parse(raw));
}
export default {
 async fetch(req,env){
  const u=new URL(req.url),path=u.pathname;
  if(!path.startsWith("/api/"))return env.ASSETS.fetch(req);
  try{
   if(req.method==="GET"&&path==="/api/catalog"){
    const rows=await env.DB.prepare("SELECT a.id,a.package,a.signature,a.published_at,(SELECT COUNT(*) FROM downloads d WHERE d.app_id=a.id) downloads,(SELECT COUNT(*) FROM reviews r WHERE r.app_id=a.id) ratings,(SELECT AVG(stars) FROM reviews r WHERE r.app_id=a.id) rating FROM apps a WHERE a.revoked=0 ORDER BY a.id LIMIT 64").all();
    return json(rows.results.map(r=>({...r,package:JSON.parse(r.package),raw:r.package})));
   }
   const m=path.match(/^\/api\/apps\/([a-z][a-z0-9-]{1,31})\/(reviews|download)$/);
   if(m){
    const [,id,kind]=m,exists=await env.DB.prepare("SELECT id FROM apps WHERE id=? AND revoked=0").bind(id).first();
    if(!exists)return json({error:"App unavailable"},404);
    if(req.method==="GET"&&kind==="reviews"){
      const r=await env.DB.prepare("SELECT stars,body,created FROM reviews WHERE app_id=? ORDER BY created DESC LIMIT 50").bind(id).all();return json(r.results);
    }
    if(req.method!=="POST")return json({error:"Method"},405);
    const b=await body(req,2048);if(typeof b.device!=="string"||!token.test(b.device))return json({error:"Invalid device token"},400);
    if(!env.DEVICE_SALT||!env.WRITE_LIMITER)return json({error:"Write service not configured"},503);
    const ip=req.headers.get("CF-Connecting-IP");
    if(!ip)return json({error:"Missing edge identity"},403);
    const rate=await env.WRITE_LIMITER.limit({key:await digest(env.DEVICE_SALT+"\n"+ip)});
    if(!rate.success)return json({error:"Rate limited"},429);
    const device=await digest(env.DEVICE_SALT+"\n"+b.device);
    if(kind==="download"){
      await env.DB.prepare("INSERT OR IGNORE INTO downloads(app_id,device,day) VALUES(?,?,date('now'))").bind(id,device).run();
    }else{
      if(!Number.isInteger(b.stars)||b.stars<1||b.stars>5||typeof b.body!=="string"||b.body.length>240)return json({error:"Invalid review"},400);
      await env.DB.prepare("INSERT INTO reviews(app_id,device,stars,body) VALUES(?,?,?,?) ON CONFLICT(app_id,device) DO UPDATE SET stars=excluded.stars,body=excluded.body,created=unixepoch()").bind(id,device,b.stars,b.body).run();
    }
    return json({ok:true});
   }
   if(path==="/api/admin/publish"&&req.method==="POST"){
     if(!await authorized(req,env))return json({error:"Unauthorized"},401);
     const b=await body(req);const item=await appSignature(b.raw,b.signature,env);
     if(["star-courier","crystal-maze"].includes(item.id))return json({error:"Built-in app ID reserved"},409);
     const previous=await env.DB.prepare("SELECT package FROM apps WHERE id=?").bind(item.id).first();
     if(previous&&JSON.parse(previous.package).version>=item.version)return json({error:"Version must increase"},409);
     await env.DB.prepare("INSERT INTO apps(id,package,signature) VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET package=excluded.package,signature=excluded.signature,revoked=0,published_at=unixepoch()").bind(item.id,b.raw,b.signature).run();return json({ok:true});
   }
   if(path==="/api/admin/revoke"&&req.method==="POST"){
     if(!await authorized(req,env))return json({error:"Unauthorized"},401);
     const b=await body(req,1024);if(typeof b.id!=="string"||!ID.test(b.id)||["star-courier","crystal-maze"].includes(b.id))return json({error:"Invalid community app ID"},400);
     await env.DB.prepare("UPDATE apps SET revoked=1 WHERE id=?").bind(b.id).run();return json({ok:true});
   }
   return json({error:"Not found"},404);
  }catch(e){return json({error:"Request rejected"},400)}
 }
};
export {valid};
