import json, re, hashlib, datetime as dt, pathlib, urllib.request, urllib.parse, urllib.robotparser
from html.parser import HTMLParser
from zoneinfo import ZoneInfo
ROOT=pathlib.Path(__file__).resolve().parents[1]
TODAY=dt.datetime.now(ZoneInfo('Europe/Rome')).date().isoformat()
UA='NeiParaggiCalendar/1.0'
import html, csv, io, unicodedata
import time, xml.etree.ElementTree as ET
from collections import deque, Counter
last_request={}
class Parser(HTMLParser):
 def __init__(self): super().__init__(); self.active=False; self.buf=''; self.data=[]; self.links=[]; self.feeds=[]
 def handle_starttag(self,tag,attrs):
  a=dict(attrs)
  if tag=='script' and a.get('type')=='application/ld+json': self.active=True; self.buf=''
  if tag=='a' and a.get('href'): self.links.append(a['href'])
  if tag=='link' and a.get('href') and a.get('type') in ('application/rss+xml','application/atom+xml'): self.feeds.append(a['href'])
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
class NoRedirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self, req, fp, code, msg, headers, newurl):return None
opener=urllib.request.build_opener(NoRedirect())
robots={}
def fetch(url, hops=0):
 if hops>5:raise ValueError("Troppi redirect")
 if urllib.parse.urlsplit(url).scheme != "https":raise ValueError("URL non HTTPS")
 p=urllib.parse.urlsplit(url);base=p.scheme+'://'+p.netloc
 if base not in robots:
  r=urllib.robotparser.RobotFileParser(base+'/robots.txt')
  try:
   with opener.open(urllib.request.Request(r.url,headers={'User-Agent':UA}),timeout=10) as response:r.parse(response.read(500000).decode('utf-8','replace').splitlines())
  except urllib.error.HTTPError as ex:
   if ex.code==404:r.parse([])
   else:raise
  robots[base]=r
 if not robots[base].can_fetch(UA,url):raise ValueError('robots.txt non consente accesso')
 delay=max(1.0,robots[base].crawl_delay(UA) or 0)
 if delay>15:raise ValueError('Crawl-delay troppo elevato per questo aggiornamento')
 time.sleep(max(0,delay-(time.monotonic()-last_request.get(base,0))))
 last_request[base]=time.monotonic()
 try:
  with opener.open(urllib.request.Request(url,headers={'User-Agent':UA}),timeout=20) as r:
   body=r.read(3000000).decode('utf-8','replace')
 except urllib.error.HTTPError as ex:
  if ex.code in (301,302,303,307,308) and ex.headers.get('Location'):
   return fetch(urllib.parse.urljoin(url,ex.headers['Location']),hops+1)
  raise
 page=Parser().parse(body);page.url=url
 if body.lstrip().startswith('<?xml') or body.lstrip().startswith(('<rss','<feed')):
  try:
   root=ET.fromstring(body)
   for item in root.iter():
    if item.tag.split('}')[-1] in ('item','entry'):
     for child in item:
      if child.tag.split('}')[-1]=='link':page.links.append(child.get('href') or child.text or '')
  except ET.ParseError:pass
 return page
def norm(s):return re.sub(r'[^\w]+',' ',str(s).lower()).strip()
REGIONS='Abruzzo,Basilicata,Calabria,Campania,Emilia-Romagna,Friuli-Venezia Giulia,Lazio,Liguria,Lombardia,Marche,Molise,Piemonte,Puglia,Sardegna,Sicilia,Toscana,Trentino-Alto Adige,Umbria,Valle d’Aosta,Veneto'.split(',')
# Public geographical reference, derived from ISTAT by OpenDataSicilia.
GEO_URL='https://raw.githubusercontent.com/opendatasicilia/comuni-italiani/main/dati/comuni.csv'
GEO={}
GEO_STATUS='not loaded'
def geo_norm(v):
 return norm(''.join(c for c in unicodedata.normalize('NFKD',str(v or '')) if not unicodedata.combining(c)))
def load_geo():
 global GEO_STATUS
 try:
  with urllib.request.urlopen(urllib.request.Request(GEO_URL,headers={'User-Agent':UA}),timeout=25) as r: data=r.read(8000000).decode('utf-8-sig')
  reader=csv.DictReader(io.StringIO(data),delimiter=csv.Sniffer().sniff(data[:4096],delimiters=',;').delimiter)
  index={}
  for row in reader:
   town=row['comune']; region=next((x for x in REGIONS if geo_norm(x)==geo_norm(row['den_reg'])),None)
   if town and region:index.setdefault(geo_norm(town),[]).append((town,region,row['sigla'],row['den_prov']))
  if len(index)<7000:raise ValueError('archivio incompleto')
  GEO.update(index);GEO_STATUS=f'{len(index)} denominazioni'
 except Exception as ex:GEO_STATUS=str(ex)[:180]
