"""ChangeWatch: local web dashboard, public HTML extraction, and SQLite storage."""
import argparse
import concurrent.futures
import datetime as dt
import http.server
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import webbrowser

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent
DB = Path(os.environ.get("CHANGEWATCH_DB", str(ROOT / "data" / "changewatch.sqlite3")))
HOST, PORT = "127.0.0.1", 8765
ORIGIN = f"http://{HOST}:{PORT}"
MAX_TARGETS, MAX_BYTES, MAX_HISTORY = 15, 2_000_000, 90
MAX_SELECTOR = 4000
BROWSER_LOCK = threading.BoundedSemaphore(2)

def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()

def norm(v):
    return " ".join(str(v if v is not None else "").split())

def public_url(raw, resolve=False):
    try:
        u = urllib.parse.urlsplit(raw)
        h = (u.hostname or "").lower().rstrip(".")
        if (u.scheme != "https" or u.username is not None or u.password is not None
            or u.port not in (None,443) or "." not in h or ":" in h or len(raw)>2000
            or h.endswith((".local",".localhost",".internal",".lan",".home",".test",".invalid",".example",".onion"))):
            raise ValueError
        try:
            ipaddress.ip_address(h)
        except ValueError:
            pass
        else:
            raise ValueError
        if resolve:
            try:
                ips = socket.getaddrinfo(h, 443, type=socket.SOCK_STREAM)
            except OSError as e:
                raise ConnectionError("Could not resolve the public website. Check your Internet connection or the URL.") from e
            if not ips or any(not ipaddress.ip_address(a[4][0]).is_global for a in ips):
                raise ValueError
        return urllib.parse.urlunsplit((u.scheme,u.netloc,u.path or "/",u.query,""))
    except (ValueError, TypeError):
        raise ValueError("Use a public HTTPS website on the standard port; private addresses are not supported.")

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None

def get_html(url):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    for attempt in range(6):
        url = public_url(url,resolve=True)
        request = urllib.request.Request(url,headers={"User-Agent":"ChangeWatch/1.0 (personal page change monitor)","Accept":"text/html,application/xhtml+xml","Cache-Control":"no-cache"})
        try:
            with opener.open(request,timeout=12) as r:
                if r.headers.get_content_type() not in ("text/html","application/xhtml+xml"):
                    raise ValueError("Response is not an HTML page.")
                raw = r.read(MAX_BYTES+1)
                if len(raw)>MAX_BYTES:
                    raise ValueError("HTML exceeds the 2 MB check limit.")
                return BeautifulSoup(raw,"html.parser",from_encoding=r.headers.get_content_charset())
        except urllib.error.HTTPError as e:
            if e.code in (301,302,303,307,308) and attempt<5 and e.headers.get("Location"):
                url=urllib.parse.urljoin(url,e.headers["Location"])
                e.close()
                continue
            e.close()
            if e.code in (301,302,303,307,308):
                raise ValueError("Redirect limit reached or redirect destination missing. Use the direct product URL.")
            raise ValueError(f"Website returned HTTP {e.code}. No successful value was replaced.")
    raise ValueError("Too many redirects.")

def validate(v):
    w = {k:norm(v.get(k)) for k in ("name","kind","phrase")}
    w["selector"] = str(v.get("selector") or "").strip()
    w["url"] = public_url(v.get("url",""))
    if not 1<=len(w["name"])<=80: raise ValueError("Enter a tracker name (1–80 characters).")
    if w["kind"] not in ("price","phrase","text"): raise ValueError("Choose a tracker type.")
    if len(w["selector"])>MAX_SELECTOR: raise ValueError("CSS selector exceeds 4,000 characters. Shorten it.")
    w["mode"] = v.get("mode") or "html"
    if w["mode"] not in ("html","browser"): raise ValueError("Choose HTML or Browser rendering.")
    if w["mode"]=="browser" and not w["selector"]: raise ValueError("Browser rendering requires a specific CSS selector, so loading errors cannot be mistaken for changes.")
    if w["kind"]=="text" and not w["selector"]: raise ValueError("Enter a CSS selector.")
    if w["kind"]=="phrase" and not 1<=len(w["phrase"])<=300: raise ValueError("Enter a phrase of 1–300 characters.")
    if w["kind"]!="phrase": w["phrase"]=""
    return w

