"""Catálogo de URLs; não baixa, extrai ou retransmite mídia."""
import datetime as dt
import json
import re
import urllib.request
import urllib.parse
import urllib.error
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / 'docs'
CATEGORIES = ['Desenhos','Comerciais','Filmes','Séries','Novelas','Auditório','Música','Esportes','Jornalismo','Memórias','Outros']
ID = re.compile(r'^[\w-]{11}$', re.ASCII)
NS = {'a':'http://www.w3.org/2005/Atom','yt':'http://www.youtube.com/xml/schemas/2015'}

def stamp(): return dt.datetime.now(dt.timezone.utc).isoformat()

def read(name): return json.loads((ROOT/name).read_text(encoding='utf-8'))

def save(name, data):
    p = ROOT/name
    temp = p.with_suffix('.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2)+'\n',encoding='utf-8')
    temp.replace(p)

def fetch(url):
    request = urllib.request.Request(url, headers={'User-Agent':'TV-Saudades-Eternas/2.0','Accept':'application/json, application/atom+xml, text/xml'})
    with urllib.request.urlopen(request, timeout=15) as response:
        return response.read(2_000_000)

def feed_url(source):
    raw = source.strip()
    if re.fullmatch(r'UC[\w-]{22}',raw):
        return 'https://www.youtube.com/feeds/videos.xml?channel_id='+raw
    u=urllib.parse.urlparse(raw)
    if u.scheme!='https' or u.hostname not in ('youtube.com','www.youtube.com','m.youtube.com'):
        raise ValueError('Fonte inválida')
    match=re.fullmatch(r'/channel/(UC[\w-]{22})/?',u.path)
    if match: return 'https://www.youtube.com/feeds/videos.xml?channel_id='+match[1]
    playlist=urllib.parse.parse_qs(u.query).get('list',[''])[0]
    if u.path=='/playlist' and re.fullmatch(r'[\w-]{10,120}', playlist):
        return 'https://www.youtube.com/feeds/videos.xml?playlist_id='+playlist
    raise ValueError('Informe ID UC… ou URL de canal/playlist')

def normalize(text):
    import unicodedata
    return ''.join(c for c in unicodedata.normalize('NFD',text.lower()) if not unicodedata.combining(c))

def classify(title, hint):
    years=set(re.findall(r'\b(?:19\d{2}|20\d{2})\b',title))
    year=int(next(iter(years))) if len(years)==1 else (hint.get('year') if not years else None)
    t=normalize(title)
    rules=[('Comerciais',r'comercia|propaganda|vinheta'),('Filmes',r'filme|longa.metragem|cinema'),('Desenhos',r'desenho|animacao|tv colosso'),('Novelas',r'novela|capitulo'),('Auditório',r'auditorio|domingo legal|faustao|silvio santos|gugu'),('Séries',r'serie|chaves|chapolin|episodio'),('Música',r'musica|videoclipe|\bclipe\b'),('Esportes',r'futebol|copa do mundo|formula 1'),('Jornalismo',r'jornal|reportagem|noticia'),('Memórias',r'nostalgia|memorias|infancia')]
    category=next((c for c,p in rules if re.search(p,t)),hint.get('category') or 'Outros')
    broadcaster=re.search(r'\b(globo|sbt|record|band|manchete|cultura|rede tv)\b',title,re.I)
    return {'year':year,'category':category,'broadcaster':broadcaster.group(0) if broadcaster else ''}

def reason(v):
    if not isinstance(v.get('year'),int) or not 1980<=v['year']<=2009: return 'Ano original precisa de confirmação (1980–2009).'
    if v.get('category') not in CATEGORIES or v.get('category')=='Outros': return 'Categoria precisa de confirmação.'
    if v['category']=='Filmes' and (not isinstance(v.get('duration'),int) or v['duration']<2400 or re.search(r'trailer|teaser|trecho',v.get('title',''),re.I)): return 'Confirme que é um filme completo e informe duração.'
    return None

def metadata(video_id):
    url='https://www.youtube.com/oembed?'+urllib.parse.urlencode({'url':'https://www.youtube.com/watch?v='+video_id,'format':'json'})
    return json.loads(fetch(url))

def sync():
    cfg=read('fontes.json'); old=read('catalogo.json'); errors=[]; removed=0
    sources={s['url']:s for s in cfg.get('sources',[]) if s.get('authorized') is True}
    manual={v['id']:v for v in cfg.get('videos',[]) if v.get('authorized') is True and ID.fullmatch(v.get('id',''))}
    excluded=set(cfg.get('excluded',[])); records={}
    for v in old.get('videos',[])+old.get('review',[])+old.get('unavailable',[]):
        if v['id'] in excluded: continue
        if v.get('source') in sources or v['id'] in manual: records[v['id']]=dict(v)
    for source, hint in sources.items():
        try:
            root=ET.fromstring(fetch(feed_url(source)))
            for entry in root.findall('a:entry',NS):
                vid=entry.findtext('yt:videoId',default='',namespaces=NS)
                if not ID.fullmatch(vid) or vid in excluded: continue
                title=entry.findtext('a:title',default='',namespaces=NS)
                if vid not in records: records[vid]={'id':vid,'source':source,'misses':0,'checked':None}
                v=records[vid];v['source']=source;v['title']=title
                v.update(classify(title,hint))
                v['author']=entry.findtext('a:author/a:name',default='Canal do YouTube',namespaces=NS)
                v['author_url']=entry.findtext('a:author/a:uri',default=source,namespaces=NS)
        except Exception as e: errors.append(f'Fonte {source}: {type(e).__name__}'); continue
    for vid,m in manual.items():
        if vid in excluded: continue
        v=records.setdefault(vid,{'id':vid,'title':'Aguardando metadados','author':'Canal do YouTube','author_url':'','misses':0,'checked':None})
        v.update({k:m.get(k) for k in ('year','category','broadcaster','duration')})
    # Rotação incremental, no máximo 100 consultas por ciclo; falhas transitórias não excluem nada.
    pending=sorted(records.values(),key=lambda v:v.get('attempted') or '')[:100]
    for v in pending:
        vid=v['id']; v['attempted']=stamp()
        try:
            m=metadata(vid)
            if not m.get('title') or not m.get('author_name'): raise ValueError('Metadados incompletos')
            v.update(title=m['title'],author=m['author_name'],author_url=m.get('author_url',''),checked=stamp(),misses=0)
            if vid not in manual and v.get('source') in sources: v.update(classify(v['title'],sources[v['source']]))
        except urllib.error.HTTPError as e:
            if e.code in (401,404,410):
                v['misses']=v.get('misses',0)+1
                if v['misses']==2: removed+=1
            else: errors.append(f'Vídeo {vid}: HTTP {e.code}, mantido para nova tentativa')
        except Exception as e: errors.append(f'Vídeo {vid}: {type(e).__name__}, mantido para nova tentativa')
    videos=[]; review=[]; unavailable=[]
    for v in records.values():
        if v.get('misses',0)>=2: unavailable.append(v); continue
        why=reason(v)
        if not v.get('checked'): why='Disponibilidade ainda não confirmada.'
        if why: review.append({**v,'reason':why})
        else: videos.append(v)
    result={'updated':stamp(),'videos':sorted(videos,key=lambda v:v['id']),'review':review,'unavailable':unavailable,'removed':removed,'errors':errors[:100],'sources':list(sources)}
    save('catalogo.json',result)
    print(f'Catálogo: {len(videos)} aprovados; {len(review)} em revisão; {len(unavailable)} indisponíveis; {len(errors)} avisos.')

if __name__=='__main__': sync()
