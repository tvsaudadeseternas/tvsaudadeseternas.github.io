"""YouTube Data API v3; only public metadata and official embedding IDs."""
import argparse, datetime as dt, json, os, re, urllib.error, urllib.parse, urllib.request
from pathlib import Path
from sync import ROOT, read, save, stamp, normalize, classify, reason, ID, CATEGORIES

KEY=os.environ.get('YOUTUBE_API_KEY','')
MAX_CALLS=700
calls=0

class ApiError(Exception): pass

def api(endpoint, **params):
    global calls
    if not KEY: raise ApiError('Segredo YOUTUBE_API_KEY ausente.')
    if calls>=MAX_CALLS: raise ApiError('Limite de consultas desta execução atingido; continuará no próximo ciclo.')
    calls+=1
    query=urllib.parse.urlencode({**params,'key':KEY})
    try:
        with urllib.request.urlopen('https://www.googleapis.com/youtube/v3/'+endpoint+'?'+query,timeout=25) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise ApiError(f'YouTube API: HTTP {e.code}') from None
    except Exception:
        raise ApiError('Falha de conexão com a API.') from None

def parse_source(raw):
    raw=raw.strip()
    if re.fullmatch(r'UC[\w-]{22}',raw): return 'id',raw
    if re.fullmatch(r'@[\w.\-]+',raw): return 'forHandle',raw
    u=urllib.parse.urlparse(raw)
    if u.scheme!='https' or u.hostname not in ('youtube.com','www.youtube.com','m.youtube.com'): raise ValueError('Use uma URL do YouTube, @nome ou ID UC…')
    parts=[p for p in u.path.split('/') if p]
    playlist=urllib.parse.parse_qs(u.query).get('list',[''])[0]
    if playlist and re.fullmatch(r'[\w-]{10,120}',playlist): return 'playlist',playlist
    if parts and parts[0].startswith('@'): return 'forHandle',parts[0]
    if len(parts)>=2 and parts[0]=='channel' and re.fullmatch(r'UC[\w-]{22}',parts[1]): return 'id',parts[1]
    if len(parts)>=2 and parts[0]=='user': return 'forUsername',parts[1]
    raise ValueError('Use /@nome, /channel/UC…, /user/… ou playlist?list=…')

def duration(s):
    m=re.fullmatch(r'PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?',s or '')
    return sum(int(x or 0)*scale for x,scale in zip(m.groups(),(3600,60,1))) if m else 0

def extract_year(text):
    match=set(int(y) for y in re.findall(r'\b(?:19\d{2}|20\d{2})\b',text or ''))
    return next(iter(match)) if len(match)==1 else None

# Usar períodos como referência quando o episódio não tem data própria.
# Não atribuir ano de estreia a remakes, trailers, homenagens ou bastidores recentes.
MODERN=re.compile(r'\b(?:trailer|teaser|remake|reboot|reencontro|homenagem|aniversario|bastidores|ccxp|react|reacao|remix|edit|making of|se o castelo fosse|todas as vezes que|lista listilha listosa)\b')
CASTELO_SEGMENTS=re.compile(r'\b(?:porteiro|poemas?|lustre do castelo|tibio e peronio|porque sim nao e resposta|ratinho|mau e godofredo|dedolandia|etevaldo|celeste|caipora|morgana|nino|biba|zequinha|pedro|episodio|capitulo|quadro|escovando os dentes|lavar as maos)\b')
PROGRAMS=[(r'\bmundo da lua\b','Séries',1991,1992),(r'\bconfissoes de adolescente\b','Séries',1994,1995),(r'\bglub glub\b','Séries',1991,1999),(r'\bilha ra tim bum\b','Séries',2002,2002),(r'\bra tim bum\b','Séries',1990,1994)]