def numeric_price(value):
    s=norm(value)
    # Keep the original numeric formatting and currency; reject ambiguous values.
    p=re.findall(r"(?:₹|INR\s*|\$|USD\s*|€|EUR\s*|£|GBP\s*)\s*\d[\d,.]*|\b\d[\d,.]*\s+(?:INR|USD|EUR|GBP)\b",s,re.I)
    if len(set(map(norm,p)))==1: return norm(p[0])
    if len(set(map(norm,p)))>1: raise ValueError("Multiple different prices found. Use a more specific CSS selector.")
    if re.fullmatch(r"\d[\d,.]*",s): return s
    raise ValueError("No unambiguous price found. Choose the exact current-price element.")

def structured_prices(soup):
    amounts={norm(m.get("content")) for m in soup.select('meta[property="product:price:amount"], meta[itemprop="price"]') if m.get("content")}
    currencies={norm(m.get("content")) for m in soup.select('meta[property="product:price:currency"], meta[itemprop="priceCurrency"]') if m.get("content")}
    if len(amounts)==1 and len(currencies)<=1 and re.fullmatch(r"\d[\d,.]*",next(iter(amounts))):
        return norm(f"{next(iter(currencies),'')} {next(iter(amounts))}")
    offers=set()
    def walk(x):
        if isinstance(x,list):
            for v in x: walk(v)
        elif isinstance(x,dict):
            if x.get("price") is not None and x.get("priceCurrency") and re.fullmatch(r"\d[\d,.]*",str(x["price"])):
                offers.add(norm(f'{x["priceCurrency"]} {x["price"]}'))
            for k in ("@graph","offers","mainEntity"):
                if k in x: walk(x[k])
    for script in soup.select('script[type="application/ld+json"]'):
        try: walk(json.loads(script.string or ""))
        except (ValueError, TypeError): pass
    if len(offers)==1: return next(iter(offers))
    raise ValueError("Automatic price detection found no single structured price. Add a specific CSS selector.")

def extract(soup,w):
    title=norm(soup.title.get_text(" ",strip=True) if soup.title else "")
    # Collect structured metadata prior to removing scripts.
    structured = None
    if w["kind"]=="price" and not w["selector"]:
        try: structured=structured_prices(soup)
        except ValueError: pass
    for x in soup.select("script,style,noscript,template"):
        x.decompose()
    body=norm((soup.body or soup).get_text(" ",strip=True))
    if re.search(r"access denied|verify (that )?you are human|robot check|just a moment|attention required|captcha|request blocked",title+" "+body[:1000],re.I):
        raise ValueError("Page looks like an access challenge or error; not treated as a change.")
    if w["kind"]=="price" and not w["selector"]:
        if structured is not None: return structured
        raise ValueError("Automatic price detection found no single structured price. Add a specific CSS selector.")
    selected=body
    if w["selector"]:
        try: matches=soup.select(w["selector"])
        except Exception: raise ValueError("Invalid or unsupported CSS selector.")
        if len(matches)!=1:
            raise ValueError(f"Selector matched {len(matches)} elements; choose exactly one element. The page may require JavaScript.")
        m=matches[0]
        selected=norm(m.get("content") or m.get("value") or m.get_text(" ",strip=True))
    if not selected or (not w["selector"] and w["kind"]=="phrase" and len(selected)<35):
        raise ValueError("No substantial readable text. This page may require JavaScript.")
    if len(selected)>6000 and w["kind"]!="phrase": raise ValueError("Select a narrower element (maximum 6,000 characters).")
    if w["kind"]=="price": return numeric_price(selected)
    if w["kind"]=="phrase": return "Phrase present" if w["phrase"].casefold() in selected.casefold() else "Phrase not found"
    return selected

