"""BC Lead Finder: finds BC businesses (OpenStreetMap, free), ranks them as website leads,
checks their real websites and looks for public emails. Data is saved in ~/BCLeadFinder/leads.db"""
import sys, os, traceback
_LOG = os.path.join(os.path.expanduser("~"), "BCLeadFinder", "crash.log"); os.makedirs(os.path.dirname(_LOG), exist_ok=True)
def _crash(et, ev, tb):
    try:
        with open(_LOG, "a") as f: f.write("\n--- " + __import__("time").ctime() + " ---\n" + "".join(traceback.format_exception(et, ev, tb)))
    except Exception: pass
sys.excepthook = _crash
import faulthandler
try: faulthandler.enable(open(_LOG, "a"))
except Exception: pass
import base64, io, sqlite3, threading, re, csv, os, sys, time, datetime, webbrowser, tempfile, subprocess, shlex
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin, urlparse
import requests
from bs4 import BeautifulSoup
import customtkinter as ctk
from PIL import Image
from tkinter import ttk, filedialog, messagebox

VERSION = "1.0.0"
REPO = "hrouuz/bc-lead-finder"
HOME = os.path.join(os.path.expanduser("~"), "BCLeadFinder"); os.makedirs(HOME, exist_ok=True)
DB = sqlite3.connect(os.path.join(HOME, "leads.db"), check_same_thread=False); DB.row_factory = sqlite3.Row
DB.execute("""CREATE TABLE IF NOT EXISTS biz(id TEXT PRIMARY KEY,name,cat,city,lat,lon,phone,email,addr,site,hours,
label,score INT,issues DEFAULT '',status DEFAULT 'New',notes DEFAULT '',deep INT DEFAULT 0, fav INT DEFAULT 0)"""); DB.commit()
try: DB.execute("ALTER TABLE biz ADD COLUMN fav INT DEFAULT 0"); DB.commit()
except sqlite3.OperationalError: pass
LOCK = threading.Lock()
LOGO_B64 = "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"
CITIES = {"Vancouver":(49.20,-123.23,49.32,-123.02),"Victoria":(48.38,-123.55,48.55,-123.28),"Kelowna":(49.80,-119.57,49.97,-119.35),
"Surrey":(49.00,-122.90,49.25,-122.68),"Burnaby":(49.19,-123.03,49.29,-122.89),"Richmond":(49.08,-123.20,49.20,-123.05),
"Nanaimo":(49.10,-124.05,49.25,-123.90),"Kamloops":(50.62,-120.50,50.75,-120.25),"Prince George":(53.85,-122.90,53.95,-122.65),
"Abbotsford":(49.00,-122.43,49.12,-122.20),"Chilliwack":(49.10,-122.05,49.20,-121.85),"Vernon":(50.22,-119.35,50.32,-119.22),
"Penticton":(49.43,-119.65,49.55,-119.52),"Courtenay / Comox":(49.62,-125.05,49.75,-124.90),"Whistler":(50.08,-123.08,50.15,-122.93)}
SEL = {"Restaurants":['["amenity"~"^(restaurant|fast_food|pub|bar)$"]'],"Cafés & Bakeries":['["amenity"="cafe"]','["shop"="bakery"]'],
"Salons & Barbers":['["shop"~"^(hairdresser|beauty|barber)$"]'],
"Retail Shops":['["shop"~"^(clothes|gift|florist|books|jewelry|furniture|hardware|sports|pet|variety_store|art)$"]'],
"Trades & Services":['["craft"]','["shop"~"^(car_repair|tyres|laundry|dry_cleaning)$"]','["office"~"^(accountant|lawyer|insurance|estate_agent)$"]'],
"Health & Wellness":['["amenity"~"^(dentist|clinic|doctors|veterinary)$"]','["healthcare"]'],
"Fitness":['["leisure"="fitness_centre"]'],"Hotels & Stays":['["tourism"~"^(hotel|motel|guest_house|hostel)$"]']}
STAT = ["New","Contacted","Replied","Client","Not interested"]
COL = {"Hot":"#e8553f","Warm":"#e39a1f","Cool":"#3f8f77"}
UA = {"User-Agent": "Mozilla/5.0 (BCLeadFinder)"}
JUNK = re.compile(r"\.(png|jpe?g|gif|svg|webp)$|sentry|wixpress|example\.|no-?reply|@2x", re.I)
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

