const {chromium,devices}=require('playwright');
const {readFileSync}=require('node:fs');
const {resolve}=require('node:path');
const {createServer}=require('node:http');
const assert=require('node:assert/strict');
const index=readFileSync(process.argv[2]||resolve(__dirname,'index.html'));
const updated=new Date().toISOString();
const actual=process.env.NJB_LIVE_FIXTURE?JSON.parse(readFileSync(process.env.NJB_LIVE_FIXTURE,'utf8')):null;
const make=(id,title,scope,counties,c=1)=>({id,title,scope,counties,c,date:updated.slice(0,10),url:'https://example.com/',source:'Test'});
const items=[make('a','Passaic Only','county',['Passaic'],0),make('b','Bergen and Passaic','county',['Bergen','Passaic']),make('c','Federal Only','federal',[])];
const server=createServer((_,r)=>{r.setHeader('Content-Type','text/html; charset=UTF-8');r.end(index)});
(async()=>{
 await new Promise((ok,reject)=>server.listen(0,'127.0.0.1',ok).on('error',reject));
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox']});
 try{
  const context=await browser.newContext(devices['iPhone 13']);
  const page=await context.newPage();
  const origin='http://127.0.0.1:'+server.address().port;
  let fail=false;
  await page.route('https://raw.githubusercontent.com/**',r=>fail
    ?r.abort()
    :r.fulfill({status:200,headers:{'access-control-allow-origin':'*'},json:{updated,items}}));
  await page.goto(origin);
  await page.getByRole('heading',{name:'Federal Only'}).waitFor();
  const county=page.getByLabel('County filtresi');
  await county.selectOption('Passaic');
  assert.equal(await page.getByRole('heading',{name:'Federal Only'}).count(),0);
  await page.getByRole('heading',{name:'Passaic Only'}).waitFor();
  await page.getByRole('heading',{name:'Bergen and Passaic'}).waitFor();
  await page.locator('article').filter({hasText:'Passaic Only'}).getByRole('button',{name:'Favori'}).click();
  await county.selectOption('Bergen');
  assert.equal(await page.getByRole('heading',{name:'Passaic Only'}).count(),0);
  await page.getByRole('button',{name:'Favoriler'}).click();
  await page.getByRole('heading',{name:'Passaic Only'}).waitFor();
  await page.getByRole('button',{name:'Tümü'}).click();
  await page.getByRole('button',{name:'Kaynak rehberi'}).click();
  await page.getByRole('heading',{name:'Bergen County'}).waitFor();
  await page.getByRole('button',{name:'Canlı duyurular'}).click();
  await county.selectOption('');
  fail=true;
  await page.getByRole('button',{name:'Güncelle'}).click();
  await page.getByRole('status').getByText('Son kayıt gösteriliyor',{exact:false}).waitFor();
  await page.getByRole('heading',{name:'Federal Only'}).waitFor();
  await page.evaluate(()=>localStorage.clear());
  await page.reload();
  await page.getByRole('heading',{name:'NJHelps'}).waitFor();
  await page.getByRole('button',{name:'Canlı duyurular'}).waitFor();
  if(actual){
   const actualContext=await browser.newContext(devices['iPhone 13']);
   try{
    const p=await actualContext.newPage();
    await p.route('https://raw.githubusercontent.com/**',r=>r.fulfill({status:200,headers:{'access-control-allow-origin':'*'},json:actual}));
    await p.goto(origin);
    await p.locator('article h3').first().waitFor();
    await p.locator('#period').selectOption('90');
    for(const region of ['Bergen','Essex','Hudson','Morris','Passaic','Sussex','Union','Warren']){
     const expected=actual.items.filter(x=>x.scope==='county'&&x.counties?.includes(region)).map(x=>x.title);
     assert.ok(expected.length,region+' should have collected items');
     await p.getByLabel('County filtresi').selectOption(region);
     assert.deepEqual(await p.locator('article h3').allTextContents(),expected);
    }
    console.log('PASS: actual feed to mobile Chromium, all eight county filters');
   }finally{await actualContext.close()}
  }
  console.log('PASS: Chromium mobile emulation, county selector, local-only matches, favorites, county guide, cache fallback, and initial offline guide label');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1}).finally(()=>server.close());
