import {validate2,validMeta,canonical2,summary,GUIDE2,TEMPLATE2,MAX_BYTES,DEFAULT_BYTES} from "./sdk2.mjs";
const valid=p=>p?.sdk===2?validate2(p):valid1(p);
const canonical=p=>p?.sdk===2?canonical2(p):canonical1(p);
const route=(row,path)=>(row.package.sdk===2?"v2/":"")+path;
import {valid as valid1,canonical as canonical1,PALETTE,SDK_GUIDE,TEMPLATE} from "./sdk.mjs";
const $=id=>document.getElementById(id);
const el=(tag,text,cls)=>{const x=document.createElement(tag);if(text!==undefined)x.textContent=text;if(cls)x.className=cls;return x};
const status=(id,message,error=false)=>{$(id).textContent=message;$(id).classList.toggle("error",error)};
const encoder=new TextEncoder();
const digest=async raw=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",raw)),v=>v.toString(16).padStart(2,"0")).join("");
let catalog=[],live=false,capabilities={},selected=null,preview=null,previousAI=null,requestID=0,aiBusy=false,quotaRequest=0;
const api=async(path,data,admin)=>{const headers={...(admin?{Authorization:"Bearer "+admin}:{}),...(data===undefined?{}:{"Content-Type":"application/json"})};
 const r=await fetch("/api/"+path,{method:data===undefined?"GET":"POST",headers,cache:"no-store",...((path.startsWith("admin/")||path.startsWith("v2/admin/"))?{signal:AbortSignal.timeout(15000)}:{}),...(data===undefined?{}:{body:JSON.stringify(data)})});
 let result;try{result=await r.json()}catch{throw Error("Store service unavailable")}
 if(!r.ok){const e=Error(result.error||"Request failed ("+r.status+")");e.payload=result;throw e}return result};
