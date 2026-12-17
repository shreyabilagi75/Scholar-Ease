#!/usr/bin/env python3
"""ScholarEase: standard-library Python + SQLite local demo.
Run with: python app.py
No pip packages, XAMPP, PHP, or MySQL required.
"""
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, quote
from email.parser import BytesParser
from email.policy import default
from http.cookies import SimpleCookie
from pathlib import Path
import sqlite3, hashlib, hmac, base64, json, secrets, mimetypes, html, os
from datetime import datetime
from http import cookies

ROOT = Path(__file__).resolve().parent
DB = ROOT / "scholarease.db"
UPLOAD_DIR = ROOT / "storage" / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
SECRET = b"scholarease-local-demo-secret-change-before-deployment"
MAX_UPLOAD = 2 * 1024 * 1024

def db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con

def init_db():
    with db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL,
            course TEXT NOT NULL DEFAULT '', year_of_study INTEGER NOT NULL DEFAULT 1,
            role TEXT NOT NULL DEFAULT 'student', created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS scholarships (
            id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, provider TEXT NOT NULL,
            category TEXT NOT NULL, description TEXT NOT NULL, amount REAL NOT NULL,
            max_income REAL NOT NULL, min_percentage REAL NOT NULL, deadline TEXT NOT NULL,
            is_active INTEGER NOT NULL DEFAULT 1, created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
            scholarship_id INTEGER NOT NULL, annual_income REAL NOT NULL,
            percentage REAL NOT NULL, eligible INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'Pending', document_path TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, scholarship_id),
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY(scholarship_id) REFERENCES scholarships(id) ON DELETE CASCADE
        );
        """)
        count = con.execute("SELECT COUNT(*) FROM scholarships").fetchone()[0]
        if count == 0:
            con.executemany("""INSERT INTO scholarships
            (title,provider,category,description,amount,max_income,min_percentage,deadline)
            VALUES (?,?,?,?,?,?,?,?)""", [
                ("Merit Support Scholarship","ScholarEase Demo Foundation","Merit-based","A sample scholarship record for students who demonstrate strong academic performance and meet the listed family income criteria.",25000,250000,60,"2027-06-30"),
                ("Future Engineers Grant","ScholarEase Demo Foundation","Engineering","A sample opportunity designed for students enrolled in engineering or technology programmes.",40000,400000,65,"2027-07-15"),
                ("Education Access Award","ScholarEase Demo Foundation","Need-based","A sample need-based award intended to demonstrate how a portal can compare student details with published criteria.",15000,300000,55,"2027-08-10")
            ])

def esc(x):
    return html.escape(str(x if x is not None else ""), quote=True)

def money(x):
    return "₹" + format(float(x), ",.0f")

def make_session(data):
    raw = json.dumps(data, separators=(",", ":")).encode()
    token = base64.urlsafe_b64encode(raw).decode().rstrip("=")
    sig = hmac.new(SECRET, token.encode(), hashlib.sha256).hexdigest()
    return token + "." + sig

def read_session(handler):
    jar = SimpleCookie()
    try: jar.load(handler.headers.get("Cookie", ""))
    except Exception: return {}
    morsel = jar.get("scholarease")
    if not morsel: return {}
    try:
        token, sig = morsel.value.rsplit(".", 1)
        expected = hmac.new(SECRET, token.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected): return {}
        raw = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
        return json.loads(raw)
    except Exception: return {}

def page(title, body, session=None, flash=""):
    session = session or {}
    nav = '<a href="/scholarships">Scholarships</a>'
    if session.get("user_id"):
        nav += '<a href="/dashboard">Dashboard</a>'
        if session.get("role") == "admin": nav += '<a href="/admin">Admin</a>'
        nav += '<a href="/logout">Log out</a>'
    else:
        nav += '<a href="/login">Log in</a><a class="nav-cta" href="/register">Create account</a>'
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>{esc(title)} | ScholarEase</title><link rel="stylesheet" href="/assets/css/style.css">
    <script src="/assets/js/app.js" defer></script></head><body>
    <header class="site-header"><a class="brand" href="/"><span class="brand-mark">S</span> ScholarEase</a><nav>{nav}</nav></header>
    <main class="container">{('<div class="alert alert-success">'+esc(flash)+'</div>') if flash else ''}{body}</main>
    <footer class="site-footer"><p>ScholarEase · Academic demonstration project · Scholarship details are sample data.</p></footer></body></html>"""

