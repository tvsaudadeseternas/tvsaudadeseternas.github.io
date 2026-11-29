"""Modo local: servidor HTTP e sincronização enquanto o computador estiver ligado."""
import http.server
import threading
import time
import webbrowser
import json
from functools import partial
from sync import ROOT, sync, save, feed_url, ID, CATEGORIES

lock=threading.Lock()
def synchronize():
    if not lock.acquire(blocking=False): return
    try: sync()
    except Exception as e: print('Sincronização:',e)
    finally: lock.release()

class LocalHandler(http.server.SimpleHTTPRequestHandler):
    def do_POST(self):
        if self.path!='/local-config' or self.headers.get('Origin')!='http://127.0.0.1:8765':
            self.send_error(403); return
        try:
            n=int(self.headers.get('Content-Length','0'))
            if not 0<n<=1_000_000: raise ValueError('Tamanho inválido')
            cfg=json.loads(self.rfile.read(n)); sources=cfg['sources'];videos=cfg['videos'];excluded=cfg.get('excluded',[])
            if not all(isinstance(x,list) for x in [sources,videos,excluded]) or len(sources)>100 or len(videos)>10000: raise ValueError('Limite inválido')
            for s in sources:
                feed_url(s['url'])
                if s.get('authorized') is not True: raise ValueError('Fonte não confirmada')
                if s.get('category') not in ['']+CATEGORIES: raise ValueError('Categoria inválida')
                if s.get('year') is not None and (not isinstance(s['year'],int) or not 1980<=s['year']<=2009): raise ValueError('Ano inválido')
            for v in videos:
                if v.get('authorized') is not True or not ID.fullmatch(v.get('id','')) or not isinstance(v.get('year'),int) or not 1980<=v['year']<=2009 or v.get('category') not in CATEGORIES: raise ValueError('Vídeo inválido')
            if not all(isinstance(x,str) and ID.fullmatch(x) for x in excluded): raise ValueError('Exclusão inválida')
            save('fontes.json',cfg)
            threading.Thread(target=synchronize,daemon=True).start()
            self.send_response(200);self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(b'{"ok":true}')
        except (ValueError,KeyError,TypeError,AttributeError): self.send_error(400,'Configuracao invalida')

def background():
    while True:
        synchronize()
        time.sleep(6*60*60)

if __name__=='__main__':
    httpd=http.server.ThreadingHTTPServer(('127.0.0.1',8765),partial(LocalHandler,directory=str(ROOT)))
    threading.Thread(target=background,daemon=True).start()
    webbrowser.open('http://127.0.0.1:8765')
    print('TV Saudades Eternas: http://127.0.0.1:8765 — feche esta janela para desligar.')
    httpd.serve_forever()
