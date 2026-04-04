#!/usr/bin/env python3
"""
Seed test data for integration testing
Creates connected runs with linked datasets, environments, and templates
"""
import json
import sqlite3
from datetime import datetime, timezone
from uuid import uuid4

db_path = "trainrail.db"

def uuid_short(prefix):
    """Generate short UUID with prefix"""
    return f"{prefix}_{uuid4().hex[:12]}"

def seed_data():
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    print("🌱 Seeding test data...\n")
    
    try:
        ts = datetime.now(timezone.utc).isoformat()
        
        # 1. Create test datasets
        print("1️⃣  Creating test datasets...")
        dataset_ids = []
        for i in range(3):
            dataset_id = uuid_short("ds")
            dataset_ids.append(dataset_id)
            cursor.execute("""
                INSERT OR IGNORE INTO dataset 
                (id, name, description, created_at)
                VALUES (?, ?, ?, ?)
            """, (dataset_id, f"test_dataset_{i}", f"Test dataset {i}", ts))
            
            # Create versions for each dataset
            version_id = uuid_short("dsv")
            schema = {
                "columns": [
                    {"name": "id", "type": "int", "nullable": False},
                    {"name": "text", "type": "string", "nullable": False},
                    {"name": "label", "type": "int", "nullable": True}
                ]
            }
            cursor.execute("""
                INSERT OR IGNORE INTO dataset_version
                (id, dataset_id, source_uri, schema_json, row_count, content_hash, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                version_id,
                dataset_id,
                f"s3://test-bucket/dataset_{i}/v1",
                json.dumps(schema),
                1000 + (i * 100),
                f"hash_{i}",
                ts
            ))
        
        print(f"   ✓ Created {len(dataset_ids)} datasets with versions")
        
        # 2. Create test environment profiles
        print("\n2️⃣  Creating test environment profiles...")
        env_profile_ids = []
        for i in range(3):
            profile_id = uuid_short("ep")
            env_profile_ids.append(profile_id)
            cursor.execute("""
                INSERT OR IGNORE INTO environmentprofile
                (id, name, description, created_at, promotion_state, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (profile_id, f"test_env_{i}", f"Test environment {i}", ts, "approved", ts))
            
            # Create version for each profile
            version_id = uuid_short("epv")
            toolchain = {
                "installed_packages": [
                    {"name": "torch", "version": "2.0.0"},
                    {"name": "transformers", "version": "4.30.0"}
                ],
                "environment_variables": {"CUDA_VISIBLE_DEVICES": "0"}
            }
            cursor.execute("""
                INSERT OR IGNORE INTO environmentprofileversion
                (id, profile_id, version_label, framework, cuda_version, python_version, 
                 toolchain_json, content_hash, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                version_id,
                profile_id,
                f"v1.{i}",
                "pytorch",
                "12.1",
                "3.11",
                json.dumps(toolchain),
                f"epv_hash_{i}",
                ts
            ))
        
        print(f"   ✓ Created {len(env_profile_ids)} environment profiles with versions")
        
        # 3. Create test training templates
        print("\n3️⃣  Creating test training templates...")
        template_ids = []
        template_types = ["sft", "dpo", "preference_optimization"]
        trainer_by_template = {
            "sft": "qlora-sft",
            "dpo": "dpo",
            "preference_optimization": "preference-optimization",
        }
        for i, tmpl_type in enumerate(template_types):
            template_id = uuid_short("tmpl")
            template_ids.append(template_id)
            
            spec = {
                "required_config_keys": ["learning_rate", "epochs"],
                "default_config": {
                    "epochs": 3,
                    "batch_size": 32,
                    "learning_rate": 2e-5
                },
                "compatible_executors": ["local", "container", "distributed"]
            }
            if tmpl_type == "dpo":
                spec["required_config_keys"] = ["learning_rate", "epochs", "beta", "reference_model"]
                spec["default_config"]["beta"] = 0.1
                spec["default_config"]["reference_model"] = "meta-llama/Llama-3-8B"
            elif tmpl_type == "preference_optimization":
                spec["required_config_keys"] = ["learning_rate", "epochs", "preference_weight"]
                spec["default_config"]["preference_weight"] = 0.5
            
            cursor.execute("""
                INSERT OR IGNORE INTO trainingtemplate
                (id, name, template_type, promotion_state, spec_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                template_id,
                f"test_{tmpl_type}_template",
                tmpl_type,
                "approved",
                json.dumps(spec),
                ts,
                ts
            ))
        
        print(f"   ✓ Created {len(template_ids)} training templates")
        
        # 4. Create test runs with linked data
        print("\n4️⃣  Creating test runs with linked data...")
        for run_idx in range(3):
            run_id = uuid_short("run")
            
            config = {
                "epochs": 3,
                "batch_size": 16,
                "learning_rate": 1e-5,
                "warmup_steps": 100
            }
            
            cursor.execute("""
                INSERT OR IGNORE INTO run
                (id, model_name, dataset_uri, compute_target, trainer, config_json, 
                 status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                run_id,
                f"test_model_{run_idx}",
                f"s3://test-bucket/dataset_{run_idx}",
                "local",
                trainer_by_template[template_types[run_idx % len(template_types)]],
                json.dumps(config),
                "succeeded" if run_idx < 2 else "running",
                ts
            ))
            
            # Link to dataset
            cursor.execute("""
                INSERT OR IGNORE INTO rundatasetlink
                (run_id, dataset_version_id, created_at)
                SELECT ?, id, ?
                FROM dataset_version
                LIMIT 1 OFFSET ?
            """, (run_id, ts, run_idx % 3))
            
            # Link to environment
            cursor.execute("""
                INSERT OR IGNORE INTO runenvironmentlink
                (run_id, environment_profile_version_id, created_at)
                SELECT ?, id, ?
                FROM environmentprofileversion
                LIMIT 1 OFFSET ?
            """, (run_id, ts, run_idx % 3))
            
            # Link to template
            cursor.execute("""
                INSERT OR IGNORE INTO runtemplatelink
                (run_id, training_template_id, created_at)
                SELECT ?, id, ?
                FROM trainingtemplate
                LIMIT 1 OFFSET ?
            """, (run_id, ts, run_idx % 3))
            
            # Add run events
            if run_idx < 2:
                for event_idx in range(3):
                    cursor.execute("""
                        INSERT INTO runevent
                        (id, run_id, event_type, status, message, metadata_json, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                    """, (
                        uuid_short("event"),
                        run_id,
                        ["provisioning", "running", "completed"][event_idx],
                        ["pending", "in_progress", "success"][event_idx],
                        f"Run {run_idx} event {event_idx}",
                        json.dumps({"step": event_idx, "epoch": event_idx}),
                        ts
                    ))
        
        print(f"   ✓ Created 3 test runs with linked datasets, environments, templates, and events")
        
        # 5. Add some artifacts
        print("\n5️⃣  Adding test artifacts...")
        # Get first successful run
        cursor.execute("SELECT id FROM run WHERE status = 'succeeded' LIMIT 1")
        run_result = cursor.fetchone()
        if run_result:
            run_id = run_result[0]
            for artifact_type in ["model", "metrics", "logs"]:
                cursor.execute("""
                    INSERT INTO artifact
                    (id, run_id, kind, uri, metadata_json, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (
                    uuid_short("artifact"),
                    run_id,
                    artifact_type,
                    f"s3://test-bucket/{run_id}/outputs/{artifact_type}",
                    json.dumps({"type": artifact_type, "version": "1.0"}),
                    ts
                ))
        
        print(f"   ✓ Created test artifacts")
        
        conn.commit()
        
        print("\n" + "=" * 80)
        print("✅ TEST DATA SEEDED SUCCESSFULLY")
        print("=" * 80)
        
        # Summary
        cursor.execute("SELECT COUNT(*) FROM dataset")
        print(f"\n📊 Test Data Summary:")
        print(f"   • Datasets: {cursor.fetchone()[0]}")
        
        cursor.execute("SELECT COUNT(*) FROM dataset_version")
        print(f"   • Dataset Versions: {cursor.fetchone()[0]}")
        
        cursor.execute("SELECT COUNT(*) FROM environmentprofile")
        print(f"   • Environment Profiles: {cursor.fetchone()[0]}")
        
        cursor.execute("SELECT COUNT(*) FROM trainingtemplate")
        print(f"   • Training Templates: {cursor.fetchone()[0]}")
        
        cursor.execute("SELECT COUNT(*) FROM run")
        print(f"   • Runs: {cursor.fetchone()[0]}")
        
        cursor.execute("SELECT COUNT(*) FROM runevent")
        print(f"   • Run Events: {cursor.fetchone()[0]}")
        
        cursor.execute("SELECT COUNT(*) FROM artifact")
        print(f"   • Artifacts: {cursor.fetchone()[0]}")
        
        print("\n✨ All test data seeded and ready for integration testing!")
        
    except sqlite3.IntegrityError as e:
        print(f"\n⚠️  Some records already exist (idempotent): {e}")
        conn.commit()
    except Exception as e:
        print(f"\n❌ Error seeding data: {e}")
        import traceback
        traceback.print_exc()
        conn.rollback()
        return False
    finally:
        conn.close()
    
    return True

if __name__ == "__main__":
    success = seed_data()
    exit(0 if success else 1)
