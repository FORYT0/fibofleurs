#!/usr/bin/env python3
"""FiboFLEURS server - zero dependencies (Python 3.9+).
Run:  py server.py        (then open http://localhost:8000/fibofleurs-studio.html)
Env:  ADMIN_PASSWORD (required for /admin, 12+ chars), PORT, PUBLIC_URL,
      ALLOWED_ORIGINS (comma list, e.g. https://fibofleur.vercel.app; default: same-origin only), TRUST_PROXY=1 (behind Caddy/nginx),
      MPESA_ENV=sandbox|production, MPESA_KEY, MPESA_SECRET, MPESA_SHORTCODE, MPESA_PASSKEY (optional, enables real STK Push)
"""
import base64, hashlib, hmac, json, mimetypes, os, re, secrets, sqlite3, sys, threading, time, urllib.request, urllib.parse
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, "data"); os.makedirs(os.path.join(DATA, "proofs"), exist_ok=True)
DB_PATH = os.path.join(DATA, "fibofleurs.db")
PORT = int(os.environ.get("PORT", "8000"))
BIND = os.environ.get("BIND", "0.0.0.0")   # use 127.0.0.1 when a reverse proxy (Caddy) is in front
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
PUBLIC_URL = os.environ.get("PUBLIC_URL", "").rstrip("/")
ALLOWED_ORIGINS = {o.strip().rstrip("/") for o in os.environ.get("ALLOWED_ORIGINS","").split(",") if o.strip()}
TRUST_PROXY = os.environ.get("TRUST_PROXY","") == "1"
def _secret():
    f = os.path.join(DATA, "secret.key")
    if not os.path.exists(f):
        with open(f, "w") as fh: fh.write(secrets.token_hex(32))
        try: os.chmod(f, 0o600)
        except OSError: pass
    return open(f).read().strip().encode()
SECRET = _secret()
def sign(text): return hmac.new(SECRET, text.encode(), hashlib.sha256).hexdigest()[:20]

class Limiter:
    """tiny in-memory sliding-window limiter: allow(key, max, seconds)"""
    def __init__(self): self.h = {}; self.l = threading.Lock()
    def allow(self, key, n, per):
        now = time.time()
        with self.l:
            q = [t for t in self.h.get(key, []) if t > now-per]
            ok = len(q) < n
            if ok: q.append(now)
            self.h[key] = q
            if len(self.h) > 5000: self.h = {k:v for k,v in self.h.items() if v and v[-1] > now-3600}
            return ok
    def count(self, key, per):
        now = time.time()
        with self.l: return len([t for t in self.h.get(key, []) if t > now-per])
    def hit(self, key):
        with self.l: self.h.setdefault(key, []).append(time.time())
RL = Limiter()
PUBLIC_FILES = {"config.js","og-image.png","favicon.ico","favicon-32.png","apple-touch-icon.png","icon-192.png","icon-512.png","fibofleurs-studio.html","fibofleurs-embed.js","inventory.json","shops.json","admin.html","portal.html"}
lock = threading.Lock()

def db():
    c = sqlite3.connect(DB_PATH, timeout=10); c.row_factory = sqlite3.Row; c.execute("PRAGMA foreign_keys=ON"); return c

