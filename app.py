#!/usr/bin/env python3
"""PrestigeRP Forum - phase 1. Run: python3 app.py  ->  http://localhost:8000
The FIRST account registered automatically becomes Owner."""
from html.parser import HTMLParser
import sqlite3, os, re, html, hashlib, secrets, time, datetime, hmac, random, zlib, struct, base64, math
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from http.cookies import SimpleCookie

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.environ.get('PRESTIGE_DB', os.path.join(BASE, 'prestige.db'))
e = lambda s: html.escape(str(s if s is not None else ''))
fmt = lambda t: time.strftime('%d %b %Y, %H:%M', time.localtime(t))

# key, name, rank, color, permissions (owner can edit these in phase 2)
ROLES = [
 ('guest','Guest',0,'#6b7280','view'),
 ('member','Player',1,'#eab308','view,reply,thread,submit'),
 ('verified','Verified Member',2,'#38bdf8','view,reply,thread,submit'),
 ('org_member','Organization Member',3,'#22c55e','view,reply,thread,submit'),
 ('org_leader','Organization Leader',4,'#f59e0b','view,reply,thread,submit,org_manage'),
 ('org_deputy','Organization Deputy',5,'#fbbf24','view,reply,thread,submit,org_manage'),
 ('moderator','Moderator',6,'#a78bfa','view,reply,thread,submit,moderate,review'),
 ('administrator','Administrator',7,'#3b82f6','view,reply,thread,submit,moderate,review,ban,logs'),
 ('senior_admin','Senior Administrator',8,'#2563eb','view,reply,thread,submit,moderate,review,ban,logs,manage_users'),
 ('chief_admin','Chief Administrator',9,'#1d4ed8','view,reply,thread,submit,moderate,review,ban,logs,manage_users,manage_staff'),
 ('forum_admin','Forum Administrator',10,'#ef4444','view,reply,thread,submit,moderate,review,ban,logs,manage_users,manage_staff,admin_panel'),
 ('owner','Owner',11,'#dc2626','*'),
]
CUR = 'For curator of the project'
PREFIXES = ['Important','Pending review','On consideration','Reviewed','Approved','Rejected','Interesting','Closed', CUR]
NOPFX = ('Private organizations','Ballas','Families','Vagos','Marabunta','Bloods','LSPD','SAHP','FIB','NG','EMS','Government','DOC')
STATE = [('LSPD','Los Santos Police Department'),('SAHP','San Andreas Highway Patrol'),('FIB','Federal Investigation Bureau'),('NG','National Guard'),
         ('EMS','Emergency Medical Services'),('Government','Government of San Andreas'),('DOC','Department of Corrections')]
def F(n, d='', r=1, k=()): return (n, d, r, list(k))
def _server():
    arc = lambda: F('Archive', '', 6)
    return [F('Server Rules', '', 6),
     F('Complaints', '', 6, [F('Complaints about administrators and assistants', '', 1, [arc()]), F('Complaints about players', '', 1, [arc()])]),
     F('Applications', '', 6, [F('Application for admins', '', 1, [arc()]), F('Application for leaders', '', 1, [arc()])]),
     F('State organizations', '', 6, [F(n, d, 4) for n, d in STATE]),
     F('Ghetto', '', 6, [F(n, '', 4) for n in ('Ballas', 'Families', 'Vagos', 'Marabunta', 'Bloods')]),
     F('Private organizations'), F("Radio station 'LifeInvader'"),
     F('Role Play biographies', '', 1, [F('Approved biographies'), F('Rejected biographies')]),
     F('Global events', '', 1, [arc()])]
SECTIONS = [('Main Forum', [F('Server Rules', 'Rules every player must follow', 6), F('Suggestions', 'Ideas to improve PrestigeRP')]),
            ('Server #1 | EN', _server())]

def conn():
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row; c.execute('PRAGMA foreign_keys=ON'); return c

def init():
    c = conn()
    c.executescript('''
    CREATE TABLE IF NOT EXISTS roles(key TEXT PRIMARY KEY,name TEXT,rank INT,color TEXT,perms TEXT);
    CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,username TEXT UNIQUE COLLATE NOCASE,pw TEXT,salt TEXT,nickname TEXT,dob TEXT,status TEXT,email TEXT UNIQUE COLLATE NOCASE,bio TEXT DEFAULT '',avatar TEXT,
      character TEXT,player_id INT,role TEXT DEFAULT 'member',banned INT DEFAULT 0,created INT,last_seen INT);
    CREATE TABLE IF NOT EXISTS reads(user_id INT,thread_id INT,ts INT,PRIMARY KEY(user_id,thread_id));
    CREATE TABLE IF NOT EXISTS watches(user_id INT,thread_id INT,PRIMARY KEY(user_id,thread_id));
    CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,user_id INT,created INT);
    CREATE TABLE IF NOT EXISTS categories(id INTEGER PRIMARY KEY,parent_id INT,name TEXT,descr TEXT,icon TEXT,pos INT,post_rank INT DEFAULT 1);
    CREATE TABLE IF NOT EXISTS threads(id INTEGER PRIMARY KEY,cat_id INT,user_id INT,title TEXT,prefix TEXT,created INT,last_post INT,pinned INT DEFAULT 0,locked INT DEFAULT 0,views INT DEFAULT 0);
    CREATE TABLE IF NOT EXISTS posts(id INTEGER PRIMARY KEY,thread_id INT,user_id INT,body TEXT,created INT);''')
    try: c.execute('ALTER TABLE threads ADD COLUMN views INT DEFAULT 0')
    except sqlite3.OperationalError: pass
    for col in ('nickname TEXT', 'dob TEXT', 'status TEXT'):
        try: c.execute('ALTER TABLE users ADD COLUMN ' + col)
        except sqlite3.OperationalError: pass
    if not c.execute('SELECT 1 FROM roles').fetchone():
        c.executemany('INSERT INTO roles VALUES(?,?,?,?,?)', ROLES)
        n = [0]
        def add(parent, name, descr='', rank=1):
            n[0] += 1
            return c.execute('INSERT INTO categories(parent_id,name,descr,icon,pos,post_rank) VALUES(?,?,?,?,?,?)', (parent, name, descr, '', n[0], rank)).lastrowid
        def seed(parent, items):
            for name, descr, rank, kids in items: seed(add(parent, name, descr, rank), kids)
        for sec, forums in SECTIONS: seed(add(None, sec), forums)
    c.commit(); c.close()

def hash_pw(pw, salt): return hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1).hex()
# ---------------------------------------------------------------- bot protection (no external services)
SECRET = os.environ.get('SECRET_KEY', secrets.token_hex(32)).encode()
USED, HITS = {}, {}
FONT = {'0':(14,17,19,21,25,17,14),'1':(4,12,4,4,4,4,14),'2':(14,17,1,2,4,8,31),'3':(31,2,4,2,1,17,14),'4':(2,6,10,18,31,2,2),
        '5':(31,16,30,1,1,17,14),'6':(6,8,16,30,17,17,14),'7':(31,1,2,4,8,8,8),'8':(14,17,17,14,17,17,14),'9':(14,17,17,15,1,2,12)}
def sign(*a): return hmac.new(SECRET, '|'.join(map(str, a)).encode(), hashlib.sha256).hexdigest()[:32]
def new_challenge():
    ans = ''.join(secrets.choice('0123456789') for _ in range(6)); ts = int(time.time()); nonce = secrets.token_hex(6)
    return f'{ts}.{nonce}.{sign(ans, ts, nonce)}', ans
def check_captcha(token, answer):
    bad = 'Wrong verification code. Please try the new one.'
    try: ts, nonce, sig = token.split('.'); ts = int(ts)
    except Exception: return bad
    now = int(time.time())
    for k in [k for k, v in USED.items() if now - v > 1200]: USED.pop(k, None)
    if nonce in USED or now - ts > 900: return bad
    USED[nonce] = ts  # one attempt per code
    if now - ts < 3: return 'You submitted too fast. Please try again.'
    return None if hmac.compare_digest(sig, sign(answer.strip(), ts, nonce)) else bad
def throttle(key, limit, window):
    now = time.time(); h = [t for t in HITS.get(key, []) if now - t < window]
    if len(h) >= limit: HITS[key] = h; return True
    h.append(now); HITS[key] = h; return False
