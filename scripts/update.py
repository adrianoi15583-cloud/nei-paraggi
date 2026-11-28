import json, re, hashlib, datetime as dt, pathlib, urllib.request, urllib.parse, urllib.robotparser
from html.parser import HTMLParser
from zoneinfo import ZoneInfo
ROOT=pathlib.Path(__file__).resolve().parents[1]
TODAY=dt.datetime.now(ZoneInfo('Europe/Rome')).date().isoformat()
UA='NeiParaggiCalendar/0.3'
class Parser(HTMLParser):
 def __init__(self): super().__init__(); self.active=False; self.buf=''; self.data=[]; self.links=[]
 def handle_starttag(self,tag,attrs):
  a=dict(attrs)
  if tag=='script' and a.get('type')=='application/ld+json': self.active=True; self.buf=''
  if tag=='a' and a.get('href'): self.links.append(a['href'])
 def handle_data(self,d):
  if self.active:self.buf+=d
 def handle_endtag(self,t):
  if t=='script' and self.active:
   self.active=False
   try:self.data.append(json.loads(self.buf))
   except ValueError:pass
 def parse(self,s):self.feed(s);return self
 def events(self):
  def walk(x):
   if isinstance(x,list):
    for y in x:yield from walk(y)
   elif isinstance(x,dict):
    typ=x.get('@type',[]);typ=[typ] if isinstance(typ,str) else typ
    if any(str(t).split('/')[-1].endswith('Event') for t in typ):yield x
    for y in x.values():yield from walk(y)
  yield from walk(self.data)
robots={}
def fetch(url):
 p=urllib.parse.urlsplit(url);base=p.scheme+'://'+p.netloc
 if base not in robots:
  r=urllib.robotparser.RobotFileParser(base+'/robots.txt');r.read();robots[base]=r
 if not robots[base].can_fetch(UA,url):raise ValueError('robots.txt non consente accesso')
 with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':UA}),timeout=12) as r:return Parser().parse(r.read(3000000).decode('utf-8','replace'))
def norm(s):return re.sub(r'[^\w]+',' ',str(s).lower()).strip()
REGIONS='Abruzzo,Basilicata,Calabria,Campania,Emilia-Romagna,Friuli-Venezia Giulia,Lazio,Liguria,Lombardia,Marche,Molise,Piemonte,Puglia,Sardegna,Sicilia,Toscana,Trentino-Alto Adige,Umbria,Valle d’Aosta,Veneto'.split(',')
def convert(e,url,src):
 name=e.get('name');loc=e.get('location');loc=loc if isinstance(loc,dict) else {};a=loc.get('address');a=a if isinstance(a,dict) else {};town=a.get('addressLocality');region=a.get('addressRegion');region=next((r for r in REGIONS if norm(r)==norm(region)),None) or src.get('region');start=str(e.get('startDate',''))[:10];end=str(e.get('endDate') or start)[:10]
 if not all(isinstance(x,str) and x.strip() for x in [name,town,region]):return
 try:dt.date.fromisoformat(start);dt.date.fromisoformat(end)
 except ValueError:return
 if end<start:return
 key=hashlib.sha256((norm(name)+'|'+norm(town)+'|'+start).encode()).hexdigest()[:20]
 if 'Cancelled' in str(e.get('eventStatus')) or 'Postponed' in str(e.get('eventStatus')):return {'id':key,'cancelled':True}
 if end<TODAY:return
 geo=loc.get('geo') or {};lat=lon=None
 try:
  lat=float(geo['latitude']);lon=float(geo['longitude'])
  if not (35<=lat<=48 and 6<=lon<=19):lat=lon=None
 except (ValueError,TypeError,KeyError):pass
 n=norm(name);cat='Sagre' if 'sagra' in n else 'Mercatini' if 'mercat' in n else 'Feste' if 'festa' in n else 'Cultura';link=urllib.parse.urljoin(url,str(e.get('url') or url));link=link if link.startswith('https://') else url
 return dict(id=key,name=name,town=town,region=region,start=start,end=end,lat=lat,lon=lon,category=cat,icon={'Sagre':'🍴','Mercatini':'🛍️','Feste':'🎉','Cultura':'🏛️'}[cat],cost='Da verificare',description=f'{cat}: appuntamento a {town}. Consulta la fonte per programma, orari e conferma.',source=link,sourceName=src['name'])
def main():
 old=json.loads((ROOT/'eventi.json').read_text());events={e['id']:e for e in old if e.get('source') and e['end']>=TODAY};report=[];cancelled=set()
 for src in json.loads((ROOT/'fonti.json').read_text()):
  count=0;errors=[]
  try:
   page=fetch(src['url']); pages=[(src['url'],page)];base=urllib.parse.urlsplit(src['url']).netloc
   links=list(dict.fromkeys(urllib.parse.urljoin(src['url'],x).split('#')[0] for x in page.links));links=[x for x in links if urllib.parse.urlsplit(x).netloc==base and re.search(r'/[^/]*(sagra|festa|evento|mercatin|fiera)[^/]+',urllib.parse.urlsplit(x).path,re.I) and x!=src['url']][:12]
   for link in links:
    try:pages.append((link,fetch(link)))
    except Exception as ex:errors.append(str(ex)[:120])
   for url,p in pages:
    for raw in p.events():
     e=convert(raw,url,src)
     if e:
      if e.get('cancelled'):cancelled.add(e['id'])
      else:events[e['id']]=e;count+=1
  except Exception as ex:errors.append(str(ex)[:160])
  report.append(dict(name=src['name'],found=count,errors=errors[:5]))
 for k in cancelled:events.pop(k,None)
 (ROOT/'eventi.json').write_text(json.dumps(sorted(events.values(),key=lambda e:e['start']),ensure_ascii=False,indent=2)+'\n')
 (ROOT/'aggiornamento.json').write_text(json.dumps(dict(date=dt.datetime.now(dt.timezone.utc).isoformat(),total=len(events),sources=report),ensure_ascii=False,indent=2)+'\n')
if __name__=='__main__':main()
