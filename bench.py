"""Monolit (ichki modul) va mikroservis variantining javob vaqti va xotira sarfi."""
import os, subprocess, sys, time, statistics, tempfile, requests, sqlite3, random
from datetime import date, timedelta

PY = sys.executable
N_MED, N_REQ = 50, 100
tmp = tempfile.mkdtemp()


def rss_mb(pid):
    for line in open(f"/proc/{pid}/status"):
        if line.startswith("VmRSS"):
            return int(line.split()[1]) / 1024


def start(cmd, port, env):
    p = subprocess.Popen(cmd, env={**os.environ, **env}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(50):
        try:
            requests.get(f"http://127.0.0.1:{port}/health", timeout=0.5); return p
        except requests.RequestException:
            time.sleep(0.2)
    raise SystemExit("server ishga tushmadi")


def run(label, url_env, port, extra=None):
    db = os.path.join(tmp, label + ".db")
    env = {"DATABASE": db, "PORT": str(port), "EXPIRY_SERVICE_URL": url_env}
    mon = start([PY, "monolith/app.py"], port, env)
    con = sqlite3.connect(db)
    for i in range(N_MED):
        con.execute("INSERT INTO medicines(name,category_id,price,quantity,expiry_date) VALUES (?,?,?,?,?)",
                    (f"D{i}", 1, 1000, 10, (date.today() + timedelta(days=random.randint(-20, 300))).isoformat()))
    con.commit(); con.close()
    times = []
    for _ in range(N_REQ):
        t = time.perf_counter(); requests.get(f"http://127.0.0.1:{port}/alerts"); times.append((time.perf_counter() - t) * 1000)
    mem = rss_mb(mon.pid) + (rss_mb(extra.pid) if extra else 0)
    mon.terminate()
    return statistics.mean(times), statistics.median(times), max(times), mem


a = run("mono", "", 5100)
svc = start([PY, "expiry_service/app.py"], 5101, {"PORT": "5101"})
b = run("micro", "http://127.0.0.1:5101", 5102, svc)
svc.terminate()
print(f"{N_MED} ta dori, /alerts sahifasiga {N_REQ} ta so'rov")
print("variant;o'rtacha_ms;median_ms;maks_ms;xotira_MB")
print("monolit;%.1f;%.1f;%.1f;%.1f" % a)
print("mikroservis;%.1f;%.1f;%.1f;%.1f" % b)