def png_captcha(code):
    W, H = 210, 64; rnd = random.SystemRandom(); px = bytearray([238, 242, 255] * (W * H))
    def put(x, y, c):
        if 0 <= x < W and 0 <= y < H: i = (y * W + x) * 3; px[i:i + 3] = bytes(c)
    def line(c, w=1):
        x1, y1, x2, y2 = rnd.randint(0, W), rnd.randint(0, H), rnd.randint(0, W), rnd.randint(0, H)
        for t in range(150):
            for d in range(w): put(x1 + (x2 - x1) * t // 150, y1 + (y2 - y1) * t // 150 + d, c)
    for _ in range(3): line((170, 178, 214))
    for i, ch in enumerate(code):
        sc = rnd.randint(3, 4); x0 = 10 + i * 32 + rnd.randint(-2, 2); y0 = rnd.randint(6, 20); ph = rnd.random() * 6
        col = rnd.choice([(30, 58, 138), (76, 29, 149), (15, 118, 110), (127, 29, 29)])
        for r, row in enumerate(FONT[ch]):
            for b in range(5):
                if row >> (4 - b) & 1:
                    for dy in range(sc):
                        for dx in range(sc): put(x0 + b * sc + dx + int(3 * math.sin(ph + r * .8)), y0 + r * sc + dy, col)
    for _ in range(2): line((130, 140, 190), 1)
    for _ in range(260): put(rnd.randint(0, W), rnd.randint(0, H), rnd.choice([(120, 130, 170), (205, 210, 235)]))
    raw = b''.join(b'\x00' + bytes(px[y * W * 3:(y + 1) * W * 3]) for y in range(H))
    ck = lambda t, d: struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    png = b'\x89PNG\r\n\x1a\n' + ck(b'IHDR', struct.pack('>IIBBBBB', W, H, 8, 2, 0, 0, 0)) + ck(b'IDAT', zlib.compress(raw)) + ck(b'IEND', b'')
    return base64.b64encode(png).decode()
def captcha_html():
    token, ans = new_challenge()
    return f"""<label>Verification — type the 6 digits you see</label><div class="cap"><img src="data:image/png;base64,{png_captcha(ans)}" width="210" height="64" alt="Verification code"><a href="/register" class="muted">↻ New code</a></div>
<input name="captcha" required inputmode="numeric" pattern="[0-9]{{6}}" maxlength="6" autocomplete="off" placeholder="Enter the 6 digits"><input type="hidden" name="ctoken" value="{token}">
<div class="hp" aria-hidden="true"><input name="website" tabindex="-1" autocomplete="off"></div>"""

def valid_dob(v):
    try: d = datetime.date.fromisoformat(v)
    except Exception: return False
    t = datetime.date.today(); age = t.year - d.year - ((t.month, t.day) < (d.month, d.day))
    return 13 <= age <= 100
def can(u, perm):
    p = u['perms'] if u else 'view'
    return p == '*' or perm in p.split(',')
def avatar(name, uid, size=40):
    return f'<span class="av" style="width:{size}px;height:{size}px;background:hsl({(uid or 0)*67%360},55%,38%);font-size:{size//2}px">{e(name[:1].upper())}<img src="/avatar/{uid}" alt="" loading="lazy" onerror="this.remove()"></span>'
def badge(name, color): return f'<span class="badge" style="color:{color};border-color:{color}">{e(name)}</span>'

LOGO = '<svg viewBox="0 0 40 40" width="34" height="34"><path d="M20 2 36 10v14c0 8-7 13-16 15C11 37 4 32 4 24V10z" fill="#0b1220" stroke="#3b82f6" stroke-width="2"/><path d="M14 28V12h8a5 5 0 0 1 0 10h-8" fill="none" stroke="#60a5fa" stroke-width="3" stroke-linecap="round"/></svg>'

def layout(u, title, body, q=''):
    nav = [('/','Home'),('/forum','Forum'),('/members','Members')]
    links = ''.join(f'<a href="{h}">{t}</a>' for h, t in nav)
    if u:
        right = acct_menu(u)
    else:
        right = '<a href="/login">Log in</a><a class="btn" href="/register">Register</a>'
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(title)} • PrestigeRP</title><link rel="stylesheet" href="/static/style.css"></head><body>
<header><div class="wrap nav"><a class="logo" href="/">{LOGO}<b>Prestige</b>RP</a><nav>{links}</nav>
<form action="/search" class="search"><input name="q" placeholder="Search threads…" value="{e(q)}"></form><div class="right">{right}</div></div></header>
<main class="wrap">{body}</main>
<footer><div class="wrap">© PrestigeRP Community Forum — an independent GTA 5 roleplay server. Not affiliated with any other project.</div></footer></body></html>'''

def flash(msg, kind='err'): return f'<div class="flash {kind}">{e(msg)}</div>' if msg else ''

# ---------------------------------------------------------------- pages
def home(db, u):
    s = lambda q: db.execute(q).fetchone()[0]
    newest = db.execute('SELECT username FROM users ORDER BY id DESC LIMIT 1').fetchone()
    online = db.execute('SELECT u.id,u.username,r.color FROM users u JOIN roles r ON r.key=u.role WHERE last_seen>? ORDER BY last_seen DESC', (time.time()-300,)).fetchall()
    stats = f'''<div class="stats"><div><b>{s("SELECT COUNT(*) FROM users")}</b>Members</div><div><b>{s("SELECT COUNT(*) FROM threads")}</b>Threads</div>
<div><b>{s("SELECT COUNT(*) FROM posts")}</b>Posts</div><div><b>{e(newest[0]) if newest else "—"}</b>Newest member</div></div>'''
    hero = '<section class="hero"><h1>Welcome to <span>PrestigeRP</span></h1><p>The official community forum for the PrestigeRP GTA 5 roleplay server — rules, complaints, applications and organizations.</p>'
    if not u: hero += '<a class="btn" href="/register">Create your account</a> <a class="btn ghost" href="/login">Log in</a>'
    hero += '</section>'
    on = ', '.join(f'<a style="color:{o["color"]}" href="/profile/{o["id"]}">{e(o["username"])}</a>' for o in online) or 'No members online right now'
    return '<h1 class="pagehead">Forums</h1>' + forum_index(db)

CHAT = '<svg viewBox="0 0 24 24" width="28" height="28" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><path d="M4 4h16v12H9l-5 4z"/><path d="M8 8h8M8 12h5"/></svg>'
fmtn = lambda n: f'{n/1000:.1f}K' if n >= 1000 else str(n)
pfx = lambda p: f'<span class="pf pf-{e(p).lower().replace(" ","-")}">{e(p)}</span>' if p else ''
def ago(t):
    d = int(time.time()) - t
    if d < 60: return 'just now'
    if d < 3600: return f'{d//60} minutes ago'
    if d < 86400: return f'{d//3600} hours ago'
    return time.strftime('%b %d, %Y', time.localtime(t))
def subtree(db, cid):
    ids = [cid]; i = 0
    while i < len(ids):
        ids += [r[0] for r in db.execute('SELECT id FROM categories WHERE parent_id=?', (ids[i],))]; i += 1
    return ids
def forum_row(db, c):
    ids = subtree(db, c['id']); ph = ','.join('?' * len(ids))
    tc = db.execute(f'SELECT COUNT(*) FROM threads WHERE cat_id IN ({ph})', ids).fetchone()[0]
    pc = db.execute(f'SELECT COUNT(*) FROM posts p JOIN threads t ON t.id=p.thread_id WHERE t.cat_id IN ({ph})', ids).fetchone()[0]
    lt = db.execute(f'SELECT t.id,t.title,t.prefix,t.last_post,u.id uid,u.username,r.color FROM threads t JOIN users u ON u.id=t.user_id JOIN roles r ON r.key=u.role WHERE t.cat_id IN ({ph}) ORDER BY t.last_post DESC LIMIT 1', ids).fetchone()
    kids = db.execute('SELECT * FROM categories WHERE parent_id=? ORDER BY pos', (c['id'],)).fetchall()
    subs = '<details class="subs"><summary>Sub-forums</summary>' + ''.join(f'<a href="/category/{k["id"]}">{e(k["name"])}</a>' for k in kids) + '</details>' if kids else ''
    new = '<span class="new">NEW</span>' if lt and time.time() - lt['last_post'] < 86400 else ''
    last = '<span class="muted">No threads yet</span>'
    if lt:
        last = f'{avatar(lt["username"],lt["uid"],34)}<div>{pfx(lt["prefix"])} <a href="/thread/{lt["id"]}">{e(lt["title"][:28])}</a><div class="muted">{ago(lt["last_post"])} · <b style="color:{lt["color"]}">{e(lt["username"])}</b></div></div>'
    return f"""<div class="frow"><div class="ficon{' on' if tc or kids else ''}">{CHAT}</div><div class="fmain"><a class="fname{' bold' if tc or kids else ''}" href="/category/{c["id"]}">{e(c["name"])}</a> {new}{subs}
{f'<div class="muted">{e(c["descr"])}</div>' if c['descr'] and not kids else ''}</div><div class="fstat"><b>{fmtn(tc)}</b>Threads</div><div class="fstat"><b>{fmtn(pc)}</b>Messages</div><div class="flast">{last}</div></div>"""
def forum_index(db):
    groups = db.execute('SELECT * FROM categories WHERE parent_id IS NULL ORDER BY pos').fetchall(); out = ''
    for g in [g for g in groups if not g['name'].startswith('Server #')]:
        out += f'<section class="group"><h2>📢 {e(g["name"])}</h2>' + ''.join(forum_row(db, k) for k in db.execute('SELECT * FROM categories WHERE parent_id=? ORDER BY pos', (g['id'],))) + '</section>'
    return out + '<section class="group"><h2>🎮 Game Section</h2>' + ''.join(forum_row(db, g) for g in groups if g['name'].startswith('Server #')) + '</section>'
def category(db, u, cid, msg=''):
    c = db.execute('SELECT * FROM categories WHERE id=?', (cid,)).fetchone()
    if not c: return None
    kids = db.execute('SELECT * FROM categories WHERE parent_id=? ORDER BY pos', (cid,)).fetchall()
    if not kids: return category_old(db, u, cid, msg)
    trail, p = [], c['parent_id']
    while p:
        a = db.execute('SELECT * FROM categories WHERE id=?', (p,)).fetchone(); trail.insert(0, f'<a href="/category/{a["id"]}">{e(a["name"])}</a>'); p = a['parent_id']
    gs = 'Game Section › ' if trail and 'Server #' in trail[0] else ''
    crumb = '<div class="crumb"><a href="/">Home</a> › <a href="/forum">Forums</a> › ' + ('Game Section' if c['parent_id'] is None and c['name'].startswith('Server #') else gs + ''.join(t + ' › ' for t in trail) + e(c['name'])) + '</div>'
    return f'{crumb}<div class="ptitle"><h1>{e(c["name"])}</h1></div><section class="group">' + ''.join(forum_row(db, k) for k in kids) + '</section>'

def forum_index_old(db):
    out = ''
    for g in db.execute('SELECT * FROM categories WHERE parent_id IS NULL ORDER BY pos'):
        rows = ''
        for c in db.execute('''SELECT c.*,(SELECT COUNT(*) FROM threads t WHERE t.cat_id=c.id) tc,
          (SELECT COUNT(*) FROM posts p JOIN threads t ON t.id=p.thread_id WHERE t.cat_id=c.id) pc,
          (SELECT t.id||'|'||t.title||'|'||t.last_post FROM threads t WHERE t.cat_id=c.id ORDER BY t.last_post DESC LIMIT 1) lt
          FROM categories c WHERE parent_id=? ORDER BY pos''', (g['id'],)):
            last = '<span class="muted">No threads yet</span>'
            if c['lt']:
                tid, ttl, ts = c['lt'].split('|', 2)
                last = f'<a href="/thread/{tid}">{e(ttl[:34])}</a><br><span class="muted">{fmt(int(ts))}</span>'
            rows += f'''<div class="row"><div class="ico">{c["icon"]}</div><div class="grow"><a class="cat" href="/category/{c["id"]}">{e(c["name"])}</a>
