#!/usr/bin/env python3
"""
Database to Code Review: Cross-reference DB schema against Python model definitions
"""
import sqlite3
import ast
import os
from pathlib import Path
from typing import Dict, List, Tuple

db_path = "trainrail.db"
repo_root = Path(__file__).resolve().parent
models_dir = repo_root / "apps" / "api" / "trainrail_api" / "models"

# Map DB table names to Python model files
table_to_model = {
    "artifact": "artifact.py",
    "dataset": "dataset.py",
    "datasetqualityreport": "dataset_quality_report.py",
    "dataset_version": "dataset_version.py",
    "environmentpreset": "environment_preset.py",
    "environmentprofile": "environment_profile.py",
    "environmentprofileversion": "environment_profile_version.py",
    "environmentvalidationrecord": "environment_validation_record.py",
    "run": "run.py",
    "rundatasetlink": "run_dataset_link.py",
    "runenvironmentlink": "run_environment_link.py",
    "runevent": "run_event.py",
    "runtemplatelink": "run_template_link.py",
    "trainingtemplate": "training_template.py",
}

def get_db_schema():
    """Extract schema from database"""
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name;")
    tables = [t[0] for t in cursor.fetchall()]
    
    schema = {}
    for table_name in tables:
        cursor.execute(f"PRAGMA table_info({table_name});")
        columns = cursor.fetchall()
        schema[table_name] = {col[1]: col[2] for col in columns}  # name -> type
    
    conn.close()
    return schema

def extract_model_fields(model_file):
    """Extract field definitions from Python model file"""
    if not model_file.exists():
        return None, f"File not found: {model_file}"
    
    try:
        with open(model_file, 'r') as f:
            content = f.read()
        
        tree = ast.parse(content)
        
        # Find the main class definition
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                # Look for Field annotations
                fields = {}
                for item in node.body:
                    if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                        field_name = item.target.id
                        # Try to extract type hint
                        if isinstance(item.annotation, ast.Name):
                            field_type = item.annotation.id
                        elif isinstance(item.annotation, ast.Subscript):
                            field_type = ast.unparse(item.annotation)
                        else:
                            field_type = ast.unparse(item.annotation)
                        fields[field_name] = field_type
                
                if fields:
                    return fields, None
        
        return None, "No class with fields found"
    except Exception as e:
        return None, f"Parse error: {str(e)}"

def compare_schema_to_model(table_name, db_schema, model_file):
    """Compare database table schema to Python model"""
    db_cols = db_schema.get(table_name, {})
    model_fields, error = extract_model_fields(model_file)
    
    if error:
        return {
            "table": table_name,
            "status": "ERROR",
            "details": error,
            "db_columns": list(db_cols.keys()),
            "model_fields": None
        }
    
    if not model_fields:
        return {
            "table": table_name,
            "status": "NO_FIELDS_FOUND",
            "db_columns": list(db_cols.keys()),
            "model_fields": None
        }
    
    # Compare
    missing_in_model = set(db_cols.keys()) - set(model_fields.keys())
    missing_in_db = set(model_fields.keys()) - set(db_cols.keys())
    
    status = "✅ OK"
    if missing_in_model or missing_in_db:
        status = "⚠️ MISMATCH"
    
    return {
        "table": table_name,
        "model_file": str(model_file),
        "status": status,
        "db_columns": db_cols,
        "model_fields": model_fields,
        "missing_in_model": list(missing_in_model),
        "missing_in_db": list(missing_in_db),
    }

# Main execution
print("\n" + "=" * 100)
print("DATABASE TO CODE ALIGNMENT REVIEW")
print("=" * 100)

db_schema = get_db_schema()
all_results = []

for table_name, model_file_name in sorted(table_to_model.items()):
    model_file = models_dir / model_file_name
    result = compare_schema_to_model(table_name, db_schema, model_file)
    all_results.append(result)
    
    print(f"\n{result['status']} {result['table'].upper()}")
    print(f"   Model: {result['model_file']}")
    
    if result['status'] == "ERROR":
        print(f"   Error: {result['details']}")
        print(f"   DB Columns: {result['db_columns']}")
    elif result['status'] == "NO_FIELDS_FOUND":
        print(f"   ⚠️ Could not extract fields from model")
        print(f"   DB Columns: {result['db_columns']}")
    else:
        if result['missing_in_model']:
            print(f"   ❌ Missing in MODEL: {result['missing_in_model']}")
        if result['missing_in_db']:
            print(f"   ❌ Missing in DB: {result['missing_in_db']}")
        if not result['missing_in_model'] and not result['missing_in_db']:
            print(f"   ✓ All columns aligned ({len(result['db_columns'])} fields)")

# Summary
print("\n\n" + "=" * 100)
print("SUMMARY")
print("=" * 100)

ok_count = sum(1 for r in all_results if r['status'] == '✅ OK')
mismatch_count = sum(1 for r in all_results if r['status'] == '⚠️ MISMATCH')
error_count = sum(1 for r in all_results if r['status'].startswith(('ERROR', 'NO_FIELDS')))

print(f"\n✅ Aligned: {ok_count}")
print(f"⚠️  Mismatches: {mismatch_count}")
print(f"❌ Errors: {error_count}")
print(f"📊 Total tables: {len(all_results)}")

# Detailed mismatch report
if mismatch_count > 0:
    print("\n" + "─" * 100)
    print("DETAILED MISMATCH REPORT")
    print("─" * 100)
    
    for result in all_results:
        if result['status'] == '⚠️ MISMATCH':
            print(f"\n📋 {result['table'].upper()}")
            if result['missing_in_model']:
                print(f"   DB columns not in model: {result['missing_in_model']}")
            if result['missing_in_db']:
                print(f"   Model fields not in DB: {result['missing_in_db']}")

print("\n")