def get_rendered_html(w):
    """Render a public webpage in an isolated, cookie-free browser context."""
    try:
        from playwright.sync_api import sync_playwright, Error as PlaywrightError
    except ImportError as e:
        raise ValueError("Browser rendering is not installed. Run INSTALL_BROWSER.bat once.") from e

    public_url(w["url"],resolve=True)
    with BROWSER_LOCK, sync_playwright() as pw:
        browser = None
        # Use a standard Chromium or an installed Chrome/Edge, never an existing signed-in profile.
        attempts = [{}]
        if os.environ.get("CHANGEWATCH_CHROMIUM"):
            attempts.insert(0,{"executable_path":os.environ["CHANGEWATCH_CHROMIUM"]})
        attempts.extend([{"channel":"chrome"},{"channel":"msedge"}])
        for opts in attempts:
            try:
                browser=pw.chromium.launch(headless=True,**opts)
                break
            except PlaywrightError:
                pass
        if browser is None:
            raise ValueError("No supported browser available. Run INSTALL_BROWSER.bat and ensure Chrome or Edge is installed.")
        try:
            context=browser.new_context(service_workers="block",accept_downloads=False,permissions=[])
            checked_hosts={}
            def allow(route):
                r=route.request
                # Allow only read-only public HTTPS resources, not private or local services.
                if r.method not in ("GET","HEAD"):
                    return route.abort()
                try:
                    u=urllib.parse.urlsplit(r.url)
                    key=(u.scheme,u.netloc)
                    if key not in checked_hosts:
                        public_url(r.url,resolve=True)
                        checked_hosts[key]=True
                except Exception:
                    return route.abort()
                return route.continue_()
            context.route("**/*",allow)
            page=context.new_page()
            page.set_default_timeout(15000)
            response=page.goto(w["url"],wait_until="domcontentloaded",timeout=25000)
            if response is None: raise ValueError("Browser did not receive an HTML page.")
            if response.status>=400:
                raise ValueError(f"Website returned HTTP {response.status}. No successful value was replaced.")
            public_url(page.url,resolve=True)
            # CSS selected element must actually exist; let the browser run normal page JavaScript.
            # 'attached' also supports legitimate visually-hidden accessibility price elements.
            try:
                page.locator(w["selector"]).first.wait_for(state="attached",timeout=15000)
            except PlaywrightError:
                html=page.content()
                soup=BeautifulSoup(html,"html.parser")
                title=norm(soup.title.get_text(" ",strip=True) if soup.title else "")
                body=norm((soup.body or soup).get_text(" ",strip=True))
                if re.search(r"access denied|verify (that )?you are human|robot check|just a moment|attention required|captcha|request blocked",title+" "+body[:1000],re.I):
                    raise ValueError("Website presented an access challenge; no value was changed.")
                raise ValueError("Browser loaded the page but could not find the selected element. Check the selector or whether sign-in is required.")
            # Re-read only after the element has non-empty text/content.
            deadline=time.monotonic()+4
            while time.monotonic()<deadline:
                try:
                    value=page.locator(w["selector"]).first.text_content(timeout=1000)
                    if norm(value): break
                    if page.locator(w["selector"]).first.get_attribute("content",timeout=1000): break
                except PlaywrightError: pass
                time.sleep(.25)
            public_url(page.url,resolve=True)
            html=page.content()
            if len(html.encode("utf-8"))>8_000_000:
                raise ValueError("Rendered HTML exceeds the 8 MB limit.")
            return BeautifulSoup(html,"html.parser")
        finally:
            browser.close()

def observe(w):
    if w.get("mode","html")=="browser":
        return extract(get_rendered_html(w),w)
    return extract(get_html(w["url"]),w)

def connect():
    DB.parent.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(DB,timeout=30)
    c.row_factory=sqlite3.Row
    c.execute("PRAGMA busy_timeout=30000")
    return c

def init():
    with connect() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript((ROOT/"schema.sql").read_text())
        c.execute("BEGIN IMMEDIATE")
        if "mode" not in {r[1] for r in c.execute("PRAGMA table_info(watches)")}:
            c.execute("ALTER TABLE watches ADD COLUMN mode TEXT NOT NULL DEFAULT 'html'")

def rows():
    with connect() as c:
        return [dict(r) for r in c.execute("SELECT * FROM watches ORDER BY created_at DESC")]

def add(v):
    w=validate(v)
    id=str(uuid.uuid4())
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        if c.execute("SELECT COUNT(*) FROM watches").fetchone()[0]>=MAX_TARGETS:
            raise ValueError("Maximum 15 trackers in this version.")
        c.execute("INSERT INTO watches(id,name,url,kind,selector,phrase,created_at,mode) VALUES(?,?,?,?,?,?,?,?)",(id,w["name"],w["url"],w["kind"],w["selector"],w["phrase"],now(),w["mode"]))
    return {"id":id}

