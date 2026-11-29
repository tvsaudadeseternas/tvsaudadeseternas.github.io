import unittest
import tempfile
import json
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
import sync as module
from sync import classify, reason, feed_url

class TestCatalog(unittest.TestCase):
    def test_comerciais(self): self.assertEqual(classify('Comerciais Globo 1995',{}),{'year':1995,'category':'Comerciais','broadcaster':'Globo'})
    def test_ambiguo(self): self.assertIsNone(classify('Filme 1998 restaurado 2025',{})['year'])
    def test_fora_periodo(self): self.assertIsNotNone(reason({'year':2012,'category':'Filmes','duration':5400}))
    def test_filme(self):
        self.assertIsNone(reason({'year':2002,'category':'Filmes','duration':5400,'title':'Filme completo'}))
        self.assertIsNotNone(reason({'year':2002,'category':'Filmes','duration':None,'title':'Filme completo'}))
    def test_source(self): self.assertIn('channel_id=UC',feed_url('UC'+'A'*22))
    def test_host_validation(self):
        with self.assertRaises(ValueError): feed_url('https://example.com/channel/UC'+'A'*22)
    def test_catalog_removes_only_after_two_confirmations(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(module,'ROOT',Path(tmp)):
            module.save('fontes.json',{'sources':[],'videos':[{'id':'abcdefghijk','year':1995,'category':'Filmes','duration':5400,'authorized':True}],'excluded':[]})
            module.save('catalogo.json',{'videos':[],'review':[]})
            with patch.object(module,'metadata',return_value={'title':'Filme completo','author_name':'Fonte teste','author_url':'https://www.youtube.com/channel/UC'+'A'*22}):
                module.sync()
            self.assertEqual(len(module.read('catalogo.json')['videos']),1)
            with patch.object(module,'metadata',side_effect=HTTPError('test',503,'',{},None)):
                module.sync()
            self.assertEqual(len(module.read('catalogo.json')['videos']),1)
            with patch.object(module,'metadata',side_effect=HTTPError('test',404,'',{},None)):
                module.sync(); self.assertEqual(len(module.read('catalogo.json')['videos']),1)
                module.sync(); self.assertEqual(len(module.read('catalogo.json')['videos']),0)
            self.assertEqual(len(module.read('catalogo.json')['unavailable']),1)

if __name__=='__main__': unittest.main()
