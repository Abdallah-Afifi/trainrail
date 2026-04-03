#!/usr/bin/env python3
"""Generate KPI snapshots for Phase 2 compliance tracking.

Usage:
    # Create baseline (must be done before measurement phase)
    python scripts/weekly_kpi_snapshot.py --phase baseline --window-days 7
    
    # Create measurement snapshot after collecting data
    python scripts/weekly_kpi_snapshot.py --phase measurement --window-days 7
"""
import argparse
import sys
import os

# Add parent dir to path for imports
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'apps', 'api'))

from sqlmodel import Session, create_engine
from trainrail_api.services.metrics_scheduler import MetricsScheduler
from trainrail_api.models import MetricsSnapshot, WindowType
from datetime import datetime


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate Phase 2 KPI snapshots"
    )
    parser.add_argument(
        "--phase",
        choices=["baseline", "measurement"],
        default="measurement",
        help="Whether to create baseline or measurement snapshot",
    )
    parser.add_argument(
        "--window-days",
        type=int,
        default=7,
        help="Size of measurement window in days (1-90)",
    )
    parser.add_argument(
        "--db-url",
        default=os.getenv("DATABASE_URL", "sqlite:///./trainrail.db"),
        help="Database URL",
    )
    
    args = parser.parse_args()
    
    if not (1 <= args.window_days <= 90):
        print("Error: window-days must be between 1 and 90", file=sys.stderr)
        return 1
    
    try:
        engine = create_engine(args.db_url, echo=False)
        with Session(engine) as session:
            scheduler = MetricsScheduler(session)
            
            if args.phase == "baseline":
                print(f"Creating BASELINE snapshot ({args.window_days} day window)...")
                snapshot = scheduler.create_baseline_snapshot(args.window_days)
                print(f"✓ Baseline created: ID={snapshot.id}")
            else:
                print(f"Creating MEASUREMENT snapshot ({args.window_days} day window)...")
                snapshot = scheduler.collect_weekly_snapshot() if args.window_days == 7 else \
                           scheduler.create_snapshot(
                               datetime.utcnow() - __import__('datetime').timedelta(days=args.window_days),
                               datetime.utcnow(),
                               WindowType.MEASUREMENT,
                           )
                print(f"✓ Measurement snapshot created: ID={snapshot.id}")
            
            # Print summary
            print("\n=== Phase 2 KPI Snapshot Summary ===")
            print(f"Window Type: {snapshot.window_type.value}")
            print(f"Period: {snapshot.window_start} → {snapshot.window_end}")
            print()
            
            print("Milestone 1 (DatasetOps):")
            print(f"  Total runs: {snapshot.m1_total_runs}")
            print(f"  Dataset-linked: {snapshot.m1_dataset_linked_runs}/{snapshot.m1_total_runs} ({snapshot.m1_dataset_linked_pct*100:.1f}%)")
            print()
            
            print("Milestone 2 (Environment Layer):")
            print(f"  Total runs: {snapshot.m2_total_runs}")
            print(f"  Validated environment: {snapshot.m2_validated_environment_runs}/{snapshot.m2_total_runs} ({snapshot.m2_validated_environment_pct*100:.1f}%)")
            print()
            
            print("Milestone 3 (Training Templates):")
            print(f"  Total runs: {snapshot.m3_total_runs}")
            print(f"  Template types: {snapshot.m3_template_count}")
            print()
            
            print("Overall Metrics:")
            print(f"  Success rate: {snapshot.overall_success_rate*100:.1f}%")
            print(f"  Template breakdown: {snapshot.template_breakdown}")
            print(f"  Top failure class: {snapshot.top_failure_class or 'N/A'}")
            print()
            
            # Show thresholds for measurement snapshots
            if args.phase == "measurement":
                print("Success Metric Status:")
                print(f"  M1 Dataset linked (target ≥95%): {snapshot.m1_dataset_linked_pct*100:.1f}% {'✓' if snapshot.m1_dataset_linked_pct >= 0.95 else '✗'}")
                print(f"  M2 Environment adoption (target ≥80%): {snapshot.m2_validated_environment_pct*100:.1f}% {'✓' if snapshot.m2_validated_environment_pct >= 0.80 else '✗'}")
                print(f"  Overall success rate: {snapshot.overall_success_rate*100:.1f}%")
            
            return 0
    
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
