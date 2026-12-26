export const DEFAULT_BYTES=5_000_000, MAX_BYTES=10_000_000;
const IDs=/^[a-z][a-z0-9-]{1,31}$/, KEY=/^[a-z][a-z0-9-]{0,31}$/;
const perms=new Set(["private-data","weather","wikipedia"]);
const ops=new Map([["page",null],["asset",null],["save","private-data"],["load","private-data"],["weather","weather"],["wikipedia","wikipedia"]]);
export const META=["id","name","version","description","author","sdk","icon","publisher","allocation","permissions"];
const exact=(p,keys)=>p&&typeof p==="object"&&!Array.isArray(p)&&Object.keys(p).sort().join(",")===[...keys].sort().join(",");
const text=(v,max,empty=false,multi=false)=>typeof v==="string"&&v.length>=(empty?0:1)&&v.length<=max&&!(multi?/[^ -~\n]/:/[^ -~]/).test(v);
const slug=(v,re=IDs)=>typeof v==="string"&&re.test(v);
const fail=msg=>{throw Error(msg)};
export const summary=p=>Object.fromEntries(META.map(k=>[k,p[k]]));
export function validMeta(p){
 if(!exact(p,META)||!slug(p.id)||!slug(p.publisher)||p.id.startsWith("official-")||p.id.startsWith("dev-")||p.publisher==="pi84-official"||p.sdk!==2||!Number.isInteger(p.version)||p.version<1||p.version>65535||!Number.isInteger(p.allocation)||p.allocation<DEFAULT_BYTES||p.allocation>MAX_BYTES)fail("Invalid SDK 2 metadata");
 for(const [k,n] of [["name",40],["author",32],["description",78]])if(!text(p[k],n))fail("Invalid label");
 if(!Array.isArray(p.icon)||p.icon.length!==8||p.icon.some(r=>typeof r!=="string"||!/^[0-7]{8}$/.test(r)))fail("Invalid icon");
 if(!Array.isArray(p.permissions)||p.permissions.some(a=>!perms.has(a))||new Set(p.permissions).size!==p.permissions.length)fail("Invalid permissions");
 return p;
}
function stable(v){if(Array.isArray(v))return v.map(stable);if(v&&typeof v==="object")return Object.fromEntries(Object.keys(v).sort().map(k=>[k,stable(v[k])]));return v}
export function canonical2(p){validate2(p);const raw=JSON.stringify(stable(p));if(new TextEncoder().encode(raw).length>p.allocation)fail("Package exceeds requested allocation");return raw}
export function validate2(p){
 if(!exact(p,[...META,"pages","assets"]))fail("Invalid SDK 2 schema");validMeta(summary(p));
 if(!Array.isArray(p.pages)||!p.pages.length||p.pages.length>64||!p.assets||typeof p.assets!=="object"||Array.isArray(p.assets)||Object.keys(p.assets).length>64)fail("Invalid pages/assets");
 for(const [k,v] of Object.entries(p.assets))if(!slug(k,KEY)||!text(v,MAX_BYTES,true,true))fail("Invalid text asset");
 const pages=new Set();
 for(const page of p.pages){
  if(!exact(page,["id","title","body","actions"])||!slug(page.id,KEY)||pages.has(page.id)||!text(page.title,32)||!text(page.body,240,true,true)||!Array.isArray(page.actions)||page.actions.length>5)fail("Invalid page");
  pages.add(page.id);
  for(const a of page.actions){
   if(!exact(a,["label","op","arg"])||!text(a.label,32)||!text(a.arg,32,true)||!ops.has(a.op)||(ops.get(a.op)&&!p.permissions.includes(ops.get(a.op))))fail("Invalid action or missing permission");
   if(["save","load","page","asset"].includes(a.op)?!slug(a.arg,KEY):a.arg!=="")fail("Invalid action argument");
  }
 }
 for(const page of p.pages)for(const a of page.actions)if(a.op==="page"&&!pages.has(a.arg)||a.op==="asset"&&!Object.hasOwn(p.assets,a.arg))fail("Unknown action target");
 return p;
}
export const TEMPLATE2={id:"my-notes",name:"My Notes",version:1,description:"Save and read a private note.",author:"Developer",publisher:"my-publisher",sdk:2,icon:["00033000","00333300","03366330","33666633","33666633","03366330","00333300","00033000"],allocation:DEFAULT_BYTES,permissions:["private-data"],pages:[{id:"home",title:"Notes",body:"Keep a note on your Pi.",actions:[{label:"Write note",op:"save",arg:"note"},{label:"Read note",op:"load",arg:"note"}]}],assets:{}};
export const GUIDE2=`Pi84 SDK 2 is declarative, data-only JSON. No scripts, shell, URLs, root access, raw Bluetooth, other app data, API keys or camera access. Output exactly the template schema. SDK 2 has id, name, version, description, author, publisher, sdk:2, icon (8x8 digits 0-7), allocation:5000000 (request up to 10000000 only with owner approval), permissions (private-data, weather, wikipedia), pages (1-64), assets (0-64 plain ASCII text entries). Each page has id,title,body (240 ASCII chars),actions (max five). Each action has label,op,arg. page goes to page ID; asset reads text asset by key; save/load require private-data and a key; weather/wikipedia take user text and require the corresponding permission and empty arg. All operations require a user button press; network uses fixed broker endpoints. No arbitrary code. Preserve publisher and id across updates, bump version. Use only printable ASCII, newlines only in body and assets. Template: ${JSON.stringify(TEMPLATE2)}`;
