import json, urllib.request, urllib.parse, datetime, pathlib, concurrent.futures, xml.etree.ElementTree as ET, email.utils, re
P = pathlib.Path('news.json')
old = json.loads(P.read_text()) if P.exists() else {'items': []}
now = datetime.datetime.now(datetime.timezone.utc)
cutoff = (now-datetime.timedelta(days=90)).date().isoformat()
patterns = {
 1: r'housing assistance|rental assistance|housing voucher|affordable housing|energy assistance|food assistance|nutrition assistance|medicaid|child care assistance|snap benefits|head start',
 2: r'small business (?:grant|loan|assistance|development|program)|business grants?|entrepreneur|microloan|economic development|tax credit|funding opportunity',
 3: r'apprenticeship|workforce development|vocational training|job training|career training|training grants?',
 4: r'minimum wage|overtime pay|paid leave|employment authorization|adjustment of status|immigration benefit|visa bulletin|income tax|tax deduction|tax filing|tax return|taxpayer|work permit'
}
exclude = r'sunshine act meetings?|restricted area|military exercise|airworthiness|airspace|antidumping|countervailing duty|disaster declaration|major disaster|wildfires|fishery|fisheries'
local = r'new jersey|passaic county|bergen county|essex county|morris county'
def classify(x):
 t = x.get('title','').lower(); d = x.get('desc','').lower(); s=t+' '+d
 if re.search(exclude,t): return None
 if x.get('source') == 'NJEDA': return 2
 if x.get('source') == 'Federal Register' and x.get('type') == 'Notice' and not re.search(local,s) and not re.search(r'funding opportunity|grant program|application|benefits|taxpayer|employment authorization|visa bulletin',t): return None
 for c,p in patterns.items():
  if re.search(p,t): return c
 if re.search(local,s):
  for c,p in patterns.items():
   if re.search(p,s): return c
 return None

def get(url):
 with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'NJ Bulletin public news reader/2.0'}),timeout=25) as r: return r.read()
def federal(term):
 params=[('conditions[term]',term),('conditions[publication_date][gte]',cutoff),('per_page','50'),('order','newest')]+[('fields[]',f) for f in ['document_number','title','abstract','html_url','publication_date','type','effective_on','comments_close_on']]
 j=json.loads(get('https://www.federalregister.gov/api/v1/documents.json?'+urllib.parse.urlencode(params)))
 return [dict(id=x['document_number'],title=x['title'],desc=x.get('abstract') or '',url=x['html_url'],date=x['publication_date'],type=x.get('type'),effective=x.get('effective_on'),deadline=x.get('comments_close_on'),source='Federal Register') for x in j['results']]
def rss(url,source):
 root=ET.fromstring(get(url)); out=[]
 for x in root.findall('.//item'):
  link=x.findtext('link'); date=x.findtext('pubDate'); title=x.findtext('title')
  if not link or not date or not title: continue
  try: day=email.utils.parsedate_to_datetime(date).date().isoformat()
  except (ValueError,TypeError): continue
  if day>=cutoff: out.append(dict(id=link,title=title,desc='',url=link,date=day,source=source,type='Duyuru'))
 return out
jobs=[(t,lambda t=t:federal(t)) for t in ['housing assistance','small business grants','apprenticeship','employment authorization','adjustment of status','income tax','minimum wage','New Jersey','workforce development','child care assistance','energy assistance']]
jobs.append(('NJEDA RSS',lambda:rss('https://www.njeda.gov/feed/','NJEDA')))
items={}; status={}
def add(rows):
 for x in rows:
  c=classify(x)
  if c and x.get('date','')>=cutoff: items[x['id']]={**x,'c':c}
add(old.get('items',[]))
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
 for name,f in [(n,pool.submit(fn)) for n,fn in jobs]:
  try:
   rows=f.result(); add(rows); status[name]={'ok':True,'count':sum(classify(x) is not None for x in rows)}
  except Exception as e: status[name]={'ok':False,'error':str(e)}
if not any(x['ok'] for x in status.values()): raise SystemExit('All sources failed; previous file preserved')
P.write_text(json.dumps({'updated':now.isoformat(),'sources':status,'items':sorted(items.values(),key=lambda x:x['date'],reverse=True)},ensure_ascii=False,indent=2),encoding='utf-8')
