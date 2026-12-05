import os, sqlite3, uuid
from pathlib import Path
from functools import wraps
from urllib.parse import urlparse
from flask import Flask, render_template, request, redirect, url_for, flash, session, abort
from werkzeug.utils import secure_filename
from authlib.integrations.flask_client import OAuth

BASE = Path(__file__).resolve().parent
DB = BASE / "instance" / "naar.db"
UPLOADS = BASE / "static" / "uploads"
UPLOADS.mkdir(parents=True, exist_ok=True)

app = Flask(__name__)
app.secret_key = os.environ.get("NAAR_SECRET_KEY", "change-this-secret-before-deployment")
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
# Set NAAR_HTTPS_ONLY=1 when the production site is served over HTTPS.
app.config["SESSION_COOKIE_SECURE"] = os.environ.get("NAAR_HTTPS_ONLY") == "1"

oauth = OAuth(app)
google = oauth.register(
    name="google",
    client_id=os.environ.get("GOOGLE_CLIENT_ID"),
    client_secret=os.environ.get("GOOGLE_CLIENT_SECRET"),
    server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
    client_kwargs={"scope": "openid email profile"},
)

DISTRICTS = [("kathmandu", "Kathmandu"), ("lalitpur", "Lalitpur"), ("bhaktapur", "Bhaktapur")]
CATEGORIES = ["Flooding", "Landslide", "Earthquake", "Fire", "Storm", "Other"]
ALLOWED = {"png", "jpg", "jpeg", "webp", "gif"}