def geography(e,src):
 loc=e.get('location');loc=loc if isinstance(loc,dict) else {'name':loc} if isinstance(loc,str) else {}
 a=loc.get('address');a=a if isinstance(a,dict) else {'streetAddress':a} if isinstance(a,str) else {}
 town=a.get('addressLocality'); region=next((r for r in REGIONS if geo_norm(r)==geo_norm(a.get('addressRegion'))),None)
 hint=region or src.get('region'); province=geo_norm(a.get('addressRegion')) if not region else ''
 for value in (town,loc.get('name'),a.get('streetAddress')):
  if not isinstance(value,str):continue
  # Only exact names or comma-separated address components; no title guessing.
  for part in [value]+value.split(','):
   part=re.sub(r'^\s*\d{5}\s+','',part.strip());part=re.sub(r'\s*\([^)]*\)\s*$','',part)
   matches=GEO.get(geo_norm(part),[])
   matches=[m for m in matches if (not hint or m[1]==hint) and (not province or province in (geo_norm(m[2]),geo_norm(m[3])))]
   if len(matches)==1:return (*matches[0][:3],loc,a)
 if isinstance(town,str) and town.strip() and hint in REGIONS:return town,hint,'',loc,a
 raise ValueError('comune mancante o ambiguo' if not town else 'regione non riconosciuta')
def approved_poster(e,url,src):
 # Only explicitly approved, event-specific poster URLs; never assume image metadata grants rights.
 entries=src.get('approvedPosters',{})
 if not isinstance(entries,dict):return {}
 event_url=urllib.parse.urljoin(url,str(e.get('url') or url))
 approved=entries.get(event_url)
 if isinstance(approved,str) and urllib.parse.urlsplit(approved).scheme=='https' and urllib.parse.urlsplit(approved).hostname:
  return {'posterUrl':approved,'posterAuthorized':True}
 return {}
def convert(e,url,src):
 name=e.get('name');start=str(e.get('startDate',''))[:10];end=str(e.get('endDate') or start)[:10]
 if not isinstance(name,str) or not name.strip():raise ValueError('titolo mancante')
 town,region,province,loc,a=geography(e,src)
 try:dt.date.fromisoformat(start);dt.date.fromisoformat(end)
 except ValueError:raise ValueError("data non valida")
 if end<start:raise ValueError("intervallo non valido")
 key=hashlib.sha256((norm(name)+'|'+norm(town)+'|'+start).encode()).hexdigest()[:20]
 if 'Cancelled' in str(e.get('eventStatus')) or 'Postponed' in str(e.get('eventStatus')):return {'id':key,'cancelled':True}
 if end<TODAY:raise ValueError("evento passato")
 geo=loc.get('geo') or {};lat=lon=None
 try:
  lat=float(geo['latitude']);lon=float(geo['longitude'])
  if not (35<=lat<=48 and 6<=lon<=19):lat=lon=None
 except (ValueError,TypeError,KeyError):pass
 n=norm(name);cat='Sagre' if 'sagra' in n else 'Mercatini' if 'mercat' in n else 'Feste' if 'festa' in n else 'Cultura';link=urllib.parse.urljoin(url,str(e.get('url') or url));link=link if link.startswith('https://') else url
 description=html.unescape(re.sub(r'<[^>]+>', ' ', str(e.get('description') or '')));description=' '.join(description.split())[:600]
 schedule=e.get('eventSchedule');schedule=schedule if isinstance(schedule,dict) else {}
 days=schedule.get('byDay',[]);days=[days] if isinstance(days,str) else days
 weekdays=[i for i,n in enumerate(['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday']) if any(str(d).endswith(n) for d in days)]
 offers=e.get('offers');offers=offers if isinstance(offers,dict) else {}
 cost='Gratuito' if e.get('isAccessibleForFree') is True or str(offers.get('price')) in ('0','0.0','0.00') else 'Da verificare'
 def clean(v):
  return ' '.join(html.unescape(re.sub(r'<[^>]+>',' ',v)).split())[:300] if isinstance(v,str) else ''
 org=e.get('organizer');org=org if isinstance(org,dict) else {}
 extra={k:v for k,v in dict(address=clean(a.get('streetAddress')),province=province,organizer=clean(org.get('name')),phone=clean(org.get('telephone')),email=clean(org.get('email')),hours=' – '.join(x for x in [clean(schedule.get('startTime')),clean(schedule.get('endTime'))] if x)).items() if v}
 return dict(id=key,name=name,town=town,region=region,start=start,end=end,lat=lat,lon=lon,category=cat,icon={'Sagre':'🍴','Mercatini':'🛍️','Feste':'🎉','Cultura':'🏛️'}[cat],weekdays=weekdays, scheduleUncertain=(cat=='Mercatini' and start!=end and not weekdays),cost=cost,description=description,source=link,sourceName=src['name'],**extra,**approved_poster(e,url,src))