function renderAIQuota(){
 const q=capabilities.aiQuota;
 $("aiState").textContent=!capabilities.ai?"Not connected":q&&q.remaining===0?"Daily limit reached":aiBusy?"Generating…":"Available";
 $("generate").disabled=!capabilities.ai||aiBusy||!!(q&&q.remaining===0);
 if(!capabilities.ai||!q){$("aiQuota").textContent=capabilities.ai?"Request allowance unavailable; refresh to check.":"AI is not connected.";return}
 const date=new Date(q.resetAt);
 const reset=Number.isNaN(date.getTime())?"00:00 UTC":date.toLocaleString(undefined,{month:"short",day:"numeric",hour:"numeric",minute:"2-digit",timeZoneName:"short"});
 $("aiQuota").textContent=q.perIpRemaining+"/"+q.perIpLimit+" personal requests left · "+q.globalRemaining+"/"+q.globalLimit+" shared requests left · Resets "+reset+" (00:00 UTC)";
}
async function refreshAIQuota(){
 if(!live)return;
 const id=++quotaRequest;
 try{const result=await api("status");if(id!==quotaRequest)return;capabilities={...capabilities,ai:result.ai,aiQuota:result.aiQuota};renderAIQuota();}catch{if(id===quotaRequest){capabilities.aiQuota=null;renderAIQuota()}}
}
function paintIcon(canvas,p){const ctx=canvas.getContext("2d");canvas.width=canvas.height=8;for(let y=0;y<8;y++)for(let x=0;x<8;x++){ctx.fillStyle=PALETTE[Number(p.icon[y][x])];ctx.fillRect(x,y,1,1)}}
function rLabel(row){return row.native?"Pi84 · Downloadable native app":row.official?"Pi84 · Official firmware app":"By "+row.package.author}
function render(){
 const q=$("search").value.trim().toLowerCase(),sort=$("sort").value;
 const rows=catalog.filter(r=>(sort!=="verified"||r.official)&&[r.package.name,r.package.description,r.package.author].join(" ").toLowerCase().includes(q)).sort((a,b)=>sort==="downloads"?(b.downloads||0)-(a.downloads||0):sort==="rating"?(b.rating||0)-(a.rating||0)||(b.ratings||0)-(a.ratings||0):sort==="new"?(b.published_at||0)-(a.published_at||0):a.package.name.localeCompare(b.package.name));
 $("count").textContent=rows.length+" "+(rows.length===1?"app":"apps");$("grid").replaceChildren();
 for(const row of rows){const p=row.package,card=el("article",undefined,"app"),top=el("div",undefined,"app-top"),icon=el("canvas"),info=el("div");
   paintIcon(icon,p);icon.setAttribute("aria-label",p.name+" pixel icon");info.append(el("h3",p.name),el("p",rLabel(row)));top.append(icon,info);
   const rating=row.ratings?Number(row.rating).toFixed(1)+" stars ("+row.ratings+")":"Not rated";
   const buttons=el("div",undefined,"actions"),details=el("button","View app","primary"),dl=el("button",row.official?"Setup guide":"Download","ghost");
   details.onclick=()=>show(row);dl.onclick=()=>row.official?window.open(row.native?"https://github.com/ThirdMonster529/Pi84PlusCE/blob/main/docs/V072.md":"https://pi84-website.pages.dev/guide/phone-v070","_blank","noopener"):show(row,true);buttons.append(details,dl);
   card.append(top,el("p",p.description),el("p",live?(row.downloads||0)+" downloads · "+rating:"Local demo · Free"),buttons);$("grid").append(card)}
 if(!rows.length)$("grid").append(el("p","No apps match your search.","muted"));
}
const NATIVE_BASE="https://raw.githubusercontent.com/ThirdMonster529/Pi84PlusCE/native-store/";
async function nativeCatalog(){
 const [a,b]=await Promise.all([fetch(NATIVE_BASE+"catalog.json",{cache:"no-store"}),fetch(NATIVE_BASE+"public-key.json",{cache:"no-store"})]);
 if(!a.ok||!b.ok)return [];
 const rows=await a.json(),pub=await b.json(),un64=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0));
 if(!Array.isArray(rows)||rows.length>256)return [];
 const key=await crypto.subtle.importKey("raw",un64(pub.key),{name:"Ed25519"},false,["verify"]);
 const verified=[];
 for(const row of rows){try{
  const m=row.manifest;
  if(!/^official-native-[a-z][a-z0-9-]{0,14}$/.test(m.id)||m.author!=="Pi84"||m.abi!==1||!Number.isInteger(m.version)||m.version<1||m.version>65535||!Number.isInteger(m.size)||m.size<1||m.size>20971520||!Array.isArray(m.icon)||m.icon.length!==8||!m.icon.every(x=>/^[0-7]{8}$/.test(x))||typeof m.name!=="string"||typeof m.description!=="string"||!Array.isArray(m.permissions))continue;
  const canonical=JSON.stringify(Object.fromEntries(Object.keys(m).sort().map(k=>[k,m[k]])));
  if(!await crypto.subtle.verify("Ed25519",key,un64(row.signature),encoder.encode("PI84-NATIVE-APP-V1\n"+canonical)))continue;
  verified.push({package:m,official:true,native:true});
 }catch{}}
 return verified;
}
async function load(){
 $("refresh").disabled=true;status("catalogStatus","Loading catalog…");const id=++requestID;
 try{const rows=await api("catalog");if(!Array.isArray(rows))throw Error("Invalid catalog");
   if(id!==requestID)return;catalog=rows.filter(r=>{try{valid(r.package);return true}catch{return false}});live=true;
   try{let after="";for(let i=0;i<16;i++){const batch=await api("v2/catalog?after="+encodeURIComponent(after));if(!Array.isArray(batch)||batch.length>64)break;for(const row of batch){validMeta(row.package);catalog.push(row)}if(batch.length<64)break;after=batch.at(-1).package.id}}catch{/* SDK1 fallback on legacy deployment */}

   try{capabilities=await api("status")}catch{capabilities={}}
 }catch{try{const response=await fetch("./demo-catalog.json");catalog=(await response.json()).filter(r=>valid(r.package));}catch{catalog=[]}live=false;capabilities={}}
 finally{if(id===requestID){
 try{const r=await fetch("./official-v070.json");if(r.ok){const official=await r.json();if(Array.isArray(official))catalog.push(...official)}}catch{}
 try{catalog.push(...await nativeCatalog())}catch{}
 $("refresh").disabled=false;$("connection").textContent=live?"● Online catalog":"○ Local preview";$("connection").classList.toggle("offline",!live);status("catalogStatus",live?"Live community catalog":"Offline demo catalog — downloads are local files, statistics and submissions are not live.",!live);renderAIQuota();$("submit").disabled=!capabilities.submissions;render()}}
}
function device(){let d;try{d=localStorage.getItem("pi84-store-device")}catch{}if(!/^[a-f0-9]{48}$/.test(d||"")){d=Array.from(crypto.getRandomValues(new Uint8Array(24)),v=>v.toString(16).padStart(2,"0")).join("");try{localStorage.setItem("pi84-store-device",d)}catch{}}return d}
function saveFile(data,name,type="application/json"){const url=URL.createObjectURL(new Blob([data],{type})),a=el("a");a.href=url;a.download=name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000)}
async function downloadPackage(row){
 const p=row.package;let raw=p.sdk===1?encoder.encode(canonical(p)):null;
 if(live){
   const res=await fetch("/api/"+route(row,"apps/"+p.id+"/package?version="+p.version),{cache:"no-store"});
   if(!res.ok)throw Error("Package unavailable; refresh catalog");
   raw=new Uint8Array(await res.arrayBuffer());if(raw.length>(p.sdk===2?p.allocation:8192))throw Error("Package too large");
   if(await digest(raw)!==res.headers.get("X-Pi84-SHA256"))throw Error("Package checksum mismatch");
   if(row.raw&&new TextDecoder().decode(raw)!==row.raw)throw Error("Package changed; refresh catalog");
   if(p.sdk===2){const full=validate2(JSON.parse(new TextDecoder().decode(raw)));if(JSON.stringify(summary(full))!==JSON.stringify(p)||await digest(raw)!==row.sha256||raw.length!==row.size)throw Error("Package changed; refresh catalog")}
   else if(canonical(JSON.parse(new TextDecoder().decode(raw)))!==canonical(p))throw Error("Package changed; refresh catalog");
   if((res.headers.get("X-Pi84-Signature")||"")!==(row.signature||""))throw Error("Package signature differs from catalog");
 }
 saveFile(raw,p.id+"-v"+p.version+".pi84app.json");
 if(live){try{await api(route(row,"apps/"+p.id+"/download"),{device:device()})}catch{status("detailStatus","Package saved. Download counting is unavailable.");return}}
 status("detailStatus",live?"Package saved to your PC.":"Local demo source saved to your PC.");
}
async function show(row,autoDownload=false){
 selected=row;const p=row.package;$("detailTitle").textContent=p.name;$("detailInfo").textContent=p.description+" · By "+p.author+" · Version "+p.version+(row.native?" · Native package · "+p.size+" bytes":row.official?" · Native firmware app":" · SDK "+p.sdk)+" · Permissions: "+(p.permissions?.join(", ")||"none");
 $("review").value="";$("reviews").replaceChildren();$("sendReview").disabled=!live||row.official;$("downloadSig").hidden=!row.signature||!!row.native;$("openSource").hidden=!!row.official;$("download").textContent=row.native?"Installation guide":row.official?"Get official firmware":"Download package";status("detailStatus","");
 if(!$("details").open)$("details").showModal();
 if(row.native){$("reviews").append(el("p","Install directly from Verified apps on Pi84 0.7.2 or later. Your Pi verifies the app signature against its locally pinned firmware key. No firmware download is required for new app versions.","muted"));return}
 if(row.official){$("reviews").append(el("p","Preview: included with Pi84 "+(row.native?"0.7.2":"0.7.1")+" firmware. Install from Verified apps on the calculator after release approval. No separate package or review endpoint.","muted"));return}
 if(live){try{const r=await api(route(row,"apps/"+p.id+"/reviews"));if(selected!==row)return;for(const review of r)$("reviews").append(el("div","★".repeat(review.stars)+" "+review.body,"review-item"));if(!r.length)$("reviews").append(el("p","No reviews yet.","muted"))}catch{$("reviews").append(el("p","Reviews unavailable.","muted"))}}
 else $("reviews").append(el("p","Reviews require a live catalog.","muted"));
 if(autoDownload&&selected===row)$("download").click();
}
$("download").onclick=async()=>{if(!selected)return;if(selected.native){window.open("https://github.com/ThirdMonster529/Pi84PlusCE/blob/main/docs/V072.md","_blank","noopener");return;}if(selected.official){window.open("https://github.com/ThirdMonster529/Pi84PlusCE/releases","_blank","noopener");return;}$("download").disabled=true;status("detailStatus","Retrieving package…");try{await downloadPackage(selected)}catch(e){status("detailStatus",e.message,true)}finally{$("download").disabled=false}};
$("downloadSig").onclick=()=>{try{const p=selected.package,sig=Uint8Array.from(atob(selected.signature),c=>c.charCodeAt(0));if(sig.length!==64)throw Error();saveFile(sig,p.id+"-v"+p.version+".sig","application/octet-stream")}catch{status("detailStatus","Invalid signature file",true)}};
$("sendReview").onclick=async()=>{const row=selected;if(!row||!live)return;$("sendReview").disabled=true;try{await api(route(row,"apps/"+row.package.id+"/reviews"),{device:device(),stars:Number($("stars").value),body:$("review").value});await show(row);status("detailStatus","Review saved");await load()}catch(e){status("detailStatus",e.message,true)}finally{$("sendReview").disabled=!live}};
$("closeDetails").onclick=()=>$("details").close();
$("search").oninput=$("sort").onchange=render;$("refresh").onclick=load;
function navigate(section){const studio=section==="studio";$("store").hidden=studio;$("studio").hidden=!studio;$("navStore").classList.toggle("active",!studio);$("navStudio").classList.toggle("active",studio);if(location.hash!=="#"+section)history.replaceState(null,"","#"+section);if(studio&&live&&!aiBusy)refreshAIQuota()}
$("navStore").onclick=()=>navigate("store");$("navStudio").onclick=$("createApp").onclick=()=>navigate("studio");window.addEventListener("hashchange",()=>navigate(location.hash==="#studio"?"studio":"store"));
function setEditor(p){$("editor").value=JSON.stringify(p,null,2);saveDraft();validateEditor()}
function saveDraft(){try{localStorage.setItem("pi84-studio-draft",$("editor").value)}catch{}}
function readEditor(){if($("editor").value.length>MAX_BYTES*2)throw Error("Source too large");return valid(JSON.parse($("editor").value))}
function validateEditor(){try{const p=readEditor();status("validation","Valid SDK "+p.sdk+" package · "+encoder.encode(canonical(p)).length+" bytes"+(p.sdk===2?" / "+p.allocation+" requested":""));startPreview(p);return p}catch(e){status("validation",e.message,true);return null}}
$("editor").oninput=()=>{saveDraft();status("validation","Edited — validate to update the preview.");};
$("validate").onclick=validateEditor;$("newApp").onclick=()=>{if(window.confirm("Replace the current editor draft?"))setEditor($("sdkVersion").value==="2"?TEMPLATE2:TEMPLATE)};
$("importBtn").onclick=()=>$("fileInput").click();
$("fileInput").onchange=async()=>{const file=$("fileInput").files[0];if(!file)return;try{if(file.size>MAX_BYTES*2)throw Error("Package too large");const p=valid(JSON.parse(await file.text()));setEditor(p)}catch(e){status("validation",e.message,true)}finally{$("fileInput").value=""}};
$("export").onclick=()=>{const p=validateEditor();if(p)saveFile(encoder.encode(canonical(p)),p.id+"-v"+p.version+".pi84app.json")};
$("openSource").onclick=async()=>{if(!selected)return;let base=selected.package;if(base.sdk===2){try{const r=await fetch("/api/v2/apps/"+base.id+"/package?version="+base.version);if(!r.ok)throw Error("Package unavailable");base=validate2(await r.json())}catch(e){status("detailStatus",e.message,true);return}}
const p={...base,id:base.id.slice(0,27)+"-fork",author:"Developer",version:1,...(base.sdk===2?{publisher:"my-publisher",allocation:DEFAULT_BYTES}:{})};$("details").close();navigate("studio");setEditor(p)};
let simState={},simPage=null;
function startPreview(p){
 $("sdkVersion").value=String(p.sdk);$("sdkGuide").textContent=p.sdk===2?GUIDE2:SDK_GUIDE;
 $("game").hidden=p.sdk===2;$("sdk2Preview").hidden=p.sdk!==2;$("devSign").hidden=p.sdk!==2;
 if(p.sdk===2){preview={package:p};simState={};simPage=p.pages[0];paintIcon($("previewIcon"),p);$("previewName").textContent=p.name;$("previewMeta").textContent="SDK 2 · v"+p.version;drawSDK2();return}
 preview={package:p,tiles:[...p.board.join("")],position:p.board.join("").indexOf("S"),moves:0,won:false};preview.tiles[preview.position]=".";paintIcon($("previewIcon"),p);$("previewName").textContent=p.name;$("previewMeta").textContent="SDK 1 · v"+p.version;drawGame()}