<div class="muted">{e(c["descr"])}</div></div><div class="num"><b>{c["tc"]}</b> threads<br><b>{c["pc"]}</b> posts</div><div class="last">{last}</div></div>'''
        out += f'<section class="group"><h2>{g["icon"]} {e(g["name"])}</h2>{rows}</section>'
    return out

def category_old(db, u, cid, msg=''):
    c = db.execute('SELECT * FROM categories WHERE id=? AND parent_id IS NOT NULL', (cid,)).fetchone()
    if not c: return None
    ts = db.execute('''SELECT t.*,u.username,u.id uid,(SELECT COUNT(*)-1 FROM posts p WHERE p.thread_id=t.id) rc FROM threads t JOIN users u ON u.id=t.user_id
      WHERE cat_id=? ORDER BY pinned DESC,last_post DESC LIMIT 100''', (cid,)).fetchall()
    rows = ''.join(f'''<div class="row"><div class="ico">{avatar(t["username"],t["uid"])}</div><div class="grow">
{pfx(t["prefix"])} <a class="cat" href="/thread/{t["id"]}">{e(t["title"])}</a>
<div class="muted">by {e(t["username"])} • {fmt(t["created"])}</div></div><div class="num"><b>{t["rc"]}</b> replies</div></div>''' for t in ts) or '<div class="row muted">No threads here yet.</div>'
    rank = u['rank'] if u else 0
    btn = f'<a class="btn" href="/category/{cid}/new">+ New thread</a>' if can(u,'thread') and rank >= c['post_rank'] else \
          ('<a class="btn ghost" href="/login">Log in to post</a>' if not u else '<span class="muted">Only higher ranks can start threads here.</span>')
    return f'<div class="crumb"><a href="/forum">Forum</a> › {e(c["name"])}</div><div class="bar"><h1>{c["icon"]} {e(c["name"])}</h1>{btn}</div>{flash(msg)}<section class="group">{rows}</section>'

def new_thread_form(c, msg='', f={}, staff=False):
    opts = ''.join(f'<option{" selected" if f.get("prefix")==p else ""}>{p}</option>' for p in ([''] + (PREFIXES if staff else ['Pending review', 'Interesting'])))
    return f'''<div class="crumb"><a href="/forum">Forum</a> › <a href="/category/{c["id"]}">{e(c["name"])}</a> › New thread</div>{flash(msg)}
<form method="post" class="panel form"><label>Prefix</label><select name="prefix">{opts}</select><label>Title</label>
<input name="title" maxlength="120" required value="{e(f.get("title",""))}"><label>Message (add evidence links on separate lines)</label>
<textarea name="body" rows="10" required>{e(f.get("body",""))}</textarea><button class="btn">Post thread</button></form>'''

def thread(db, u, tid, msg=''):
    t = db.execute('SELECT t.*,c.name cname,c.id cid FROM threads t JOIN categories c ON c.id=t.cat_id WHERE t.id=?', (tid,)).fetchone()
    if not t: return None
    posts = db.execute('''SELECT p.*,u.username,u.nickname,u.role,u.last_seen,u.created ucr,(SELECT COUNT(*) FROM posts x WHERE x.user_id=u.id) msgs,r.name rname,r.color rcolor FROM posts p JOIN users u ON u.id=p.user_id
      JOIN roles r ON r.key=u.role WHERE thread_id=? ORDER BY p.id''', (tid,)).fetchall()
    ph = ''.join(f'''<div class="post"><div class="side">{card({"username":p["username"],"nickname":p["nickname"],"id":p["user_id"],"last_seen":p["last_seen"],"role":p["role"],"rname":p["rname"],"color":p["rcolor"],"created":p["ucr"]},p["msgs"])}<small>{e(p["nickname"] or "")}</small></div>
<div class="content"><div class="muted">{fmt(p["created"])}</div><div class="text">{render_body(p["body"])}</div></div></div>''' for p in posts)
    reply = ('<div class="muted panel">This thread is locked.</div>' if t['locked'] else
      f'<form method="post" action="/thread/{tid}/reply" class="panel form"><label>Reply</label>{editor_html("")}<button class="btn">Post reply</button></form>'
      if u and can(u,'reply') else '<div class="panel muted"><a href="/login">Log in</a> to reply.</div>')
    return f'<div class="crumb"><a href="/forum">Forum</a> › <a href="/category/{t["cid"]}">{e(t["cname"])}</a></div><h1>{pfx(t["prefix"])} {e(t["title"])}</h1>{flash(msg)}{modbar(u,t,db)}{ph}{reply}'

EYE = '<button type="button" class="eye" title="Show / hide password" onclick="var i=this.previousElementSibling;i.type=i.type==\'password\'?\'text\':\'password\'">👁</button>'
def auth_page(kind, msg='', f={}):
    reg = kind == 'register'
    today = datetime.date.today().isoformat()
    extra = f"""<label>Nickname</label><input name="nickname" required minlength="2" maxlength="24" placeholder="How others will see you" value="{e(f.get("nickname",""))}">""" if reg else ''
    mail = f"""<label>Email</label><input name="email" type="email" required value="{e(f.get("email",""))}">
<label>Date of birth</label><input name="dob" type="date" required max="{today}" value="{e(f.get("dob",""))}">""" if reg else ''
    pw2 = f'<label>Confirm password</label><div class="pw"><input name="pw2" type="password" required>{EYE}</div>' if reg else ''
    cap = captcha_html() if reg else ''
    alt = '<p class="muted">Already registered? <a href="/login">Log in</a></p>' if reg else '<p class="muted">No account? <a href="/register">Register</a></p>'
    return f"""<div class="authbox panel"><h1>{"Create account" if reg else "Log in"}</h1>{flash(msg)}<form method="post" class="form">{extra}
<label>{"Username" if reg else "Username or email"}</label><input name="username" required maxlength="60" value="{e(f.get("username",""))}">{mail}
<label>Password</label><div class="pw"><input name="pw" type="password" required minlength="{8 if reg else 1}">{EYE}</div>{pw2}{cap}<button class="btn">{"Register" if reg else "Log in"}</button></form>{alt}</div>"""

def members(db):
    rows = ''.join(f'''<div class="row"><div class="ico">{avatar(m["username"],m["id"])}</div><div class="grow"><a class="cat" href="/profile/{m["id"]}">{e(m["username"])}</a>
<div class="muted">{e(m["nickname"] or "")}</div></div><div>{badge(m["rname"],m["color"])}</div><div class="num muted">Joined {fmt(m["created"])}</div></div>'''
      for m in db.execute('SELECT u.*,r.name rname,r.color FROM users u JOIN roles r ON r.key=u.role ORDER BY r.rank DESC,u.id'))
    return f'<h1>👥 Members</h1><section class="group">{rows}</section>'

def staff(db):
    out = ''
    for r in db.execute('SELECT * FROM roles WHERE rank>=6 ORDER BY rank DESC'):
        us = db.execute('SELECT * FROM users WHERE role=? AND banned=0', (r['key'],)).fetchall()
        if us: out += f'<section class="group"><h2 style="color:{r["color"]}">{e(r["name"])}</h2>' + ''.join(
            f'<div class="row"><div class="ico">{avatar(x["username"],x["id"])}</div><div class="grow"><a class="cat" href="/profile/{x["id"]}">{e(x["username"])}</a><div class="muted">{e(x["nickname"] or "")}</div></div></div>' for x in us) + '</section>'
    return '<h1>🛡️ Staff Team</h1>' + (out or '<p class="muted">No staff yet.</p>')

def profile_old(db, uid):
    m = db.execute('SELECT u.*,r.name rname,r.color FROM users u JOIN roles r ON r.key=u.role WHERE u.id=?', (uid,)).fetchone()
    if not m: return None
    on = m['last_seen'] and m['last_seen'] > time.time()-300
    n = db.execute('SELECT COUNT(*) FROM posts WHERE user_id=?', (uid,)).fetchone()[0]
    return f'''<div class="panel profile">{avatar(m["username"],m["id"],96)}<div><h1>{e(m["username"])} {badge(m["rname"],m["color"])}</h1>
