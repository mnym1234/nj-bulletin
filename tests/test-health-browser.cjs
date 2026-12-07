const assert=require('node:assert/strict');
const {chromium,devices}=require('playwright');
const {createServer}=require('node:http');
const {readFileSync}=require('node:fs');
const {resolve}=require('node:path');
const html=readFileSync(process.argv[2]||resolve(__dirname,'..','health.html'));
const server=createServer((_req,res)=>{res.setHeader('Content-Type','text/html; charset=utf-8');res.end(html)});
(async()=>{
 await new Promise((resolve,reject)=>server.listen(0,'127.0.0.1',resolve).on('error',reject));
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox']});
 try{
  const context=await browser.newContext(devices['iPhone 13']);
  const page=await context.newPage();
  const checks={'data_integrity':{ok:true},'payload_budget':{ok:true},'netlify_quota':{ok:null}};
  const base={checked_at:new Date().toISOString(),last_successful_update:new Date().toISOString(),status:'degraded',checks,sources:{
    'Sussex County':{ok:true,count:3},'Bergen County':{ok:false,reason:'timeout'}
  }};
  let healthy=false;
  await page.route('https://raw.githubusercontent.com/**',route=>route.fulfill({status:200,headers:{'access-control-allow-origin':'*'},json:healthy?{...base,status:'healthy',sources:{'Sussex County':{ok:true},'Bergen County':{ok:true}}}:base}));
  await page.goto('http://127.0.0.1:'+server.address().port);
  await page.getByRole('status').getByText('Kısmi sorun',{exact:false}).waitFor();
  await page.getByRole('list',{name:'Yayıncıların durumu'}).getByText('Zaman aşımı',{exact:false}).waitFor();
  await page.getByRole('list',{name:'Sistem kontrolleri'}).getByText('Netlify kullanım kotası').waitFor();
  assert.ok(await page.getByRole('link',{name:'NJ Bulletin ana sayfası'}).isVisible());
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'mobile layout fits viewport');
  healthy=true;
  await page.getByRole('button',{name:'Durumu yenile'}).click();
  await page.getByRole('status').getByText('Haber akışı güncel',{exact:false}).waitFor();
  assert.equal(await page.locator('#active').textContent(),'2 / 2');
  await context.close();
  console.log('PASS: mobile Chromium health panel, source failure and refresh, quota labels, layout');
 }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exitCode=1}).finally(()=>server.close());
