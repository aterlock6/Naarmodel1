import os
import sqlite3
import uuid

from pathlib import Path
from functools import wraps

from flask import Flask, render_template, request, redirect, url_for, flash, session, abort
from werkzeug.utils import secure_filename
from authlib.integrations.flask_client import OAuth

BASE = Path(__file__).resolve().parent
DB = BASE / "instance" / "naar.db"
UPLOADS = BASE / "static" / "uploads"

UPLOADS.mkdir(parents=True, exist_ok=True)

app = Flask(__name__)

app.secret_key = os.environ.get(
    "NAAR_SECRET_KEY",
    "change-this-secret-before-deployment"
)

app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

if os.environ.get("NAAR_HTTPS_ONLY") == "1":
    app.config["SESSION_COOKIE_SECURE"] = True

oauth = OAuth(app)

google = oauth.register(
    name="google",
    client_id=os.environ.get("GOOGLE_CLIENT_ID"),
    client_secret=os.environ.get("GOOGLE_CLIENT_SECRET"),
    server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
    client_kwargs={"scope": "openid email profile"}
)

DISTRICTS = [
    ("kathmandu", "Kathmandu"),
    ("lalitpur", "Lalitpur"),
    ("bhaktapur", "Bhaktapur")
]

CATEGORIES = [
    "Flooding",
    "Landslide",
    "Earthquake",
    "Fire",
    "Storm",
    "Other"
]

ALLOWED = ["png", "jpg", "jpeg", "webp", "gif"]

STOP = """
the and for are was were with from this that have has had
not you your people their there then them they about into
over under problem problems report reports district area
areas near very much some more
""".split()

def db():

    DB.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(DB)
    connection.row_factory = sqlite3.Row

    return connection

