import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from bs4 import BeautifulSoup
import server as s

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.old=s.DB
        s.DB=Path(self.tmp.name)/"test.sqlite3"
        s.init()
    def tearDown(self):
        s.DB=self.old
        self.tmp.cleanup()
    def w(self,kind="price",selector="#price",phrase=""):
        return dict(name="Test",url="https://www.iana.org/",kind=kind,selector=selector,phrase=phrase)
    def parse(self,h,w): return s.extract(BeautifulSoup(h,"html.parser"),w)
    def test_price(self):
        self.assertEqual(self.parse('<div id="price">₹ 1,499</div>',self.w()),"₹ 1,499")
    def test_meta(self):
        self.assertEqual(self.parse('<meta property="product:price:amount" content="99"><meta property="product:price:currency" content="INR">',self.w(selector="")),"INR 99")
    def test_jsonld(self):
        self.assertEqual(self.parse('<script type="application/ld+json">{"@type":"Product","offers":{"@type":"Offer","price":42,"priceCurrency":"INR"}}</script>',self.w(selector="")),"INR 42")
    def test_phrase(self):
        w=self.w("phrase",".stock","Out of stock")
        self.assertEqual(self.parse('<span class="stock">Out of STOCK</span>',w),"Phrase present")
        self.assertEqual(self.parse('<span class="stock">Available</span>',w),"Phrase not found")
    def test_text(self):
        self.assertEqual(self.parse('<p id="status">Open <b>today</b></p>',self.w("text","#status")),"Open today")
    def test_invalid(self):
        for h in ['<span>Nothing</span>','<div id="price">₹ 12 and ₹ 35</div>','<div id="price">12</div><div id="price">13</div>','<title>Access denied</title><div id="price">12</div>']:
            with self.assertRaises(ValueError): self.parse(h,self.w())
    def test_private(self):
        for u in ("http://website.com","https://127.0.0.1","https://router.local","https://user@www.example.com","https://www.example.com:8443"):
            with self.assertRaises(ValueError): s.public_url(u)
    def test_dns_private(self):
        with patch("socket.getaddrinfo",return_value=[(2,1,6,"",("192.168.0.1",443))]):
            with self.assertRaises(ValueError): s.public_url("https://website.com",resolve=True)
    def test_persistence_and_history(self):
        id=s.add(self.w())["id"]
        for val,expected in [("100","baseline"),("100","unchanged"),("95","changed")]:
            with patch.object(s,"observe",return_value=val): self.assertEqual(s.check_all()[0]["status"],expected)
        with patch.object(s,"observe",side_effect=ValueError("Blocked")):
            self.assertEqual(s.check_all()[0]["status"],"error")
        s.init()
        w=s.rows()[0]
        self.assertEqual(w["current_value"],"95")
        self.assertEqual(w["previous_value"],"100")
        self.assertIsNotNone(w["changed_at"])
        self.assertEqual(len(s.history(id)),4)
        s.remove(id)
        self.assertEqual(s.rows(),[])
        self.assertEqual(s.history(id),[])
    def test_long_selector(self):
        w=self.w(selector="div > "*100+"p")
        self.assertGreater(len(s.validate(w)["selector"]),250)
    def test_browser_mode(self):
        w={**self.w(),"mode":"browser"}
        w=s.validate(w)
        id=s.add(w)["id"]
        self.assertEqual(s.rows()[0]["mode"],"browser")
        with patch.object(s,"get_rendered_html",return_value=BeautifulSoup('<div id="price">19320</div>',"html.parser")):
            self.assertEqual(s.check_all()[0]["observed"],"19320")
        self.assertEqual(s.history(id)[0]["status"],"baseline")
    def test_browser_requires_specific_selector(self):
        with self.assertRaises(ValueError): s.validate({**self.w(selector=""),"mode":"browser"})
    def test_old_database_migration(self):
        with s.connect() as c:
            c.execute("ALTER TABLE watches DROP COLUMN mode")
            c.execute("INSERT INTO watches(id,name,url,kind,selector,phrase,created_at,current_value) VALUES('old','Old','https://example.com/','text','h1','',?,'baseline')",(s.now(),))
        s.init()
        self.assertEqual(s.rows()[0]["mode"],"html")
        self.assertEqual(s.rows()[0]["current_value"],"baseline")
    def test_multiple(self):
        s.add(self.w()); s.add(self.w("phrase",".stock","Out of stock"))
        with patch.object(s,"observe",return_value="test"):
            self.assertEqual(len(s.check_all()),2)
if __name__=="__main__": unittest.main(verbosity=2)
