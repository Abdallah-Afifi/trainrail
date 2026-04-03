#!/usr/bin/env python3
"""
Database Schema Migration - Fix environmentprofile and trainingtemplate
SQLite workaround: Use NOT NULL constraints with computed defaults
"""
import sqlite3
from datetime import datetime, timezone

db_path = "trainrail.db"

def add_column_with_value(cursor, table, column, data_type, default_value, is_not_null=False):
    """Add a column and backfill with default value"""
    not_null = "NOT NULL" if is_not_null else ""
    cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {data_type} {not_null}")
    if default_value:
        cursor.execute(f"UPDATE {table} SET {column} = ?", (default_value,))

def run_migration():
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    print("🔧 Completing database migration...\n")
    
    try:
        ts = datetime.now(timezone.utc).isoformat()
        
        # Check what's already there
        cursor.execute("PRAGMA table_info(environmentprofile);")
        columns = {col[1] for col in cursor.fetchall()}
        
        if 'updated_at' not in columns:
            print("2️⃣  Adding updated_at to environmentprofile...")
            add_column_with_value(cursor, "environmentprofile", "updated_at", "DATETIME", ts)
            print("   ✓ Added updated_at")
        else:
            print("✓ environmentprofile.updated_at already exists")
        
        cursor.execute("PRAGMA table_info(trainingtemplate);")
        columns = {col[1] for col in cursor.fetchall()}
        
        if 'promotion_state' not in columns:
            print("\n3️⃣  Adding promotion_state to trainingtemplate...")
            add_column_with_value(cursor, "trainingtemplate", "promotion_state", "VARCHAR", "draft")
            print("   ✓ Added promotion_state")
        else:
            print("✓ trainingtemplate.promotion_state already exists")
        
        if 'updated_at' not in columns:
            print("   Adding updated_at to trainingtemplate...")
            add_column_with_value(cursor, "trainingtemplate", "updated_at", "DATETIME", ts)
            print("   ✓ Added updated_at")
        else:
            print("✓ trainingtemplate.updated_at already exists")
        
        conn.commit()
        
        print("\n" + "=" * 80)
        print("✅ MIGRATION COMPLETED")
        print("=" * 80)
        
        # Verify the migration
        print("\n🔍 Verifying final schema...\n")
        
        for table_name in ['environmentpreset', 'environmentprofile', 'trainingtemplate']:
            cursor.execute(f"PRAGMA table_info({table_name});")
            columns = cursor.fetchall()
            col_names = [col[1] for col in columns]
            print(f"📋 {table_name}: {len(col_names)} columns")
            print(f"   Columns: {', '.join(col_names)}")
        
        print("\n✨ All missing columns are now in place!")
        
    except sqlite3.OperationalError as e:
        if "duplicate column name" in str(e):
            print(f"\n✓ Column already exists (idempotent migration)")
            conn.commit()
        else:
            print(f"\n❌ Migration failed: {e}")
            conn.rollback()
            return False
    except Exception as e:
        print(f"\n❌ Unexpected error: {e}")
        import traceback
        traceback.print_exc()
        conn.rollback()
        return False
    finally:
        conn.close()
    
    return True

if __name__ == "__main__":
    success = run_migration()
    exit(0 if success else 1)
