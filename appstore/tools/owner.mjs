// Local/offline Pi84 owner tooling. Never upload keys or send them to a model.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import {createPrivateKey,createPublicKey,generateKeyPairSync,randomBytes,sign,verify} from "node:crypto";
import {canonical} from "../public/sdk.mjs";
import {canonical2,DEFAULT_BYTES,MAX_BYTES} from "../public/sdk2.mjs";

const root=process.env.PI84_OWNER_DIR || path.join(os.homedir(),".pi84-community-owner");
const privatePath=path.join(root,"community-private.pem");
const publicPath=path.join(root,"community-public.pem");
const tokenPath=path.join(root,"admin-token.txt");
function writeNew(file,contents,mode=0o600){
  fs.writeFileSync(file,contents,{mode,flag:"wx"});
}
function privateFile(file){
  const st=fs.lstatSync(file);
  if(!st.isFile() || st.nlink!==1 || (process.platform!=="win32"&&
    (st.uid!==process.getuid()||(st.mode&0o077)!==0)))throw Error("Unsafe owner secret file");
  return fs.readFileSync(file);
}
function publicInfo(key){
  if(key.asymmetricKeyType!=="ed25519")throw Error("Expected Ed25519");
  const der=key.export({format:"der",type:"spki"});
  if(der.length!==44||der.subarray(0,12).toString("hex")!=="302a300506032b6570032100")throw Error("Unexpected public key encoding");
  return der.subarray(12).toString("base64");
}
function publicKey(){return createPublicKey(fs.readFileSync(publicPath))}
function init(){
  // Fail rather than replace or reuse an existing key. Never overwrite.
  fs.mkdirSync(root,{mode:0o700});
  const {privateKey,publicKey}=generateKeyPairSync("ed25519");
  writeNew(privatePath,privateKey.export({format:"pem",type:"pkcs8"}));
  writeNew(publicPath,publicKey.export({format:"pem",type:"spki"}),0o644);
  writeNew(tokenPath,randomBytes(32).toString("base64url")+"\n");
  console.error("Created a separate owner key and admin token in "+root);
  console.error("Back up this folder privately. Never share its private key or token.");
  console.log(publicInfo(publicKey)); // Only the public key is printed.
}
function signPackage(file,large=false){
  const info=fs.statSync(file);
  if(!info.isFile()||info.size<1||info.size>MAX_BYTES)throw Error("Invalid review file size");
  const raw=fs.readFileSync(file), p=JSON.parse(raw.toString("utf8"));
  if(!raw.equals(Buffer.from(p.sdk===2?canonical2(p):canonical(p),"utf8")))throw Error("Review file is not the exact canonical package; re-export it");
  if(p.sdk===2&&p.allocation>DEFAULT_BYTES&&!large)throw Error("For requested allocation above 5 MB, use --approve-large after review");
  if(["star-courier","crystal-maze"].includes(p.id))throw Error("Built-in ID is reserved");
  const privateKey=createPrivateKey(privateFile(privatePath));
  const pub=publicKey();
  if(publicInfo(createPublicKey(privateKey))!==publicInfo(pub))throw Error("Owner keys do not match");
  const signature=sign(null,raw,privateKey);
  if(signature.length!==64||!verify(null,raw,pub,signature))throw Error("Signature failed self-check");
  console.log(signature.toString("base64"));
}
try{
  const [command,...args]=process.argv.slice(2);
  if(command==="init"&&args.length===0)init();
  else if(command==="public"&&args.length===0)console.log(publicInfo(publicKey()));
  else if(command==="admin-token"&&args.length===0)process.stdout.write(privateFile(tokenPath));
  else if(command==="sign"&&args.length===2&&["--approve","--approve-large"].includes(args[1]))signPackage(args[0],args[1]==="--approve-large");
  else throw Error("Usage: node appstore/tools/owner.mjs init | public | admin-token | sign <review.json> --approve");
}catch(e){console.error(e.message);process.exitCode=1}