def connect():
    DB.parent.mkdir(exist_ok=True)
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    with connect() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            google_sub TEXT NOT NULL UNIQUE,
            email TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            picture TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            last_login TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""")
        con.execute("""CREATE TABLE IF NOT EXISTS reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT, district TEXT NOT NULL,
            title TEXT NOT NULL, category TEXT NOT NULL, description TEXT NOT NULL,
            image TEXT, location TEXT, incident_date TEXT, source TEXT,
            is_example INTEGER DEFAULT 0, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""")
        if con.execute("SELECT COUNT(*) FROM reports").fetchone()[0] == 0:
            examples = [
                ("kathmandu","Urban flooding and waterlogging","Flooding","Heavy rainfall can overwhelm drainage systems and cause waterlogging in low-lying streets. Follow local warnings and avoid floodwater.","images/flooding.svg","Kathmandu","", "Example preparedness information",1),
                ("kathmandu","Earthquake preparedness","Earthquake","Learn safe actions to take during shaking, secure heavy furniture and prepare a family communication plan.","images/earthquake.svg","Kathmandu Valley","", "Example preparedness information",1),
                ("lalitpur","River and stream flooding","Flooding","Heavy monsoon rainfall can raise river levels and affect nearby settlements. Stay away from riverbanks during high water.","images/flooding.svg","Lalitpur","", "Example preparedness information",1),
                ("lalitpur","Slope instability and landslides","Landslide","Prolonged rainfall can weaken slopes. Follow official warnings and avoid unstable slopes during heavy rain.","images/landslide.svg","Lalitpur","", "Example preparedness information",1),
                ("bhaktapur","Monsoon flooding","Flooding","Intense rainfall can cause water to collect in low-lying areas. Check official weather and local authority notices.","images/flooding.svg","Bhaktapur","", "Example preparedness information",1),
                ("bhaktapur","Fire preparedness","Fire","Fires can spread quickly in closely spaced buildings. Keep exits clear and follow emergency-service instructions.","images/fire.svg","Bhaktapur","", "Example preparedness information",1)
            ]
            con.executemany("""INSERT INTO reports
                (district,title,category,description,image,location,incident_date,source,is_example)
                VALUES (?,?,?,?,?,?,?,?,?)""", examples)

def get_district(slug):
    return next(({"slug": s, "name": n} for s,n in DISTRICTS if s == slug), None)

def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("admin"):
            return redirect(url_for("login", next=request.path))
        return fn(*args, **kwargs)
    return wrapper

def store_image(file):
    if not file or not file.filename:
        return None
    name = secure_filename(file.filename)
    if "." not in name or name.rsplit(".",1)[1].lower() not in ALLOWED:
        raise ValueError("Use a PNG, JPG, WEBP or GIF image.")
    ext = name.rsplit(".",1)[1].lower()
    filename = f"{uuid.uuid4().hex}.{ext}"
    file.save(UPLOADS / filename)
    return "uploads/" + filename

def remove_image(path):
    if path and path.startswith("uploads/"):
        target = UPLOADS / Path(path).name
        if target.exists():
            target.unlink()

def safe_local_next(value):
    """Allow only local relative destinations after authentication."""
    if not value:
        return url_for("home")
    parsed = urlparse(value)
    if parsed.scheme or parsed.netloc or not value.startswith("/") or value.startswith("//"):
        return url_for("home")
    return value

@app.route("/")
def home():
    query = request.args.get("q","").strip().lower()
    districts = [{"slug":s,"name":n} for s,n in DISTRICTS if not query or query in n.lower()]
    return render_template("index.html", districts=districts, query=request.args.get("q",""))

@app.route("/district/<slug>")
def district(slug):
    info = get_district(slug)
    if not info: abort(404)
    with connect() as con:
        reports = con.execute("SELECT * FROM reports WHERE district=? ORDER BY id DESC",(slug,)).fetchall()
    return render_template("district.html", district=info, reports=reports)

@app.route("/login")
def user_login():
    return render_template("user_login.html", google_configured=bool(
        os.environ.get("GOOGLE_CLIENT_ID") and os.environ.get("GOOGLE_CLIENT_SECRET")
    ))

@app.route("/login/google")
def google_login():
    if not os.environ.get("GOOGLE_CLIENT_ID") or not os.environ.get("GOOGLE_CLIENT_SECRET"):
        flash("Google sign-in has not been configured yet. Please try again later.", "error")
        return redirect(url_for("user_login"))
    session["login_next"] = safe_local_next(request.args.get("next"))
    redirect_uri = url_for("google_callback", _external=True)
    return google.authorize_redirect(redirect_uri)

@app.route("/login/google/callback")
def google_callback():
    try:
        token = google.authorize_access_token()
        userinfo = token.get("userinfo")
        if not userinfo:
            userinfo = google.get("userinfo").json()
    except Exception:
        app.logger.exception("Google sign-in failed")
        flash("Google sign-in could not be completed. Please try again.", "error")
        return redirect(url_for("user_login"))

    google_sub = userinfo.get("sub")
    email = (userinfo.get("email") or "").strip().lower()
    email_verified = userinfo.get("email_verified") is True or userinfo.get("email_verified") == "true"
    name = (userinfo.get("name") or email).strip()
    picture = userinfo.get("picture")

    if not google_sub or not email or not email_verified:
        flash("Google did not provide a verified email address. Sign-in was not completed.", "error")
        return redirect(url_for("user_login"))

    with connect() as con:
        con.execute("""INSERT INTO users (google_sub, email, name, picture)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(google_sub) DO UPDATE SET
                email=excluded.email, name=excluded.name, picture=excluded.picture,
                last_login=CURRENT_TIMESTAMP""", (google_sub, email, name, picture))
        user = con.execute("SELECT id, email, name, picture FROM users WHERE google_sub=?", (google_sub,)).fetchone()

    session["user"] = {"id": user["id"], "email": user["email"],
                       "name": user["name"], "picture": user["picture"]}
    flash("You are now signed in.", "success")
    return redirect(safe_local_next(session.pop("login_next", None)))

@app.route("/logout", methods=["POST"])
def user_logout():
    session.pop("user", None)
    flash("You have been signed out.", "success")
    return redirect(url_for("home"))

@app.route("/admin/login", methods=["GET","POST"])
def login():
    if request.method == "POST":
        username = os.environ.get("NAAR_ADMIN_USER","admin")
        password = os.environ.get("NAAR_ADMIN_PASSWORD","change-this-password")
        if request.form.get("username") == username and request.form.get("password") == password:
            session["admin"] = True
            return redirect(request.args.get("next") or url_for("admin"))
        flash("Incorrect username or password.","error")
    return render_template("login.html")

@app.route("/admin/logout", methods=["POST"])
@admin_required
def logout():
    session.clear()
    return redirect(url_for("home"))

@app.route("/admin")
@admin_required
def admin():
    with connect() as con:
        reports = con.execute("SELECT * FROM reports ORDER BY id DESC").fetchall()
    return render_template("admin.html", reports=reports)

@app.route("/admin/new", methods=["GET","POST"])
@admin_required
def new_report():
    return save_report()

@app.route("/admin/edit/<int:rid>", methods=["GET","POST"])
@admin_required
def edit_report(rid):
    with connect() as con:
        old = con.execute("SELECT * FROM reports WHERE id=?",(rid,)).fetchone()
    if not old: abort(404)
    return save_report(old, rid)

def save_report(old=None, rid=None):
    if request.method == "POST":
        data = request.form
        district_name = data.get("district","")
        title, category, description = data.get("title","").strip(), data.get("category",""), data.get("description","").strip()
        if not get_district(district_name) or not title or not category or not description:
            flash("Please complete all required fields.","error")
            return render_template("report_form.html", report=data, districts=DISTRICTS, categories=CATEGORIES)
        image = old["image"] if old else "images/flooding.svg"
        try:
            uploaded = store_image(request.files.get("image"))
        except ValueError as e:
            flash(str(e),"error")
            return render_template("report_form.html", report=data, districts=DISTRICTS, categories=CATEGORIES)
        if uploaded:
            remove_image(image)
            image = uploaded
        values = (district_name,title,category,description,image,data.get("location","").strip(),data.get("incident_date") or None,data.get("source","").strip())
        with connect() as con:
            if rid:
                con.execute("""UPDATE reports SET district=?,title=?,category=?,description=?,image=?,location=?,incident_date=?,source=?,is_example=0 WHERE id=?""", values+(rid,))
            else:
                con.execute("""INSERT INTO reports (district,title,category,description,image,location,incident_date,source,is_example) VALUES (?,?,?,?,?,?,?,?,0)""", values)
        flash("Report saved.","success")
        return redirect(url_for("admin"))
    return render_template("report_form.html", report=old or {}, districts=DISTRICTS, categories=CATEGORIES)

@app.route("/admin/delete/<int:rid>", methods=["POST"])
@admin_required
def delete_report(rid):
    with connect() as con:
        row = con.execute("SELECT image FROM reports WHERE id=?",(rid,)).fetchone()
        if row:
            remove_image(row["image"])
            con.execute("DELETE FROM reports WHERE id=?",(rid,))
    flash("Report deleted.","success")
    return redirect(url_for("admin"))

@app.errorhandler(404)
def not_found(e):
    return render_template("404.html"),404

init_db()
if __name__ == "__main__":
    app.run(debug=True)