def kl(s): return "Hot" if s >= 85 else "Warm" if s >= 70 else "Cool"

def cat_of(t):
    a, s = t.get("amenity"), t.get("shop")
    if a in ("restaurant","fast_food","pub","bar"): return "Restaurants"
    if a == "cafe" or s == "bakery": return "Cafés & Bakeries"
    if s in ("hairdresser","beauty","barber"): return "Salons & Barbers"
    if s in ("car_repair","tyres","laundry","dry_cleaning") or t.get("craft") or t.get("office"): return "Trades & Services"
    if a in ("dentist","clinic","doctors","veterinary") or t.get("healthcare"): return "Health & Wellness"
    if t.get("leisure") == "fitness_centre": return "Fitness"
    if t.get("tourism"): return "Hotels & Stays"
    return "Retail Shops" if s else "Other"

SOCIAL = ("facebook.com", "instagram.com", "linktr.ee", "tiktok.com", "twitter.com", "x.com", "yelp.com", "yelp.ca", "yellowpages.ca", "yellowpages.com")
BUILDERS = ("wixsite.com", "weebly.com", "godaddysites.com", "wordpress.com", "blogspot.com", "square.site", "business.site", "webs.com", "jimdosite.com", "jimdofree.com")

def host_of(u):
    h = (urlparse(u if "//" in u else "//" + u).hostname or "").lower()
    return h[4:] if h.startswith("www.") else h

def on(h, doms): return any(h == d or h.endswith("." + d) for d in doms)

def quick_rate(t):
    w = t.get("website") or t.get("contact:website") or t.get("url")
    if not w: return w, 100, "No website"
    h = host_of(w)
    if on(h, SOCIAL): return w, 90, "Social page only"
    if on(h, BUILDERS): return w, 75, "Basic builder site"
    if w.lower().startswith("http://"): return w, 80, "Not secure (likely outdated)"
    return w, 20, "Has a website (not checked yet)"

ERR = [""]
SERVERS = ("https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter", "https://overpass.kumi.systems/api/interpreter")
OSM_UA = {"User-Agent": "BCLeadFinder/1.0 (personal lead research app)"}

def fetch_osm(city, cats):
    b = CITIES[city]; sel = [s for c in cats for s in SEL[c]]
    q = "[out:json][timeout:60];(" + "".join(f'nwr{s}["name"]({",".join(map(str,b))});' for s in sel) + ");out tags center 1500;"
    errs = []
    for url in SERVERS:
        host = url.split("/")[2]
        for attempt in range(2):
            try:
                r = requests.post(url, data={"data": q}, headers=OSM_UA, timeout=120)
                if r.status_code == 200: return r.json()["elements"]
                errs.append(f"{host} replied {r.status_code}")
                if r.status_code not in (429, 504): break
                time.sleep(6)
            except Exception as e:
                errs.append(f"{host}: {type(e).__name__}"); break
    ERR[0] = "; ".join(errs[:3]); return None

def save_osm(city, elements):
    with LOCK:
        for e in elements:
            t = e["tags"]; w, s, lab = quick_rate(t)
            if t.get("phone") or t.get("contact:phone"): s = min(100, s + 3) if s >= 75 else s
            if t.get("email") or t.get("contact:email"): s = min(100, s + 4) if s >= 75 else s
            c = e.get("center", {}); addr = ", ".join(x for x in [" ".join(filter(None,[t.get("addr:housenumber"),t.get("addr:street")])), t.get("addr:city"), t.get("addr:postcode")] if x)
            DB.execute("INSERT OR IGNORE INTO biz(id,name,cat,city,lat,lon,phone,email,addr,site,hours,label,score) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (e["type"]+str(e["id"]), t["name"], cat_of(t), city, e.get("lat", c.get("lat")), e.get("lon", c.get("lon")),
                 t.get("phone") or t.get("contact:phone"), t.get("email") or t.get("contact:email"), addr, w, t.get("opening_hours"), lab, s))
        DB.commit()

