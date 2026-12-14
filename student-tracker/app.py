import base64, csv, io, os, sqlite3, threading, urllib.parse, urllib.request
from datetime import datetime, timedelta
from functools import wraps
from flask import Flask, g, jsonify, request, session, render_template, Response
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret-in-production")
DB = os.path.join(os.path.dirname(__file__), "students.db")
AUDIT_DAYS, TRASH_DAYS = 180, 365   # retention rules (see ROADMAP.md)

def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB); g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys=ON")
    return g.db

@app.teardown_appcontext
def close(_):
    d = g.pop("db", None)
    if d: d.close()

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE, pw TEXT, role TEXT);
CREATE TABLE IF NOT EXISTS students(id INTEGER PRIMARY KEY, roll TEXT UNIQUE, name TEXT, class TEXT, guardian TEXT, phone TEXT, deleted_at TEXT, parent_id INTEGER);
CREATE TABLE IF NOT EXISTS attendance(student_id INTEGER REFERENCES students(id) ON DELETE CASCADE, date TEXT, status TEXT, UNIQUE(student_id,date));
CREATE TABLE IF NOT EXISTS marks(id INTEGER PRIMARY KEY, student_id INTEGER REFERENCES students(id) ON DELETE CASCADE, subject TEXT, exam TEXT, score REAL, max REAL);
CREATE TABLE IF NOT EXISTS alerts(id INTEGER PRIMARY KEY, ts TEXT, student_id INTEGER, date TEXT, channel TEXT, status TEXT, detail TEXT, UNIQUE(student_id,date,channel));
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, ts TEXT, user TEXT, action TEXT);
"""

def init():
    c = sqlite3.connect(DB); c.executescript(SCHEMA); c.execute("PRAGMA foreign_keys=ON")
    try: c.execute("ALTER TABLE students ADD COLUMN parent_id INTEGER")
    except sqlite3.OperationalError: pass
    if not c.execute("SELECT 1 FROM users").fetchone():
        c.execute("INSERT INTO users(username,pw,role) VALUES('admin',?,'admin')", (generate_password_hash("admin123"),))
    now = datetime.now()
    c.execute("DELETE FROM audit WHERE ts < ?", ((now - timedelta(days=AUDIT_DAYS)).isoformat(),))
    c.execute("DELETE FROM alerts WHERE ts < ?", ((now - timedelta(days=AUDIT_DAYS)).isoformat(),))
    c.execute("DELETE FROM students WHERE deleted_at IS NOT NULL AND deleted_at < ?", ((now - timedelta(days=TRASH_DAYS)).isoformat(),))
    c.commit(); c.close()

def log(action):
    db().execute("INSERT INTO audit(ts,user,action) VALUES(?,?,?)", (datetime.now().isoformat(), session.get("user"), action))

def login_required(f):
    @wraps(f)
    def w(*a, **k):
        if "user" not in session: return jsonify(error="Please log in"), 401
        return f(*a, **k)
    return w

def admin_only(f):
    @wraps(f)
    def w(*a, **k):
        if session.get("role") != "admin": return jsonify(error="Admin only"), 403
        return f(*a, **k)
    return w

@app.route("/")
def home(): return render_template("index.html")

@app.post("/api/login")
def login():
    d = request.get_json(force=True)
    u = db().execute("SELECT * FROM users WHERE username=?", (d.get("username", ""),)).fetchone()
    if not u or not check_password_hash(u["pw"], d.get("password", "")):
        return jsonify(error="Wrong username or password"), 401
    session.update(user=u["username"], role=u["role"]); log("login"); db().commit()
    return jsonify(user=u["username"], role=u["role"])

@app.post("/api/logout")
def logout(): session.clear(); return jsonify(ok=True)

@app.get("/api/me")
def me():
    return jsonify(user=session.get("user"), role=session.get("role"))

@app.get("/api/students")
@login_required
def students():
    q = f"%{request.args.get('q', '')}%"
    rows = db().execute("SELECT * FROM students WHERE deleted_at IS NULL AND (name LIKE ? OR roll LIKE ? OR class LIKE ?) ORDER BY class, roll", (q, q, q)).fetchall()
    return jsonify([dict(r) for r in rows])

@app.post("/api/students")
@login_required
def add_student():
    d = request.get_json(force=True)
    if not d.get("name") or not d.get("roll"): return jsonify(error="Name and roll number are required"), 400
    try:
        db().execute("INSERT INTO students(roll,name,class,guardian,phone) VALUES(?,?,?,?,?)", (d["roll"], d["name"], d.get("class", ""), d.get("guardian", ""), d.get("phone", "")))
    except sqlite3.IntegrityError:
        return jsonify(error="This roll number already exists"), 400
    log(f"add student {d['roll']}"); db().commit(); return jsonify(ok=True)

@app.put("/api/students/<int:sid>")
@login_required
def edit_student(sid):
    d = request.get_json(force=True)
    db().execute("UPDATE students SET name=?,class=?,guardian=?,phone=? WHERE id=?", (d["name"], d.get("class", ""), d.get("guardian", ""), d.get("phone", ""), sid))
    log(f"edit student {sid}"); db().commit(); return jsonify(ok=True)

@app.delete("/api/students/<int:sid>")
@login_required
@admin_only
def del_student(sid):  # soft delete: moved to trash, purged after TRASH_DAYS
    db().execute("UPDATE students SET deleted_at=? WHERE id=?", (datetime.now().isoformat(), sid))
    log(f"trash student {sid}"); db().commit(); return jsonify(ok=True)

@app.get("/api/attendance")
@login_required
def get_att():
    date = request.args.get("date", datetime.now().date().isoformat())
    rows = db().execute("SELECT s.id,s.roll,s.name,s.class,a.status FROM students s LEFT JOIN attendance a ON a.student_id=s.id AND a.date=? WHERE s.deleted_at IS NULL ORDER BY s.class,s.roll", (date,)).fetchall()
    return jsonify([dict(r) for r in rows])

ALERT_CHANNELS = [x.strip() for x in os.environ.get("ALERT_CHANNEL", "sms").split(",") if x.strip()]  # sms, whatsapp or sms,whatsapp
SCHOOL = os.environ.get("SCHOOL_NAME", "School")

def phone_e164(p):
    d = "".join(ch for ch in (p or "") if ch.isdigit() or ch == "+")
    if d.startswith("+"): return d
    d = d.lstrip("0")
    return "+91" + d if len(d) == 10 else ("+" + d if len(d) > 10 else None)

def twilio_send(channel, phone, body):
    sid, tok = os.environ.get("TWILIO_SID"), os.environ.get("TWILIO_TOKEN")
    frm = os.environ.get("TWILIO_WA_FROM" if channel == "whatsapp" else "TWILIO_SMS_FROM")
    if not (sid and tok and frm): return "not_configured", "Set TWILIO_SID, TWILIO_TOKEN and a From number (see README)"
    to = ("whatsapp:" + phone) if channel == "whatsapp" else phone
    req = urllib.request.Request(f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
        urllib.parse.urlencode({"To": to, "From": frm, "Body": body}).encode())
    req.add_header("Authorization", "Basic " + base64.b64encode(f"{sid}:{tok}".encode()).decode())
    try:
        urllib.request.urlopen(req, timeout=15); return "sent", ""
    except Exception as e:
        return "failed", str(e)[:200]

def send_alerts(items, date):  # runs in a background thread with its own DB connection
    c = sqlite3.connect(DB)
    for s in items:
        phone = phone_e164(s["phone"])
        body = f"सूचना: आपका बच्चा {s['name']} (कक्षा {s['class']}) आज {date} स्कूल में अनुपस्थित है। - {SCHOOL}"
        for ch in ALERT_CHANNELS:
            st, detail = ("no_phone", "No valid phone number saved for this student") if not phone else twilio_send(ch, phone, body)
            c.execute("INSERT INTO alerts(ts,student_id,date,channel,status,detail) VALUES(?,?,?,?,?,?) ON CONFLICT(student_id,date,channel) DO UPDATE SET ts=excluded.ts,status=excluded.status,detail=excluded.detail",
                      (datetime.now().isoformat(), s["id"], date, ch, st, detail))
            c.commit()
    c.close()

def queue_alerts(date, absent_ids):
    if date != datetime.now().date().isoformat() or not absent_ids: return 0  # alerts only for today's attendance
    c = db(); todo = []
    for sid in absent_ids:
        s = c.execute("SELECT id,name,class,phone FROM students WHERE id=?", (sid,)).fetchone()
        done = c.execute("SELECT COUNT(*) FROM alerts WHERE student_id=? AND date=? AND status='sent'", (sid, date)).fetchone()[0]
        if s and done < len(ALERT_CHANNELS): todo.append(dict(s))   # already-sent alerts are never repeated
    if todo: threading.Thread(target=send_alerts, args=(todo, date), daemon=True).start()
    return len(todo)

@app.post("/api/attendance")
@login_required
def save_att():
    d = request.get_json(force=True); c = db()
    for r in d["records"]:
        c.execute("INSERT INTO attendance(student_id,date,status) VALUES(?,?,?) ON CONFLICT(student_id,date) DO UPDATE SET status=excluded.status", (r["id"], d["date"], r["status"]))
    log(f"attendance {d['date']}"); c.commit()
    return jsonify(ok=True, alerts=queue_alerts(d["date"], [r["id"] for r in d["records"] if r["status"] == "A"]))

@app.get("/api/alerts")
@login_required
def get_alerts():
    rows = db().execute("SELECT a.date,a.channel,a.status,a.detail,s.name,s.class FROM alerts a JOIN students s ON s.id=a.student_id ORDER BY a.ts DESC LIMIT 50").fetchall()
    return jsonify([dict(r) for r in rows])

@app.get("/api/marks")
@login_required
def get_marks():
    rows = db().execute("SELECT m.*,s.name,s.roll FROM marks m JOIN students s ON s.id=m.student_id WHERE s.deleted_at IS NULL ORDER BY m.id DESC LIMIT 200").fetchall()
    return jsonify([dict(r) for r in rows])

@app.post("/api/marks")
@login_required
def add_marks():
    d = request.get_json(force=True)
    try: score, mx = float(d["score"]), float(d["max"])
    except (KeyError, ValueError): return jsonify(error="Score and max must be numbers"), 400
    if mx <= 0 or score < 0 or score > mx: return jsonify(error="Score must be between 0 and max"), 400
    db().execute("INSERT INTO marks(student_id,subject,exam,score,max) VALUES(?,?,?,?,?)", (d["student_id"], d["subject"], d["exam"], score, mx))
    log("add marks"); db().commit(); return jsonify(ok=True)

@app.get("/api/stats")
@login_required
def stats():
    c = db(); today = datetime.now().date().isoformat()
    total = c.execute("SELECT COUNT(*) FROM students WHERE deleted_at IS NULL").fetchone()[0]
    pres = c.execute("SELECT COUNT(*) FROM attendance WHERE date=? AND status='P'", (today,)).fetchone()[0]
    avg = c.execute("SELECT AVG(score*100.0/max) FROM marks").fetchone()[0]
    low = c.execute("""SELECT s.name,s.class,ROUND(100.0*SUM(a.status='P')/COUNT(*),0) pct FROM students s JOIN attendance a ON a.student_id=s.id
        WHERE s.deleted_at IS NULL GROUP BY s.id HAVING pct<75 ORDER BY pct LIMIT 5""").fetchall()
    return jsonify(total=total, present_today=pres, avg_score=round(avg, 1) if avg else None, low_attendance=[dict(r) for r in low])

@app.get("/api/export/students.csv")
@login_required
def export():
    rows = db().execute("SELECT roll,name,class,guardian,phone FROM students WHERE deleted_at IS NULL").fetchall()
    out = io.StringIO(); w = csv.writer(out); w.writerow(["Roll", "Name", "Class", "Guardian", "Phone"])
    w.writerows([list(r) for r in rows]); log("export csv"); db().commit()
    return Response(out.getvalue(), mimetype="text/csv", headers={"Content-Disposition": "attachment; filename=students.csv"})

PARENT_OK = ("/api/login", "/api/logout", "/api/me", "/api/parent/summary")

@app.before_request
def guard_parents():  # parents can only see their own children's attendance
    if session.get("role") == "parent" and request.path.startswith("/api/") and request.path not in PARENT_OK:
        return jsonify(error="Not allowed"), 403

@app.post("/api/parents")
@login_required
@admin_only
def add_parent():
    d = request.get_json(force=True)
    rolls = [x.strip() for x in d.get("rolls", "").split(",") if x.strip()]
    if not d.get("username") or len(d.get("password", "")) < 6 or not rolls:
        return jsonify(error="Username, password (6+ characters) and at least one roll number are required"), 400
    c = db()
    try:
        cur = c.execute("INSERT INTO users(username,pw,role) VALUES(?,?,'parent')", (d["username"], generate_password_hash(d["password"])))
    except sqlite3.IntegrityError:
        return jsonify(error="This username is already taken"), 400
    n = c.execute(f"UPDATE students SET parent_id=? WHERE roll IN ({','.join('?'*len(rolls))}) AND deleted_at IS NULL", [cur.lastrowid, *rolls]).rowcount
    log(f"create parent {d['username']}"); c.commit()
    return jsonify(ok=True, linked=n)

@app.get("/api/parent/summary")
@login_required
def parent_summary():
    month = request.args.get("month", datetime.now().strftime("%Y-%m")); today = datetime.now().date().isoformat(); c = db()
    uid = c.execute("SELECT id FROM users WHERE username=?", (session["user"],)).fetchone()["id"]
    out = []
    for k in c.execute("SELECT id,name,class FROM students WHERE parent_id=? AND deleted_at IS NULL", (uid,)).fetchall():
        rows = c.execute("SELECT date,status FROM attendance WHERE student_id=? AND date LIKE ? ORDER BY date", (k["id"], month + "%")).fetchall()
        p = sum(r["status"] == "P" for r in rows)
        t = c.execute("SELECT status FROM attendance WHERE student_id=? AND date=?", (k["id"], today)).fetchone()
        out.append(dict(name=k["name"], cls=k["class"], present=p, absent=len(rows) - p, pct=round(100 * p / len(rows)) if rows else None,
                        today=t["status"] if t else None, days=[dict(r) for r in rows]))
    return jsonify(month=month, children=out)

init()
if __name__ == "__main__":
    app.run(debug=True)