def check_one(w):
    value=err=None
    try: value=observe(w)
    except Exception as e: err=norm(e)[:350] or "Check failed"
    at=now()
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        existing=c.execute("SELECT current_value FROM watches WHERE id=?",(w["id"],)).fetchone()
        if not existing: return {"id":w["id"],"status":"error","error":"Tracker was removed."}
        prev=existing[0]
        status="error" if err else "baseline" if prev is None else "unchanged" if prev==value else "changed"
        if err:
            c.execute("UPDATE watches SET status=?,checked_at=?,error=? WHERE id=?",(status,at,err,w["id"]))
        else:
            c.execute("UPDATE watches SET previous_value=?,current_value=?,status=?,checked_at=?,successful_at=?,changed_at=CASE WHEN ?='changed' THEN ? ELSE changed_at END,error=NULL WHERE id=?",(prev,value,status,at,at,status,at,w["id"]))
        c.execute("INSERT INTO checks(watch_id,checked_at,status,previous_value,observed_value,error) VALUES(?,?,?,?,?,?)",(w["id"],at,status,prev,value,err))
        c.execute("DELETE FROM checks WHERE watch_id=? AND id NOT IN (SELECT id FROM checks WHERE watch_id=? ORDER BY id DESC LIMIT ?)",(w["id"],w["id"],MAX_HISTORY))
    return {"id":w["id"],"name":w["name"],"status":status,"previous":prev,"observed":value,"error":err,"checked_at":at}

def check_all(id=None):
    targets=[w for w in rows() if id is None or w["id"]==id]
    if id is not None and not targets: raise ValueError("Tracker no longer exists.")
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        return list(pool.map(check_one,targets))

def history(id):
    with connect() as c:
        return [dict(r) for r in c.execute("SELECT checked_at,status,previous_value,observed_value,error FROM checks WHERE watch_id=? ORDER BY id DESC LIMIT ?",(id,MAX_HISTORY))]

def remove(id):
    if not isinstance(id,str): raise ValueError("Tracker ID required.")
    with connect() as c:
        c.execute("DELETE FROM checks WHERE watch_id=?",(id,))
        c.execute("DELETE FROM watches WHERE id=?",(id,))
    return {"removed":True}

class Handler(http.server.BaseHTTPRequestHandler):
    def send(self,data,status=200,html=False):
        body=data if html else json.dumps(data,ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type","text/html; charset=utf-8" if html else "application/json; charset=utf-8")
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'")
        self.send_header("Content-Length",str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def valid_host(self):
        return self.headers.get("Host")==f"{HOST}:{PORT}"
    def do_GET(self):
        if not self.valid_host(): return self.send({"error":"Invalid host"},403)
        u=urllib.parse.urlsplit(self.path)
        if u.path=="/": return self.send((ROOT/"index.html").read_bytes(),html=True)
        if u.path=="/api/watches": return self.send({"watches":rows()})
        if u.path=="/api/history": return self.send({"checks":history(urllib.parse.parse_qs(u.query).get("id",[""])[0])})
        return self.send({"error":"Not found"},404)
    def do_POST(self):
        if not self.valid_host() or self.headers.get("Origin") not in (None,ORIGIN):
            return self.send({"error":"Cross-origin request denied"},403)
        if self.headers.get_content_type()!="application/json": return self.send({"error":"JSON required"},415)
        try:
            length=int(self.headers.get("Content-Length","0"))
            if not 0<length<=16000: raise ValueError("Invalid request size.")
            v=json.loads(self.rfile.read(length))
            if not isinstance(v,dict): raise ValueError("JSON object required.")
            if self.path=="/api/probe": result={"observed":observe(validate(v))}
            elif self.path=="/api/add": result=add(v)
            elif self.path=="/api/check": result={"results":check_all(v.get("id") or None)}
            elif self.path=="/api/remove": result=remove(v.get("id"))
            else: return self.send({"error":"Not found"},404)
            return self.send(result)
        except Exception as e: return self.send({"error":norm(e)[:500] or "Request failed"},400)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check",action="store_true",help="Check all saved trackers without opening the dashboard.")
    parser.add_argument("--no-browser",action="store_true",help="Do not open the browser on launch.")
    args=parser.parse_args()
    init()
    if args.check:
        results=check_all()
        print(json.dumps(results,ensure_ascii=True,indent=2))
        return
    server=http.server.ThreadingHTTPServer((HOST,PORT),Handler)
    print(f"ChangeWatch running at {ORIGIN}. Press Ctrl+C to stop.",flush=True)
    if not args.no_browser: webbrowser.open(ORIGIN)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()

if __name__=="__main__": main()