function drawGame(){if(!preview)return;const ctx=$("game").getContext("2d");const colors={".":0,"#":1,G:4,"*":5};for(let i=0;i<80;i++){ctx.fillStyle=PALETTE[i===preview.position?3:colors[preview.tiles[i]]];ctx.fillRect((i%10)*20,Math.floor(i/10)*20,19,19)}$("gameStatus").textContent=preview.won?"You won! Moves: "+preview.moves:"Moves: "+preview.moves+" · Stars left: "+preview.tiles.filter(x=>x==="*").length}
function move(dir){if(!preview||preview.package.sdk!==1||preview.won)return;const [dx,dy]=[[0,-1],[0,1],[-1,0],[1,0]][dir],x=preview.position%10+dx,y=Math.floor(preview.position/10)+dy,j=y*10+x;if(x<0||x>=10||y<0||y>=8||preview.tiles[j]==="#")return;preview.position=j;preview.moves++;if(preview.tiles[j]==="*")preview.tiles[j]=".";preview.won=preview.tiles[j]==="G"&&!preview.tiles.includes("*");drawGame()}
for(const button of document.querySelectorAll("[data-move]"))button.onclick=()=>move(Number(button.dataset.move));
$("game").onkeydown=e=>{const dir=["ArrowUp","ArrowDown","ArrowLeft","ArrowRight"].indexOf(e.key);if(dir>=0){e.preventDefault();move(dir)}};
$("resetGame").onclick=()=>{if(preview)startPreview(preview.package)};
function drawSDK2(){
 const area=$("sdk2Preview");area.replaceChildren(el("strong",simPage.title),el("p",simPage.body));$("gameStatus").textContent="SDK 2 browser simulation";
 for(const a of simPage.actions){const btn=el("button",a.label,"ghost");btn.onclick=()=>{
  if(a.op==="page"){simPage=preview.package.pages.find(p=>p.id===a.arg);drawSDK2()}
  else if(a.op==="asset")$("gameStatus").textContent=preview.package.assets[a.arg].slice(0,220);
  else if(a.op==="load")$("gameStatus").textContent=simState[a.arg]||"Nothing saved.";
  else if(a.op==="save"){const value=window.prompt(a.label);if(value!==null){simState[a.arg]=value.slice(0,480);$("gameStatus").textContent="Saved in preview only."}}
  else $("gameStatus").textContent="This action uses the selected service on a real Pi; preview does not make network calls."
 };area.append(btn)}
}
$("sdkVersion").onchange=()=>{if(window.confirm("Replace the editor with the selected SDK template?"))setEditor($("sdkVersion").value==="2"?TEMPLATE2:TEMPLATE);else $("sdkVersion").value=String(readEditor().sdk)};
$("sdkGuide").textContent=SDK_GUIDE;
const b64=buffer=>{let s="";const a=new Uint8Array(buffer);for(let i=0;i<a.length;i++)s+=String.fromCharCode(a[i]);return btoa(s)};
const unb64=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0));
$("createDevKey").onclick=async()=>{try{const k=await crypto.subtle.generateKey("Ed25519",true,["sign","verify"]);const file={private:b64(await crypto.subtle.exportKey("pkcs8",k.privateKey)),public:b64(await crypto.subtle.exportKey("spki",k.publicKey))};saveFile(encoder.encode(JSON.stringify(file)),"pi84-developer-key.json");status("validation","Developer key saved. Keep it private and reuse it for updates.")}catch(e){status("validation","Browser does not support Ed25519 key creation.",true)}};
$("devSign").onclick=()=>{$("devKeyFile").click()};
$("devKeyFile").onchange=async()=>{try{
 const p=validateEditor();if(!p||p.sdk!==2||p.allocation>DEFAULT_BYTES)throw Error("Local developer packages must use SDK 2 and 5 MB");
 const file=$("devKeyFile").files[0];if(!file||file.size>4096)throw Error("Choose your local developer key");
 const k=JSON.parse(await file.text()),priv=await crypto.subtle.importKey("pkcs8",unb64(k.private),{name:"Ed25519"},false,["sign"]),pub=await crypto.subtle.importKey("spki",unb64(k.public),{name:"Ed25519"},false,["verify"]),raw=canonical2(p),sig=await crypto.subtle.sign("Ed25519",priv,encoder.encode(raw));
 if(!await crypto.subtle.verify("Ed25519",pub,sig,encoder.encode(raw)))throw Error("Developer keys do not match");
 const name=p.id+"-v"+p.version+".pi84dev.json";saveFile(encoder.encode(JSON.stringify({raw,signature:b64(sig),public:"-----BEGIN PUBLIC KEY-----\n"+k.public+"\n-----END PUBLIC KEY-----\n"})),name);
 $("scpHelp").textContent='scp "'+name+'" pi@pi.local:~/pi84-dev/inbox/\nssh pi@pi.local\ncd /opt/pi84-current\nsudo python3 -m pi84 --dev-install /home/pi/pi84-dev/inbox/'+name;
 status("validation","Signed locally; no key or package was uploaded. Create the inbox first with mkdir -p ~/pi84-dev/inbox on the Pi.");
 }catch(e){status("validation",e.message,true)}finally{$("devKeyFile").value=""}};

