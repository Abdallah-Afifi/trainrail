#!/usr/bin/env python3
import sqlite3
import os

db_path = "trainrail.db"

if not os.path.exists(db_path):
    print(f"❌ Database not found at {db_path}")
    exit(1)

conn = sqlite3.connect(db_path)
cursor = conn.cursor()

# Get all tables
cursor.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name;")
tables = [t[0] for t in cursor.fetchall()]

if not tables:
    print("⚠️  No tables found in database")
    conn.close()
    exit(0)

print("=" * 80)
print("DATABASE SCHEMA ANALYSIS")
print("=" * 80)
print(f"\n📊 Tables Found ({len(tables)}): {', '.join(tables)}\n")

schema_report = {}

for table_name in tables:
    # Get table schema
    cursor.execute(f"PRAGMA table_info({table_name});")
    columns = cursor.fetchall()
    
    # Get table constraints
    cursor.execute(f"PRAGMA foreign_key_list({table_name});")
    fks = cursor.fetchall()
    
    # Get row count
    cursor.execute(f"SELECT COUNT(*) FROM {table_name};")
    row_count = cursor.fetchone()[0]
    
    schema_report[table_name] = {
        "columns": columns,
        "foreign_keys": fks,
        "row_count": row_count
    }

# Print detailed schema
for table_name in sorted(schema_report.keys()):
    schema = schema_report[table_name]
    print(f"\n{'─' * 80}")
    print(f"📋 TABLE: {table_name} ({schema['row_count']} rows)")
    print(f"{'─' * 80}")
    
    print("\n   Columns:")
    for col in schema['columns']:
        cid, name, col_type, notnull, default, pk = col
        pk_marker = " [PRIMARY KEY]" if pk else ""
        nn_marker = " [NOT NULL]" if notnull else ""
        default_marker = f" = {default}" if default else ""
        print(f"      • {name:<25} {col_type:<12}{pk_marker}{nn_marker}{default_marker}")
    
    if schema['foreign_keys']:
        print(f"\n   Foreign Key Constraints:")
        for fk in schema['foreign_keys']:
            fk_id, seq, ref_table, from_col, to_col, on_delete, on_update, match = fk
            print(f"      • {from_col} → {ref_table}.{to_col}")

print(f"\n\n{'=' * 80}")
print("ANALYSIS COMPLETE")
print(f"{'=' * 80}\n")

conn.close()