def historical_context(title, author='', channel_id='', parent=''):
    t=normalize(title).replace('-',' '); a=normalize(author).replace('-',' '); p=normalize(parent).replace('-',' ')
    if MODERN.search(t) or MODERN.search(p): return None
    if re.search(r'\b(?:20[1-9]\d)\b',t): return None
    is_castelo=channel_id=='UCSTzvPF1Fti4v7DBc9WfJGA' or 'castelo ra tim bum' in a or 'castelo ra tim bum' in t or 'castelo ra tim bum' in p
    if is_castelo and (CASTELO_SEGMENTS.search(t) or CASTELO_SEGMENTS.search(p)):
        return {'year':1994,'category':'Séries','period':'1994–1997','year_basis':'period','program':'Castelo Rá-Tim-Bum'}
    for pattern,category,start,end in PROGRAMS:
        if re.search(pattern,t) or re.search(pattern,p):
            # Ilha e Castelo são tratados antes do Rá-Tim-Bum genérico.
            if start==1990 and is_castelo: continue
            return {'year':start,'category':category,'period':f'{start}–{end}' if start!=end else str(start),'year_basis':'period'}
    if re.search(r'\bchiquititas\b',t+' '+p) and re.search(r'\b1997\b',t+' '+p):
        return {'year':1997,'category':'Novelas','period':'1997–2001','year_basis':'period','program':'Chiquititas (versão original)'}
    # Cocoricó atravessa 1996–2009 e versões posteriores: não presumir década.
    return None

def refine(title, desc, playlist, source):
    hint={'category':playlist.get('category') or source.get('category') or '', 'year':playlist.get('year') or source.get('year')}
    out=classify(title,hint)
    title_years=re.findall(r'\b(?:19\d{2}|20\d{2})\b',title)
    if not title_years and not out['year']:
        original=re.search(r'(?:ano(?: de (?:lancamento|producao|exibicao))?|lancado em|exibido em|year of production)\s*[:\-]?\s*((?:19|20)\d{2})',normalize(desc))
        if original: out['year']=int(original[1])
    # Contexto explícito de playlist (por exemplo Chiquititas) supera palavra genérica "capítulo".
    if hint['category'] in CATEGORIES and hint['category']!='Outros': out['category']=hint['category']
    context=historical_context(title,playlist.get('author',''),playlist.get('channel_id',''),playlist.get('title',''))
    if context:
        out['category']=context['category']
        if not title_years and (not out['year'] or playlist.get('year_basis')=='period'):
            out.update(context)
    if MODERN.search(normalize(title).replace('-',' ')) or MODERN.search(normalize(playlist.get('title','')).replace('-',' ')):
        if not title_years: out['year']=None
        out.pop('period',None);out.pop('year_basis',None)
    return out

def playlist_info(p, source):
    s=p['snippet'];t=s['title']; inferred=classify(t,source)
    if 'chiquititas' in t.lower() or 'marisol' in t.lower(): inferred['category']='Novelas'
    known=historical_context(t,s.get('channelTitle',''),s.get('channelId',''))
    if known and not re.search(r'\b(?:19|20)\d{2}\b',t): inferred.update(known)
    elif MODERN.search(normalize(t).replace('-',' ')):
        inferred.update(year=None,category='Memórias')
    return {'id':p['id'],'title':t,'author':s.get('channelTitle',''),'channel_id':s.get('channelId',''),'year':inferred['year'],'category':inferred['category'],'period':inferred.get('period'),'year_basis':inferred.get('year_basis'),'total':p.get('contentDetails',{}).get('itemCount',0)}

def public_video(v):
    status=v.get('status',{});s=v.get('snippet',{});r=v.get('contentDetails',{}).get('regionRestriction',{})
    return status.get('privacyStatus') in ('public','unlisted') and status.get('embeddable') is True and s.get('liveBroadcastContent','none')=='none' and duration(v.get('contentDetails',{}).get('duration'))>0 and 'BR' not in r.get('blocked',[]) and ('allowed' not in r or 'BR' in r['allowed'])