def check_site(site):
    """Loads the real website. Returns (label, base score, issues, emails)."""
    emails, issues = set(), []
    try:
        t0 = time.time(); r = requests.get(site if site.startswith("http") else "http://" + site, headers=UA, timeout=10); dt = time.time() - t0
    except requests.exceptions.SSLError: return "Broken website", 95, ["Security certificate problem"], emails
    except requests.exceptions.Timeout: return "Slow or not responding", 80, ["Did not respond in 10 seconds"], emails
    except Exception: return "Broken website", 95, ["Site did not load"], emails
    if r.status_code in (401, 403, 429, 503, 999): return "Could not check (blocks automated visits)", 40, [], emails
    if r.status_code >= 400: return "Broken website", 95, [f"Error {r.status_code}"], emails
    html = r.text; soup = BeautifulSoup(html, "html.parser")
    if not r.url.startswith("https"): issues.append("Not secure (http)")
    if not soup.find("meta", attrs={"name": "viewport"}): issues.append("Not mobile friendly")
    if dt > 4: issues.append(f"Slow to load ({dt:.1f}s)")
    yrs = [int(y) for y in re.findall(r"(?:©|&copy;|copyright)[^0-9]{0,25}((?:19|20)\d\d)", html, re.I)]
    if yrs and max(yrs) <= datetime.date.today().year - 3: issues.append(f"Copyright year {max(yrs)}")
    if soup.find(["font", "marquee"]) or re.search(r"\.swf", html, re.I): issues.append("Old-style code")
    pages = [html]
    for p in ("/contact", "/contact-us", "/about"):
        try: pages.append(requests.get(urljoin(r.url, p), headers=UA, timeout=6).text)
        except Exception: pass
    for h in pages:
        emails |= {m.lower() for m in EMAIL.findall(h) if not JUNK.search(m)}
    n = len(issues)
    lab, s = ("Outdated website", 88) if n >= 3 else ("Outdated website", 80) if n == 2 else ("Needs a refresh", 65) if n == 1 else ("Modern website", 20)
    return lab, s, issues, emails

def pitch(b):
    n, l = b["name"], b["label"]
    if l == "No website": return f"Hi, I noticed {n} doesn't have a website yet. I build simple, mobile-friendly sites for local businesses and I'd love to show you a quick draft for {n}. Would that be useful?"
    if l == "Social page only": return f"Hi, I saw {n} is only on social media right now. A simple website would help customers find your hours and services on Google. Can I show you a free draft?"
    return f"Hi, I took a look at {n}'s website and see a few easy ways to make it faster and more modern on phones. Can I send you a quick draft of what that could look like?"

def vtuple(v): return tuple(int(x) for x in re.findall(r"\d+", v))

def latest_release():
    r = requests.get(f"https://api.github.com/repos/{REPO}/releases/latest", headers=UA, timeout=15); r.raise_for_status()
    j = r.json(); a = next((a for a in j.get("assets", []) if a["name"].endswith("-mac.zip")), None)
    return j["tag_name"], (a["browser_download_url"] if a else None)

