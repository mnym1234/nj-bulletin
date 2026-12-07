import json, urllib.request, urllib.parse, datetime, pathlib, concurrent.futures, xml.etree.ElementTree as ET, email.utils
P=pathlib.Path('news.json'); old=json.loads(P.read_text()) if P.exists() else {'items':[]}; now=datetime.datetime.now(datetime.timezone.utc); cutoff=(now-datetime.timedelta(days=90)).date().isoformat()
def get(url):
 with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'NJ Bulletin public news reader/1.0'}),timeout=25) as r:return r.read()
def federal(term,c):
 params=[('conditions[term]',term),('conditions[publication_date][gte]',cutoff),('per_page','50'),('order','newest')]+[('fields[]',f) for f in ['document_number','title','abstract','html_url','publication_date','type','effective_on','comments_close_on']]
 j=json.loads(get('https://www.federalregister.gov/api/v1/documents.json?'+urllib.parse.urlencode(params)))
 return [dict(id=x['document_number'],c=c,title=x['title'],desc=x.get('abstract') or '',url=x['html_url'],date=x['publication_date'],type=x.get('type'),effective=x.get('effective_on'),deadline=x.get('comments_close_on'),source='Federal Register') for x in j['results']]
def rss(url,c,source):
 root=ET.fromstring(get(url)); out=[]
 for x in root.findall('.//item'):
  link=x.findtext('link'); date=x.findtext('pubDate'); title=x.findtext('title')
  if not link or not date or not title:continue
  day=email.utils.parsedate_to_datetime(date).date().isoformat()
  if day>=cutoff:out.append(dict(id=link,c=c,title=title,desc='',url=link,date=day,source=source,type='Duyuru'))
 return out
jobs=[(t,lambda t=t,c=c:federal(t,c)) for t,c in [('housing assistance',1),('small business',2),('apprenticeship',3),('immigration',4),('tax',4),('minimum wage',4)]]
jobs += [('NJEDA RSS',lambda:rss('https://www.njeda.gov/feed/',2,'NJEDA'))]
items={x['id']:x for x in old['items'] if x.get('date','')>=cutoff}; status={}
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
 for name,f in [(n,pool.submit(fn)) for n,fn in jobs]:
  try:
   rows=f.result();items.update({x['id']:x for x in rows});status[name]={'ok':True,'count':len(rows)}
  except Exception as e:status[name]={'ok':False,'error':str(e)}
P.write_text(json.dumps({'updated':now.isoformat(),'sources':status,'items':sorted(items.values(),key=lambda x:x['date'],reverse=True)},ensure_ascii=False,indent=2))
if not any(x['ok'] for x in status.values()):raise SystemExit('All sources failed')
