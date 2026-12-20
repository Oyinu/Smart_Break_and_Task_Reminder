import sqlite3
import os

import paths

DB_PATH = paths.DB_PATH

conn = sqlite3.connect(DB_PATH)
cur = conn.cursor()
cur.execute('SELECT * FROM activity_log ORDER BY id DESC LIMIT 10')
for row in cur.fetchall():
    print(row)
conn.close()