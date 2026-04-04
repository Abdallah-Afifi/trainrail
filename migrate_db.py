#!/usr/bin/env python3
"""
Database Schema Migration: Add missing columns to fix schema drift
Migrates:
  - environmentpreset: add min_cpu_count, recommended_cpu_count
  - environmentprofile: add promotion_state, updated_at
  - trainingtemplate: add promotion_state, updated_at
"""
import sqlite3
from datetime import datetime, timezone

db_path = "trainrail.db"

def run_migration():
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    print("🔧 Starting database migration...\n")
    
    try:
        # Migration 1: environmentpreset
        print("1️⃣  Migrating environmentpreset table...")
        cursor.execute("""
            ALTER TABLE environmentpreset 
            ADD COLUMN min_cpu_count INTEGER DEFAULT 2
        """)
        print("   ✓ Added min_cpu_count")
        
        cursor.execute("""
            ALTER TABLE environmentpreset 
            ADD COLUMN recommended_cpu_count INTEGER DEFAULT 4
        """)
        print("   ✓ Added recommended_cpu_count")
        
        # Migration 2: environmentprofile
        print("\n2️⃣  Migrating environmentprofile table...")
        cursor.execute("""
            ALTER TABLE environmentprofile 
            ADD COLUMN promotion_state VARCHAR DEFAULT 'draft'
        """)
        print("   ✓ Added promotion_state")
        
        ts = datetime.now(timezone.utc).isoformat()
        cursor.execute(f"""
            ALTER TABLE environmentprofile 
            ADD COLUMN updated_at DATETIME DEFAULT '{ts}'
        """)
        print("   ✓ Added updated_at")
        
        # Update existing records to 'approved' status
        cursor.execute("""
            UPDATE environmentprofile 
            SET promotion_state = 'approved' 
            WHERE promotion_state = 'draft' OR promotion_state IS NULL
        """)
        updated_count = cursor.rowcount
        print(f"   ✓ Updated {updated_count} existing records to 'approved'")
        
        # Migration 3: trainingtemplate
        print("\n3️⃣  Migrating trainingtemplate table...")
        cursor.execute("""
            ALTER TABLE trainingtemplate 
            ADD COLUMN promotion_state VARCHAR DEFAULT 'draft'
        """)
        print("   ✓ Added promotion_state")
        
        cursor.execute(f"""
            ALTER TABLE trainingtemplate 
            ADD COLUMN updated_at DATETIME DEFAULT '{ts}'
        """)
        print("   ✓ Added updated_at")
        
        # Commit all changes
        conn.commit()
        
        print("\n" + "=" * 80)
        print("✅ MIGRATION SUCCESSFUL")
        print("=" * 80)
        
        # Verify the migration
        print("\n🔍 Verifying migrated schema...\n")
        
        for table_name in ['environmentpreset', 'environmentprofile', 'trainingtemplate']:
            cursor.execute(f"PRAGMA table_info({table_name});")
            columns = cursor.fetchall()
            col_names = [col[1] for col in columns]
            print(f"📋 {table_name}: {len(col_names)} columns")
            print(f"   Columns: {', '.join(col_names)}")
        
        print("\n✨ Schema migration completed successfully!")
        
    except sqlite3.OperationalError as e:
        if "duplicate column name" in str(e):
            print(f"\n⚠️  Column already exists (safe): {e}")
            print("   This is OK - migration is idempotent")
            conn.commit()
        else:
            print(f"\n❌ Migration failed: {e}")
            conn.rollback()
            return False
    except Exception as e:
        print(f"\n❌ Unexpected error: {e}")
        conn.rollback()
        return False
    finally:
        conn.close()
    
    return True

if __name__ == "__main__":
    success = run_migration()
    exit(0 if success else 1)