def init_db():

    with db() as connection:

        connection.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                google_sub TEXT NOT NULL UNIQUE,
                email TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                picture TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                last_login TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                district TEXT NOT NULL,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                location TEXT,
                report_date TEXT,
                image TEXT,
                category TEXT DEFAULT 'Other',
                incident_date TEXT,
                source TEXT,
                is_example INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        columns = connection.execute(
            "PRAGMA table_info(reports)"
        ).fetchall()

        column_names = []

        for column in columns:
            column_names.append(column["name"])

        if "category" not in column_names:
            connection.execute(
                "ALTER TABLE reports ADD COLUMN category TEXT DEFAULT 'Other'"
            )

        if "incident_date" not in column_names:
            connection.execute(
                "ALTER TABLE reports ADD COLUMN incident_date TEXT"
            )

        if "source" not in column_names:
            connection.execute(
                "ALTER TABLE reports ADD COLUMN source TEXT"
            )

        if "is_example" not in column_names:
            connection.execute(
                "ALTER TABLE reports ADD COLUMN is_example INTEGER DEFAULT 0"
            )

        if "report_date" not in column_names:
            connection.execute(
                "ALTER TABLE reports ADD COLUMN report_date TEXT"
            )

        connection.execute("""
            UPDATE reports
            SET incident_date = report_date
            WHERE incident_date IS NULL
            AND report_date IS NOT NULL
        """)

        report_count = connection.execute(
            "SELECT COUNT(*) FROM reports"
        ).fetchone()[0]

        if report_count == 0:

            examples = [
                (
                    "kathmandu",
                    "Urban flooding and waterlogging",
                    "Flooding",
                    "Heavy rainfall can overwhelm drainage systems and cause waterlogging in low-lying streets. Follow local warnings and avoid floodwater.",
                    "images/flooding.svg",
                    "Kathmandu",
                    None,
                    None,
                    "Example preparedness information",
                    1
                ),
                (
                    "kathmandu",
                    "Earthquake preparedness",
                    "Earthquake",
                    "Learn safe actions to take during shaking, secure heavy furniture and prepare a family communication plan.",
                    "images/earthquake.svg",
                    "Kathmandu Valley",
                    None,
                    None,
                    "Example preparedness information",
                    1
                ),
                (
                    "lalitpur",
                    "River and stream flooding",
                    "Flooding",
                    "Heavy monsoon rainfall can raise river levels and affect nearby settlements. Stay away from riverbanks during high water.",
                    "images/flooding.svg",
                    "Lalitpur",
                    None,
                    None,
                    "Example preparedness information",
                    1
                ),
                (
                    "lalitpur",
                    "Slope instability and landslides",
                    "Landslide",
                    "Prolonged rainfall can weaken slopes. Follow official warnings and avoid unstable slopes during heavy rain.",
                    "images/landslide.svg",
                    "Lalitpur",
                    None,
                    None,
                    "Example preparedness information",
                    1
                ),
                (
                    "bhaktapur",
                    "Monsoon flooding",
                    "Flooding",
                    "Intense rainfall can cause water to collect in low-lying areas. Check official weather and local authority notices.",
                    "images/flooding.svg",
                    "Bhaktapur",
                    None,
                    None,
                    "Example preparedness information",
                    1
                ),
                (
                    "bhaktapur",
                    "Fire preparedness",
                    "Fire",
                    "Fires can spread quickly in closely spaced buildings. Keep exits clear and follow emergency-service instructions.",
                    "images/fire.svg",
                    "Bhaktapur",
                    None,
                    None,
                    "Example preparedness information",
                    1
                )
            ]

            for example in examples:

                connection.execute("""
                    INSERT INTO reports (
                        district,
                        title,
                        category,
                        description,
                        image,
                        location,
                        report_date,
                        incident_date,
                        source,
                        is_example
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, example)

def district(slug):

    for slug_name, district_name in DISTRICTS:

        if slug == slug_name:

            return {
                "slug": slug_name,
                "name": district_name
            }

    return None

def rankings(reports):
    counts = {}

    for report in reports:
        category = report["category"]

        if category not in counts:
            counts[category] = 0

        counts[category] += 1

    result = []

    for category in counts:
        result.append((category, counts[category]))

    result.sort(key=lambda item: item[1], reverse=True)

    return result

def all_reports(connection):
    reports = connection.execute(
        "SELECT * FROM reports ORDER BY created_at DESC"
    ).fetchall()

    report_list = []

    for report in reports:
        report_list.append(dict(report))

    keywords = rankings(report_list)

    return report_list, keywords

def admin(view):

    @wraps(view)
    def check_login(*args, **kwargs):

        if not session.get("admin"):

            return redirect(
                url_for("login", next=request.path)
            )

        return view(*args, **kwargs)

    return check_login

def upload(file):

    if not file or not file.filename:
        return None

    filename = secure_filename(file.filename)

    if "." not in filename:
        raise ValueError("Use a PNG, JPG, WEBP or GIF image.")

    extension = filename.rsplit(".", 1)[-1].lower()

    if extension not in ALLOWED:
        raise ValueError("Use a PNG, JPG, WEBP or GIF image.")

    UPLOADS.mkdir(parents=True, exist_ok=True)

    new_name = uuid.uuid4().hex + "." + extension

    file.save(UPLOADS / new_name)

    return "uploads/" + new_name

def remove_image(path):

    if path and path.startswith("uploads/"):

        image_file = UPLOADS / Path(path).name

        if image_file.exists():
            image_file.unlink()

def safe_local_next(value):

    if not value:
        return url_for("home")

    if not value.startswith("/"):
        return url_for("home")

    if value.startswith("//"):
        return url_for("home")

    return value

@app.route("/")
def home():

    search = request.args.get("q", "").strip().lower()

    with db() as connection:

        reports, keywords = all_reports(connection)

        districts = []

        for slug, name in DISTRICTS:

            if not search or search in name.lower():

                count = connection.execute(
                    "SELECT COUNT(*) FROM reports WHERE district = ?",
                    (slug,)
                ).fetchone()[0]

                districts.append({
                    "slug": slug,
                    "name": name,
                    "count": count
                })

    return render_template(
        "index.html",
        districts=districts,
        keywords=keywords,
        recent=reports[:5],
        search_query=request.args.get("q", ""),
        query=request.args.get("q", "")
    )

@app.route("/district/<slug>")
def district_page(slug):

    selected_district = district(slug)

    if not selected_district:
        abort(404)

    with db() as connection:

        reports = connection.execute("""
            SELECT *
            FROM reports
            WHERE district = ?
            ORDER BY created_at DESC, id DESC
        """, (slug,)).fetchall()

        all_data, keywords = all_reports(connection)

    return render_template(
        "district.html",
        district=selected_district,
        reports=reports,
        keywords=keywords
    )

@app.route("/login")
def user_login():

    google_configured = (
        os.environ.get("GOOGLE_CLIENT_ID")
        and os.environ.get("GOOGLE_CLIENT_SECRET")
    )

    return render_template(
        "user_login.html",
        google_configured=bool(google_configured)
    )

@app.route("/login/google")
def google_login():

    client_id = os.environ.get("GOOGLE_CLIENT_ID")
    client_secret = os.environ.get("GOOGLE_CLIENT_SECRET")

    if not client_id or not client_secret:

        flash(
            "Google sign-in has not been configured yet. Please try again later.",
            "error"
        )

        return redirect(url_for("user_login"))

    session["login_next"] = safe_local_next(
        request.args.get("next")
    )

    redirect_uri = url_for(
        "google_callback",
        _external=True
    )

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

        flash(
            "Google sign-in could not be completed. Please try again.",
            "error"
        )

        return redirect(url_for("user_login"))

    google_sub = userinfo.get("sub")
    email = (userinfo.get("email") or "").strip().lower()

    email_verified = userinfo.get("email_verified")

    name = (userinfo.get("name") or email).strip()
    picture = userinfo.get("picture")

    if not google_sub or not email or not email_verified:

        flash(
            "Google did not provide a verified email address.",
            "error"
        )

        return redirect(url_for("user_login"))

    with db() as connection:

        user = connection.execute(
            "SELECT * FROM users WHERE google_sub = ?",
            (google_sub,)
        ).fetchone()

        if user:

            connection.execute("""
                UPDATE users
                SET email = ?,
                    name = ?,
                    picture = ?,
                    last_login = CURRENT_TIMESTAMP
                WHERE google_sub = ?
            """, (email, name, picture, google_sub))

        else:

            connection.execute("""
                INSERT INTO users (
                    google_sub,
                    email,
                    name,
                    picture
                )
                VALUES (?, ?, ?, ?)
            """, (google_sub, email, name, picture))

        user = connection.execute(
            "SELECT id, email, name, picture FROM users WHERE google_sub = ?",
            (google_sub,)
        ).fetchone()

    session["user"] = {
        "id": user["id"],
        "email": user["email"],
        "name": user["name"],
        "picture": user["picture"]
    }

    flash("You are now signed in.", "success")

    next_page = session.pop("login_next", None)

    return redirect(safe_local_next(next_page))

@app.route("/logout", methods=["POST"])
def user_logout():

    session.pop("user", None)

    flash("You have been signed out.", "success")

    return redirect(url_for("home"))

@app.route("/admin/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        username = os.environ.get(
            "NAAR_ADMIN_USER",
            "admin"
        )

        password = os.environ.get(
            "NAAR_ADMIN_PASSWORD",
            "change-this-password"
        )

        entered_username = request.form.get("username")
        entered_password = request.form.get("password")

        if entered_username == username and entered_password == password:

            session["admin"] = True

            next_page = request.args.get("next")

            if not next_page:
                next_page = url_for("admin_page")

            return redirect(safe_local_next(next_page))

        flash("Incorrect username or password.", "error")

    return render_template("login.html")

@app.route("/admin/logout", methods=["POST"])
@admin
def logout():

    session.pop("admin", None)

    return redirect(url_for("home"))

@app.route("/admin")
@admin
def admin_page():

    with db() as connection:
        reports, keywords = all_reports(connection)

    return render_template(
        "admin.html",
        reports=reports,
        keywords=keywords
    )

@app.route("/admin/new", methods=["GET", "POST"])
@admin
def new_report():

    if request.method == "POST":
        return save_report()

    return render_template(
        "report_form.html",
        report={},
        districts=DISTRICTS,
        categories=CATEGORIES,
        heading="Add a problem"
    )
@app.route("/admin/edit/<int:rid>", methods=["GET", "POST"])
@admin
def edit_report(rid):

    with db() as connection:

        report = connection.execute(
            "SELECT * FROM reports WHERE id = ?",
            (rid,)
        ).fetchone()

    if not report:
        abort(404)

    if request.method == "POST":
        return save_report(report, rid)

    return render_template(
        "report_form.html",
        report=report,
        districts=DISTRICTS,
        categories=CATEGORIES,
        heading="Edit problem",
        current_image=report["image"]
    )

def save_report(old=None, rid=None):

    data = request.form

    selected_district = data.get("district", "")
    title = data.get("title", "").strip()
    description = data.get("description", "").strip()
    category = data.get("category", "Other").strip()

    if not category:
        category = "Other"

    if not district(selected_district) or not title or not description or category not in CATEGORIES:

        flash("Please complete all required fields.", "error")

        return render_template(
            "report_form.html",
            report=data,
            districts=DISTRICTS,
            categories=CATEGORIES,
            heading="Edit problem" if old else "Add a problem",
            current_image=old["image"] if old else None
        )

    image = "images/flooding.svg"

    if old:
        image = old["image"]

    try:

        uploaded_image = upload(
            request.files.get("image")
        )

    except ValueError as error:

        flash(str(error), "error")

        return render_template(
            "report_form.html",
            report=data,
            districts=DISTRICTS,
            categories=CATEGORIES,
            heading="Edit problem" if old else "Add a problem",
            current_image=old["image"] if old else None
        )

    if uploaded_image:

        remove_image(image)
        image = uploaded_image

    report_date = data.get("incident_date")

    if not report_date:
        report_date = data.get("report_date")

    if not report_date:
        report_date = None

    location = data.get("location", "").strip()
    source = data.get("source", "").strip()

    values = (
        selected_district,
        title,
        category,
        description,
        image,
        location,
        report_date,
        report_date,
        source
    )

    with db() as connection:

        if rid:

            connection.execute("""
                UPDATE reports
                SET district = ?,
                    title = ?,
                    category = ?,
                    description = ?,
                    image = ?,
                    location = ?,
                    report_date = ?,
                    incident_date = ?,
                    source = ?,
                    is_example = 0
                WHERE id = ?
            """, values + (rid,))

        else:

            connection.execute("""
                INSERT INTO reports (
                    district,
                    title,
                    category,
                    description,
                    image,
                    location,
                    report_date,
                    incident_date,
                    source,
                    is_example
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
            """, values)

    flash("Report saved.", "success")

    return redirect(url_for("admin_page"))

@app.route("/admin/delete/<int:rid>", methods=["POST"])
@admin
def delete_report(rid):

    with db() as connection:

        report = connection.execute(
            "SELECT image FROM reports WHERE id = ?",
            (rid,)
        ).fetchone()

        if report:

            remove_image(report["image"])

            connection.execute(
                "DELETE FROM reports WHERE id = ?",
                (rid,)
            )

    flash("Report deleted.", "success")

    return redirect(url_for("admin_page"))

@app.errorhandler(404)
def missing(error):

    return render_template("404.html"), 404

init_db()

if __name__ == "__main__":
    app.run(debug=True)
