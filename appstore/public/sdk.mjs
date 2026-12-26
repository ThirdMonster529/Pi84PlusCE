const ID=/^[a-z][a-z0-9-]{1,31}$/;
export function valid(p){
  if(!p||typeof p!=="object"||Array.isArray(p)||Object.keys(p).sort().join(",")!=="author,board,description,icon,id,name,sdk,version"||typeof p.id!=="string"||!ID.test(p.id)||p.id.startsWith("official-")||p.id.startsWith("dev-")||p.sdk!==1||!Number.isInteger(p.version)||p.version<1||p.version>65535)throw Error("Invalid package");
  for(const [key,max] of [["name",40],["description",78],["author",32]])if(typeof p[key]!=="string"||p[key].length<1||p[key].length>max||/[^ -~]/.test(p[key]))throw Error("Invalid label");
  if(!Array.isArray(p.icon)||p.icon.length!==8||p.icon.some(r=>typeof r!=="string"||!/^[0-7]{8}$/.test(r))||!Array.isArray(p.board)||p.board.length!==8||p.board.some(r=>typeof r!=="string"||!/^[#.SG*]{10}$/.test(r)))throw Error("Invalid grid");
  const grid=p.board.join("");if([...grid].filter(x=>x==="S").length!==1||[...grid].filter(x=>x==="G").length!==1||[...grid].filter(x=>x==="*").length>12)throw Error("Invalid objectives");
  const seen=new Set([grid.indexOf("S")]),q=[...seen];while(q.length){const i=q.pop(),x=i%10,y=Math.floor(i/10);for(const [a,b] of [[x+1,y],[x-1,y],[x,y+1],[x,y-1]]){const j=b*10+a;if(a>=0&&a<10&&b>=0&&b<8&&grid[j]!=="#"&&!seen.has(j)){seen.add(j);q.push(j)}}}
  if([...grid].some((t,i)=>(t==="G"||t==="*")&&!seen.has(i)))throw Error("Unreachable objective");
  return p;
}

// Stable source bytes for offline signing and verified updates.
export function canonical(p){valid(p);return JSON.stringify(Object.fromEntries(Object.keys(p).sort().map(k=>[k,p[k]])))}
export const PALETTE=["#111c2d","#3455d1","#60a5fa","#a5f3fc","#d1fae5","#fbbf24","#fff4bc","#fa7185"];
export const SDK_GUIDE=`Pi84 SDK 1 is a declarative, data-only grid game format, not JavaScript, Python or native code. Output one JSON object with exactly these keys:
id: lowercase slug /^[a-z][a-z0-9-]{1,31}$/; name: 1-40 printable ASCII chars; author: 1-32; description: 1-78; sdk: integer 1; version: integer 1-65535; icon: exactly 8 strings, each 8 digits 0-7; board: exactly 8 strings, each 10 chars from # . S G * (no spaces). # wall, . floor, S unique start, G unique goal, * collectible (0-12). Every star and goal must be reachable from S via four-direction moves without crossing walls. Win by collecting all stars then reaching G. No scripts, permissions, commands, network, filesystem, API keys, HTML or extra fields. Existing package ID must stay unchanged when editing. Use printable ASCII only. The runtime controls movement, graphics and storage. Example: a maze with reachable goal. Built-in IDs star-courier and crystal-maze are reserved.`;
export const TEMPLATE={id:"my-maze",name:"My Maze",version:1,description:"Collect the stars and reach the goal.",author:"Developer",sdk:1,icon:["00055000","00555500","05566550","55666655","05566550","00555500","00055000","00000000"],board:["##########","#S..*....#","#.###.##.#","#...#....#","###.#.##.#","#*..#..*.#","#.....#G.#","##########"]};
