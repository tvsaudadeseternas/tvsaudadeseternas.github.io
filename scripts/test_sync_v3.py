import unittest, tempfile
from pathlib import Path
from unittest.mock import patch
import sync_v3 as v3
import sync as base

class CatalogTest(unittest.TestCase):
    def test_handle(self): self.assertEqual(v3.parse_source('https://www.youtube.com/@sbt/playlists'),('forHandle','@sbt'))
    def test_playlist(self): self.assertEqual(v3.parse_source('https://www.youtube.com/playlist?list=PL1234567890'),('playlist','PL1234567890'))
    def test_duration(self): self.assertEqual(v3.duration('PT1H30M10S'),5410)
    def test_classification(self):
        self.assertEqual(v3.refine('Chiquititas - capítulo 2','',{'year':1997,'category':'Novelas'},{})['year'],1997)
        self.assertEqual(v3.refine('Filme completo','Ano de lançamento: 1995',{},{} )['year'],1995)
        self.assertEqual(v3.refine('Filme 2023','',{'year':1995,'category':'Filmes'},{})['year'],2023)
    def test_import(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(base,'ROOT',Path(folder)), patch.object(v3,'KEY','dummy'):
            base.save('fontes.json',{'sources':[],'videos':[],'excluded':[]});base.save('catalogo.json',{'videos':[]})
            def api(name,**kw):
                if name=='channels':return {'items':[{'id':'UC'+'A'*22,'snippet':{'title':'Canal Teste'},'contentDetails':{'relatedPlaylists':{'uploads':'UU'+'A'*22}}}]}
                if name=='playlists':return {'items':[{'id':'PL1234567890','snippet':{'title':'Filmes 1995','channelTitle':'Canal Teste','channelId':'UC'+'A'*22},'contentDetails':{'itemCount':1}}]}
                if name=='playlistItems':return {'items':[{'contentDetails':{'videoId':'abc12345678'}}]}
                if name=='videos':return {'items':[{'id':'abc12345678','snippet':{'title':'Filme completo','channelId':'UC'+'A'*22,'channelTitle':'Canal Teste','liveBroadcastContent':'none'},'status':{'privacyStatus':'public','embeddable':True},'contentDetails':{'duration':'PT1H30M'}}]}
            with patch.object(v3,'api',side_effect=api): v3.sync('https://www.youtube.com/@test','all')
            d=base.read('catalogo.json');self.assertEqual(len(d['videos']),1);self.assertEqual(d['videos'][0]['year'],1995);self.assertEqual(len(d['playlists']),1)

if __name__=='__main__':unittest.main()
