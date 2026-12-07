const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const target=process.argv[2]||path.join(__dirname,'..','health.html');
const src=fs.readFileSync(target,'utf8').match(/<script>([\s\S]*?)<\/script>/)[1];
const recent=new Date(Date.now()-3600000).toISOString();
const stale=new Date(Date.now()-49*3600000).toISOString();
const make=()=>({textContent:'',children:[],disabled:false,appendChild(child){this.children.push(child)},replaceChildren(){this.children=[]},addEventListener(_,fn){this.click=fn}});
async function boot(health,feed){
 const nodes=new Map(),calls=[];
 function get(id){if(!nodes.has(id))nodes.set(id,make());return nodes.get(id)}
 vm.runInNewContext(src,{
  document:{getElementById:get,createElement:make},
  fetch:async url=>{calls.push(url);const data=url.endsWith('/health.json')?health:feed;if(data instanceof Error)throw data;return {ok:!!data,json:async()=>data}},
  Intl,AbortController,setTimeout,clearTimeout,
 });
 for(let i=0;i<10&&get('refresh').disabled;i++)await new Promise(setImmediate);
 assert.equal(get('refresh').disabled,false,'refresh finished');
 assert.ok(calls.every(url=>url.startsWith('https://raw.githubusercontent.com/mnym1234/nj-bulletin/main/')));
 return {get,calls};
}
(async()=>{
 const normal={checked_at:recent,status:'healthy',last_successful_update:recent,sources:{NJEDA:{ok:true,count:3}}};
 {
  const {get,calls}=await boot(normal,null);
  assert.match(get('status').textContent,/Normal/);
  assert.equal(get('active').textContent,'1 / 1');
  assert.equal(get('sources').children[0].children[1].textContent,'Erişilebilir · 3 duyuru');
  assert.equal(get('checks-panel').hidden,true);
  assert.equal(calls.length,1);
  await get('refresh').click();
  assert.equal(calls.length,2);
 }
 {
  const payload='<img src=x onerror=alert(1)>';
  const {get}=await boot({...normal,status:'degraded',sources:{[payload]:{ok:false,error:'internal diagnostic file /tmp/private'},Local:{ok:true,errors:2}},checks:{netlify_quota:{status:'unknown'},integrity:{ok:true},secret:{ok:false}}},null);
  assert.match(get('status').textContent,/Kısmi sorun/);
  assert.equal(get('failures').textContent,'2');
  assert.equal(get('sources').children[0].children[0].textContent,payload);
  assert.equal(get('sources').children[0].children[1].textContent,'Erişilemedi');
  assert.equal(get('checks').children.length,2);
  assert.equal(get('checks-panel').hidden,false);
 }
 {
  const {get}=await boot({...normal,last_successful_update:stale},null);
  assert.match(get('status').textContent,/48 saattir/);
  assert.match(get('updated').textContent,/ ET/);
 }
 {
  const {get}=await boot({...normal,last_successful_update:stale,status:'unavailable',checked_at:stale},null);
  assert.match(get('status').textContent,/Kısmi sorun/);
  assert.doesNotMatch(get('status').textContent,/Akışa erişilemiyor/);
 }
 {
  const {get,calls}=await boot(new Error('offline'),{updated:recent,sources:{'Legacy query':{ok:true}}});
  assert.match(get('status').textContent,/Durum bilinmiyor/);
  assert.equal(get('checked').textContent,'Doğrulanmadı');
  assert.equal(get('active').textContent,'1 / 1 kontrol*');
  assert.equal(calls.length,2);
 }
 {
  const {get}=await boot({status:'unavailable',checked_at:recent},null);
  assert.match(get('status').textContent,/Akışa erişilemiyor/);
 }
 {
  const {get}=await boot(new Error('offline'),new Error('offline'));
  assert.match(get('status').textContent,/Durum bilinmiyor/);
  assert.equal(get('sources').children.length,0);
 }
 console.log('PASS: health panel healthy, stale, partial, offline, legacy, safe rendering and optional checks');
})().catch(error=>{console.error(error);process.exitCode=1});
