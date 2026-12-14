import os
import sqlite3
from datetime import date

import requests
from flask import Flask, g, redirect, render_template, request, url_for, flash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
app = Flask(__name__, template_folder=os.path.join(BASE_DIR, "templates"))
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret")
DATABASE = os.environ.get("DATABASE", "pharmacy.db")
EXPIRY_SERVICE_URL = os.environ.get("EXPIRY_SERVICE_URL", "")  # bo'sh bo'lsa - ichki (monolit) hisob

SCHEMA = """
CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS medicines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    category_id INTEGER NOT NULL REFERENCES categories(id),
    price REAL NOT NULL CHECK(price >= 0),
    quantity INTEGER NOT NULL CHECK(quantity >= 0),
    expiry_date TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sales (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    medicine_id INTEGER NOT NULL REFERENCES medicines(id) ON DELETE CASCADE,
    amount INTEGER NOT NULL CHECK(amount > 0),
    total REAL NOT NULL,
    sold_at TEXT NOT NULL
);
"""


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = sqlite3.connect(DATABASE)
    db.executescript(SCHEMA)
    if db.execute("SELECT COUNT(*) FROM categories").fetchone()[0] == 0:
        db.executemany("INSERT INTO categories(name) VALUES (?)",
                       [("Antibiotiklar",), ("Og'riq qoldiruvchi",), ("Vitaminlar",)])
        db.commit()
    db.close()


# ---------- Yaroqlilik muddati (ichki variant va mikroservis varianti) ----------
def local_expiry_status(expiry_date, today=None):
    today = today or date.today()
    days = (date.fromisoformat(expiry_date) - today).days
    if days < 0:
        return {"status": "expired", "days_left": days}
    if days <= 30:
        return {"status": "critical", "days_left": days}
    if days <= 90:
        return {"status": "warning", "days_left": days}
    return {"status": "ok", "days_left": days}


def expiry_status(expiry_date):
    """EXPIRY_SERVICE_URL berilgan bo'lsa REST API orqali mikroservisga murojaat qiladi."""
    if EXPIRY_SERVICE_URL:
        try:
            r = requests.get(f"{EXPIRY_SERVICE_URL}/api/expiry",
                             params={"date": expiry_date}, timeout=3)
            r.raise_for_status()
            return r.json()
        except requests.RequestException:
            pass  # xizmat ishlamasa - ichki hisobga qaytamiz (fallback)
    return local_expiry_status(expiry_date)


def expiry_statuses(dates):
    """Bir nechta sanani bitta so'rov (batch) bilan tekshiradi."""
    if EXPIRY_SERVICE_URL and dates:
        try:
            r = requests.post(f"{EXPIRY_SERVICE_URL}/api/expiry/batch", json={"dates": dates}, timeout=3)
            r.raise_for_status()
            return r.json()
        except requests.RequestException:
            pass
    return [local_expiry_status(d) for d in dates]


def validate_medicine(form):
    errors = []
    name = form.get("name", "").strip()
    if not name:
        errors.append("Dori nomi bo'sh bo'lmasligi kerak")
    try:
        price = float(form.get("price", ""))
        if price < 0:
            errors.append("Narx manfiy bo'lmasligi kerak")
    except ValueError:
        errors.append("Narx son bo'lishi kerak"); price = 0
    try:
        qty = int(form.get("quantity", ""))
        if qty < 0:
            errors.append("Qoldiq manfiy bo'lmasligi kerak")
    except ValueError:
        errors.append("Qoldiq butun son bo'lishi kerak"); qty = 0
    try:
        date.fromisoformat(form.get("expiry_date", ""))
    except ValueError:
        errors.append("Yaroqlilik muddati YYYY-MM-DD formatida bo'lishi kerak")
    return errors, name, price, qty


# ---------- Dorilar CRUD ----------
@app.route("/")
def index():
    q = request.args.get("q", "").strip()
    db = get_db()
    rows = db.execute(
        """SELECT m.*, c.name AS category FROM medicines m
           JOIN categories c ON c.id = m.category_id
           WHERE m.name LIKE ? ORDER BY m.name""", (f"%{q}%",)).fetchall()
    statuses = expiry_statuses([r["expiry_date"] for r in rows])
    medicines = []
    for r, st in zip(rows, statuses):
        item = dict(r)
        item.update(status=st["status"], days_left=st["days_left"])
        medicines.append(item)
    return render_template("index.html", medicines=medicines, q=q)