class App(ctk.CTk):
    def __init__(s):
        super().__init__(); s.title(f"BC Lead Finder {VERSION}"); s.geometry("1300x800"); ctk.set_appearance_mode("system"); s.cur = None
        top = ctk.CTkFrame(s); top.pack(fill="x", padx=14, pady=(14, 6))
        s.logo = ctk.CTkImage(Image.open(io.BytesIO(base64.b64decode(LOGO_B64))), size=(46, 46))
        ctk.CTkLabel(top, image=s.logo, text="  BC Lead Finder", compound="left", font=("Helvetica", 24, "bold")).pack(side="left", padx=12, pady=8)
        s.city = ctk.CTkOptionMenu(top, values=list(CITIES), command=lambda v: s.refresh()); s.city.pack(side="left", padx=6)
        ctk.CTkButton(top, text="Find businesses", fg_color="#e8553f", hover_color="#c9432f", command=s.search).pack(side="left", padx=6)
        ctk.CTkButton(top, text="Check websites + find emails", fg_color="#1f7a5c", hover_color="#17604a", command=s.deepcheck).pack(side="left", padx=6)
        ctk.CTkButton(top, text="Export CSV", fg_color="gray40", command=s.export).pack(side="right", padx=10)
        ctk.CTkButton(top, text="Check for updates", fg_color="gray40", command=s.update).pack(side="right", padx=4)
        s.msg = ctk.CTkLabel(top, text="Pick a city and categories, then press Find businesses."); s.msg.pack(side="left", padx=12)
        cf = ctk.CTkFrame(s); cf.pack(fill="x", padx=14, pady=4); s.cv = {}
        for c in SEL:
            s.cv[c] = ctk.BooleanVar(value=c in ("Restaurants", "Salons & Barbers"))
            ctk.CTkCheckBox(cf, text=c, variable=s.cv[c], command=s.refresh, width=20).pack(side="left", padx=10, pady=8)
        ff = ctk.CTkFrame(s); ff.pack(fill="x", padx=14, pady=4)
        s.rank = ctk.CTkSegmentedButton(ff, values=["All", "Hot", "Warm", "Cool"], command=lambda v: s.refresh()); s.rank.set("All"); s.rank.pack(side="left", padx=10, pady=8)
        s.stf = ctk.CTkOptionMenu(ff, values=["All status"] + STAT, command=lambda v: s.refresh()); s.stf.pack(side="left", padx=6)
        s.q = ctk.CTkEntry(ff, placeholder_text="Search by name…", width=240); s.q.pack(side="left", padx=6); s.q.bind("<KeyRelease>", lambda e: s.refresh())
        s.favonly = False
        s.favbtn = ctk.CTkButton(ff, text="★ Favourites", width=120, fg_color="transparent", border_width=2, border_color="#f5b301", text_color="#f5b301", hover_color="#3a3320", command=s.togglefav); s.favbtn.pack(side="left", padx=10)
        s.stats = ctk.CTkLabel(ff, text=""); s.stats.pack(side="right", padx=12)
        body = ctk.CTkFrame(s, fg_color="transparent"); body.pack(fill="both", expand=True, padx=14, pady=(4, 14))
        left = ctk.CTkFrame(body); left.pack(side="left", fill="both", expand=True)
        dark = ctk.get_appearance_mode() == "Dark"; bg, fg = ("#1c2b38", "#e6eef3") if dark else ("#ffffff", "#12283a")
        st = ttk.Style(); st.theme_use("clam"); st.configure("Treeview", background=bg, fieldbackground=bg, foreground=fg, rowheight=30, font=("Helvetica", 13), borderwidth=0)
        st.configure("Treeview.Heading", font=("Helvetica", 12, "bold")); st.map("Treeview", background=[("selected", "#4a6b82")])
        cols = ("fav", "score", "rank", "name", "cat", "label", "status")
        s.tv = ttk.Treeview(left, columns=cols, show="headings", selectmode="browse")
        HEAD = {"fav": "★", "score": "Score", "rank": "Rank", "name": "Name", "cat": "Category", "label": "Website status", "status": "Status"}
        for c, w in zip(cols, (40, 60, 70, 280, 150, 220, 110)): s.tv.heading(c, text=HEAD[c]); s.tv.column(c, width=w, anchor="w")
        for k, v in COL.items(): s.tv.tag_configure(k, foreground=v)
        sb = ttk.Scrollbar(left, command=s.tv.yview); s.tv.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y", padx=(0, 4), pady=4); s.tv.pack(fill="both", expand=True, padx=(8, 0), pady=8)
        s.tv.bind("<<TreeviewSelect>>", lambda e: s.show()); s.tv.bind("<Button-1>", s.tvclick)
        s.d = ctk.CTkScrollableFrame(body, width=400); s.d.pack(side="right", fill="y", padx=(12, 0))
        s.name = ctk.CTkLabel(s.d, text="Select a business", font=("Helvetica", 20, "bold"), wraplength=360, justify="left"); s.name.pack(anchor="w", pady=(6, 2))
        s.badge = ctk.CTkLabel(s.d, text="", font=("Helvetica", 13, "bold")); s.badge.pack(anchor="w")
        s.favd = ctk.CTkButton(s.d, text="☆ Add to favourites", fg_color="#f5b301", text_color="#1a1a1a", hover_color="#d99f00", command=lambda: s.cur and s.setfav(s.cur)); s.favd.pack(anchor="w", pady=(8, 0))
        s.info = ctk.CTkLabel(s.d, text="", justify="left", wraplength=360, anchor="w"); s.info.pack(anchor="w", pady=8)
        bf = ctk.CTkFrame(s.d, fg_color="transparent"); bf.pack(anchor="w")
        for i, (t, f) in enumerate([("Copy phone", lambda: s.copy("phone")), ("Copy email", lambda: s.copy("email")), ("Open website", s.site), ("Open map", s.map), ("Copy opener", s.opener)]):
            ctk.CTkButton(bf, text=t, width=110, command=f).grid(row=i // 2, column=i % 2, padx=3, pady=3)
        ctk.CTkLabel(s.d, text="Status", font=("Helvetica", 14, "bold")).pack(anchor="w", pady=(14, 2))
        s.status = ctk.CTkOptionMenu(s.d, values=STAT, command=lambda v: s.save()); s.status.pack(anchor="w")
        ctk.CTkLabel(s.d, text="Notes", font=("Helvetica", 14, "bold")).pack(anchor="w", pady=(10, 2))
        s.notes = ctk.CTkTextbox(s.d, height=130, width=360); s.notes.pack(anchor="w"); s.notes.bind("<KeyRelease>", lambda e: s.save())
        s.refresh()

    def togglefav(s):
        s.favonly = not s.favonly
        if s.favonly: s.favbtn.configure(text="★ Showing favourites", fg_color="#f5b301", text_color="#1a1a1a", hover_color="#d99f00"); s.msg.configure(text="Showing your favourites from every city.")
        else: s.favbtn.configure(text="★ Favourites", fg_color="transparent", text_color="#f5b301", hover_color="#3a3320"); s.msg.configure(text="")
        s.refresh()

    def setfav(s, bid):
        with LOCK: DB.execute("UPDATE biz SET fav = 1 - fav WHERE id=?", [bid]); DB.commit()
        if s.cur == bid:
            b = DB.execute("SELECT fav FROM biz WHERE id=?", [bid]).fetchone()
            s.favd.configure(text="★ Favourited (click to remove)" if b["fav"] else "☆ Add to favourites")
        sel = s.tv.selection(); s.refresh()
        if sel and s.tv.exists(sel[0]): s.tv.selection_set(sel[0])

    def tvclick(s, e):
        if s.tv.identify("region", e.x, e.y) == "cell" and s.tv.identify_column(e.x) == "#1":
            row = s.tv.identify_row(e.y)
            if row: s.setfav(row); return "break"

    def report_callback_exception(s, et, ev, tb): _crash(et, ev, tb)

    def rows(s):
        cats = [c for c, v in s.cv.items() if v.get()]
        if s.favonly: out = DB.execute("SELECT * FROM biz WHERE fav=1 AND name LIKE ? ORDER BY score DESC, name", [f"%{s.q.get()}%"]).fetchall()
        elif not cats: return []
        else:
            q = f"SELECT * FROM biz WHERE city=? AND cat IN ({','.join('?' * len(cats))}) AND name LIKE ? ORDER BY score DESC, name"
            out = DB.execute(q, [s.city.get(), *cats, f"%{s.q.get()}%"]).fetchall()
        return [r for r in out if (s.rank.get() == "All" or kl(r["score"]) == s.rank.get()) and (s.stf.get() == "All status" or r["status"] == s.stf.get())]

    def refresh(s):
        s.tv.delete(*s.tv.get_children()); rs = s.rows()
        for r in rs: s.tv.insert("", "end", iid=r["id"], values=("★" if r["fav"] else "", r["score"], kl(r["score"]), r["name"], r["cat"], r["label"], r["status"]), tags=(kl(r["score"]),))
        allc = DB.execute("SELECT score,site,status FROM biz WHERE city=?", [s.city.get()]).fetchall()
        nf = DB.execute("SELECT COUNT(*) FROM biz WHERE fav=1").fetchone()[0]
        s.stats.configure(text=f"Showing {len(rs)}  |  Favourites {nf}  |  Hot leads {sum(r['score'] >= 85 for r in allc)}  |  No website {sum(not r['site'] for r in allc)}  |  Contacted {sum(r['status'] != 'New' for r in allc)}")

    def show(s):
        sel = s.tv.selection()
        if not sel: return
        b = DB.execute("SELECT * FROM biz WHERE id=?", [sel[0]]).fetchone(); s.cur = b["id"]; k = kl(b["score"])
        s.name.configure(text=b["name"]); s.badge.configure(text=f"{k} lead  {b['score']}/100  ·  {b['label']}", text_color=COL[k])
        s.info.configure(text=f"Category: {b['cat']}\nPhone: {b['phone'] or 'Not listed'}\nEmail: {b['email'] or 'No public email found'}\nAddress: {b['addr'] or 'Not listed'}\nWebsite: {b['site'] or 'None'}\nHours: {b['hours'] or 'Not listed'}" + (f"\nIssues found: {b['issues']}" if b["issues"] else ""))
        s.favd.configure(text="★ Favourited (click to remove)" if b["fav"] else "☆ Add to favourites")
        s.status.set(b["status"]); s.notes.delete("1.0", "end"); s.notes.insert("1.0", b["notes"] or "")

    def save(s):
        if not s.cur: return
        with LOCK: DB.execute("UPDATE biz SET status=?, notes=? WHERE id=?", [s.status.get(), s.notes.get("1.0", "end").strip(), s.cur]); DB.commit()
        s.tv.set(s.cur, "status", s.status.get())

    def b(s): return DB.execute("SELECT * FROM biz WHERE id=?", [s.cur]).fetchone() if s.cur else None
    def copy(s, f):
        b = s.b()
        if b and b[f]: s.clipboard_clear(); s.clipboard_append(b[f]); s.msg.configure(text=f"Copied {f}.")
    def opener(s):
        b = s.b()
        if b: s.clipboard_clear(); s.clipboard_append(pitch(b)); s.msg.configure(text="Opening message copied.")
    def site(s):
        b = s.b()
        if b and b["site"]: webbrowser.open(b["site"] if b["site"].startswith("http") else "http://" + b["site"])
    def map(s):
        b = s.b()
        if b and b["lat"]: webbrowser.open(f"https://www.openstreetmap.org/?mlat={b['lat']}&mlon={b['lon']}#map=18/{b['lat']}/{b['lon']}")

    def search(s):
        cats = [c for c, v in s.cv.items() if v.get()]
        if not cats: s.msg.configure(text="Pick at least one category."); return
        s.msg.configure(text="Searching OpenStreetMap…"); city = s.city.get()
        def run():
            el = fetch_osm(city, cats)
            if el is None: s.after(0, lambda: s.msg.configure(text="Search failed (" + ERR[0] + "). Try again in a minute.")); return
            save_osm(city, el); s.after(0, lambda: (s.msg.configure(text=f"Done: {len(el)} businesses found."), s.refresh()))
        threading.Thread(target=run, daemon=True).start()

    def deepcheck(s):
        todo = DB.execute("SELECT id,site,phone,email FROM biz WHERE city=? AND site IS NOT NULL AND deep=0 AND label NOT IN ('Social page only')", [s.city.get()]).fetchall()
        if not todo: s.msg.configure(text="Nothing left to check in this city."); return
        done = [0]
        def one(r):
            lab, sc, iss, em = check_site(r["site"])
            if sc >= 65: sc = min(100, sc + (3 if r["phone"] else 0) + (4 if r["email"] or em else 0))
            with LOCK:
                DB.execute("UPDATE biz SET label=?,score=?,issues=?,deep=1,email=COALESCE(email,?) WHERE id=?", [lab, sc, "; ".join(iss), sorted(em)[0] if em else None, r["id"]]); DB.commit()
            done[0] += 1; s.after(0, lambda: s.msg.configure(text=f"Checked {done[0]} of {len(todo)} websites…"))
        def run():
            with ThreadPoolExecutor(8) as ex: list(ex.map(one, todo))
            s.after(0, lambda: (s.msg.configure(text="Website check finished."), s.refresh()))
        threading.Thread(target=run, daemon=True).start()

   
    def update(s):
        s.msg.configure(text="Checking for updates...")

        def run():
            try:
                tag, url = latest_release()

                if vtuple(tag) <= vtuple(VERSION):
                    s.after(0, lambda: s.msg.configure(
                        text=f"You're up to date ({VERSION})."))
                    return

                if not url:
                    raise RuntimeError("Release has no macOS ZIP.")

                s.after(0, lambda: s.ask_update(tag, url))

            except Exception as e:
                error = str(e)
                s.after(0, lambda: s.msg.configure(
                    text=f"Update check failed: {error}"))

        threading.Thread(target=run, daemon=True).start()

    def ask_update(s, tag, url):
        if not getattr(sys, "frozen", False):
            s.msg.configure(text="Updates require the packaged app.")
            return

        if "/AppTranslocation/" in sys.executable:
            messagebox.showwarning(
                "Installation required",
                "Move BC Lead Finder to Applications using Finder, "
                "then reopen it before updating."
            )
            return

        if not messagebox.askyesno(
            "Update available",
            f"Version {tag} is available.\n"
            f"Current version: {VERSION}\n\n"
            "Install the update now?"
        ):
            s.msg.configure(text="Update cancelled.")
            return

        s.msg.configure(text="Downloading update...")
        threading.Thread(
            target=s.install,
            args=(url,),
            daemon=True
        ).start()

    def install(s, url):
        log = os.path.join(HOME, "update.log")

        try:
            app = sys.executable.split(".app/")[0] + ".app"

            if "/AppTranslocation/" in app:
                raise RuntimeError("Application is translocated.")

            if not os.access(os.path.dirname(app), os.W_OK):
                raise RuntimeError("Application folder is not writable.")

            tmp = tempfile.mkdtemp(prefix="bclf_")
            z = os.path.join(tmp, "update.zip")
            extracted = os.path.join(tmp, "extracted")

            with requests.get(url, stream=True, timeout=120) as r:
                r.raise_for_status()

                with open(z, "wb") as f:
                    for chunk in r.iter_content(1024 * 1024):
                        if chunk:
                            f.write(chunk)

            subprocess.run(
                ["/usr/bin/ditto", "-x", "-k", z, extracted],
                check=True
            )

            new = next(
                os.path.join(extracted, name)
                for name in os.listdir(extracted)
                if name == "BC Lead Finder.app"
            )

            executable = os.path.join(
                new, "Contents", "MacOS", "BC Lead Finder"
            )

            if not os.path.isfile(executable):
                raise RuntimeError("Invalid application bundle.")

            sh = os.path.join(tmp, "update.sh")

            with open(sh, "w") as f:
                f.write(f'''#!/bin/bash
exec >> {shlex.quote(log)} 2>&1

echo "Update started: $(date)"

APP={shlex.quote(app)}
NEW={shlex.quote(new)}
BACKUP="$APP.backup.{os.getpid()}"
PID={os.getpid()}

for i in {{1..60}}; do
    if ! kill -0 "$PID" 2>/dev/null; then
        break
    fi
    sleep 0.5
done

if kill -0 "$PID" 2>/dev/null; then
    echo "Old application did not close."
    exit 1
fi

if ! mv "$APP" "$BACKUP"; then
    echo "Could not move old application."
    exit 1
fi

if ! mv "$NEW" "$APP"; then
    echo "Installation failed. Restoring backup."
    mv "$BACKUP" "$APP"
    open "$APP"
    exit 1
fi

if open "$APP"; then
    echo "New application launch requested."
    echo "Backup retained at $BACKUP"
else
    echo "Could not launch the new application."
    mv "$APP" "$APP.failed.{os.getpid()}"
    mv "$BACKUP" "$APP"
    open "$APP"
    exit 1
fi

echo "Update finished: $(date)"
''')

            with open(log, "a") as output:
                subprocess.Popen(
                    ["/bin/bash", sh],
                    stdout=output,
                    stderr=output,
                    start_new_session=True
                )

            s.after(0, s.destroy)

        except Exception as e:
            error = str(e)

            with open(log, "a") as f:
                f.write(traceback.format_exc())

            s.after(0, lambda: s.msg.configure(
                text=f"Update failed: {error}"))

    def export(s):
        p = filedialog.asksaveasfilename(defaultextension=".csv", initialfile="bc-leads.csv")
        if not p: return
        with open(p, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f); w.writerow(["Name", "Category", "Rank", "Score", "Status of website", "Phone", "Email", "Address", "Website", "Issues", "Tracking", "Notes", "Favourite"])
            for r in s.rows(): w.writerow([r["name"], r["cat"], kl(r["score"]), r["score"], r["label"], r["phone"], r["email"], r["addr"], r["site"], r["issues"], r["status"], r["notes"], "Yes" if r["fav"] else ""])
        s.msg.configure(text="Exported.")

if __name__ == "__main__": App().mainloop()
