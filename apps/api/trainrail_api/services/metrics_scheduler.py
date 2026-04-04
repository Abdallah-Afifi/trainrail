"""Metrics collection and snapshot generation service."""
from datetime import datetime, timedelta
import json
from typing import Dict, Optional
from sqlmodel import Session, select, and_
import logging

from ..models import (
    MetricsSnapshot,
    WindowType,
    Run,
    RunStatus,
    RunDatasetLink,
    RunEnvironmentLink,
    RunTemplateLink,
    TrainingTemplate,
    RunEvent,
    EnvironmentValidationRecord,
)


logger = logging.getLogger(__name__)


class MetricsScheduler:
    """Calculates and stores periodic KPI snapshots for Phase 2 compliance."""
    
    def __init__(self, session: Session):
        self.session = session
    
    def collect_daily_snapshot(self) -> MetricsSnapshot:
        """Collect metrics for the most recent day."""
        end_time = datetime.utcnow()
        start_time = end_time - timedelta(days=1)
        
        return self.create_snapshot(start_time, end_time, WindowType.MEASUREMENT)
    
    def collect_weekly_snapshot(self) -> MetricsSnapshot:
        """Collect metrics for the most recent 7 days."""
        end_time = datetime.utcnow()
        start_time = end_time - timedelta(days=7)
        
        return self.create_snapshot(start_time, end_time, WindowType.MEASUREMENT)
    
    def create_baseline_snapshot(self, window_days: int = 7) -> MetricsSnapshot:
        """Create a baseline snapshot (must be called before measurement phase)."""
        end_time = datetime.utcnow()
        start_time = end_time - timedelta(days=window_days)
        
        return self.create_snapshot(start_time, end_time, WindowType.BASELINE)
    
    def create_snapshot(
        self,
        window_start: datetime,
        window_end: datetime,
        window_type: WindowType,
    ) -> MetricsSnapshot:
        """Core snapshot calculation logic."""
        
        # Get all runs in window
        runs_query = select(Run).where(
            and_(
                Run.created_at >= window_start,
                Run.created_at <= window_end,
            )
        )
        runs = self.session.exec(runs_query).all()
        
        logger.info(
            f"Creating {window_type.value} snapshot with {len(runs)} runs "
            f"from {window_start} to {window_end}"
        )
        
        if not runs:
            snapshot = MetricsSnapshot(
                window_type=window_type,
                window_start=window_start,
                window_end=window_end,
            )
            self.session.add(snapshot)
            self.session.commit()
            return snapshot
        
        # Calculate metrics by milestone
        m1_stats = self._calculate_m1_metrics(runs)
        m2_stats = self._calculate_m2_metrics(runs)
        m3_stats = self._calculate_m3_metrics(runs)
        vision_stats = self._calculate_vision_metrics(runs)
        
        # Overall metrics
        success_rate = (
            len([r for r in runs if r.status == RunStatus.SUCCEEDED.value]) / len(runs)
            if runs
            else 0.0
        )
        template_breakdown = self._calculate_template_breakdown(runs)
        failure_breakdown = self._calculate_failure_breakdown(runs)
        
        snapshot = MetricsSnapshot(
            window_type=window_type,
            window_start=window_start,
            window_end=window_end,
            **m1_stats,
            **m2_stats,
            **m3_stats,
            **vision_stats,
            overall_success_rate=success_rate,
            template_breakdown=template_breakdown,
            failure_class_breakdown=failure_breakdown,
            top_failure_class=next(iter(failure_breakdown), None) if failure_breakdown else None,
        )
        
        self.session.add(snapshot)
        self.session.commit()
        self.session.refresh(snapshot)
        
        logger.info(f"Snapshot {snapshot.id} created: {snapshot}")
        return snapshot
    
    def _calculate_m1_metrics(self, runs: list) -> Dict[str, float]:
        """Calculate Milestone 1 (DatasetOps) metrics."""
        dataset_linked = 0
        
        for run in runs:
            link_query = select(RunDatasetLink).where(RunDatasetLink.run_id == run.id)
            if self.session.exec(link_query).first():
                dataset_linked += 1
        
        dataset_linked_pct = (dataset_linked / len(runs)) if runs else 0.0
        
        return {
            "m1_total_runs": len(runs),
            "m1_dataset_linked_runs": dataset_linked,
            "m1_dataset_linked_pct": dataset_linked_pct,
        }
    
    def _calculate_m2_metrics(self, runs: list) -> Dict[str, float]:
        """Calculate Milestone 2 (Environment Layer) metrics."""
        validated_version_ids = {
            record.environment_profile_version_id
            for record in self.session.exec(select(EnvironmentValidationRecord)).all()
            if record.result == "pass"
        }

        env_linked = 0
        for run in runs:
            link_query = select(RunEnvironmentLink).where(RunEnvironmentLink.run_id == run.id)
            link = self.session.exec(link_query).first()
            if link and link.environment_profile_version_id in validated_version_ids:
                env_linked += 1
        
        env_linked_pct = (env_linked / len(runs)) if runs else 0.0
        
        return {
            "m2_total_runs": len(runs),
            "m2_validated_environment_runs": env_linked,
            "m2_validated_environment_pct": env_linked_pct,
        }
    
    def _calculate_m3_metrics(self, runs: list) -> Dict[str, float]:
        """Calculate Milestone 3 (Training Abstraction) metrics."""
        run_ids = [run.id for run in runs]
        if not run_ids:
            return {
                "m3_total_runs": 0,
                "m3_template_count": 0,
            }

        links = self.session.exec(
            select(RunTemplateLink).where(RunTemplateLink.run_id.in_(run_ids))
        ).all()
        template_ids = {link.training_template_id for link in links if link.training_template_id}
        
        return {
            "m3_total_runs": len(runs),
            "m3_template_count": len(template_ids),
        }
    
    def _calculate_vision_metrics(self, runs: list) -> Dict[str, float]:
        """Calculate Vision-Aligned Feature metrics."""
        eval_runs = len([
            r for r in runs
            if hasattr(r, 'eval_job_id') and r.eval_job_id is not None
        ])
        
        eval_pct = (eval_runs / len(runs)) if runs else 0.0
        
        return {
            "track_a_recipe_adoption_pct": 0.0,  # Requires custom tracking
            "track_a_config_failure_reduction_pct": 0.0,
            "track_b_environment_abstraction_pct": 0.0,
            "track_b_unified_api_exception_reduction_pct": 0.0,
            "track_c_eval_default_pct": eval_pct,
            "track_c_mttd_reduction_pct": 0.0,
            "track_d_budget_overrun_reduction_pct": 0.0,
            "track_d_team_workspace_adoption_pct": 0.0,
        }
    
    def _calculate_template_breakdown(self, runs: list) -> Dict[str, int]:
        """Count runs by template type."""
        breakdown: Dict[str, int] = {}

        run_ids = [run.id for run in runs]
        if not run_ids:
            return breakdown

        links = self.session.exec(
            select(RunTemplateLink).where(RunTemplateLink.run_id.in_(run_ids))
        ).all()
        template_ids = {link.training_template_id for link in links if link.training_template_id}

        template_type_by_id: Dict[str, str] = {}
        if template_ids:
            templates = self.session.exec(
                select(TrainingTemplate).where(TrainingTemplate.id.in_(template_ids))
            ).all()
            template_type_by_id = {template.id: template.template_type for template in templates}

        template_type_by_run_id: Dict[str, str] = {}
        for link in links:
            if link.run_id in template_type_by_run_id:
                continue
            template_type = template_type_by_id.get(link.training_template_id)
            if template_type:
                template_type_by_run_id[link.run_id] = template_type

        for run in runs:
            template_type = template_type_by_run_id.get(run.id)
            if template_type:
                breakdown[template_type] = breakdown.get(template_type, 0) + 1
            else:
                breakdown["untemplated"] = breakdown.get("untemplated", 0) + 1
        
        return breakdown
    
    def _calculate_failure_breakdown(self, runs: list) -> Dict[str, int]:
        """Count runs by failure class."""
        breakdown: Dict[str, int] = {}
        
        for run in runs:
            if run.status == RunStatus.FAILED.value:
                if run.failure_category:
                    failure_class = str(run.failure_category)
                    breakdown[failure_class] = breakdown.get(failure_class, 0) + 1
                    continue

                # Try to find failure class from run events
                events_query = select(RunEvent).where(RunEvent.run_id == run.id)
                events = self.session.exec(events_query).all()
                
                for event in events:
                    failure_class = None
                    try:
                        metadata = json.loads(event.metadata_json or "{}")
                    except json.JSONDecodeError:
                        metadata = {}

                    if isinstance(metadata, dict):
                        failure_class = (
                            metadata.get("failure_class")
                            or metadata.get("failure_category")
                            or metadata.get("error_category")
                        )

                    if failure_class:
                        failure_key = str(failure_class)
                        breakdown[failure_key] = breakdown.get(failure_key, 0) + 1
                        break  # Use first failure event found
        
        return breakdown
