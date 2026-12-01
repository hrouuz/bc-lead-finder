"""BC Lead Finder: finds BC businesses (OpenStreetMap, free), ranks them as website leads,
checks their real websites and looks for public emails. Data is saved in ~/BCLeadFinder/leads.db"""
import sqlite3, threading, re, csv, os, sys, time, datetime, webbrowser, tempfile, subprocess, shlex
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin
import requests
from bs4 import BeautifulSoup
import customtkinter as ctk
from tkinter import ttk, filedialog, messagebox

VERSION = "1.0.0"
REPO = "hrouuz/bc-lead-finder"
HOME = os.path.join(os.path.expanduser("~"), "BCLeadFinder"); os.makedirs(HOME, exist_ok=True)
DB = sqlite3.connect(os.path.join(HOME, "leads.db"), check_same_thread=False); DB.row_factory = sqlite3.Row
DB.execute("""CREATE TABLE IF NOT EXISTS biz(id TEXT PRIMARY KEY,name,cat,city,lat,lon,phone,email,addr,site,hours,
label,score INT,issues DEFAULT '',status DEFAULT 'New',notes DEFAULT '',deep INT DEFAULT 0)"""); DB.commit()
LOCK = threading.Lock()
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

def quick_rate(t):
    w = t.get("website") or t.get("contact:website") or t.get("url")
    if not w: return w, 100, "No website"
    u = w.lower()
    if re.search(r"facebook\.|instagram\.|linktr\.ee|tiktok\.|twitter\.|x\.com|yelp\.|yellowpages", u): return w, 90, "Social page only"
    if re.search(r"wixsite|weebly|godaddysites|wordpress\.com|blogspot|square\.site|business\.site|webs\.com|jimdo", u): return w, 75, "Basic builder site"
    if u.startswith("http://"): return w, 80, "Not secure (likely outdated)"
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
    except Exception: return "Broken website", 95, ["Site did not load"], emails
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
        ctk.CTkLabel(top, text="BC Lead Finder", font=("Helvetica", 24, "bold")).pack(side="left", padx=12, pady=10)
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
        s.stats = ctk.CTkLabel(ff, text=""); s.stats.pack(side="right", padx=12)
        body = ctk.CTkFrame(s, fg_color="transparent"); body.pack(fill="both", expand=True, padx=14, pady=(4, 14))
        left = ctk.CTkFrame(body); left.pack(side="left", fill="both", expand=True)
        dark = ctk.get_appearance_mode() == "Dark"; bg, fg = ("#1c2b38", "#e6eef3") if dark else ("#ffffff", "#12283a")
        st = ttk.Style(); st.theme_use("clam"); st.configure("Treeview", background=bg, fieldbackground=bg, foreground=fg, rowheight=30, font=("Helvetica", 13), borderwidth=0)
        st.configure("Treeview.Heading", font=("Helvetica", 12, "bold")); st.map("Treeview", background=[("selected", "#4a6b82")])
        cols = ("score", "rank", "name", "cat", "label", "status")
        s.tv = ttk.Treeview(left, columns=cols, show="headings", selectmode="browse")
        HEAD = {"score": "Score", "rank": "Rank", "name": "Name", "cat": "Category", "label": "Website status", "status": "Status"}
        for c, w in zip(cols, (60, 70, 280, 150, 220, 110)): s.tv.heading(c, text=HEAD[c]); s.tv.column(c, width=w, anchor="w")
        for k, v in COL.items(): s.tv.tag_configure(k, foreground=v)
        sb = ttk.Scrollbar(left, command=s.tv.yview); s.tv.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y", padx=(0, 4), pady=4); s.tv.pack(fill="both", expand=True, padx=(8, 0), pady=8)
        s.tv.bind("<<TreeviewSelect>>", lambda e: s.show())
        s.d = ctk.CTkScrollableFrame(body, width=400); s.d.pack(side="right", fill="y", padx=(12, 0))
        s.name = ctk.CTkLabel(s.d, text="Select a business", font=("Helvetica", 20, "bold"), wraplength=360, justify="left"); s.name.pack(anchor="w", pady=(6, 2))
        s.badge = ctk.CTkLabel(s.d, text="", font=("Helvetica", 13, "bold")); s.badge.pack(anchor="w")
        s.info = ctk.CTkLabel(s.d, text="", justify="left", wraplength=360, anchor="w"); s.info.pack(anchor="w", pady=8)
        bf = ctk.CTkFrame(s.d, fg_color="transparent"); bf.pack(anchor="w")
        for i, (t, f) in enumerate([("Copy phone", lambda: s.copy("phone")), ("Copy email", lambda: s.copy("email")), ("Open website", s.site), ("Open map", s.map), ("Copy opener", s.opener)]):
            ctk.CTkButton(bf, text=t, width=110, command=f).grid(row=i // 2, column=i % 2, padx=3, pady=3)
        ctk.CTkLabel(s.d, text="Status", font=("Helvetica", 14, "bold")).pack(anchor="w", pady=(14, 2))
        s.status = ctk.CTkOptionMenu(s.d, values=STAT, command=lambda v: s.save()); s.status.pack(anchor="w")
        ctk.CTkLabel(s.d, text="Notes", font=("Helvetica", 14, "bold")).pack(anchor="w", pady=(10, 2))
        s.notes = ctk.CTkTextbox(s.d, height=130, width=360); s.notes.pack(anchor="w"); s.notes.bind("<KeyRelease>", lambda e: s.save())
        s.refresh()

    def rows(s):
        cats = [c for c, v in s.cv.items() if v.get()]
        if not cats: return []
        q = f"SELECT * FROM biz WHERE city=? AND cat IN ({','.join('?' * len(cats))}) AND name LIKE ? ORDER BY score DESC, name"
        out = DB.execute(q, [s.city.get(), *cats, f"%{s.q.get()}%"]).fetchall()
        return [r for r in out if (s.rank.get() == "All" or kl(r["score"]) == s.rank.get()) and (s.stf.get() == "All status" or r["status"] == s.stf.get())]

    def refresh(s):
        s.tv.delete(*s.tv.get_children()); rs = s.rows()
        for r in rs: s.tv.insert("", "end", iid=r["id"], values=(r["score"], kl(r["score"]), r["name"], r["cat"], r["label"], r["status"]), tags=(kl(r["score"]),))
        allc = DB.execute("SELECT score,site,status FROM biz WHERE city=?", [s.city.get()]).fetchall()
        s.stats.configure(text=f"Showing {len(rs)}  |  Hot leads {sum(r['score'] >= 85 for r in allc)}  |  No website {sum(not r['site'] for r in allc)}  |  Contacted {sum(r['status'] != 'New' for r in allc)}")

    def show(s):
        sel = s.tv.selection()
        if not sel: return
        b = DB.execute("SELECT * FROM biz WHERE id=?", [sel[0]]).fetchone(); s.cur = b["id"]; k = kl(b["score"])
        s.name.configure(text=b["name"]); s.badge.configure(text=f"{k} lead  {b['score']}/100  ·  {b['label']}", text_color=COL[k])
        s.info.configure(text=f"Category: {b['cat']}\nPhone: {b['phone'] or 'Not listed'}\nEmail: {b['email'] or 'No public email found'}\nAddress: {b['addr'] or 'Not listed'}\nWebsite: {b['site'] or 'None'}\nHours: {b['hours'] or 'Not listed'}" + (f"\nIssues found: {b['issues']}" if b["issues"] else ""))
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
        s.msg.configure(text="Checking for updates…")
        def run():
            try: tag, url = latest_release()
            except Exception as e: s.after(0, lambda: s.msg.configure(text=f"Update check failed ({type(e).__name__}).")); return
            if not url or vtuple(tag) <= vtuple(VERSION): s.after(0, lambda: s.msg.configure(text=f"You're up to date (version {VERSION}).")); return
            s.after(0, lambda: s.ask_update(tag, url))
        threading.Thread(target=run, daemon=True).start()

    def ask_update(s, tag, url):
        if not getattr(sys, "frozen", False): s.msg.configure(text=f"Version {tag} is available, but updating only works in the installed app."); return
        if not messagebox.askyesno("Update available", f"Version {tag} is available (you have {VERSION}).\nUpdate now? The app will restart. Your leads and notes are kept."):
            s.msg.configure(text=""); return
        s.msg.configure(text="Downloading update…")
        threading.Thread(target=lambda: s.install(url), daemon=True).start()

    def install(s, url):
        try:
            app = sys.executable.split(".app/")[0] + ".app"; tmp = tempfile.mkdtemp(prefix="bclf_"); z = os.path.join(tmp, "u.zip")
            with requests.get(url, stream=True, timeout=60) as r:
                r.raise_for_status()
                with open(z, "wb") as f:
                    for ch in r.iter_content(1 << 20): f.write(ch)
            subprocess.run(["ditto", "-x", "-k", z, os.path.join(tmp, "x")], check=True)
            new = next(os.path.join(tmp, "x", n) for n in os.listdir(os.path.join(tmp, "x")) if n.endswith(".app"))
            sh = os.path.join(tmp, "go.sh")
            with open(sh, "w") as f:
                f.write(f'''#!/bin/bash
while kill -0 {os.getpid()} 2>/dev/null; do sleep 0.5; done
APP={shlex.quote(app)}; NEW={shlex.quote(new)}
if mv "$APP" "$APP.old" && mv "$NEW" "$APP"; then rm -rf "$APP.old"; else [ -d "$APP.old" ] && mv "$APP.old" "$APP"; fi
xattr -dr com.apple.quarantine "$APP" 2>/dev/null
open "$APP"
''')
            subprocess.Popen(["/bin/bash", sh], start_new_session=True)
            s.after(0, s.destroy)
        except Exception as e:
            s.after(0, lambda: s.msg.configure(text=f"Update failed ({type(e).__name__}). Use the manual download instead."))

    def export(s):
        p = filedialog.asksaveasfilename(defaultextension=".csv", initialfile="bc-leads.csv")
        if not p: return
        with open(p, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f); w.writerow(["Name", "Category", "Rank", "Score", "Status of website", "Phone", "Email", "Address", "Website", "Issues", "Tracking", "Notes"])
            for r in s.rows(): w.writerow([r["name"], r["cat"], kl(r["score"]), r["score"], r["label"], r["phone"], r["email"], r["addr"], r["site"], r["issues"], r["status"], r["notes"]])
        s.msg.configure(text="Exported.")

if __name__ == "__main__": App().mainloop()