<p>🎭 Nickname: <b>{e(m["nickname"] or m["username"])}</b></p>
<p>{"🟢 Online" if on else "⚫ Offline"} • Joined {fmt(m["created"])} • {n} posts{" • <b style='color:#ef4444'>BANNED</b>" if m["banned"] else ""}</p></div></div>'''

def search(db, q):
    res = ''
    if q:
        like = f'%{q}%'
        res = ''.join(f'<div class="row"><div class="grow">{pfx(t["prefix"])} <a class="cat" href="/thread/{t["id"]}">{e(t["title"])}</a><div class="muted">in {e(t["cname"])}</div></div></div>'
          for t in db.execute('''SELECT DISTINCT t.*,c.name cname FROM threads t JOIN categories c ON c.id=t.cat_id LEFT JOIN posts p ON p.thread_id=t.id
            WHERE t.title LIKE ? OR p.body LIKE ? ORDER BY t.last_post DESC LIMIT 50''', (like, like))) or '<div class="row muted">No results.</div>'
    return f'<h1>🔍 Search</h1><section class="group">{res or "<div class=row>Type a keyword in the search box.</div>"}</section>'

ICONS = {'guest':'👤','member':'👥','verified':'✔️','org_member':'🏢','org_leader':'⭐','org_deputy':'🌟','moderator':'🛡️',
         'administrator':'⚔️','senior_admin':'⚔️','chief_admin':'👑','forum_admin':'🔧','owner':'💎'}
def card(m, msgs):
    nick = (m['nickname'] if 'nickname' in m.keys() else '') or m['username']
    dot = '<i class="online%s"></i>' % ('' if m['last_seen'] and m['last_seen'] > time.time()-300 else ' off')
    return f"""<div class="pcard"><div class="avwrap">{avatar(m["username"],m["id"],104)}{dot}</div><a class="pname" style="color:{m["color"]}" href="/profile/{m["id"]}">{e(nick)}</a>
<div class="rtitle">{e(m["rname"])}</div><div class="rbar" style="background:{m["color"]};border-color:{m["color"]}">{e(m["rname"])}</div>
<dl><dt>Joined:</dt><dd>{time.strftime("%b %d, %Y", time.localtime(m["created"]))}</dd><dt>Messages:</dt><dd>{msgs}</dd></dl></div>"""

def profile(db, uid, viewer=None):
    m = db.execute('SELECT u.*,r.name rname,r.color FROM users u JOIN roles r ON r.key=u.role WHERE u.id=?', (uid,)).fetchone()
    if not m: return None
    n = db.execute('SELECT COUNT(*) FROM posts WHERE user_id=?', (uid,)).fetchone()[0]
    edit = '<p><a class="btn" href="/settings">Edit profile</a></p>' if viewer and viewer['id'] == uid else ''
    bio = e(m['bio']).replace(chr(10), '<br>') or '<span class="muted">This user has not written a bio yet.</span>'
    ban = '<p style="color:#ef4444"><b>BANNED</b></p>' if m['banned'] else ''
    return f"""<div class="profile">{card(m, n)}<div class="panel grow"><h2>{e(m["username"])}</h2>{ban}
<p>🎭 Nickname: <b>{e(m["nickname"] or m["username"])}</b></p><p class="muted">{e(m["status"] or "")}</p><h3>About</h3><p>{bio}</p>{edit}</div></div>"""

SETTINGS_JS = """<script>
document.getElementById('pic').onchange=function(){var f=this.files[0];if(!f)return;var r=new FileReader();r.onload=function(){var i=new Image();i.onload=function(){
var c=document.createElement('canvas');c.width=c.height=256;var s=Math.min(i.width,i.height),x=c.getContext('2d');
x.drawImage(i,(i.width-s)/2,(i.height-s)/2,s,s,0,0,256,256);var d=c.toDataURL('image/jpeg',0.85);
document.getElementById('avatar').value=d;document.getElementById('prev').src=d;document.getElementById('prev').style.display='block'};i.src=r.result};r.readAsDataURL(f)};</script>"""

def settings_page(u, msg='', ok=False):
    return f"""<h1>⚙️ Profile settings</h1>{flash(msg, 'ok' if ok else 'err')}<form method="post" class="panel form" style="max-width:560px">
<label>Profile picture (any image — it is cropped to a square automatically)</label><input type="file" id="pic" accept="image/*">
<img id="prev" style="display:none;width:96px;height:96px;border-radius:50%;object-fit:cover"><input type="hidden" name="avatar" id="avatar">
<label>Nickname</label><input name="nickname" maxlength="24" value="{e(u["nickname"] or "")}"><label>Bio (max 500 characters)</label><textarea name="bio" rows="6" maxlength="500">{e(u["bio"])}</textarea><button class="btn">Save changes</button></form>{SETTINGS_JS}"""

def modbar(u, t, db):
    if not can(u, 'moderate'): return ''
    opts = ''.join(f'<option value="{p}"{" selected" if t["prefix"]==p else ""}>{p or "(No prefix)"}</option>' for p in PREFIXES + [''])
    arc = db.execute("SELECT 1 FROM categories WHERE parent_id=? AND name='Archive'", (t['cat_id'],)).fetchone()
    ab = '<button class="btn" name="act" value="archive">📦 Move to Archive</button>' if arc else ''
    return f'<form method="post" action="/thread/{t["id"]}/mod" class="panel arow"><b>Staff:</b><select name="prefix">{opts}</select><button class="btn" name="act" value="prefix">Set status</button><button class="btn" name="act" value="pin">{"Unpin" if t["pinned"] else "Pin"}</button><button class="btn" name="act" value="lock">{"Unlock" if t["locked"] else "Lock"}</button>{ab}</form>'
def trow(db, u, t):
    dot = '<i class="udot"></i>' if u and (t['rts'] is None or t['rts'] < t['last_post']) else ''
    new = time.time() - t['created'] < 86400
    lp = db.execute('SELECT u.username,u.id,r.color FROM posts p JOIN users u ON u.id=p.user_id JOIN roles r ON r.key=u.role WHERE p.thread_id=? ORDER BY p.id DESC LIMIT 1', (t['id'],)).fetchone()
    icons = ('<span title="Locked">🔒</span>' if t['locked'] else '') + ('<span title="Pinned">📌</span>' if t['pinned'] else '')
    nb = ' <span class="new">NEW</span>' if new else ''
    return f"""<div class="trow"><div class="tav">{dot}{avatar(t["username"],t["uid"],40)}</div><div class="tmain">{pfx(t["prefix"])} <a class="tt{' bold' if new else ''}" href="/thread/{t["id"]}">{e(t["title"])}</a>{nb}
<div class="muted"><b style="color:{t["color"]}">{e(t["username"])}</b> · {ago(t["created"])}</div></div><div class="tmi">{icons}</div><div class="tcol">{t["rc"]}</div><div class="tcol">{fmtn(t["views"])}</div>
<div class="tlast">{ago(t["last_post"])}<br><b style="color:{lp["color"]}">{e(lp["username"])}</b></div>{avatar(lp["username"],lp["id"],28)}</div>"""
def category(db, u, cid, msg='', qs=None):
    qs = qs or {}
    c = db.execute('SELECT * FROM categories WHERE id=?', (cid,)).fetchone()
    if not c: return None
    kids = db.execute('SELECT * FROM categories WHERE parent_id=? ORDER BY pos', (cid,)).fetchall()
    trail, p = [], c['parent_id']
    while p:
        a = db.execute('SELECT * FROM categories WHERE id=?', (p,)).fetchone(); trail.insert(0, f'<a href="/category/{a["id"]}">{e(a["name"])}</a>'); p = a['parent_id']
    top = c['parent_id'] is None
    gs = 'Game Section › ' if trail and 'Server #' in trail[0] else ''
    crumb = '<div class="crumb"><a href="/">Home</a> › <a href="/forum">Forums</a> › ' + ('Game Section' if top and c['name'].startswith('Server #') else gs + ''.join(t + ' › ' for t in trail) + e(c['name'])) + '</div>'
    canpost = bool(not top and u and can(u, 'thread') and u['rank'] >= c['post_rank'])
    btn = f'<a class="postbtn" href="/category/{cid}/new">✎ POST THREAD</a>' if canpost else ''
    out = f'{crumb}{flash(msg)}<div class="ptitle tbar"><h1>{e(c["name"])}</h1>{btn}</div>'
    if kids: out += '<section class="group">' + ''.join(forum_row(db, k) for k in kids) + '</section>'
    if top: return out
    pf = qs.get('prefix', ''); pf = pf if pf in PREFIXES else ''
    ts = db.execute('SELECT t.*,u.username,u.id uid,r.color,(SELECT COUNT(*)-1 FROM posts p WHERE p.thread_id=t.id) rc,(SELECT ts FROM reads WHERE user_id=? AND thread_id=t.id) rts FROM threads t JOIN users u ON u.id=t.user_id JOIN roles r ON r.key=u.role WHERE t.cat_id=?'
        + (' AND t.prefix=?' if pf else '') + ' ORDER BY t.pinned DESC,t.last_post DESC LIMIT 100', [u['id'] if u else 0, cid] + ([pf] if pf else [])).fetchall()
    if kids and not ts and not pf: return out
    tool = f'<div class="toolbar"><form method="post" action="/category/{cid}/read"><button class="tb">☑</button><button class="tb">MARK READ</button></form></div>' if u else ''
    flt = f'<details class="filters"><summary>Filters ▾</summary><div><a href="/category/{cid}">All</a>' + ''.join(f'<a href="/category/{cid}?prefix={p.replace(" ", "+")}">{p}</a>' for p in PREFIXES) + '</div></details>'
    quick = ''
    if canpost:
        ap = allowed_prefixes(c, u['rank']); sel = '<select name="prefix">' + ''.join(f'<option value="{x}">{x or "(No prefix)"}</option>' for x in ap) + '</select>' if ap else ''
        quick = f'<form action="/category/{cid}/new" class="quick">{avatar(u["username"],u["id"],36)}<div class="qbox">{sel}<input name="title" placeholder="Thread title" maxlength="120"></div></form>'
    head = '<div class="thead"><span class="tl">Title</span><span>Replies</span><span>Views</span><span class="tr">Latest</span></div>'
    rows = ''.join(trow(db, u, t) for t in ts) or '<div class="row muted">No threads here yet.</div>'
    nop = '' if canpost else '<div class="noperm">YOU HAVE INSUFFICIENT PRIVILEGES TO POST THREADS HERE.</div>'
    return f'{out}{tool}<section class="group tlist">{flt}{quick}{head}{rows}</section>{nop}'

PERMS = {'view':'View forum','reply':'Reply to threads','thread':'Create threads','submit':'Submit complaints / applications','org_manage':'Manage own organization','moderate':'Moderate threads (status, pin, lock, archive)','review':'Review complaints & applications','ban':'Warn & ban users','logs':'View admin logs','manage_users':'Manage users & assign roles','manage_staff':'Promote / demote staff','manage_roles':'Create & edit roles','admin_panel':'Manage forums / admin dashboard'}
PID = ('Your ID', 'In-game ID', 'text'); PN = ("Player's nickname", 'Enter your game nickname (for example: Crazy_Moore)', 'text'); PROOF = ('Proofs', '[LINK ONLY] [MULTIPLE POSSIBLE]', 'proof')
FORMS = {'Complaints about administrators and assistants': [PID, PN, ("Administrator's nickname", "Specify the administrator's nickname (for example: Crazy_Moore)", 'text'), ('Date', 'Enter the date', 'date'), ('Time', 'Specify the time', 'text'), PROOF],
         'Complaints about players': [PID, PN, ('Suspect ID', 'Enter the suspect ID', 'text'), ('Date of violation', '', 'date'), ('Time of violation', 'Specify exact time of violation', 'text'), PROOF]}
FORM_JS = "<script>function wrap(a,b){var t=document.getElementById('body'),s=t.selectionStart,e=t.selectionEnd;t.value=t.value.slice(0,s)+a+t.value.slice(s,e)+b+t.value.slice(e);t.focus()}function addlink(){var u=prompt('Paste the link (https://...)');if(u)wrap(u,'')}</script>"
def allowed_prefixes(c, rank):
    if c['name'] in NOPFX: return []
    adm = c['name'].startswith('Complaints about admin')
    if rank >= 6: return [p for p in PREFIXES if p != CUR or adm] + ['']
    return ['Pending review'] + ([CUR] if adm else []) + ['']
def bb(t):
    t = e(t)
    t = re.sub(r'(https?://[^\s<]+)', r'<a href="\1" target="_blank" rel="nofollow noopener">\1</a>', t)
    t = re.sub(r'\[b\](.*?)\[/b\]', r'<b>\1</b>', t, flags=re.S); t = re.sub(r'\[i\](.*?)\[/i\]', r'<i>\1</i>', t, flags=re.S)
    return re.sub(r'\[quote\](.*?)\[/quote\]', r'<blockquote>\1</blockquote>', t, flags=re.S).replace('\n', '<br>')
def thread_form(c, spec, allowed, f, msg=''):
    cur = f.get('prefix') or (allowed[0] if allowed else '')
    sel = '<select name="prefix">' + ''.join(f'<option value="{x}"{" selected" if x == cur else ""}>{x or "(No prefix)"}</option>' for x in allowed) + '</select>' if allowed else ''
    rows = ''.join(f"""<div class="frm"><div class="fl"><b>{e(l)}:</b><small>Required</small></div><div class="fi"><input name="f{i}" type="{'date' if k == 'date' else 'text'}" required value="{e(f.get(f'f{i}', ''))}">{f'<div class="hint">{e(h)}</div>' if h else ''}</div></div>""" for i, (l, h, k) in enumerate(spec))
    return f"""<div class="crumb"><a href="/forum">Forums</a> › <a href="/category/{c["id"]}">{e(c["name"])}</a></div><div class="ptitle"><h1>Post thread</h1></div>{flash(msg)}
<form method="post" class="group nform"><div class="titlerow">{sel}<input name="title" placeholder="Thread title" required maxlength="120" value="{e(f.get("title", ""))}"></div>
{editor_html(f.get("body", ""))}{rows}
<div class="frm"><div class="fl">Options:</div><div class="fi"><label class="chk"><input type="checkbox" name="watch" value="1" checked> Watch this thread…</label><label class="chk sub"><input type="checkbox" disabled> and receive email notifications <span class="muted">(coming soon)</span></label></div></div>
<div class="fbar"><button class="postbtn">✎ POST THREAD</button></div></form>"""
def roles_post(db, u, key, form):
    owner = u['perms'] == '*'
    r = db.execute('SELECT * FROM roles WHERE key=?', (key,)).fetchone() if key != 'new' else None
    if key != 'new' and not r: return 'Role not found.', False
    if r and not owner and r['rank'] >= u['rank']: return 'You cannot change a role at or above your own rank.', False
    if form.get('act') == 'delete':
        if not r or r['key'] in ('owner', 'guest', 'member'): return 'Built-in roles cannot be deleted.', False
        db.execute("UPDATE users SET role='member' WHERE role=?", (key,)); db.execute('DELETE FROM roles WHERE key=?', (key,)); db.commit(); return 'Role deleted. Its members are now Player.', True
    name, color = form.get('name', '').strip()[:30], form.get('color', '')
    try: rank = int(form.get('rank', '1'))
    except ValueError: rank = -1
    if not name or not re.fullmatch(r'#[0-9a-fA-F]{6}', color) or not 0 <= rank <= 998: return 'Enter a name, a colour and a rank (0-998).', False
    if not owner and rank >= u['rank']: return 'The rank must be lower than your own.', False
    perms = ','.join(k for k in form['_all'].get('perm', []) if k in PERMS)
    if r and r['key'] == 'owner': db.execute('UPDATE roles SET name=?,color=? WHERE key=?', (name, color, key))
    elif r: db.execute('UPDATE roles SET name=?,color=?,rank=?,perms=? WHERE key=?', (name, color, rank, perms, key))
    else: db.execute('INSERT INTO roles VALUES(?,?,?,?,?)', (re.sub(r'[^a-z0-9]+', '_', name.lower()).strip('_')[:20] + '_' + secrets.token_hex(2), name, rank, color, perms))
    db.commit(); return 'Role saved.', True
def roles_admin(db, u, key=None, msg='', ok=False):
    if key is not None:
        r = None if key == 'new' else db.execute('SELECT * FROM roles WHERE key=?', (key,)).fetchone()
        if key != 'new' and not r: return None
        cur = (r['perms'] if r else 'view,reply,thread,submit').split(',')
        lock = ' disabled' if r and r['key'] == 'owner' else ''
        checks = ''.join(f'<label class="chk"><input type="checkbox" name="perm" value="{k}"{" checked" if "*" in cur or k in cur else ""}{lock}> {v}</label>' for k, v in PERMS.items())
        dele = '<button class="btn red" name="act" value="delete" onclick="return confirm(\'Delete this role?\')">Delete role</button>' if r and r['key'] not in ('owner', 'guest', 'member') else ''
        return f"""<h1>{"Edit role" if r else "Create role"}</h1><form method="post" action="/admin/roles/{key}" class="panel"><div class="arow"><label>Name<br><input name="name" required maxlength="30" value="{e(r['name'] if r else '')}"></label>
<label>Colour<br><input type="color" name="color" class="colorin" value="{r['color'] if r else '#3b82f6'}"></label><label>Rank (higher = more senior)<br><input name="rank" type="number" min="0" max="998" value="{r['rank'] if r else 1}" style="width:110px"></label></div>
<h3>Permissions</h3><div class="perms">{checks}</div><button class="btn">Save role</button> <a class="btn ghost" href="/admin/roles">Cancel</a> {dele}</form>"""
    rows = ''.join(f"""<div class="row"><span class="dot" style="background:{r["color"]}"></span><div class="grow">{badge(r["name"], r["color"])}<div class="muted">Rank {r["rank"]} • {"all permissions" if r["perms"] == "*" else str(len([x for x in r["perms"].split(",") if x])) + " permissions"} • {r["n"]} members</div></div><a class="btn" href="/admin/roles/{r["key"]}">Edit</a></div>"""
        for r in db.execute('SELECT r.*,(SELECT COUNT(*) FROM users x WHERE x.role=r.key) n FROM roles r ORDER BY rank DESC'))
    return f'<div class="bar"><h1>👑 Roles</h1><span><a class="btn ghost" href="/admin/users">Assign roles to members →</a> <a class="btn" href="/admin/roles/new">+ Create role</a></span></div>{flash(msg, "ok" if ok else "err")}<div class="panel">{rows}</div>'
def users_post(db, u, form):
    owner = u['perms'] == '*'
    m = db.execute('SELECT u.*,r.rank rk FROM users u JOIN roles r ON r.key=u.role WHERE u.id=?', (form.get('id', '0'),)).fetchone()
    if not m or m['id'] == u['id'] or not (owner or m['rk'] < u['rank']): return 'Not allowed.', False
    if form.get('act') == 'role':
        r = db.execute('SELECT * FROM roles WHERE key=?', (form.get('role', ''),)).fetchone()
        if not r or r['key'] == 'guest' or (not owner and r['rank'] >= u['rank']): return 'Not allowed.', False
        db.execute('UPDATE users SET role=? WHERE id=?', (r['key'], m['id'])); db.commit(); return f'{m["username"]} is now {r["name"]}.', True
    if form.get('act') == 'ban':
        db.execute('UPDATE users SET banned=1-banned WHERE id=?', (m['id'],)); db.execute('DELETE FROM sessions WHERE user_id=?', (m['id'],)); db.commit(); return 'Updated.', True
    return '', False
def users_admin(db, u, q='', msg='', ok=False):
    owner = u['perms'] == '*'; roles = db.execute("SELECT * FROM roles WHERE key!='guest' ORDER BY rank DESC").fetchall(); rows = ''
    for m in db.execute('SELECT u.*,r.rank rk FROM users u JOIN roles r ON r.key=u.role WHERE u.username LIKE ? OR u.nickname LIKE ? OR u.email LIKE ? ORDER BY r.rank DESC,u.id LIMIT 100', (f'%{q}%',) * 3):
        opts = ''.join(f'<option value="{x["key"]}"{" selected" if x["key"] == m["role"] else ""}>{e(x["name"])}</option>' for x in roles if owner or x['rank'] < u['rank'] or x['key'] == m['role'])
        ctl = f'<select name="role">{opts}</select><button class="btn" name="act" value="role">Save role</button><button class="btn red" name="act" value="ban">{"Unban" if m["banned"] else "Ban"}</button>' if (owner or m['rk'] < u['rank']) and m['id'] != u['id'] else '<span class="muted">—</span>'
        rows += f'<form method="post" class="row"><input type="hidden" name="id" value="{m["id"]}">{avatar(m["username"], m["id"], 36)}<div class="grow"><b>{e(m["username"])}</b>{" 🚫" if m["banned"] else ""}<div class="muted">{e(m["nickname"] or "")} • {e(m["email"])}</div></div>{ctl}</form>'
    return f'<h1>👤 Users</h1>{flash(msg, "ok" if ok else "err")}<form class="arow"><input name="q" placeholder="Search username, nickname or email" value="{e(q)}" style="min-width:280px"><button class="btn">Search</button></form><div class="panel">{rows}</div>'

def acct_menu(u):
    nick = u['nickname'] or u['username']; adm = ''
    items = [(h, t) for h, t, perm in (('/admin/forums', 'Manage forums', 'admin_panel'), ('/admin/roles', 'Roles', 'manage_roles'), ('/admin/users', 'Users', 'manage_users')) if can(u, perm)]
    if items: adm = '<div class="mgrp">Administration</div><div class="mlinks">' + ''.join(f'<a href="{h}">{t}</a>' for h, t in items) + '</div>'
    return f"""<details class="acct"><summary>{avatar(u["username"], u["id"], 30)}<span>{e(nick)}</span></summary><div class="menu"><div class="mtab">Your account</div>
<div class="mhead">{avatar(u["username"], u["id"], 64)}<div><b style="color:{u["rcolor"]}">{e(nick)}</b><div>{e(u["rname"])}</div><dl><dt>Messages:</dt><dd>{u["msgs"]}</dd><dt>Joined:</dt><dd>{time.strftime("%b %d, %Y", time.localtime(u["created"]))}</dd></dl></div></div>
<div class="mlinks"><a href="/profile/{u["id"]}">Your profile</a><a href="/settings">Account details</a><a href="/settings/password">Password and security</a></div>{adm}
<div class="mlinks"><a href="/logout">Log out</a></div><form method="post" action="/status" class="mstatus"><input name="status" placeholder="Update your status…" maxlength="100" value="{e(u["status"] or "")}"></form></div></details>
<script>document.addEventListener('click',function(x){{if(!x.target.closest('details.acct'))document.querySelectorAll('details.acct').forEach(function(d){{d.open=false}})}})</script>"""
def pw_page(msg='', ok=False):
    eye = EYE
    return f"""<div class="authbox panel"><h1>Password and security</h1>{flash(msg, 'ok' if ok else 'err')}<form method="post" class="form"><label>Current password</label><div class="pw"><input name="old" type="password" required>{eye}</div>
<label>New password (min. 8 characters)</label><div class="pw"><input name="new" type="password" required minlength="8">{eye}</div><label>Repeat new password</label><div class="pw"><input name="new2" type="password" required>{eye}</div>
<button class="btn">Change password</button></form><p class="muted">Changing your password logs you out on all other devices.</p></div>"""

# ---------------------------------------------------------------- rich-text editor + HTML sanitizer
OKTAGS = {'b','strong','i','em','u','s','strike','br','p','div','span','ul','ol','li','blockquote','a','img','table','tbody','thead','tr','td','th','code','pre','h2','h3'}
VOID = {'br', 'img'}; DROP = {'script', 'style', 'iframe', 'object', 'embed', 'textarea', 'noscript', 'svg', 'math'}
SIZES = {'1': 'x-small', '2': 'small', '3': 'medium', '4': 'large', '5': 'x-large', '6': 'xx-large', '7': 'xxx-large'}
COLOR = r'#[0-9a-fA-F]{3,8}|rgba?\(\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}\s*(,\s*[\d.]+\s*)?\)'
def clean_style(st):
    out = []
    for d in (st or '').split(';'):
        if ':' not in d: continue
        k, v = [x.strip().lower() for x in d.split(':', 1)]
        if k in ('color', 'background-color') and re.fullmatch(COLOR, v): out.append(f'{k}:{v}')
        elif k == 'font-size' and re.fullmatch(r'\d{1,2}(\.\d+)?(px|pt|em|rem)|(xx?-small|small|medium|large|x-large|xx-large|xxx-large)', v): out.append(f'{k}:{v}')
        elif k == 'text-align' and v in ('left', 'center', 'right', 'justify'): out.append(f'{k}:{v}')
    return ';'.join(out)
class San(HTMLParser):
    def __init__(s): super().__init__(convert_charrefs=True); s.o, s.stack, s.skip = [], [], 0
    def handle_starttag(s, t, a):
        if t in DROP: s.skip += 1; return
        d = dict(a)
        if t == 'font':
            t = 'span'; st = ''
            if re.fullmatch(COLOR, (d.get('color') or '').strip()): st += 'color:' + d['color'].strip() + ';'
            if d.get('size') in SIZES: st += 'font-size:' + SIZES[d['size']]
            d['style'] = st
        if s.skip or t not in OKTAGS: return
        at = ''
        if t == 'a':
            if not re.fullmatch(r'https?://[^\s"<>]+', d.get('href') or ''): return
            at = f' href="{e(d["href"])}" target="_blank" rel="nofollow noopener"'
        elif t == 'img':
            if not re.fullmatch(r'https?://[^\s"<>]+', d.get('src') or ''): return
            at = f' src="{e(d["src"])}" alt="" loading="lazy"'
        elif t in ('td', 'th'):
            for k in ('colspan', 'rowspan'):
                if (d.get(k) or '').isdigit() and int(d[k]) < 20: at += f' {k}="{d[k]}"'
        st = clean_style(d.get('style', ''))
        if st and t not in VOID and t != 'a': at += f' style="{st}"'
        s.o.append(f'<{t}{at}>')
        if t not in VOID: s.stack.append(t)
    def handle_endtag(s, t):
        if t in DROP: s.skip = max(0, s.skip - 1); return
        t = 'span' if t == 'font' else t
        if s.skip or t in VOID or t not in s.stack: return
        while s.stack:
            x = s.stack.pop(); s.o.append(f'</{x}>')
            if x == t: break
    def handle_data(s, d):
        if not s.skip: s.o.append(e(d))
def sanitize(h):
    p = San(); p.feed(h or ''); p.close()
    return ''.join(p.o) + ''.join(f'</{x}>' for x in reversed(p.stack))
def clean_body(h):
    h = sanitize(h)
    if len(h) > 30000 or (not re.sub(r'<[^>]+>|&nbsp;|\s', '', h) and '<img' not in h): return ''
    return '<!--h-->' + h
def render_body(b): return b[8:] if b.startswith('<!--h-->') else bb(b)
def field_html(label, v): return f'<p><b>{e(label)}:</b> ' + re.sub(r'(https?://[^\s<]+)', r'<a href="\1" target="_blank" rel="nofollow noopener">\1</a>', e(v)) + '</p>'
EMOJI = '😀😂😍😎😢😡👍👎🔥❤🎉✅'
EDITOR = """<div class="ed"><div class="etb">
<button type="button" title="Clear formatting" onclick="cmd('removeFormat')">⌫</button><span class="sep"></span>
<button type="button" title="Bold" onclick="cmd('bold')"><b>B</b></button><button type="button" title="Italic" onclick="cmd('italic')"><i>I</i></button><button type="button" title="Underline" onclick="cmd('underline')"><u>U</u></button>
<select title="Font size" onchange="cmd('fontSize',this.value);this.selectedIndex=0"><option value="">Aa</option><option value="2">Small</option><option value="3">Normal</option><option value="5">Large</option><option value="6">Huge</option></select>
<label class="tbc" title="Text colour">🎨<input type="color" value="#dc2626" onchange="cmd('foreColor',this.value)"></label><span class="sep"></span>
<button type="button" title="Bullet list" onclick="cmd('insertUnorderedList')">☰</button><button type="button" title="Numbered list" onclick="cmd('insertOrderedList')">1.</button>
<button type="button" title="Align left" onclick="cmd('justifyLeft')">⇤</button><button type="button" title="Centre" onclick="cmd('justifyCenter')">↔</button><button type="button" title="Align right" onclick="cmd('justifyRight')">⇥</button>
<select title="Paragraph" onchange="cmd('formatBlock',this.value);this.selectedIndex=0"><option value="">¶</option><option value="p">Paragraph</option><option value="h2">Heading</option><option value="h3">Subheading</option></select><span class="sep"></span>
<button type="button" title="Insert link" onclick="lnk()">🔗</button><button type="button" title="Insert image (link)" onclick="img()">🖼</button>
<span class="emw"><button type="button" title="Emoji" onclick="this.nextElementSibling.classList.toggle('open')">🙂</button><span class="emp">__EMO__</span></span>
<button type="button" title="Quote" onclick="cmd('formatBlock','blockquote')">❝</button><button type="button" title="Table" onclick="tbl()">▦</button>
<span class="grow"></span><button type="button" title="Undo" onclick="cmd('undo')">↶</button><button type="button" title="Redo" onclick="cmd('redo')">↷</button><button type="button" title="HTML source" onclick="src()">[ ]</button><button type="button" title="Save draft on this device" onclick="sav()">💾</button><button type="button" class="prev" onclick="prv()">🔍 Preview</button></div>
<div id="ed" class="edit" contenteditable="true">__INIT__</div><textarea id="edsrc" class="edsrc"></textarea><div id="edprev" class="edprev"></div><input type="hidden" name="body" id="bodyf">
<script>
var ed=document.getElementById('ed'),sr=document.getElementById('edsrc'),pv=document.getElementById('edprev'),srcm=false,KEY='draft:'+location.pathname;
try{document.execCommand('styleWithCSS',false,true)}catch(x){}
function cmd(c,v){if(srcm)return;ed.focus();document.execCommand(c,false,v||null)}
function lnk(){var u=prompt('Link address (https://...)');if(u)cmd('createLink',u)}
function img(){var u=prompt('Image link (https://...)');if(u)cmd('insertImage',u)}
function emo(x){cmd('insertText',x)}
function tbl(){cmd('insertHTML','<table><tbody><tr><td>&nbsp;</td><td>&nbsp;</td></tr><tr><td>&nbsp;</td><td>&nbsp;</td></tr></tbody></table><p><br></p>')}
function cur(){return srcm?sr.value:ed.innerHTML}
function src(){if(!srcm){sr.value=ed.innerHTML;sr.style.display='block';ed.style.display='none'}else{ed.innerHTML=sr.value;sr.style.display='none';ed.style.display='block'}srcm=!srcm}
function sav(){try{localStorage.setItem(KEY,cur());alert('Draft saved on this device.')}catch(x){}}
function prv(){if(pv.style.display=='block'){pv.style.display='none';return}
fetch('/preview',{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},body:'body='+encodeURIComponent(cur())}).then(function(r){return r.text()}).then(function(t){pv.innerHTML=t;pv.style.display='block'})}
try{var dr=localStorage.getItem(KEY);if(dr&&!ed.textContent.trim())ed.innerHTML=dr}catch(x){}
ed.closest('form').addEventListener('submit',function(){document.getElementById('bodyf').value=cur();try{localStorage.removeItem(KEY)}catch(x){}});
</script></div>"""
def editor_html(initial=''):
    emo = ''.join('<button type="button" onclick="emo(&quot;%s&quot;)">%s</button>' % (x, x) for x in EMOJI)
    return EDITOR.replace('__EMO__', emo).replace('__INIT__', sanitize(initial if not initial.startswith('<!--h-->') else initial[8:]))

def flat(db, pid=None, d=0):
    for c in db.execute('SELECT * FROM categories WHERE parent_id IS ? ORDER BY pos', (pid,)).fetchall():
        yield c, d
        yield from flat(db, c['id'], d + 1)
def forums_admin(db, msg='', ok=False):
    rows = ''.join(f"""<form method="post" class="arow" style="margin-left:{d*26}px"><input type="hidden" name="id" value="{c["id"]}">
<input name="name" value="{e(c["name"])}" required maxlength="60"><input name="descr" value="{e(c["descr"])}" placeholder="Description" maxlength="120">
<input name="rank" type="number" min="0" max="999" value="{c["post_rank"]}" title="Minimum role rank needed to start threads" style="width:70px">
<button class="btn" name="act" value="save">Save</button><button class="btn red" name="act" value="delete" onclick="return confirm('Delete this forum and ALL threads inside it?')">Delete</button></form>"""
        for c, d in flat(db))
    opts = '<option value="0">— Top-level section —</option>' + ''.join(f'<option value="{c["id"]}">{"– "*d}{e(c["name"])}</option>' for c, d in flat(db))
    return f"""<h1>⚙️ Manage forums</h1>{flash(msg, 'ok' if ok else 'err')}<div class="panel"><h3>Create a forum / sub-forum</h3><form method="post" class="arow">
<input type="hidden" name="act" value="add"><input name="name" placeholder="Name" required maxlength="60"><input name="descr" placeholder="Description (optional)" maxlength="120">
<select name="parent">{opts}</select><input name="rank" type="number" min="0" value="1" title="Minimum rank to start threads" style="width:70px"><button class="btn">Create</button></form>
<p class="muted">The number is the minimum role rank allowed to start threads (1 = Player, 6 = Moderator…). Pick a parent to make a sub-forum.</p></div>
<div class="panel"><h3>All forums</h3>{rows}</div>"""

# ---------------------------------------------------------------- server
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self): self.go('GET')
    def do_POST(self): self.go('POST')
    def send(self, code, body, ctype='text/html; charset=utf-8', hdrs=()):
        b = body.encode() if isinstance(body, str) else body
        self.send_response(code); self.send_header('Content-Type', dict(hdrs).get('Content-Type', ctype)); self.send_header('Content-Length', str(len(b)))
        for k, v in hdrs:
            if k != 'Content-Type': self.send_header(k, v)
        self.end_headers(); self.wfile.write(b)
    def go(self, method):
        p = urlparse(self.path); path = p.path.rstrip('/') or '/'; qs = parse_qs(p.query)
        if path == '/static/style.css':
            return self.send(200, open(os.path.join(BASE, 'style.css'), 'rb').read(), 'text/css')
        form = {}
        if method == 'POST':
            origin = self.headers.get('Origin')
            if origin and urlparse(origin).netloc != self.headers.get('Host'): return self.send(403, 'Forbidden')
            n = min(int(self.headers.get('Content-Length', 0)), 400000)
            raw = parse_qs(self.rfile.read(n).decode()); form = {k: v[0] for k, v in raw.items()}; form['_all'] = raw
        db = conn()
        try:
            ck = SimpleCookie(self.headers.get('Cookie', '')); sid = ck['sid'].value if 'sid' in ck else ''
            u = db.execute('''SELECT u.*,r.name rname,r.color rcolor,r.rank,r.perms,(SELECT COUNT(*) FROM posts x WHERE x.user_id=u.id) msgs FROM sessions s JOIN users u ON u.id=s.user_id JOIN roles r ON r.key=u.role
              WHERE s.token=? AND u.banned=0''', (sid,)).fetchone()
            if u: db.execute('UPDATE users SET last_seen=? WHERE id=?', (int(time.time()), u['id'])); db.commit()
            code, body, hdrs = self.route(db, u, method, path, qs, form, sid)
            self.send(code, body, hdrs=hdrs)
        except Exception as ex:
            print('ERROR', ex); self.send(500, 'Server error')
        finally: db.close()
    def route(self, db, u, method, path, qs, form, sid):
        page = lambda t, b, q='': (200, layout(u, t, b, q), ())
        redir = lambda to, h=(): (302, '', [('Location', to), *h])
        notfound = (404, layout(u, 'Not found', '<h1>404</h1><p>Page not found.</p>'), ())
        if path == '/': return page('Home', home(db, u))
        if path == '/forum': return page('Forum', '<h1>Forum</h1>' + forum_index(db))
        if path == '/members': return page('Members', members(db))
        if path == '/staff': return page('Staff Team', staff(db))
        if path == '/search': q = qs.get('q', [''])[0].strip(); return page('Search', search(db, q), q)
        if path == '/logout':
            db.execute('DELETE FROM sessions WHERE token=?', (sid,)); db.commit()
            return redir('/', [('Set-Cookie', 'sid=; Path=/; Max-Age=0')])
        if path in ('/login', '/register'):
            kind = path[1:]
            if u: return redir('/')
            if method == 'GET': return page(kind.title(), auth_page(kind))
            ip = self.headers.get('X-Forwarded-For', '').split(',')[0].strip() or self.client_address[0]
            if throttle(('try', kind, ip), 15, 600): return (429, layout(u, 'Too many attempts', '<h1>Too many attempts</h1><p>Please wait a few minutes and try again.</p>'), ())
            name = form.get('username', '').strip()
            if kind == 'register':
                err = None; cerr = check_captcha(form.get('ctoken', ''), form.get('captcha', ''))
                if form.get('website'): err = 'Verification failed.'
                elif cerr: err = cerr
                elif not re.fullmatch(r'[A-Za-z0-9_]{3,24}', name): err = 'Username: 3-24 letters, numbers or underscores.'
                elif len(form.get('pw', '')) < 8: err = 'Password must be at least 8 characters.'
                elif form.get('pw') != form.get('pw2'): err = 'Passwords do not match.'
                elif not 2 <= len(form.get('nickname', '').strip()) <= 24: err = 'Nickname must be 2-24 characters.'
                elif not valid_dob(form.get('dob', '')): err = 'Enter a valid date of birth (you must be at least 13).'
                elif not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', form.get('email', '').strip()): err = 'Enter a valid email address.'
                elif db.execute('SELECT 1 FROM users WHERE username=?', (name,)).fetchone(): err = 'That username is taken.'
                elif db.execute('SELECT 1 FROM users WHERE email=?', (form['email'].strip(),)).fetchone(): err = 'That email is already registered.'
                elif throttle(('reg', ip), 5, 86400): err = 'Too many accounts were created from your connection. Try again later.'
                if err: return page('Register', auth_page('register', err, form))
                salt = secrets.token_hex(16); first = not db.execute('SELECT 1 FROM users').fetchone(); now = int(time.time())
                uid = db.execute('INSERT INTO users(username,pw,salt,email,nickname,dob,role,created,last_seen) VALUES(?,?,?,?,?,?,?,?,?)',
                  (name, hash_pw(form['pw'], salt), salt, form['email'].strip(), form['nickname'].strip(), form['dob'], 'owner' if first else 'member', now, now)).lastrowid
            else:
                row = db.execute('SELECT * FROM users WHERE username=? OR email=?', (name, name)).fetchone()
                if not row or not secrets.compare_digest(row['pw'], hash_pw(form.get('pw', ''), row['salt'])):
                    return page('Log in', auth_page('login', 'Invalid username or password.', form))
                if row['banned']: return page('Log in', auth_page('login', 'This account is banned.', form))
                uid = row['id']
            tok = secrets.token_urlsafe(32)
            db.execute('INSERT INTO sessions VALUES(?,?,?)', (tok, uid, int(time.time()))); db.commit()
            return redir('/', [('Set-Cookie', f'sid={tok}; Path=/; HttpOnly; SameSite=Lax; Max-Age=2592000')])
        if path == '/preview' and method == 'POST':
            if not u: return (403, '', ())
            return (200, render_body(clean_body(form.get('body', ''))) or '<span class="muted">(nothing to preview)</span>', ())
        if path == '/status' and method == 'POST':
            if u: db.execute('UPDATE users SET status=? WHERE id=?', (form.get('status', '').strip()[:100], u['id'])); db.commit()
            return redir(urlparse(self.headers.get('Referer', '')).path or '/')
        if path == '/settings/password':
            if not u: return redir('/login')
            if method == 'GET': return page('Password and security', pw_page())
            if throttle(('pw', u['id']), 10, 600): return page('Password and security', pw_page('Too many attempts. Wait a few minutes.'))
            if not secrets.compare_digest(u['pw'], hash_pw(form.get('old', ''), u['salt'])): return page('Password and security', pw_page('Your current password is wrong.'))
            if len(form.get('new', '')) < 8 or form['new'] != form.get('new2'): return page('Password and security', pw_page('The new password must be at least 8 characters and match both times.'))
            salt = secrets.token_hex(16); db.execute('UPDATE users SET pw=?,salt=? WHERE id=?', (hash_pw(form['new'], salt), salt, u['id']))
            db.execute('DELETE FROM sessions WHERE user_id=? AND token!=?', (u['id'], sid)); db.commit()
            return page('Password and security', pw_page('Password changed.', True))
        if path == '/admin/roles' or path.startswith('/admin/roles/'):
            if not can(u, 'manage_roles'): return (403, layout(u, 'Forbidden', '<h1>403</h1><p>You do not have permission.</p>'), ())
            key = path[13:] if path != '/admin/roles' else None
            if method == 'POST' and key:
                msg, ok = roles_post(db, u, key, form); return page('Roles', roles_admin(db, u, None, msg, ok))
            body = roles_admin(db, u, key) if re.fullmatch(r'[a-z0-9_]+', key or 'x') else None
            return page('Roles', body) if body else notfound
        if path == '/admin/users':
            if not can(u, 'manage_users'): return (403, layout(u, 'Forbidden', '<h1>403</h1><p>You do not have permission.</p>'), ())
            msg, ok = users_post(db, u, form) if method == 'POST' else ('', False)
            return page('Users', users_admin(db, u, qs.get('q', [''])[0], msg, ok))
        if path == '/admin/forums':
            if not can(u, 'admin_panel'): return (403, layout(u, 'Forbidden', '<h1>403</h1><p>You do not have permission.</p>'), ())
            if method == 'GET': return page('Manage forums', forums_admin(db))
            act, msg = form.get('act'), 'Done.'
            if act == 'add' and form.get('name', '').strip():
                par = int(form.get('parent') or 0) or None
                pos = db.execute('SELECT COALESCE(MAX(pos),0)+1 FROM categories').fetchone()[0]
                db.execute('INSERT INTO categories(parent_id,name,descr,icon,pos,post_rank) VALUES(?,?,?,?,?,?)',
                  (par, form['name'].strip()[:60], form.get('descr', '').strip()[:120], '', pos, int(form.get('rank') or 1))); msg = 'Forum created.'
            elif act == 'save' and form.get('id', '').isdigit() and form.get('name', '').strip():
                db.execute('UPDATE categories SET name=?,descr=?,post_rank=? WHERE id=?', (form['name'].strip()[:60], form.get('descr', '').strip()[:120], int(form.get('rank') or 1), int(form['id']))); msg = 'Saved.'
            elif act == 'delete' and form.get('id', '').isdigit():
                ids = subtree(db, int(form['id'])); ph = ','.join('?' * len(ids))
                db.execute(f'DELETE FROM posts WHERE thread_id IN (SELECT id FROM threads WHERE cat_id IN ({ph}))', ids)
                db.execute(f'DELETE FROM threads WHERE cat_id IN ({ph})', ids); db.execute(f'DELETE FROM categories WHERE id IN ({ph})', ids); msg = 'Forum deleted.'
            db.commit(); return page('Manage forums', forums_admin(db, msg, True))
        m = re.fullmatch(r'/category/(\d+)', path)
        if m: r = category(db, u, int(m[1]), '', {k: v[0] for k, v in qs.items()}); return page('Category', r) if r else notfound
        m = re.fullmatch(r'/category/(\d+)/new', path)
        if m:
            c = db.execute('SELECT * FROM categories WHERE id=? AND parent_id IS NOT NULL', (m[1],)).fetchone()
            if not c: return notfound
            if not u: return redir('/login')
            if not can(u, 'thread') or u['rank'] < c['post_rank']: return page('Forbidden', category(db, u, c['id'], 'You do not have permission to post here.'))
            spec, allowed = FORMS.get(c['name'], []), allowed_prefixes(c, u['rank'])
            if method == 'GET': return page('Post thread', thread_form(c, spec, allowed, {k: v[0] for k, v in qs.items()}))
            t, b, pre = form.get('title', '').strip(), clean_body(form.get('body', '')), form.get('prefix', '')
            pre = '' if not allowed else (pre if pre in allowed else allowed[0])
            lines, err = [], None
            for i, (label, hint, kind) in enumerate(spec):
                v = form.get(f'f{i}', '').strip()[:300]
                if not v: err = f'"{label}" is required.'; break
                if kind == 'proof' and not all(re.fullmatch(r'https?://\S+', x) for x in re.split(r'[\s,]+', v)): err = 'Proofs must be links (https://...) only.'; break
                lines.append(field_html(label, v))
            if not err and (not t or (not spec and not b)): err = 'A title and a message are required.'
            if err: return page('Post thread', thread_form(c, spec, allowed, form, err))
            body = '<!--h-->' + ''.join(lines) + (b[8:] if b else ''); now = int(time.time())
            tid = db.execute('INSERT INTO threads(cat_id,user_id,title,prefix,created,last_post) VALUES(?,?,?,?,?,?)', (c['id'], u['id'], t[:120], pre, now, now)).lastrowid
            db.execute('INSERT INTO posts(thread_id,user_id,body,created) VALUES(?,?,?,?)', (tid, u['id'], body[:40000], now))
            db.execute('INSERT OR REPLACE INTO reads VALUES(?,?,?)', (u['id'], tid, now))
            if form.get('watch'): db.execute('INSERT OR REPLACE INTO watches VALUES(?,?)', (u['id'], tid))
            db.commit(); return redir(f'/thread/{tid}')
        m = re.fullmatch(r'/thread/(\d+)', path)
        if m:
            db.execute('UPDATE threads SET views=views+1 WHERE id=?', (m[1],))
            if u: db.execute('INSERT OR REPLACE INTO reads VALUES(?,?,?)', (u['id'], int(m[1]), int(time.time())))
            db.commit(); r = thread(db, u, int(m[1])); return page('Thread', r) if r else notfound
        m = re.fullmatch(r'/category/(\d+)/read', path)
        if m and method == 'POST':
            if u:
                ids = subtree(db, int(m[1])); ph = ','.join('?' * len(ids))
                db.execute(f'INSERT OR REPLACE INTO reads SELECT ?,id,? FROM threads WHERE cat_id IN ({ph})', [u['id'], int(time.time())] + ids); db.commit()
            return redir(f'/category/{m[1]}')
        m = re.fullmatch(r'/thread/(\d+)/mod', path)
        if m and method == 'POST':
            if not can(u, 'moderate'): return redir('/')
            act = form.get('act')
            if act == 'pin': db.execute('UPDATE threads SET pinned=1-pinned WHERE id=?', (m[1],))
            elif act == 'lock': db.execute('UPDATE threads SET locked=1-locked WHERE id=?', (m[1],))
            elif act == 'prefix' and form.get('prefix', '') in PREFIXES + ['']: db.execute('UPDATE threads SET prefix=? WHERE id=?', (form['prefix'], m[1]))
            elif act == 'archive':
                tt = db.execute('SELECT cat_id FROM threads WHERE id=?', (m[1],)).fetchone()
                a = db.execute("SELECT id FROM categories WHERE parent_id=? AND name='Archive'", (tt['cat_id'],)).fetchone() if tt else None
                if a: db.execute('UPDATE threads SET cat_id=? WHERE id=?', (a['id'], m[1]))
            db.commit(); return redir(f'/thread/{m[1]}')
        m = re.fullmatch(r'/thread/(\d+)/reply', path)
        if m and method == 'POST':
            t = db.execute('SELECT * FROM threads WHERE id=?', (m[1],)).fetchone()
            if not t: return notfound
            if not u or not can(u, 'reply') or t['locked']: return redir('/login')
            b = clean_body(form.get('body', '')); now = int(time.time())
            if b:
                db.execute('INSERT INTO posts(thread_id,user_id,body,created) VALUES(?,?,?,?)', (t['id'], u['id'], b[:40000], now))
                db.execute('UPDATE threads SET last_post=? WHERE id=?', (now, t['id'])); db.execute('INSERT OR REPLACE INTO reads VALUES(?,?,?)', (u['id'], t['id'], now)); db.commit()
            return redir(f'/thread/{t["id"]}')
        if path == '/settings':
            if not u: return redir('/login')
            if method == 'GET': return page('Settings', settings_page(u))
            av = form.get('avatar', '')
            if av:
                import base64
                try: ok = re.fullmatch(r'data:image/jpeg;base64,[A-Za-z0-9+/=]+', av) and len(av) < 200000 and base64.b64decode(av.split(',', 1)[1])[:2] == b'\xff\xd8'
                except Exception: ok = False
                if not ok: return page('Settings', settings_page(u, 'Invalid image.'))
                db.execute('UPDATE users SET avatar=? WHERE id=?', (av, u['id']))
            db.execute('UPDATE users SET bio=?,nickname=? WHERE id=?', (form.get('bio', '').strip()[:500], form.get('nickname', '').strip()[:24] or u['nickname'], u['id'])); db.commit()
            return redir(f'/profile/{u["id"]}')
        m = re.fullmatch(r'/avatar/(\d+)', path)
        if m:
            import base64
            r = db.execute('SELECT avatar FROM users WHERE id=?', (m[1],)).fetchone()
            if not r or not r[0]: return (404, '', ())
            return (200, base64.b64decode(r[0].split(',', 1)[1]), [('Content-Type', 'image/jpeg'), ('Cache-Control', 'no-cache')])
        m = re.fullmatch(r'/profile/(\d+)', path)
        if m: r = profile(db, int(m[1]), u); return page('Profile', r) if r else notfound
        return notfound

if __name__ == '__main__':
    init(); port = int(os.environ.get('PORT', 8000))
    print(f'PrestigeRP forum running on http://localhost:{port}  (first registered user becomes Owner)')
    ThreadingHTTPServer(('0.0.0.0', port), H).serve_forever()
