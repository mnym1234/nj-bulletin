const {readFileSync}=require('node:fs');
const {resolve}=require('node:path');
const {runInNewContext}=require('node:vm');
const assert=require('node:assert/strict');
const target=process.argv[2]||resolve(__dirname,'index.html');
const script=readFileSync(target,'utf8').match(/<script>([\s\S]*?)<\/script>/)[1];
const stamp=new Date().toISOString();
const make=(id,title,extra={})=>({id,title,source:'Test',date:stamp.slice(0,10),url:`https://example.com/${id}`,c:1,...extra});
const rows=[
 make('local','Wayne resource',{scope:'county',counties:['Passaic'],c:0}),
 make('joint','Joint resource',{scope:'county',counties:['Bergen','Passaic']}),
 make('state','State program',{scope:'state',counties:['Passaic']}),
 make('federal','Federal program',{scope:'federal'}),
 make('legacy','Legacy resource'),
 make('unknown','Unknown resource',{scope:'unknown',counties:['Bergen']}),
];
const data={updated:stamp,sources:{Test:{ok:true}},items:rows};
const key='njbulletin-daily';
const settle=()=>new Promise(resolve=>setImmediate(resolve));
async function boot({stored={},response=data,storageFails=false}={}){
 const nodes=new Map(),memory=new Map(Object.entries(stored));
 let fetches=0;
 const get=id=>{
  if(!nodes.has(id))nodes.set(id,{value:id==='period'?'90':'',textContent:'',innerHTML:'',querySelectorAll(selector){
   if(this[selector]?.html===this.innerHTML)return this[selector].buttons;
   const rx=selector==='button'?/data-cat="(\d+)"/g:/data-save="([^"]+)"/g;
   const key=selector==='button'?'cat':'save';
   const buttons=[...this.innerHTML.matchAll(rx)].map(m=>({dataset:{[key]:m[1].replaceAll('&amp;','&')}}));
   this[selector]={html:this.innerHTML,buttons};return buttons;
  }});
  return nodes.get(id);
 };
 const localStorage={getItem:k=>memory.get(k)??null,setItem:(k,v)=>{if(storageFails)throw Error('quota');memory.set(k,v)}};
 runInNewContext(script,{document:{getElementById:get},navigator:{},location:{protocol:'https:'},localStorage,
  fetch:async()=>{fetches++;if(response instanceof Error)throw response;return {ok:true,json:async()=>response}},
  URL,AbortController,setTimeout,clearTimeout});
 await settle();
 return {get,memory,fetches:()=>fetches,setResponse:r=>{response=r}};
}
(async()=>{
 let {get,memory,fetches}=await boot();
 const html=()=>get('results').innerHTML;
 assert.match(html(),/Legacy resource/);assert.match(html(),/Federal program/);
 get('county').value='Passaic';get('county').onchange();
 assert.match(html(),/Wayne resource/);assert.match(html(),/Yerel duyuru/);assert.match(html(),/Joint resource/);
 assert.doesNotMatch(html(),/State program|Federal program|Legacy resource|Unknown resource/);
 assert.match(get('status').textContent,/^2 duyuru/);
 get('period').onchange();assert.equal(fetches(),1);
 get('results').querySelectorAll('[data-save]')[0].onclick();assert.ok(JSON.parse(memory.get('njbulletin-fav')).local);
 get('county').value='Bergen';get('county').onchange();
 assert.match(html(),/Joint resource/);assert.doesNotMatch(html(),/Wayne resource|Unknown resource/);
 get('mode').onclick();assert.match(html(),/Bergen County/);
 get('nav').querySelectorAll('button')[5].onclick();assert.match(html(),/Wayne resource/);
 get('q').value='zzzz';get('q').oninput();assert.doesNotMatch(html(),/Wayne resource/);
 ({get,memory}=await boot({stored:{[key]:JSON.stringify(data)},response:{...data,items:[]}}));
 assert.match(html(),/Wayne resource/);assert.match(get('status').textContent,/Son kayıt gösteriliyor/);
 assert.deepEqual(JSON.parse(memory.get(key)),data);
 ({get}=await boot({stored:{[key]:'{"updated":"bad"}'},response:Error('offline')}));
 assert.match(html(),/NJHelps/);assert.equal(get('mode').textContent,'Canlı duyurular');
 get('mode').onclick();assert.equal(get('mode').textContent,'Kaynak rehberi');
 ({get}=await boot({storageFails:true}));assert.match(html(),/Wayne resource/);
 const retry=await boot({response:Error('offline')});get=retry.get;
 retry.setResponse(data);await get('refresh').onclick();
 assert.match(html(),/Wayne resource/);assert.equal(get('mode').textContent,'Kaynak rehberi');
 console.log('PASS: county & multi-county, scope/legacy isolation, category 0, guide, favorites/search, dates/no extra request, validation/cache, offline label/recovery, storage failure');
})().catch(e=>{console.error(e);process.exitCode=1});