def token_field(session):
    return f'<input type="hidden" name="csrf" value="{esc(session.get("csrf",""))}">'

def layout_form(title, heading, intro, fields, errors=""):
    return f"""<section class="form-wrap"><div class="form-intro"><span class="eyebrow">SCHOLAREASE</span>
    <h1>{heading}</h1><p>{intro}</p></div>{errors}<form method="post" class="panel form-grid">{fields}</form></section>"""

class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        print("%s - %s" % (self.address_string(), fmt % args))

    def send(self, body, status=200, content_type="text/html; charset=utf-8", extra_headers=None):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        for k,v in (extra_headers or {}).items(): self.send_header(k,v)
        self.end_headers()
        self.wfile.write(data)

    def redirect(self, path, session=None):
        headers = {"Location": path}
        if session is not None:
            headers["Set-Cookie"] = "scholarease="+make_session(session)+"; HttpOnly; SameSite=Lax; Path=/"
        self.send(b"", 303, extra_headers=headers)

    def session(self):
        s = read_session(self)
        if not s.get("csrf"):
            s["csrf"] = secrets.token_urlsafe(24)
        return s

    def form(self):
        length = int(self.headers.get("Content-Length","0"))
        raw = self.rfile.read(min(length, MAX_UPLOAD + 1024*1024))
        ctype = self.headers.get("Content-Type","")
        if "multipart/form-data" in ctype:
            msg = BytesParser(policy=default).parsebytes(
                b"Content-Type: "+ctype.encode()+b"\r\nMIME-Version: 1.0\r\n\r\n"+raw)
            fields, files = {}, {}
            for part in msg.iter_parts():
                name = part.get_param("name", header="content-disposition")
                filename = part.get_filename()
                payload = part.get_payload(decode=True) or b""
                if filename is not None:
                    files[name] = {"filename": filename, "content": payload, "type": part.get_content_type()}
                else:
                    fields[name] = payload.decode(part.get_content_charset() or "utf-8", "replace")
            return fields, files
        parsed = parse_qs(raw.decode("utf-8","replace"), keep_blank_values=True)
        return {k:v[-1] for k,v in parsed.items()}, {}

    def valid_csrf(self, form, session):
        return bool(form.get("csrf")) and hmac.compare_digest(form["csrf"], session.get("csrf",""))

    def do_GET(self):
        path = urlparse(self.path).path
        s = self.session()
        if path.startswith("/assets/"):
            target = (ROOT / path.lstrip("/")).resolve()
            if ROOT not in target.parents or not target.is_file():
                return self.send("Not found",404)
            ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
            return self.send(target.read_bytes(), content_type=ctype)
        flash = s.pop("flash", "")
        if path == "/":
            body = """<section class="hero"><div class="hero-copy"><span class="eyebrow">A simpler way to find support for your education</span>
            <h1>Your next opportunity<br><span>starts here.</span></h1><p>Explore scholarship opportunities, check sample eligibility criteria and keep your applications organised in one place.</p>
            <div class="hero-actions"><a class="btn btn-primary" href="/scholarships">Explore scholarships</a>"""+(
                '' if s.get("user_id") else '<a class="btn btn-light" href="/register">Create student account</a>')+"""</div></div>
            <div class="hero-card"><div class="mini-label">SCHOLAREASE SNAPSHOT</div>
            <div class="hero-stat"><strong>01</strong><span>Discover opportunities</span></div>
            <div class="hero-stat"><strong>02</strong><span>Review eligibility</span></div>
            <div class="hero-stat"><strong>03</strong><span>Track your application</span></div>
            <p class="muted small">A student-friendly demonstration portal.</p></div></section>
            <section class="section"><div class="section-heading"><div><span class="eyebrow">HOW IT WORKS</span><h2>Everything in a clearer flow</h2></div></div>
            <div class="feature-grid"><article class="feature-card"><span class="feature-icon">⌕</span><h3>Discover</h3><p>Browse available scholarships and review their details.</p></article>
            <article class="feature-card"><span class="feature-icon">✓</span><h3>Check eligibility</h3><p>Compare your profile with the sample criteria listed for each opportunity.</p></article>
            <article class="feature-card"><span class="feature-icon">▤</span><h3>Track applications</h3><p>Submit an application and view its status from your dashboard.</p></article></div></section>"""
            return self.send(page("Find scholarships with confidence",body,s,flash))
        if path == "/register":
            if s.get("user_id"): return self.redirect("/dashboard",s)
            fields = token_field(s)+"""<label>Full name<input name="name" required maxlength="120"></label>
            <label>Email address<input type="email" name="email" required></label>
            <label>Password<input type="password" name="password" minlength="8" required><small>At least 8 characters.</small></label>
            <label>Course / programme<input name="course" required maxlength="120" placeholder="e.g. B.E. Artificial Intelligence"></label>
            <label>Year of study<select name="year_of_study" required><option value="">Select year</option>"""+''.join(f'<option value="{i}">{i} year</option>' for i in range(1,7))+"""</select></label>
            <button class="btn btn-primary full" type="submit">Create account</button>"""
            return self.send(page("Create account",layout_form("Create account","Create your student account","Keep your scholarship applications organised in one place.",fields)+'<p class="center muted">Already registered? <a href="/login">Log in</a></p>',s,flash))
        if path == "/login":
            fields = token_field(s)+"""<label>Email address<input type="email" name="email" required></label>
            <label>Password<input type="password" name="password" required></label>
            <button class="btn btn-primary full" type="submit">Log in</button>"""
            return self.send(page("Log in",layout_form("Log in","Log in to ScholarEase","Continue managing your scholarship journey.",fields)+'<p class="center muted">New to ScholarEase? <a href="/register">Create an account</a></p>',s,flash))
        if path == "/logout":
            return self.redirect("/", {"csrf":secrets.token_urlsafe(24)})
        if path == "/scholarships":
            q = parse_qs(urlparse(self.path).query).get("q",[""])[0].strip()
            with db() as con:
                if q:
                    like = "%"+q+"%"
                    rows = con.execute("SELECT * FROM scholarships WHERE is_active=1 AND (title LIKE ? OR provider LIKE ? OR description LIKE ?) ORDER BY deadline",(like,like,like)).fetchall()
                else: rows = con.execute("SELECT * FROM scholarships WHERE is_active=1 ORDER BY deadline").fetchall()
            cards = ""
            for x in rows:
                cards += f"""<article class="scholarship-card"><div class="card-top"><span class="tag">{esc(x['category'])}</span><span class="muted small">Deadline: {esc(x['deadline'])}</span></div>
                <h2>{esc(x['title'])}</h2><p class="muted">{esc(x['provider'])}</p><p>{esc(x['description'])}</p>
                <div class="amount">{money(x['amount'])} <small>maximum award</small></div>
                <ul class="criteria"><li>Family income up to {money(x['max_income'])}</li><li>Minimum academic score: {esc(x['min_percentage'])}%</li></ul>
                <a class="btn btn-primary full" href="/apply?id={x['id']}">View and apply</a></article>"""
            body = f"""<section class="page-heading"><span class="eyebrow">OPPORTUNITIES</span><h1>Explore scholarships</h1><p>Review the details and sample eligibility criteria before applying.</p></section>
            <form class="search-bar" method="get"><input name="q" placeholder="Search by scholarship or provider" value="{esc(q)}"><button class="btn btn-primary">Search</button></form>
            {('<div class="scholarship-grid">'+cards+'</div>') if rows else '<div class="empty-state">No scholarships found. Try a different search.</div>'}"""
            return self.send(page("Explore scholarships",body,s,flash))
        if path == "/dashboard":
            if not s.get("user_id"): return self.redirect("/login",s)
            with db() as con:
                apps = con.execute("""SELECT a.*,s.title scholarship_title,s.amount FROM applications a JOIN scholarships s ON s.id=a.scholarship_id WHERE a.user_id=? ORDER BY a.created_at DESC""",(s["user_id"],)).fetchall()
            pending=sum(a["status"]=="Pending" for a in apps); approved=sum(a["status"]=="Approved" for a in apps)
            rows="".join(f"""<tr><td><strong>{esc(a['scholarship_title'])}</strong><br><span class="muted">{money(a['amount'])}</span></td><td>{esc(a['created_at'][:10])}</td><td><span class="status status-{a['status'].lower()}">{esc(a['status'])}</span></td><td>{'Uploaded' if a['document_path'] else 'Not required'}</td></tr>""" for a in apps)
            body=f"""<section class="page-heading"><span class="eyebrow">STUDENT SPACE</span><h1>Hello, {esc(s.get('name','Student'))}.</h1><p>Here is an overview of your scholarship activity.</p></section>
            <div class="stats-grid"><div class="stat-card"><span>Total applications</span><strong>{len(apps)}</strong></div><div class="stat-card"><span>Pending review</span><strong>{pending}</strong></div><div class="stat-card"><span>Approved</span><strong>{approved}</strong></div></div>
            <div class="section-heading"><h2>Your applications</h2><a href="/scholarships">Find scholarships →</a></div>"""
            if apps: body += '<div class="table-wrap"><table><thead><tr><th>Scholarship</th><th>Applied on</th><th>Status</th><th>Document</th></tr></thead><tbody>'+rows+'</tbody></table></div>'
            else: body += '<div class="empty-state"><h3>No applications yet</h3><p>Explore scholarships and submit your first application.</p><a class="btn btn-primary" href="/scholarships">Browse scholarships</a></div>'
            return self.send(page("Student dashboard",body,s,flash))
        if path == "/apply":
            if not s.get("user_id"): return self.redirect("/login",s)
            sid = parse_qs(urlparse(self.path).query).get("id",["0"])[0]
            with db() as con: x=con.execute("SELECT * FROM scholarships WHERE id=? AND is_active=1",(sid,)).fetchone()
            if not x: return self.send("Scholarship not found.",404)
            fields=token_field(s)+f"""<input type="hidden" name="scholarship_id" value="{x['id']}">
            <label>Annual family income (₹)<input type="number" name="annual_income" min="0" step="1" required></label>
            <label>Academic percentage<input type="number" name="percentage" min="0" max="100" step="0.01" required></label>
            <label>Supporting document <span class="muted">(optional, PDF/JPG/PNG, max 2 MB)</span><input type="file" name="document" accept=".pdf,.jpg,.jpeg,.png"></label>
            <p class="muted small">This is a demonstration portal. Do not upload sensitive real documents. Eligibility is an automated comparison with sample criteria, not a scholarship award decision.</p>
            <button class="btn btn-primary full" type="submit">Submit application</button>"""
            intro=f"{esc(x['provider'])} · Maximum award {money(x['amount'])}"
            body=layout_form("Apply for scholarship",esc(x["title"]),intro,fields)
            body=body.replace('<form method="post" class="panel form-grid">','<form method="post" enctype="multipart/form-data" class="panel form-grid">')
            body=body.replace('</form>',f'<div class="criteria-box"><strong>Listed demo criteria</strong><p>Family income up to {money(x["max_income"])} and academic percentage of at least {esc(x["min_percentage"])}%.</p></div></form>')
            return self.send(page("Apply for scholarship",body,s,flash))
        if path == "/admin":
            if s.get("role")!="admin": return self.send(page("Access denied","<div class='empty-state'>Access denied. Admin account required.</div>",s),403)
            with db() as con:
                rows=con.execute("""SELECT a.id,a.created_at,a.status,a.eligible,u.name student_name,u.email,s.title scholarship_title FROM applications a JOIN users u ON u.id=a.user_id JOIN scholarships s ON s.id=a.scholarship_id ORDER BY a.created_at DESC""").fetchall()
            table=""
            for a in rows:
                opts=''.join(f'<option {"selected" if a["status"]==v else ""}>{v}</option>' for v in ("Pending","Approved","Rejected"))
                table+=f"""<tr><td><strong>{esc(a['student_name'])}</strong><br><span class="muted">{esc(a['email'])}</span></td><td>{esc(a['scholarship_title'])}</td><td>{'Meets demo criteria' if a['eligible'] else 'Does not meet demo criteria'}</td><td>{esc(a['status'])}</td><td><form method="post" action="/admin/update" class="inline-form">{token_field(s)}<input type="hidden" name="application_id" value="{a['id']}"><select name="status">{opts}</select><button class="btn btn-small btn-primary">Save</button></form></td></tr>"""
            body='<section class="page-heading"><span class="eyebrow">ADMINISTRATION</span><h1>Application management</h1><p>Review demo applications and update their status.</p></section><div class="table-wrap"><table><thead><tr><th>Student</th><th>Scholarship</th><th>Criteria check</th><th>Status</th><th>Update</th></tr></thead><tbody>'+ (table or '<tr><td colspan="5">No applications have been submitted.</td></tr>')+'</tbody></table></div>'
            return self.send(page("Admin dashboard",body,s,flash))
        return self.send(page("Not found","<div class='empty-state'>Page not found.</div>",s),404)

    def do_POST(self):
        path=urlparse(self.path).path
        s=self.session()
        form, files=self.form()
        if not self.valid_csrf(form,s):
            return self.send("Invalid or expired form token. Please go back and try again.",419)
        if path=="/register":
            name=form.get("name","").strip(); email=form.get("email","").strip().lower()
            password=form.get("password",""); course=form.get("course","").strip()
            try: year=int(form.get("year_of_study","0"))
            except: year=0
            errors=[]
            if not name or not course: errors.append("Name and course are required.")
            if "@" not in email or "." not in email.split("@")[-1]: errors.append("Enter a valid email address.")
            if len(password)<8: errors.append("Password must contain at least 8 characters.")
            if year<1 or year>6: errors.append("Choose a valid year of study.")
            with db() as con:
                if con.execute("SELECT id FROM users WHERE email=?",(email,)).fetchone(): errors.append("An account with this email already exists.")
                if not errors:
                    ph=hashlib.pbkdf2_hmac("sha256",password.encode(),b"ScholarEase-local-salt",180000).hex()
                    cur=con.execute("INSERT INTO users(name,email,password_hash,course,year_of_study) VALUES(?,?,?,?,?)",(name,email,ph,course,year))
                    s.update({"user_id":cur.lastrowid,"name":name,"role":"student","flash":"Your student account has been created."})
                    return self.redirect("/dashboard",s)
            body=layout_form("Create account","Create your student account","Keep your scholarship applications organised in one place.",token_field(s)+"""<label>Full name<input name="name" required></label><label>Email address<input type="email" name="email" required></label><label>Password<input type="password" name="password" minlength="8" required></label><label>Course / programme<input name="course" required></label><label>Year of study<input type="number" min="1" max="6" name="year_of_study" required></label><button class="btn btn-primary full">Create account</button>""",'<div class="alert alert-danger">'+''.join('<p>'+esc(e)+'</p>' for e in errors)+'</div>')
            return self.send(page("Create account",body,s),400)
        if path=="/login":
            email=form.get("email","").strip().lower(); password=form.get("password","")
            with db() as con: user=con.execute("SELECT * FROM users WHERE email=?",(email,)).fetchone()
            ok=False
            if user:
                candidate=hashlib.pbkdf2_hmac("sha256",password.encode(),b"ScholarEase-local-salt",180000).hex()
                ok=hmac.compare_digest(candidate,user["password_hash"])
            if ok:
                s.update({"user_id":user["id"],"name":user["name"],"role":user["role"],"flash":"Welcome back, "+user["name"]+"."})
                return self.redirect("/admin" if user["role"]=="admin" else "/dashboard",s)
            fields=token_field(s)+"""<label>Email address<input type="email" name="email" required></label><label>Password<input type="password" name="password" required></label><button class="btn btn-primary full">Log in</button>"""
            body=layout_form("Log in","Log in to ScholarEase","Continue managing your scholarship journey.",fields,'<div class="alert alert-danger">The email or password is incorrect.</div>')
            return self.send(page("Log in",body,s),400)
        if path=="/apply":
            if not s.get("user_id"): return self.redirect("/login",s)
            try:
                sid=int(form.get("scholarship_id","0")); income=float(form.get("annual_income","-1")); pct=float(form.get("percentage","-1"))
            except: return self.send("Enter valid income and percentage values.",400)
            with db() as con: x=con.execute("SELECT * FROM scholarships WHERE id=? AND is_active=1",(sid,)).fetchone()
            errors=[]
            if not x: return self.send("Scholarship not found.",404)
            if income<0: errors.append("Enter a valid annual family income.")
            if pct<0 or pct>100: errors.append("Enter a percentage between 0 and 100.")
            docpath=None
            f=files.get("document")
            if f and f["filename"]:
                payload=f["content"]; ext=Path(f["filename"]).suffix.lower()
                mime_ext={"application/pdf":".pdf","image/jpeg":".jpg","image/png":".png"}
                if len(payload)>MAX_UPLOAD: errors.append("Document must be 2 MB or smaller.")
                elif f["type"] not in mime_ext: errors.append("Only PDF, JPG and PNG documents are accepted.")
                elif not payload.startswith(b"%PDF") and f["type"]=="application/pdf": errors.append("The PDF file does not appear valid.")
                else:
                    suffix=mime_ext[f["type"]]
                    safe=secrets.token_hex(16)+suffix
                    (UPLOAD_DIR/safe).write_bytes(payload)
                    docpath="storage/uploads/"+safe
            if errors:
                return self.send(page("Application error",'<div class="alert alert-danger">'+''.join('<p>'+esc(e)+'</p>' for e in errors)+'</div><a href="/apply?id='+str(sid)+'">Go back</a>',s),400)
            eligible=int(income<=x["max_income"] and pct>=x["min_percentage"])
            try:
                with db() as con:
                    con.execute("INSERT INTO applications(user_id,scholarship_id,annual_income,percentage,eligible,status,document_path) VALUES(?,?,?,?,?,'Pending',?)",(s["user_id"],sid,income,pct,eligible,docpath))
            except sqlite3.IntegrityError:
                if docpath: (ROOT/docpath).unlink(missing_ok=True)
                return self.send(page("Already applied","<div class='alert alert-danger'>You have already applied for this scholarship.</div><a href='/scholarships'>Back to scholarships</a>",s),400)
            s["flash"]="Application submitted. "+("You meet" if eligible else "Your profile does not meet all")+" the listed demo criteria."
            return self.redirect("/dashboard",s)
        if path=="/admin/update":
            if s.get("role")!="admin": return self.send("Access denied.",403)
            try: aid=int(form.get("application_id","0"))
            except: aid=0
            status=form.get("status","")
            if status in ("Pending","Approved","Rejected"):
                with db() as con: con.execute("UPDATE applications SET status=? WHERE id=?",(status,aid))
                s["flash"]="Application status updated."
            return self.redirect("/admin",s)
        return self.send("Not found",404)

if __name__ == "__main__":
    init_db()
    print("ScholarEase is running at http://localhost:8000")
    print("Press Ctrl+C to stop the server.")
    ThreadingHTTPServer(("127.0.0.1",8000),Handler).serve_forever()
