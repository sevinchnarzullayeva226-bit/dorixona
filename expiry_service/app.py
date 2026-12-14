"""Yaroqlilik muddati mikroservisi (REST API)."""
import os
from datetime import date

from flask import Flask, jsonify, request

app = Flask(__name__)


def classify(expiry, today=None):
    today = today or date.today()
    days = (expiry - today).days
    if days < 0:
        status = "expired"
    elif days <= 30:
        status = "critical"
    elif days <= 90:
        status = "warning"
    else:
        status = "ok"
    return {"status": status, "days_left": days}


@app.route("/api/expiry")
def expiry():
    raw = request.args.get("date", "")
    try:
        d = date.fromisoformat(raw)
    except ValueError:
        return jsonify(error="date parametri YYYY-MM-DD formatida bo'lishi kerak"), 400
    return jsonify(classify(d))


@app.route("/api/expiry/batch", methods=["POST"])
def batch():
    data = request.get_json(silent=True) or {}
    dates = data.get("dates")
    if not isinstance(dates, list):
        return jsonify(error="dates ro'yxati kerak"), 400
    out = []
    for raw in dates:
        try:
            out.append({"date": raw, **classify(date.fromisoformat(raw))})
        except (ValueError, TypeError):
            return jsonify(error=f"noto'g'ri sana: {raw}"), 400
    return jsonify(out)


@app.route("/health")
def health():
    return {"status": "ok"}


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5001)))
