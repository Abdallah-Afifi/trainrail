#!/usr/bin/env python3
import sqlite3

db_path = "trainrail.db"
conn = sqlite3.connect(db_path)
cursor = conn.cursor()

tables = ['environmentpreset', 'environmentprofile', 'trainingtemplate']

for table in tables:
    cursor.execute(f"PRAGMA table_info({table});")
    columns = cursor.fetchall()
    col_names = [col[1] for col in columns]
    print(f"\n{table.upper()}: {len(col_names)} columns")
    for col in columns:
        pk = "[PK]" if col[5] else ""
        nn = "[NN]" if col[3] else ""
        print(f"  • {col[1]:<30} {col[2]:<12} {pk} {nn}")

conn.close()