def add_source(cfg, raw, mode, selected):
    kind,key=parse_source(raw)
    if kind=='playlist': mode='playlist';selected=key
    source={'url':raw,'category':'','year':None,'authorized':True,'playlist_mode':mode}
    if selected: source['playlist_id']=selected
    if mode=='playlist' and not selected: raise ValueError('Informe o ID da playlist.')
    old=next((s for s in cfg['sources'] if s['url']==raw),None)
    if old: old.update(source)
    else: cfg['sources'].append(source)

def sync(channel='',mode='discover',playlist=''):
    cfg=read('fontes.json');old=read('catalogo.json');cfg.setdefault('sources',[])
    if channel:
        add_source(cfg,channel,mode,playlist)
        save('fontes.json',cfg)
    if not KEY: raise ApiError('Configure YOUTUBE_API_KEY nos Secrets do GitHub Actions.')
    sources={s['url']:s for s in cfg.get('sources',[]) if s.get('authorized') is True}
    manual={v['id']:v for v in cfg.get('videos',[]) if v.get('authorized') is True and ID.fullmatch(v.get('id',''))};excluded=set(cfg.get('excluded',[]))
    records={v['id']:dict(v) for v in old.get('videos',[])+old.get('review',[])+old.get('unavailable',[]) if v['id'] not in excluded and (v.get('source') in sources or v['id'] in manual)}
    plmap={p['id']:dict(p) for p in old.get('playlists',[]) if p.get('source') in sources}
    discovery=dict(old.get('discovery',{}));errors=[];removed=0
    for url,s in sources.items():
        try:
            kind,key=parse_source(url)
            if kind=='playlist' or s.get('playlist_mode')=='playlist':
                pid=key if kind=='playlist' else s['playlist_id'];p=api('playlists',part='snippet,contentDetails',id=pid).get('items',[])
                if p: plmap[pid]={**plmap.get(pid,{}),**playlist_info(p[0],s),'source':url,'selected':True}
                continue
            cached=discovery.get(url,{})
            if not cached.get('channel_id'):
                found=api('channels',part='snippet,contentDetails',**{kind:key}).get('items',[])
                if not found: raise ApiError('Canal público não encontrado.')
                c=found[0];cached={'channel_id':c['id'],'uploads':c['contentDetails']['relatedPlaylists']['uploads'],'title':c['snippet']['title']}
            # 4 páginas por canal a cada execução, com continuação automática.
            token=cached.get('cursor')
            for _ in range(4):
                result=api('playlists',part='snippet,contentDetails',channelId=cached['channel_id'],maxResults=50,**({'pageToken':token} if token else {}))
                for p in result.get('items',[]):
                    pid=p['id'];previous=plmap.get(pid,{})
                    # Uma playlist explicitamente selecionada não é desativada por outra descoberta.
                    if previous.get('selected') and previous.get('source')!=url and s.get('playlist_mode')!='all': continue
                    plmap[pid]={**previous,**playlist_info(p,s),'source':url,'selected':s.get('playlist_mode')=='all'}
                token=result.get('nextPageToken')
                if not token: break
            cached['cursor']=token;discovery[url]=cached
            # Fontes antigas mantêm o monitoramento de uploads sem varrer toda a história.
            if not s.get('playlist_mode'):
                pid=cached['uploads'];plmap[pid]={**plmap.get(pid,{}),'id':pid,'title':'Uploads — '+cached['title'],'author':cached['title'],'channel_id':cached['channel_id'],'source':url,'selected':True,'category':s.get('category') or 'Outros','year':s.get('year'),'uploads':True}
        except (ApiError,ValueError,KeyError) as e: errors.append(f'Fonte: {url} — {e}')
    # Prioridade aos registros existentes e manuais, por lotes de 50.
    for vid,m in manual.items():
        if vid not in excluded:
            records.setdefault(vid,{'id':vid,'title':'Aguardando metadados','author':'','checked':None})
            records[vid].update({k:m.get(k) for k in ('year','category','broadcaster','duration')})
    def check_batch(ids, p=None):
        nonlocal removed
        fetched=api('videos',part='snippet,contentDetails,status',id=','.join(ids)).get('items',[])
        found={v['id']:v for v in fetched};checked=stamp()
        for vid in ids:
            if vid in excluded: continue
            v=found.get(vid); oldv=records.get(vid)
            if not v or not public_video(v):
                if oldv:
                    if not oldv.get('unavailable'): removed+=1
                    oldv.update(unavailable=True,checked=checked,attempted=checked)
                continue
            s=v['snippet']; rec=oldv or {'id':vid};source_url=p['source'] if p else rec.get('source');source=sources.get(source_url,{})
            context=p or plmap.get(rec.get('playlist_id'),{})
            inferred=refine(s['title'],s.get('description',''),context,source)
            if vid in manual: inferred.update({k:manual[vid].get(k) for k in ('year','category','broadcaster')})
            # Não cadastrar data fora da faixa se for vídeo novo inequivocamente moderno.
            if not oldv and isinstance(inferred.get('year'),int) and not 1980<=inferred['year']<=2009: continue
            rec.pop('period',None);rec.pop('year_basis',None);rec.update(inferred);rec.update(title=s['title'],author=s['channelTitle'],author_url='https://www.youtube.com/channel/'+s['channelId'],duration=duration(v['contentDetails']['duration']),checked=checked,attempted=checked,unavailable=False,source=source_url)
            if p: rec['playlist_id']=p['id'];rec['playlist_title']=p['title']
            records[vid]=rec
    pending=sorted(records,key=lambda v:records[v].get('attempted') or '')[:2000]
    for i in range(0,len(pending),50):
        try: check_batch(pending[i:i+50])
        except ApiError as e: errors.append(str(e));break
    # Rotação de playlists; uma página até 50 por rodada, limite para não exceder a cota diária.
    selected=sorted((p for p in plmap.values() if p.get('selected')),key=lambda p:p.get('last_scan') or '')[:100]
    for p in selected:
        try:
            token=None if p.get('uploads') else p.get('cursor')
            result=api('playlistItems',part='contentDetails',playlistId=p['id'],maxResults=50,**({'pageToken':token} if token else {}))
            ids=list(dict.fromkeys(x.get('contentDetails',{}).get('videoId','') for x in result.get('items',[])))
            ids=[x for x in ids if ID.fullmatch(x) and x not in excluded]
            if ids: check_batch(ids,p)
            p['cursor']=result.get('nextPageToken');p['last_scan']=stamp();p['scanned']=p.get('scanned',0)+len(ids) if token else len(ids)
        except ApiError as e: errors.append(f'Playlist {p["title"]}: {e}');continue
    videos=[];review=[];unavailable=[]
    for v in records.values():
        if v.get('unavailable'): unavailable.append(v);continue
        why=reason(v)
        if not v.get('checked'): why='Disponibilidade ainda não confirmada.'
        if why: review.append({**v,'reason':why})
        else: videos.append(v)
    # Mantém o estado de paginação e os metadados para conferência incremental.
    save('catalogo.json',{'updated':stamp(),'videos':sorted(videos,key=lambda v:v['id']),'review':review,'unavailable':unavailable,'removed':removed,'errors':errors[:100],'sources':list(sources),'playlists':list(plmap.values()),'discovery':discovery,'api_calls':calls})
    print(f'V3: {len(videos)} disponíveis, {len(review)} em revisão, {len(plmap)} playlists identificadas, {calls} consultas, {len(errors)} avisos.')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--channel',default='');p.add_argument('--mode',choices=['discover','all','playlist'],default='discover');p.add_argument('--playlist',default='');args=p.parse_args()
    try: sync(args.channel,args.mode,args.playlist)
    except (ApiError,ValueError) as e: raise SystemExit(str(e))