def init_db():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS shops(id TEXT PRIMARY KEY,name TEXT,area TEXT,logo TEXT,whatsapp TEXT,mpesa_till TEXT,
          commission_pct REAL DEFAULT 10,lead_fee_kes REAL DEFAULT 0,delivery TEXT DEFAULT '{}',key_hash TEXT,active INTEGER DEFAULT 1,demo INTEGER DEFAULT 0,created REAL);
        CREATE TABLE IF NOT EXISTS stems(shop_id TEXT,sku TEXT,price REAL,in_stock INTEGER DEFAULT 1,PRIMARY KEY(shop_id,sku));
        CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY,created REAL,shop_id TEXT,channel TEXT,customer TEXT,items TEXT,layout TEXT,zone TEXT,
          subtotal REAL,delivery REAL,total REAL,fee REAL,status TEXT DEFAULT 'routed',settled INTEGER DEFAULT 0,has_proof INTEGER DEFAULT 0,mpesa TEXT);
        CREATE TABLE IF NOT EXISTS settlements(id INTEGER PRIMARY KEY AUTOINCREMENT,shop_id TEXT,created REAL,amount REAL,note TEXT);
        """)
        cols = {r[1] for r in c.execute("pragma table_info(orders)")}
        if "paid" not in cols: c.execute("alter table orders add column paid INTEGER DEFAULT 0")
        if "receipt" not in cols: c.execute("alter table orders add column receipt TEXT")
        c.execute("create unique index if not exists orders_receipt on orders(receipt) where receipt is not null")
        if c.execute("select count(*) from shops").fetchone()[0] == 0:
            p = os.path.join(ROOT, "shops.json")
            if os.path.exists(p):
                for s in json.load(open(p, encoding="utf-8"))["shops"]:
                    key = secrets.token_urlsafe(18)
                    c.execute("insert into shops values(?,?,?,?,?,?,?,?,?,?,?,?,?)",(s["id"],s["name"],s["area"],s["logo"],s["whatsapp"],s.get("mpesa_till",""),s["commission_pct"],s.get("lead_fee_kes",0),json.dumps(s["delivery_fee_kes"]),hashlib.sha256(key.encode()).hexdigest(),1,1 if s.get("demo") else 0,time.time()))
                    for sku, e in s["stems"].items(): c.execute("insert into stems values(?,?,?,?)",(s["id"],sku,e["price"],1 if e["in_stock"] else 0))
                    print(f"  seeded demo shop {s['id']}  portal key: {key}")

def inventory():
    return json.load(open(os.path.join(ROOT, "inventory.json"), encoding="utf-8"))["items"]

def shop_public(c, row):
    stems = {r["sku"]: {"price": r["price"], "in_stock": bool(r["in_stock"])} for r in c.execute("select * from stems where shop_id=?", (row["id"],))}
    return {"id":row["id"],"name":row["name"],"area":row["area"],"logo":row["logo"],"whatsapp":row["whatsapp"],"mpesa_till":row["mpesa_till"],
            "commission_pct":row["commission_pct"],"lead_fee_kes":row["lead_fee_kes"],"delivery_fee_kes":json.loads(row["delivery"]),"demo":bool(row["demo"]),"stems":stems}

def clean_phone(p):
    d = re.sub(r"\D","",p or "")
    if d.startswith("0") and len(d)==10: d = "254"+d[1:]
    elif d.startswith("7") and len(d)==9 or d.startswith("1") and len(d)==9: d = "254"+d
    return d if re.fullmatch(r"254[17]\d{8}", d) else None

# ---------- M-Pesa (Daraja STK Push) ----------
MP = {k: os.environ.get("MPESA_"+k, "") for k in ("KEY","SECRET","SHORTCODE","PASSKEY")}
MP_ENV = os.environ.get("MPESA_ENV","sandbox")
MP_BASE = "https://api.safaricom.co.ke" if MP_ENV=="production" else "https://sandbox.safaricom.co.ke"
def mpesa_enabled(): return all(MP.values()) and bool(PUBLIC_URL)
def mpesa_token():
    req = urllib.request.Request(MP_BASE+"/oauth/v1/generate?grant_type=client_credentials", headers={"Authorization":"Basic "+base64.b64encode(f"{MP['KEY']}:{MP['SECRET']}".encode()).decode()})
    return json.load(urllib.request.urlopen(req, timeout=20))["access_token"]
def stk_push(order_id, phone, amount):
    ts = time.strftime("%Y%m%d%H%M%S"); pw = base64.b64encode((MP["SHORTCODE"]+MP["PASSKEY"]+ts).encode()).decode()
    body = {"BusinessShortCode":MP["SHORTCODE"],"Password":pw,"Timestamp":ts,"TransactionType":"CustomerPayBillOnline","Amount":int(round(amount)),
            "PartyA":phone,"PartyB":MP["SHORTCODE"],"PhoneNumber":phone,"CallBackURL":f"{PUBLIC_URL}/api/mpesa/callback/{order_id}/{sign(order_id)}","AccountReference":order_id[:12],"TransactionDesc":"FiboFLEURS bouquet"}
    req = urllib.request.Request(MP_BASE+"/mpesa/stkpush/v1/processrequest", data=json.dumps(body).encode(), headers={"Authorization":"Bearer "+mpesa_token(),"Content-Type":"application/json"})
    return json.load(urllib.request.urlopen(req, timeout=25))

# ---------- order creation (prices are always recomputed on the server) ----------
def create_order(p):
    inv = {i["sku"]: i for i in inventory() if i.get("active", True)}
    sid = str(p.get("shop_id","")); zone = str(p.get("zone",""))
    cust = p.get("customer") or {}
    name = str(cust.get("name",""))[:80].strip(); phone = clean_phone(cust.get("phone"))
    if not name or not phone: raise ValueError("Customer name and a valid Kenyan phone number are required")
    want = {}
    for it in p.get("items", []):
        sku = it.get("sku"); q = int(it.get("qty",0))
        if sku not in inv or q < 1 or q > 200: raise ValueError(f"Bad item {sku}")
        want[sku] = want.get(sku,0)+q
    if not want or len(want) > 60: raise ValueError("Empty or oversized bouquet")
    with lock, db() as c:
        s = c.execute("select * from shops where id=? and active=1",(sid,)).fetchone()
        if not s: raise ValueError("Unknown or inactive shop")
        deliv = json.loads(s["delivery"]); 
        if zone == "Pickup": dfee = 0
        elif zone in deliv: dfee = deliv[zone]
        else: raise ValueError("Shop does not deliver to "+zone)
        rows=[]; sub=0
        for sku,q in want.items():
            r = c.execute("select * from stems where shop_id=? and sku=?",(sid,sku)).fetchone()
            if not r or not r["in_stock"]: raise ValueError("Out of stock at this shop: "+inv[sku]["name"])
            rows.append({"sku":sku,"name":inv[sku]["name"],"qty":q,"unit_price_kes":r["price"],"line_total_kes":r["price"]*q}); sub += r["price"]*q
        total = sub + dfee; fee = round(sub*s["commission_pct"]/100 + s["lead_fee_kes"])
        oid = "FF-"+time.strftime("%Y%m%d")+"-"+secrets.token_hex(3).upper()
        customer = {"name":name,"phone":phone,"address":str(cust.get("address",""))[:200],"date":str(cust.get("date",""))[:10],"message":str(cust.get("message",""))[:200]}
        c.execute("insert into orders(id,created,shop_id,channel,customer,items,layout,zone,subtotal,delivery,total,fee,status) values(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (oid,time.time(),sid,str(p.get("channel","whatsapp"))[:12],json.dumps(customer),json.dumps(rows),json.dumps(p.get("layout",[])[:200]),zone,sub,dfee,total,fee,"routed"))
        return {"order_id":oid,"shop":{"id":sid,"name":s["name"],"whatsapp":s["whatsapp"]},"customer":customer,"items":rows,"subtotal_kes":sub,"delivery_fee_kes":dfee,"total_kes":total,"platform_fee_kes":fee,"zone":zone,"status":"routed"}

def order_row(r, with_layout=False):
    d = {"id":r["id"],"created":r["created"],"shop_id":r["shop_id"],"channel":r["channel"],"customer":json.loads(r["customer"]),"items":json.loads(r["items"]),
         "zone":r["zone"],"subtotal":r["subtotal"],"delivery":r["delivery"],"total":r["total"],"fee":r["fee"],"status":r["status"],"settled":bool(r["settled"]),"has_proof":bool(r["has_proof"]),"paid":bool(r["paid"]),"receipt":r["receipt"]}
    if r["mpesa"]: d["mpesa"]=json.loads(r["mpesa"])
    return d

def reconcile_payment(oid, cb):
    """Mark an order paid ONLY when Safaricom says ResultCode 0 and the amount covers the total."""
    items = {i.get("Name"): i.get("Value") for i in ((cb.get("CallbackMetadata") or {}).get("Item") or [])}
    with lock, db() as c:
        r = c.execute("select total,paid from orders where id=?", (oid,)).fetchone()
        if not r: return
        info = {"callback": cb}
        ok = int(cb.get("ResultCode", -1)) == 0 and float(items.get("Amount", 0) or 0) + 0.5 >= float(r["total"]) and bool(items.get("MpesaReceiptNumber"))
        if ok and not r["paid"]:
            try: c.execute("update orders set paid=1, receipt=?, mpesa=? where id=?", (str(items["MpesaReceiptNumber"])[:20], json.dumps(info), oid))
            except sqlite3.IntegrityError: c.execute("update orders set mpesa=? where id=?", (json.dumps(info), oid))
        elif not ok and not r["paid"]:
            c.execute("update orders set mpesa=? where id=?", (json.dumps(info), oid))

BILLABLE = ("confirmed","delivered")
STATUSES = ("routed","confirmed","delivered","cancelled")

class H(BaseHTTPRequestHandler):
    server_version = "FiboFLEURS/1.0"
    def log_message(self, fmt, *a): sys.stderr.write("%s %s\n" % (self.address_string(), fmt % a))
    def _send(self, code, body, ctype="application/json", extra=None):
        if isinstance(body,(dict,list)): body = json.dumps(body).encode()
        elif isinstance(body,str): body = body.encode()
        self.send_response(code); self.send_header("Content-Type",ctype); self.send_header("Content-Length",str(len(body)))
        self.send_header("X-Content-Type-Options","nosniff"); self.send_header("Referrer-Policy","strict-origin-when-cross-origin"); self.send_header("Cache-Control","no-store")
        if PUBLIC_URL.startswith("https://"): self.send_header("Strict-Transport-Security","max-age=31536000")
        for k,v in (extra or {}).items(): self.send_header(k,v)
        self.end_headers(); self.wfile.write(body)
    def _body(self, limit=8_000_000):
        n = int(self.headers.get("Content-Length") or 0)
        if n > limit: raise ValueError("Body too large")
        return self.rfile.read(n)
    def _json(self): 
        try: return json.loads(self._body(1_000_000) or b"{}")
        except json.JSONDecodeError: raise ValueError("Invalid JSON")
    def _locked(self): return RL.count("authfail:"+self._ip(), 900) >= 10
    def _admin(self):
        if self._locked(): return False
        pw = self.headers.get("X-Admin","")
        ok = bool(ADMIN_PASSWORD) and hmac.compare_digest(pw.encode(), ADMIN_PASSWORD.encode())
        if not ok and pw: RL.hit("authfail:"+self._ip())
        return ok
    def _shop_auth(self, sid):
        if self._locked(): return False
        key = self.headers.get("X-Shop-Key","")
        with db() as c: r = c.execute("select key_hash from shops where id=? and active=1",(sid,)).fetchone()
        ok = bool(r) and hmac.compare_digest(r["key_hash"], hashlib.sha256(key.encode()).hexdigest())
        if not ok and key: RL.hit("authfail:"+self._ip())
        return ok
    def _ip(self):
        if TRUST_PROXY:
            f = (self.headers.get("X-Forwarded-For") or "").split(",")[-1].strip()
            if f: return f
        return self.client_address[0]
    def _cors(self):
        o = (self.headers.get("Origin") or "").rstrip("/")
        allow = o if o and o in ALLOWED_ORIGINS else ""
        return {**({"Access-Control-Allow-Origin":allow,"Vary":"Origin"} if allow else {}),"Access-Control-Allow-Headers":"Content-Type,X-Admin,X-Shop-Key","Access-Control-Allow-Methods":"GET,POST,PUT,OPTIONS"}
    def _cors_old(self): return {"Access-Control-Allow-Origin":"*","Access-Control-Allow-Headers":"Content-Type,X-Admin,X-Shop-Key","Access-Control-Allow-Methods":"GET,POST,PUT,OPTIONS"}
    def do_OPTIONS(self): self._send(204,b"","text/plain",self._cors())

    def do_GET(self):
        u = urllib.parse.urlparse(self.path); p = u.path
        try:
            if p == "/": return self._send(302,b"","text/plain",{"Location":"/fibofleurs-studio.html"})
            if p == "/api/health": return self._send(200,{"ok":True,"mpesa":mpesa_enabled()},extra=self._cors())
            if p == "/api/shops":
                with db() as c: return self._send(200,{"shops":[shop_public(c,r) for r in c.execute("select * from shops where active=1")]},extra=self._cors())
            if p == "/api/config": return self._send(200,{"mpesa":mpesa_enabled(),"public_url":PUBLIC_URL},extra=self._cors())
            m = re.fullmatch(r"/proof/(FF-[0-9]{8}-[0-9A-F]{4,8})\.png", p)
            if m:
                f = os.path.join(DATA,"proofs",m.group(1)+".png")
                if os.path.exists(f): return self._send(200,open(f,"rb").read(),"image/png")
                return self._send(404,{"error":"no proof"})
            m = re.fullmatch(r"/api/orders/(FF-[0-9]{8}-[0-9A-F]{4,8})/status", p)
            if m:
                if not RL.allow("stat:"+self._ip(), 60, 60): return self._send(429,{"error":"slow down"},extra=self._cors())
                with db() as c: r=c.execute("select paid,status from orders where id=?",(m.group(1),)).fetchone()
                if not r: return self._send(404,{"error":"unknown order"},extra=self._cors())
                return self._send(200,{"paid":bool(r["paid"]),"status":r["status"]},extra=self._cors())
            m = re.fullmatch(r"/api/shop/([\w-]+)/(stems|orders)", p)
            if m:
                sid, what = m.groups()
                if not self._shop_auth(sid): return self._send(401,{"error":"bad shop key"})
                with db() as c:
                    if what=="stems":
                        s=c.execute("select * from shops where id=?",(sid,)).fetchone()
                        return self._send(200,{"shop":{k:s[k] for k in("id","name","area","commission_pct")},"inventory":[{k:i[k] for k in("sku","name","layer_role","baseline_price_kes","files")} for i in inventory() if i.get("active",True)],"stems":shop_public(c,s)["stems"]})
                    return self._send(200,{"orders":[order_row(r) for r in c.execute("select * from orders where shop_id=? order by created desc limit 200",(sid,))]})
            if p.startswith("/api/admin/"):
                if not self._admin(): return self._send(401,{"error":"admin password required (set ADMIN_PASSWORD)"})
                with db() as c:
                    if p=="/api/admin/overview":
                        shops=[]
                        for s in c.execute("select * from shops order by created"):
                            o=c.execute("select count(*) n,coalesce(sum(total),0) gmv,coalesce(sum(case when status in ('confirmed','delivered') then fee end),0) billable,coalesce(sum(case when status in ('confirmed','delivered') and settled=0 then fee end),0) owed from orders where shop_id=?",(s["id"],)).fetchone()
                            shops.append({"id":s["id"],"name":s["name"],"area":s["area"],"active":bool(s["active"]),"demo":bool(s["demo"]),"commission_pct":s["commission_pct"],"lead_fee_kes":s["lead_fee_kes"],"orders":o["n"],"gmv":o["gmv"],"billable":o["billable"],"owed":o["owed"],"stems_priced":c.execute("select count(*) from stems where shop_id=?",(s["id"],)).fetchone()[0]})
                        orders=[order_row(r) for r in c.execute("select * from orders order by created desc limit 300")]
                        return self._send(200,{"shops":shops,"orders":orders,"mpesa":mpesa_enabled()})
                    if p=="/api/admin/orders.csv":
                        import csv, io; b=io.StringIO(); w=csv.writer(b); w.writerow(["order_id","created","shop","customer","phone","zone","subtotal","delivery","total","platform_fee","status","settled"])
                        for r in c.execute("select * from orders order by created"):
                            cu=json.loads(r["customer"]); w.writerow([r["id"],time.strftime("%Y-%m-%d %H:%M",time.localtime(r["created"])),r["shop_id"],cu["name"],cu["phone"],r["zone"],r["subtotal"],r["delivery"],r["total"],r["fee"],r["status"],r["settled"]])
                        return self._send(200,b.getvalue(),"text/csv")
            name = p.lstrip("/")
            if name in PUBLIC_FILES or re.fullmatch(r"fonts/[\w.-]+\.(woff2|txt)", name) or (name.startswith("botanical-assets/") and ".." not in name and re.fullmatch(r"botanical-assets/(hd|4k)/[\w.-]+\.(webp|png)", name)):
                f = os.path.join(ROOT, name)
                if os.path.isfile(f):
                    ct = mimetypes.guess_type(f)[0] or "application/octet-stream"
                    return self._send(200, open(f,"rb").read(), ct+("; charset=utf-8" if ct.startswith("text/") or "javascript" in ct or ct.endswith("json") else ""), {"Cache-Control":"no-cache"} if not name.startswith("botanical") else {"Cache-Control":"public, max-age=3600"})
            return self._send(404,{"error":"not found"})
        except ValueError as e: return self._send(400,{"error":str(e)})
        except Exception as e: sys.stderr.write(f"ERR {e!r}\n"); return self._send(500,{"error":"server error"})

    def do_POST(self): self._write("POST")
    def do_PUT(self): self._write("PUT")
    def _write(self, method):
        p = urllib.parse.urlparse(self.path).path
        try:
            ip = self._ip()
            if method=="POST" and not RL.allow("any:"+ip, 120, 60): return self._send(429,{"error":"Too many requests - slow down"},extra=self._cors())
            if p == "/api/orders":
                if not RL.allow("order:"+ip, 8, 3600): return self._send(429,{"error":"Too many orders from this connection. Try again later."},extra=self._cors())
                o = create_order(self._json()); return self._send(201,o,extra=self._cors())
            m = re.fullmatch(r"/api/orders/(FF-[0-9]{8}-[0-9A-F]{4,8})/proof", p)
            if m:
                oid=m.group(1); data=self._body(12_000_000)
                if data[:8]!=b"\x89PNG\r\n\x1a\n": raise ValueError("PNG required")
                with db() as c:
                    if not c.execute("select 1 from orders where id=? and has_proof=0 and created>?",(oid,time.time()-3600)).fetchone(): raise ValueError("Order not found or proof already stored")
                    open(os.path.join(DATA,"proofs",oid+".png"),"wb").write(data); c.execute("update orders set has_proof=1 where id=?",(oid,))
                return self._send(200,{"ok":True,"url":f"{PUBLIC_URL}/proof/{oid}.png" if PUBLIC_URL else f"/proof/{oid}.png"},extra=self._cors())
            m = re.fullmatch(r"/api/orders/(FF-[0-9]{8}-[0-9A-F]{4,8})/stk", p)
            if m:
                oid=m.group(1); phone=clean_phone(self._json().get("phone"))
                if not phone: raise ValueError("Invalid phone")
                if not RL.allow("stk:"+oid, 3, 1800) or not RL.allow("stkip:"+ip, 10, 3600): return self._send(429,{"error":"Too many payment requests. Wait a few minutes."},extra=self._cors())
                with db() as c: r=c.execute("select total from orders where id=?",(oid,)).fetchone()
                if not r: raise ValueError("Unknown order")
                if not mpesa_enabled(): return self._send(200,{"ok":False,"demo":True,"message":"M-Pesa not configured on the server (set MPESA_* and PUBLIC_URL). Nothing was charged."},extra=self._cors())
                res=stk_push(oid,phone,r["total"])
                with db() as c: c.execute("update orders set mpesa=? where id=?",(json.dumps({"request":res}),oid))
                return self._send(200,{"ok":True,"message":"Check your phone for the M-Pesa prompt."},extra=self._cors())
            m = re.fullmatch(r"/api/mpesa/callback/(FF-[0-9]{8}-[0-9A-F]{4,8})/([0-9a-f]{20})", p)
            if m:
                oid, sg = m.groups()
                if not hmac.compare_digest(sg, sign(oid)): return self._send(403,{"error":"bad callback signature"})
                body=self._json(); cb=(body.get("Body") or {}).get("stkCallback") or {}
                reconcile_payment(oid, cb)
                return self._send(200,{"ResultCode":0,"ResultDesc":"Accepted"})
            m = re.fullmatch(r"/api/shop/([\w-]+)/(stems|order-status)", p)
            if m:
                sid,what=m.groups()
                if not self._shop_auth(sid): return self._send(401,{"error":"bad shop key"})
                b=self._json()
                with lock, db() as c:
                    if what=="stems":
                        valid={i["sku"] for i in inventory()}
                        for sku,e in (b.get("stems") or {}).items():
                            if sku not in valid: continue
                            pr=float(e.get("price",0)); 
                            if not (0<pr<100000): raise ValueError(f"Bad price for {sku}")
                            c.execute("insert into stems values(?,?,?,?) on conflict(shop_id,sku) do update set price=excluded.price,in_stock=excluded.in_stock",(sid,sku,pr,1 if e.get("in_stock") else 0))
                        return self._send(200,{"ok":True})
                    st=b.get("status")
                    if st not in ("confirmed","delivered","cancelled"): raise ValueError("Bad status")
                    r=c.execute("select status,settled from orders where id=? and shop_id=?",(b.get("order_id"),sid)).fetchone()
                    if not r: raise ValueError("Order not found")
                    if r["settled"]: raise ValueError("Order already settled")
                    c.execute("update orders set status=? where id=?",(st,b["order_id"])); return self._send(200,{"ok":True})
            if p.startswith("/api/admin/"):
                if not self._admin(): return self._send(401,{"error":"admin password required"})
                b=self._json()
                with lock, db() as c:
                    if p=="/api/admin/shops":
                        sid=re.sub(r"[^a-z0-9-]","",str(b.get("id","")).lower())
                        if not sid or not b.get("name"): raise ValueError("id and name required")
                        if c.execute("select 1 from shops where id=?",(sid,)).fetchone(): raise ValueError("Shop id exists")
                        key=secrets.token_urlsafe(18)
                        c.execute("insert into shops values(?,?,?,?,?,?,?,?,?,?,?,?,?)",(sid,b["name"][:80],str(b.get("area",""))[:40],(b["name"][:1] or "F").upper(),clean_phone(b.get("whatsapp")) or "",str(b.get("mpesa_till",""))[:12],float(b.get("commission_pct",10)),float(b.get("lead_fee_kes",0)),json.dumps(b.get("delivery_fee_kes") or {"Pickup":0}),hashlib.sha256(key.encode()).hexdigest(),1,0,time.time()))
                        base=PUBLIC_URL or f"http://localhost:{PORT}"
                        return self._send(201,{"id":sid,"portal_url":f"{base}/portal.html?shop={sid}","portal_key":key,"embed":f'<script src="{base}/fibofleurs-embed.js" data-shop="{sid}"></script>',"link_in_bio":f"{base}/fibofleurs-studio.html?shop={sid}"})
                    if p=="/api/admin/shop-update":
                        sid=b.get("id"); 
                        if "active" in b: c.execute("update shops set active=? where id=?",(1 if b["active"] else 0,sid))
                        if "commission_pct" in b: c.execute("update shops set commission_pct=? where id=?",(float(b["commission_pct"]),sid))
                        if "lead_fee_kes" in b: c.execute("update shops set lead_fee_kes=? where id=?",(float(b["lead_fee_kes"]),sid))
                        if b.get("reset_key"):
                            key=secrets.token_urlsafe(18); c.execute("update shops set key_hash=? where id=?",(hashlib.sha256(key.encode()).hexdigest(),sid)); return self._send(200,{"ok":True,"portal_key":key})
                        return self._send(200,{"ok":True})
                    if p=="/api/admin/settle":
                        sid=b.get("shop_id"); r=c.execute("select coalesce(sum(fee),0) a from orders where shop_id=? and status in ('confirmed','delivered') and settled=0",(sid,)).fetchone()
                        c.execute("update orders set settled=1 where shop_id=? and status in ('confirmed','delivered') and settled=0",(sid,))
                        c.execute("insert into settlements(shop_id,created,amount,note) values(?,?,?,?)",(sid,time.time(),r["a"],str(b.get("note",""))[:200]))
                        return self._send(200,{"ok":True,"settled_kes":r["a"]})
            return self._send(404,{"error":"not found"})
        except ValueError as e: return self._send(400,{"error":str(e)},extra=self._cors())
        except (KeyError,TypeError) as e: return self._send(400,{"error":"bad request"},extra=self._cors())
        except Exception as e: sys.stderr.write(f"ERR {e!r}\n"); return self._send(500,{"error":"server error"},extra=self._cors())

if __name__ == "__main__":
    init_db()
    if ADMIN_PASSWORD and len(ADMIN_PASSWORD) < 12: print("WARNING: ADMIN_PASSWORD is shorter than 12 characters - admin login disabled until you set a longer one."); ADMIN_PASSWORD = ""
    if not ADMIN_PASSWORD: print("NOTE: ADMIN_PASSWORD is not set - /admin is disabled. Example (cmd): set ADMIN_PASSWORD=choose-a-strong-one")
    print(f"FiboFLEURS running on http://localhost:{PORT}  (studio: /fibofleurs-studio.html  admin: /admin.html  M-Pesa: {'ON' if mpesa_enabled() else 'demo'})")
    ThreadingHTTPServer((BIND, PORT), H).serve_forever()
