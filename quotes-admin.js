"use strict";
const el=id=>document.getElementById(id);
const fields="op,ticker,date,field,old,value,source,reason".split(",");
const queue=[];
const bytes=s=>new TextEncoder().encode(s);
// Same compact, sorted, ASCII JSON as approvals.encode. Form values stay strings.
const encode=obj=>JSON.stringify(obj,Object.keys(obj).sort()).replace(/[\u007f-\uffff]/g,c=>"\\u"+c.charCodeAt(0).toString(16).padStart(4,"0"));
const digest=async line=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes(line))),v=>v.toString(16).padStart(2,"0")).join("");
function parseCSV(text){
 const rows=[];let row=[],cell="",quoted=false,closed=false;
 for(let i=0;i<text.length;i++){
  let c=text[i];
  if(quoted){
   if(c!=='"') cell+=c;
   else if(text[i+1]==='"'){cell+='"';i++}
   else {quoted=false;closed=true}
  }else if(c===","||c==="\n"||c==="\r"){
   row.push(cell);cell="";closed=false;
   if(c!==","){rows.push(row);row=[];if(c==="\r"&&text[i+1]==="\n")i++}
  }else if(c==='"'&&!cell&&!closed)quoted=true;
  else if(closed||c==='"')throw Error("CSV 引號錯誤");
  else cell+=c;
 }
 if(quoted)throw Error("CSV 引號未結束");
 if(row.length||cell||closed)rows.push([...row,cell]);
 if(JSON.stringify(rows.shift())!==JSON.stringify(fields)||!rows.length)throw Error("請檢查標題與資料列");
 return rows.map(r=>{
  if(r.length!==fields.length)throw Error("CSV 欄數錯誤");
  return check(Object.fromEntries(fields.map((k,i)=>[k,r[i].trim()])));
 });
}
function check(r){
 const number=v=>v!==""&&Number.isFinite(Number(v))&&Number(v)>=0;
 if(!["lock","correct","revoke"].includes(r.op)||!Array.from(el("field").options).some(o=>o.value===r.field)||
 !/^[A-Z0-9.^=-]+$/.test(r.ticker)||!/^\d{4}-\d\d-\d\d$/.test(r.date)||r.date<"2025-12-31"||r.date>"2026-12-31"||
 !number(r.value)||!r.reason||!r.source||(r.op==="correct"&&!number(r.old)))throw Error("請核對欄位、數值、來源及原因");
 return r;
}
function bind(id,fn){el(id).onclick=async()=>{
 try{el("status").textContent="";await fn();el("preview").textContent=queue.map(r=>JSON.stringify(r)).join("\n")}
 catch(e){el("status").textContent=e.message}
}}
bind("add",()=>queue.push(check(Object.fromEntries(fields.map(k=>[k,el(k).value.trim()])))));
bind("clear",()=>queue.length=0);
bind("import",async()=>queue.push(...parseCSV(await el("csv").files[0].text())));
el("history").onchange=async()=>{el("past").textContent=(await el("history").files[0].text()).split(/\r?\n/).filter(Boolean).map(s=>JSON.stringify(JSON.parse(s).record)).join("\n")};
bind("sign",async()=>{
 if((location.protocol!=="file:"&&location.hostname!=="127.0.0.1")||window.top!==window.self)throw Error("請從可信任的本機檔案開啟");
 const file=el("history").files[0], batch=queue.slice();
 if(Boolean(file)===el("empty").checked||!batch.length||!el("key").files.length)throw Error("請確認日誌、待簽清單和私鑰");
 const lines=file?(await file.text()).trimEnd().split(/\r?\n/):[];
 let previous=lines.length?await digest(lines.at(-1)):"";
 const pem=await el("key").files[0].text();el("key").value="";
 if(JSON.stringify(batch)!==JSON.stringify(queue))throw Error("待簽清單已變更，請重新核對");
 const der=Uint8Array.from(atob(pem.replace(/-----[^-]+-----|\s/g,"")),c=>c.charCodeAt(0));
 const key=await crypto.subtle.importKey("pkcs8",der,"Ed25519",false,["sign"]);
 der.fill(0);
 if(JSON.stringify(batch)!==JSON.stringify(queue))throw Error("待簽清單已變更，請重新核對");
 if(!confirm("確認簽署畫面所列 "+batch.length+" 筆操作？"))return;
 for(const row of batch){
  const record=encode({...row,previous,time:new Date().toISOString()});
  const sig=await crypto.subtle.sign("Ed25519",key,bytes(record));
  const line='{"record":'+record+',"signature":"'+btoa(String.fromCharCode(...new Uint8Array(sig)))+'"}';
  lines.push(line);previous=await digest(line);
 }
 const a=document.createElement("a");a.href=URL.createObjectURL(new Blob([lines.join("\n")+"\n"]));a.download="approvals.jsonl";a.click();
 setTimeout(()=>URL.revokeObjectURL(a.href),10000);
 el("status").textContent="已產生簽核檔。請核對後提交完整日誌，請勿提交私鑰。";
});
