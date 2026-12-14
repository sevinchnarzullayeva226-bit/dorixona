"""Demo ma'lumotlar: python seed.py [soni]"""
import os, sys, random, sqlite3
from datetime import date, timedelta
db = sqlite3.connect(os.environ.get("DATABASE", "monolith/pharmacy.db"))
n = int(sys.argv[1]) if len(sys.argv) > 1 else 10
for i in range(n):
    db.execute("INSERT INTO medicines(name,category_id,price,quantity,expiry_date) VALUES (?,?,?,?,?)",
               (f"Dori-{i+1}", random.randint(1, 3), random.randint(2, 90) * 1000,
                random.randint(5, 200), (date.today() + timedelta(days=random.randint(-20, 400))).isoformat()))
db.commit(); print(n, "ta dori qo'shildi")
