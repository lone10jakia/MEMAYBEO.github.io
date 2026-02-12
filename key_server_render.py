"""
Key Server (Flask) - Render-ready
- Admin login bằng cookie (/login)
- Tạo key có thời gian (/admin)
- API validate cho app: GET /validate/<key>?fp=<device_fp>

ENV (Render -> Environment):
  ADMIN_PASSWORD = mật khẩu admin (bắt buộc đổi)
  FLASK_SECRET   = chuỗi bất kỳ (khuyến nghị đổi)
  KEY_DB         = đường dẫn sqlite (mặc định: keys.sqlite3)  # Render free: ephemeral
"""

import os
import time
import sqlite3
import secrets
from flask import Flask, request, jsonify, render_template_string, redirect, url_for, session, abort

APP = Flask(__name__)
APP.secret_key = os.environ.get("FLASK_SECRET", secrets.token_hex(16))

DB_PATH = os.environ.get("KEY_DB", "keys.sqlite3")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "doi_mat_khau_nay")  # đổi bắt buộc!

SCHEMA = """
CREATE TABLE IF NOT EXISTS keys (
  k TEXT PRIMARY KEY,
  duration_seconds INTEGER NOT NULL,
  max_uses INTEGER NOT NULL,
  current_uses INTEGER NOT NULL DEFAULT 0,

  bind_device INTEGER NOT NULL DEFAULT 1,
  device_fp TEXT,

  first_used INTEGER NOT NULL DEFAULT 0,
  expires_at INTEGER NOT NULL DEFAULT 0,

  created_at INTEGER NOT NULL
);
"""

def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    con = db()
    con.executescript(SCHEMA)
    con.commit()
    con.close()

def now() -> int:
    return int(time.time())

def gen_key(prefix="HK", nbytes=9):
    token = secrets.token_hex(nbytes).upper()
    return f"{prefix}-{token}"

def require_admin():
    if session.get("is_admin") is True:
        return
    abort(401)

LOGIN_HTML = """
<!doctype html>
<html>
<head>
  <meta charset="utf-8"/>
  <title>Admin Login</title>
  <style>
    body{font-family:Arial;max-width:520px;margin:40px auto;padding:0 12px}
    input{padding:10px;width:100%;margin:8px 0}
    button{padding:10px 14px;width:100%}
    .box{border:1px solid #ddd;border-radius:12px;padding:14px}
    .err{color:#c00}
  </style>
</head>
<body>
  <h2>Đăng nhập Admin</h2>
  <div class="box">
    {% if err %}<p class="err"><b>{{ err }}</b></p>{% endif %}
    <form method="post" action="/login">
      <input type="password" name="pw" placeholder="Admin password" required>
      <button type="submit">Đăng nhập</button>
    </form>
  </div>
</body>
</html>
"""

ADMIN_HTML = """
<!doctype html>
<html>
<head>
  <meta charset="utf-8"/>
  <title>Key Admin</title>
  <style>
    body{font-family:Arial;max-width:900px;margin:20px auto;padding:0 12px}
    input,select{padding:8px;margin:6px 0;width:100%}
    button{padding:10px 14px}
    .row{display:grid;grid-template-columns:1fr 1fr;gap:12px}
    .box{border:1px solid #ddd;border-radius:12px;padding:14px}
    code{background:#f4f4f4;padding:2px 6px;border-radius:6px}
    .top{display:flex;justify-content:space-between;align-items:center;gap:12px}
    a{color:#06c;text-decoration:none}
  </style>
</head>
<body>
  <div class="top">
    <h2>Key Admin</h2>
    <div><a href="/logout">Logout</a></div>
  </div>

  <div class="box">
    <form method="post" action="/admin/create">
      <div class="row">
        <div>
          <label>Thời hạn (phút)</label>
          <input type="number" name="minutes" value="60" min="1" required>
        </div>
        <div>
          <label>Max uses</label>
          <input type="number" name="max_uses" value="1" min="1" required>
        </div>
      </div>
      <label>Bind thiết bị ngay lần đầu?</label>
      <select name="bind_device">
        <option value="1" selected>Yes (khuyến nghị)</option>
        <option value="0">No</option>
      </select>
      <button type="submit">Tạo key</button>
    </form>
  </div>

  {% if created_key %}
  <p><b>Key mới:</b> <code>{{ created_key }}</code></p>
  {% endif %}

  <h3>Danh sách key (20 key mới nhất)</h3>
  <div class="box">
    <table width="100%" cellpadding="6" cellspacing="0" border="0">
      <tr>
        <th align="left">Key</th><th>Duration</th><th>Uses</th><th>Bind</th><th>Expires</th><th>Device</th>
      </tr>
      {% for r in rows %}
      <tr style="border-top:1px solid #eee">
        <td><code>{{ r["k"] }}</code></td>
        <td align="center">{{ r["duration_seconds"]//60 }}m</td>
        <td align="center">{{ r["current_uses"] }}/{{ r["max_uses"] }}</td>
        <td align="center">{{ "Y" if r["bind_device"] else "N" }}</td>
        <td align="center">{{ r["expires_at"] }}</td>
        <td align="center">{{ r["device_fp"] or "" }}</td>
      </tr>
      {% endfor %}
    </table>
  </div>
</body>
</html>
"""