def enrich(event, page, url, src):
 # Match the exact event, never transfer information from unrelated listings.
 for raw in page.events():
  if norm(raw.get('name')) != norm(event['name']):continue
  if str(raw.get('startDate',''))[:10] != event['start']:continue
  candidate=convert(raw,getattr(page,"url",url),src)
  if not candidate or candidate.get('cancelled') or norm(candidate.get('town'))!=norm(event['town']):continue
  for k in ('address','organizer','phone','email','hours','posterUrl','posterAuthorized'):
   if candidate.get(k):event[k]=candidate[k]
  if candidate.get('cost')!='Da verificare':event['cost']=candidate['cost']
  # Publish a factual summary rather than copying editorial prose.
  performers=raw.get('performer') or []; performers=performers if isinstance(performers,list) else [performers]
  names=[str(x.get('name'))[:120] for x in performers if isinstance(x,dict) and x.get('name')]
  children=raw.get('subEvent') or []; children=children if isinstance(children,list) else [children]
  program=[str(x['name'])[:180] for x in children if isinstance(x,dict) and isinstance(x.get('name'),str)]
  if names:program.append('Artisti: '+', '.join(names)[:300])
  if program:event['program']=program[:20]
  if len(candidate.get('description',''))>len(event.get('description','')):event['description']=candidate['description']
  event['detailSource']=url
  break
 return event

def main():
 load_geo()
 old=json.loads((ROOT/'eventi.json').read_text());events={e['id']:e for e in old if e.get('source') and e['end']>=TODAY};report=[];cancelled=set()
 for src in json.loads((ROOT/'fonti.json').read_text()):
  found=set();errors=[];visited=set();detail_pages={};raw_count=0;rejected=0;reasons=Counter();queue=deque([(src['url'],0)]);base=urllib.parse.urlsplit(src['url']).netloc
  while queue and len(visited)<(10 if src.get("candidate") else 24):
   url,depth=queue.popleft()
   if url in visited:continue
   visited.add(url)
   try:page=fetch(url)
   except Exception as ex:
    errors.append(str(ex)[:160])
    if depth==0 or getattr(ex,'code',None) in (403,429,503):break
    continue
   detail_pages[url]=page
   actual=page.url
   for raw in page.events():
    raw_count+=1
    try:e=convert(raw,actual,src)
    except (TypeError,ValueError,AttributeError) as ex:
     reasons[str(ex)[:100]]+=1;e=None
    if not e:rejected+=1;continue
    if e.get('cancelled'):cancelled.add(e['id'])
    else:
     previous=events.get(e['id'],{})
     if previous.get('posterAuthorized') is True and previous.get('source')==e.get('source') and not e.get('posterUrl'):
      e.update(posterAuthorized=True,posterUrl=previous.get('posterUrl'))
     if len(previous.get('description',''))>len(e.get('description','')):e['description']=previous['description']
     events[e['id']]={**previous,**e};found.add(e['id'])
   if depth>=2:continue
   candidates=[]
   for href in page.feeds+page.links:
    link=urllib.parse.urljoin(actual,href).split('#')[0];parts=urllib.parse.urlsplit(link)
    if parts.scheme!='https' or parts.netloc.removeprefix("www.")!=urllib.parse.urlsplit(actual).netloc.removeprefix("www.") or link in visited:continue
    if re.search(r'\.(jpg|png|pdf|zip|webp|svg)$',parts.path,re.I):continue
    if href in page.feeds or re.search(r'sagr|fest|event|mercatin|fier|manifestaz|appuntament|calendari|weekend|feed|rss',parts.path,re.I):candidates.append(link)
   for link in dict.fromkeys(candidates):
    if len(queue)<60:queue.append((link,depth+1))
  checked=0;enriched=0
  for key in sorted(found | {k for k,e in events.items() if e.get("sourceName")==src["name"]}):
   event=events[key];url=event.get('source','');parts=urllib.parse.urlsplit(url)
   if parts.scheme!='https' or parts.netloc.removeprefix('www.')!=base.removeprefix('www.'):continue
   if url not in detail_pages:
    if checked>=24:continue
    checked+=1
    try:detail_pages[url]=fetch(url)
    except Exception as ex:
     errors.append(str(ex)[:160])
     if getattr(ex,'code',None) in (403,429,503):break
     continue
   try:
    enrich(event,detail_pages[url],url,src)
    enriched+=bool(event.get('detailSource'))
   except (ValueError,TypeError,AttributeError):continue
  report.append(dict(detailPages=checked,enriched=enriched,name=src['name'],found=len(found),pages=len(visited),structured=raw_count,rejected=rejected,rejectionReasons=dict(reasons),posters=sum(bool(events[k].get("posterAuthorized") and events[k].get("posterUrl")) for k in found),errors=list(dict.fromkeys(errors))[:8]))
 for k in cancelled:events.pop(k,None)
 (ROOT/'eventi.json').write_text(json.dumps(sorted(events.values(),key=lambda e:e['start']),ensure_ascii=False,indent=2)+'\n')
 (ROOT/'aggiornamento.json').write_text(json.dumps(dict(date=dt.datetime.now(dt.timezone.utc).isoformat(),total=len(events),geographyReference=GEO_STATUS,posters=sum(bool(e.get("posterAuthorized") and e.get("posterUrl")) for e in events.values()),regions={r:sum(e.get("region")==r for e in events.values()) for r in REGIONS},sources=report),ensure_ascii=False,indent=2)+'\n')
if __name__=='__main__':main()
