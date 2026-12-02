import sqlite3
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, 'data', 'app.db')

conn = sqlite3.connect(DB_PATH)
cur = conn.cursor()
cur.execute('SELECT * FROM activity_log ORDER BY id DESC LIMIT 10')
for row in cur.fetchall():
    print(row)
conn.close()