@app.route("/medicines/add", methods=["GET", "POST"])
def add_medicine():
    db = get_db()
    cats = db.execute("SELECT * FROM categories ORDER BY name").fetchall()
    if request.method == "POST":
        errors, name, price, qty = validate_medicine(request.form)
        if errors:
            for e in errors:
                flash(e)
            return render_template("form.html", cats=cats, m=request.form, title="Dori qo'shish")
        db.execute("INSERT INTO medicines(name, category_id, price, quantity, expiry_date) VALUES (?,?,?,?,?)",
                   (name, request.form["category_id"], price, qty, request.form["expiry_date"]))
        db.commit()
        return redirect(url_for("index"))
    return render_template("form.html", cats=cats, m={}, title="Dori qo'shish")


@app.route("/medicines/<int:mid>/edit", methods=["GET", "POST"])
def edit_medicine(mid):
    db = get_db()
    cats = db.execute("SELECT * FROM categories ORDER BY name").fetchall()
    m = db.execute("SELECT * FROM medicines WHERE id=?", (mid,)).fetchone()
    if m is None:
        return "Topilmadi", 404
    if request.method == "POST":
        errors, name, price, qty = validate_medicine(request.form)
        if errors:
            for e in errors:
                flash(e)
            return render_template("form.html", cats=cats, m=request.form, title="Dorini tahrirlash")
        db.execute("UPDATE medicines SET name=?, category_id=?, price=?, quantity=?, expiry_date=? WHERE id=?",
                   (name, request.form["category_id"], price, qty, request.form["expiry_date"], mid))
        db.commit()
        return redirect(url_for("index"))
    return render_template("form.html", cats=cats, m=m, title="Dorini tahrirlash")


@app.route("/medicines/<int:mid>/delete", methods=["POST"])
def delete_medicine(mid):
    db = get_db()
    db.execute("DELETE FROM medicines WHERE id=?", (mid,))
    db.commit()
    return redirect(url_for("index"))


# ---------- Kategoriyalar ----------
@app.route("/categories", methods=["GET", "POST"])
def categories():
    db = get_db()
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        if name:
            try:
                db.execute("INSERT INTO categories(name) VALUES (?)", (name,))
                db.commit()
            except sqlite3.IntegrityError:
                flash("Bunday kategoriya mavjud")
        else:
            flash("Nom bo'sh bo'lmasligi kerak")
        return redirect(url_for("categories"))
    rows = db.execute("SELECT * FROM categories ORDER BY name").fetchall()
    return render_template("categories.html", cats=rows)


@app.route("/categories/<int:cid>/delete", methods=["POST"])
def delete_category(cid):
    db = get_db()
    try:
        db.execute("DELETE FROM categories WHERE id=?", (cid,))
        db.commit()
    except sqlite3.IntegrityError:
        flash("Kategoriyada dorilar bor, o'chirib bo'lmaydi")
    return redirect(url_for("categories"))


# ---------- Sotuvlar ----------
@app.route("/sales", methods=["GET", "POST"])
def sales():
    db = get_db()
    if request.method == "POST":
        try:
            mid, amount = int(request.form["medicine_id"]), int(request.form["amount"])
        except (KeyError, ValueError):
            flash("Noto'g'ri ma'lumot"); return redirect(url_for("sales"))
        m = db.execute("SELECT * FROM medicines WHERE id=?", (mid,)).fetchone()
        if m is None or amount <= 0:
            flash("Dori topilmadi yoki miqdor noto'g'ri")
        elif expiry_status(m["expiry_date"])["status"] == "expired":
            flash("Muddati o'tgan dorini sotib bo'lmaydi")
        elif amount > m["quantity"]:
            flash("Omborda yetarli qoldiq yo'q")
        else:
            db.execute("UPDATE medicines SET quantity = quantity - ? WHERE id=?", (amount, mid))
            db.execute("INSERT INTO sales(medicine_id, amount, total, sold_at) VALUES (?,?,?,?)",
                       (mid, amount, amount * m["price"], date.today().isoformat()))
            db.commit()
        return redirect(url_for("sales"))
    meds = db.execute("SELECT * FROM medicines WHERE quantity > 0 ORDER BY name").fetchall()
    history = db.execute("""SELECT s.*, m.name FROM sales s JOIN medicines m ON m.id = s.medicine_id
                            ORDER BY s.id DESC LIMIT 50""").fetchall()
    return render_template("sales.html", meds=meds, history=history)


# ---------- Ogohlantirishlar ----------
@app.route("/alerts")
def alerts():
    rows = get_db().execute("SELECT * FROM medicines ORDER BY expiry_date").fetchall()
    items = []
    statuses = expiry_statuses([r["expiry_date"] for r in rows])
    for r, st in zip(rows, statuses):
        item = dict(r); item.update(status=st["status"], days_left=st["days_left"])
        if item["status"] != "ok":
            items.append(item)
    return render_template("alerts.html", items=items,
                           mode="mikroservis" if EXPIRY_SERVICE_URL else "monolit (ichki modul)")


@app.route("/health")
def health():
    return {"status": "ok"}


init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