$("generate").onclick=async()=>{if(!capabilities.ai||aiBusy||capabilities.aiQuota?.remaining===0)return;const prompt=$("prompt").value.trim();if(!prompt)return status("aiStatus","Describe the app you want.",true);let current;try{current=$("aiMode").value==="new"?null:readEditor()}catch{return status("aiStatus","Fix or reset the current source before requesting an edit.",true)}
 const starting=$("editor").value;aiBusy=true;++quotaRequest;renderAIQuota();status("aiStatus","Generating and validating SDK package…");
 try{const result=await api("studio/ai",{prompt,current,sdk:Number($("sdkVersion").value)});if(result.quota)capabilities.aiQuota=result.quota;valid(result.package);if($("editor").value!==starting)throw Error("Editor changed while AI was working. Request again to avoid overwriting your changes.");previousAI=starting;$("undoAi").disabled=false;setEditor(result.package);status("aiStatus","AI package validated. Test and edit before submitting.")}
 catch(e){if(e.payload?.quota)capabilities.aiQuota=e.payload.quota;status("aiStatus",e.message,true)}finally{aiBusy=false;renderAIQuota();await refreshAIQuota()}};
$("undoAi").onclick=()=>{if(previousAI!==null){$("editor").value=previousAI;previousAI=null;$("undoAi").disabled=true;saveDraft();validateEditor();status("aiStatus","Previous source restored.")}};
$("submit").onclick=async()=>{const p=validateEditor();if(!p||!capabilities.submissions)return;if(!window.confirm("Send this exact app package to the owner for review?"))return;$("submit").disabled=true;try{const result=await api(p.sdk===2?"v2/submissions":"submissions",{package:p,...(p.sdk===2?{reason:$("sizeReason").value}: {})});status("validation","Submitted for review. Receipt: "+result.receipt)}catch(e){status("validation",e.message,true)}finally{$("submit").disabled=!capabilities.submissions}};
let ownerRequest=0;
const ownerToken=()=>$("adminToken").value.trim();
function ownerMessage(message,kind="info"){
 const x=$("adminLoginStatus");x.textContent=message;x.classList.toggle("error",kind==="error");x.classList.toggle("success",kind==="success");
}
function clearOwnerReview(){
 $("queue").replaceChildren();$("sig").value="";$("raw").value="";$("receipt").value="";
}
function resetOwnerLogin(){
 ++ownerRequest;clearOwnerReview();$("loadQueue").disabled=false;$("loadQueue").textContent="Load review queue";$("adminToken").removeAttribute("aria-invalid");
 ownerMessage("Enter your admin token to load pending apps.");status("adminStatus","");
}
$("ownerBtn").onclick=()=>{$("owner").showModal();resetOwnerLogin()};
$("closeOwner").onclick=()=>$("owner").close();
$("owner").addEventListener("close",()=>{$("adminToken").value="";resetOwnerLogin()});
$("adminToken").oninput=resetOwnerLogin;
function ownerError(e){
 if(e.payload?.code==="invalid_admin_token"||e.message==="Unauthorized")return "Incorrect admin token. Check the token and try again.";
 if(e.payload?.code==="admin_not_configured")return "Owner access is not configured. Set the ADMIN_TOKEN secret in Cloudflare.";
 if(e.name==="TimeoutError"||e.name==="AbortError")return "The review server did not respond. Please retry.";
 if(e instanceof TypeError)return "Could not connect to the review server. Check your connection and retry.";
 return e.message||"Could not load the review queue.";
}
async function loadQueue(){
 const token=ownerToken();if(!token)throw Error("Enter your admin token first.");
 const rows=await api("admin/submissions",undefined,token);
 try{const extra=await api("v2/admin/submissions",undefined,token);rows.push(...extra.map(x=>({...x,v2:true})))}catch{}

 if(!$("owner").open||ownerToken()!==token)return null;
 if(!Array.isArray(rows))throw Error("Invalid review queue response.");
 $("queue").replaceChildren();
 for(const row of rows){
  const item=row.v2?row.package:JSON.parse(row.package),box=el("div",undefined,"queue-item"),actions=el("div",undefined,"actions"),review=el("button","Review","ghost"),reject=el("button","Reject","ghost");
  review.onclick=async()=>{if(row.v2){const r=await fetch("/api/v2/admin/review/"+row.hash,{headers:{Authorization:"Bearer "+ownerToken()}});if(!r.ok){status("adminStatus","Review unavailable",true);return}$("raw").value=await r.text();$("largeApproval").checked=false}else $("raw").value=row.package;$("receipt").value=row.hash;$("sig").value="";status("adminStatus","Review exact source and sign it offline.")};
  reject.onclick=async()=>{if(!window.confirm("Reject this submission?"))return;try{await api(row.v2?"v2/admin/reject":"admin/reject",{hash:row.hash},ownerToken());const count=await loadQueue();if(count!==null)ownerMessage(count?count+" pending app"+(count===1?"":"s")+".":"No pending submissions.","success");status("adminStatus","Rejected")}catch(e){status("adminStatus",ownerError(e),true)}};
  actions.append(review,reject);box.append(el("strong",item.name+" · v"+item.version),el("p",item.description,"muted"),...(row.v2?[el("p",(row.size/1e6).toFixed(2)+" MB · requested allocation "+item.allocation/1e6+" MB · "+(row.reason||"Standard"),"muted")]:[]),actions);$("queue").append(box)
 }
 if(!rows.length)$("queue").append(el("p","No pending submissions.","muted"));
 return rows.length;
}
$("loadQueue").onclick=async()=>{
 const t=ownerToken();
 if(!t){$("adminToken").setAttribute("aria-invalid","true");ownerMessage("Enter your admin token first.","error");$("adminToken").focus();return}
 const id=++ownerRequest;clearOwnerReview();$("adminToken").removeAttribute("aria-invalid");$("loadQueue").disabled=true;$("loadQueue").textContent="Checking token…";ownerMessage("Checking admin token and loading pending apps…");
 try{const count=await loadQueue();if(id!==ownerRequest||count===null)return;ownerMessage(count?"Token accepted. "+count+" pending app"+(count===1?"":"s")+" ready for review.":"Token accepted. No pending submissions.","success")}
 catch(e){if(id!==ownerRequest)return;clearOwnerReview();if(e.payload?.code==="invalid_admin_token"||e.message==="Unauthorized")$("adminToken").setAttribute("aria-invalid","true");ownerMessage(ownerError(e),"error")}
 finally{if(id===ownerRequest){$("loadQueue").disabled=false;$("loadQueue").textContent="Load review queue"}}
};
$("adminToken").onkeydown=e=>{if(e.key==="Enter"){e.preventDefault();$("loadQueue").click()}};
$("raw").oninput=()=>{$("receipt").value=""};
$("saveReviewFile").onclick=()=>{try{const p=valid(JSON.parse($("raw").value));saveFile(encoder.encode($("raw").value),p.id+"-review.json")}catch(e){status("adminStatus",ownerError(e),true)}};
$("publish").onclick=async()=>{try{if(!window.confirm("Publish this signed community package?"))return;const raw=$("raw").value,signature=$("sig").value.trim(),receipt=$("receipt").value;const p=valid(JSON.parse(raw));if(p.sdk===2)await api("v2/admin/publish",{receipt,signature,approveLarge:$("largeApproval").checked},ownerToken());else await api("admin/publish",{raw,signature,...(receipt?{receipt}:{})},ownerToken());status("adminStatus","Published");$("sig").value="";await load();await loadQueue()}catch(e){status("adminStatus",ownerError(e),true)}};
$("revoke").onclick=async()=>{if(!window.confirm("Unlist this app from the catalog? Installed copies will remain."))return;try{await api($("revokeSdk").value==="2"?"v2/admin/revoke":"admin/revoke",{id:$("revokeId").value.trim()},ownerToken());status("adminStatus","Unlisted");await load()}catch(e){status("adminStatus",ownerError(e),true)}};
try{const draft=localStorage.getItem("pi84-studio-draft");if(draft){$("editor").value=draft;validateEditor()}else setEditor(TEMPLATE)}catch{setEditor(TEMPLATE)}
navigate(location.hash==="#studio"?"studio":"store");load();
setInterval(()=>{if(!document.hidden&&!$("studio").hidden&&!aiBusy)refreshAIQuota()},60000);
window.addEventListener("focus",()=>{if(!$("studio").hidden&&!aiBusy)refreshAIQuota()});