@APP.before_request
def _db_bootstrap():
    init_db()

@APP.get("/login")
def login_get():
    return render_template_string(LOGIN_HTML, err=None)

@APP.post("/login")
def login_post():
    pw = request.form.get("pw", "")
    if pw != ADMIN_PASSWORD:
        return render_template_string(LOGIN_HTML, err="Sai mật khẩu!"), 401
    session["is_admin"] = True
    return redirect(url_for("admin_home"))

@APP.get("/logout")
def logout():
    session.clear()
    return redirect(url_for("login_get"))

@APP.get("/admin")
def admin_home():
    require_admin()
    con = db()
    rows = con.execute("SELECT * FROM keys ORDER BY created_at DESC LIMIT 20").fetchall()
    con.close()
    return render_template_string(ADMIN_HTML, rows=rows, created_key=None)

@APP.post("/admin/create")
def admin_create():
    require_admin()
    minutes = int(request.form.get("minutes", "60"))
    max_uses = int(request.form.get("max_uses", "1"))
    bind_device = int(request.form.get("bind_device", "1"))
    k = gen_key()
    con = db()
    con.execute(
        "INSERT INTO keys(k, duration_seconds, max_uses, bind_device, created_at) VALUES(?,?,?,?,?)",
        (k, minutes*60, max_uses, bind_device, now())
    )
    con.commit()
    rows = con.execute("SELECT * FROM keys ORDER BY created_at DESC LIMIT 20").fetchall()
    con.close()
    return render_template_string(ADMIN_HTML, rows=rows, created_key=k)

@APP.get("/validate/<key>")
def validate(key):
    fp = (request.args.get("fp") or "").strip()
    if not fp:
        return jsonify(ok=False, message="Missing fp"), 400

    con = db()
    row = con.execute("SELECT * FROM keys WHERE k=?", (key,)).fetchone()
    if not row:
        con.close()
        return jsonify(ok=False, message="Key khong ton tai!"), 404

    first_used = int(row["first_used"])
    expires_at = int(row["expires_at"])
    duration = int(row["duration_seconds"])
    max_uses = int(row["max_uses"])
    current_uses = int(row["current_uses"])
    bind_device = int(row["bind_device"])
    device_fp = row["device_fp"]

    if first_used == 0:
        if current_uses >= max_uses:
            con.close()
            return jsonify(ok=False, message="Key da het luot dung!"), 403

        first_used = now()
        expires_at = first_used + duration
        current_uses = current_uses + 1

        if bind_device:
            device_fp = fp

        con.execute(
            "UPDATE keys SET first_used=?, expires_at=?, current_uses=?, device_fp=? WHERE k=?",
            (first_used, expires_at, current_uses, device_fp, key)
        )
        con.commit()

    if bind_device and device_fp and device_fp != fp:
        con.close()
        return jsonify(ok=False, message="Key da dung tren thiet bi khac!"), 403

    if expires_at > 0 and now() > expires_at:
        con.close()
        return jsonify(ok=False, message="Key da het han!"), 403

    con.close()
    return jsonify(ok=True, expires=expires_at, first_used=first_used, message="OK")

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8080"))
    APP.run(host="0.0.0.0", port=port)
