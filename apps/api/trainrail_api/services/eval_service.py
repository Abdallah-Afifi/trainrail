"""Evaluation job lifecycle management service."""
from datetime import datetime
from typing import Dict, Optional, Tuple
from sqlmodel import Session, select
import logging

from ..models import Run, RunStatus, EvalJob, EvalStatus, EvalResult


logger = logging.getLogger(__name__)


class EvalService:
    """Manages evaluation job creation, execution, and threshold gating."""
    
    def __init__(self, session: Session):
        self.session = session
    
    def create_eval_job(
        self,
        run_id: str,
        eval_template_type: str = "default",
        eval_config: Optional[Dict] = None,
        eval_dataset_version_id: Optional[str] = None,
        threshold_config: Optional[Dict] = None,
    ) -> EvalJob:
        """Create evaluation job for successful run.
        
        Args:
            run_id: ID of training run to evaluate
            eval_template_type: Type of evaluation
            eval_config: Evaluation configuration
            eval_dataset_version_id: Dataset version to use for eval
            threshold_config: Gating thresholds
            
        Returns:
            Created EvalJob
            
        Raises:
            ValueError: If run not found or not in SUCCESS status
        """
        
        # Verify run succeeded
        run = self.session.get(Run, run_id)
        if not run:
            raise ValueError(f"Run {run_id} not found")
        
        if run.status != RunStatus.SUCCEEDED.value:
            raise ValueError(
                f"Can only evaluate successful runs; run status is {run.status}"
            )
        
        # Create eval job
        eval_job = EvalJob(
            run_id=run_id,
            eval_template_type=eval_template_type,
            eval_config_json=eval_config or {},
            eval_dataset_version_id=eval_dataset_version_id,
            threshold_config_json=threshold_config or {},
        )
        
        self.session.add(eval_job)
        self.session.commit()
        self.session.refresh(eval_job)
        
        # Link eval job to run
        run.eval_job_id = eval_job.id
        self.session.add(run)
        self.session.commit()
        
        logger.info(
            f"Created EvalJob {eval_job.id} for Run {run_id} "
            f"(type={eval_template_type})"
        )
        
        return eval_job
    
    def update_eval_job_status(
        self,
        eval_job_id: int,
        status: EvalStatus,
        results: Optional[Dict] = None,
        error_message: Optional[str] = None,
    ) -> EvalJob:
        """Update eval job with status and results.
        
        Args:
            eval_job_id: ID of eval job
            status: New status
            results: Evaluation results
            error_message: Error if failed
            
        Returns:
            Updated EvalJob
            
        Raises:
            ValueError: If eval job not found
        """
        
        eval_job = self.session.get(EvalJob, eval_job_id)
        if not eval_job:
            raise ValueError(f"EvalJob {eval_job_id} not found")
        
        eval_job.status = status
        
        if status == EvalStatus.RUNNING and not eval_job.started_at:
            eval_job.started_at = datetime.utcnow()
        
        if status in {EvalStatus.SUCCEEDED, EvalStatus.FAILED}:
            eval_job.completed_at = datetime.utcnow()
        
        if results:
            eval_job.eval_results = results
            eval_job.eval_metrics_json = results
        
        if error_message:
            eval_job.error_message = error_message
        
        self.session.add(eval_job)
        self.session.commit()
        self.session.refresh(eval_job)
        
        logger.info(
            f"Updated EvalJob {eval_job_id} status to {status.value} "
            f"({len(results or {})} results)"
        )
        
        return eval_job
    
    def check_thresholds(self, eval_job_id: int) -> Tuple[bool, str]:
        """Check if eval results meet all thresholds.
        
        Args:
            eval_job_id: ID of eval job
            
        Returns:
            Tuple of (met: bool, reason: str)
        """
        
        eval_job = self.session.get(EvalJob, eval_job_id)
        if not eval_job:
            return False, f"EvalJob {eval_job_id} not found"
        
        if eval_job.status != EvalStatus.SUCCEEDED:
            return False, f"Eval job not completed; status={eval_job.status.value}"
        
        if not eval_job.threshold_config_json:
            # No thresholds defined - pass by default
            eval_job.thresholds_met = True
            self.session.add(eval_job)
            self.session.commit()
            return True, "No thresholds defined"
        
        # Check each threshold
        results = eval_job.eval_results or {}
        unmet = []
        
        for metric_name, threshold_value in eval_job.threshold_config_json.items():
            actual_value = results.get(metric_name)
            
            if actual_value is None:
                unmet.append(f"{metric_name}: not found in results")
                continue
            
            if isinstance(threshold_value, dict):
                # Handle range thresholds: {"min": 0.8, "max": 1.0}
                if "min" in threshold_value and actual_value < threshold_value["min"]:
                    unmet.append(
                        f"{metric_name}: {actual_value} < min {threshold_value['min']}"
                    )
                if "max" in threshold_value and actual_value > threshold_value["max"]:
                    unmet.append(
                        f"{metric_name}: {actual_value} > max {threshold_value['max']}"
                    )
            else:
                # Simple threshold: value >= threshold
                if actual_value < threshold_value:
                    unmet.append(f"{metric_name}: {actual_value} < {threshold_value}")
        
        thresholds_met = len(unmet) == 0
        eval_job.thresholds_met = thresholds_met
        
        self.session.add(eval_job)
        self.session.commit()
        
        reason = "\n".join(unmet) if unmet else "All thresholds met"
        
        logger.info(
            f"EvalJob {eval_job_id} threshold check: "
            f"met={thresholds_met}, {reason}"
        )
        
        return thresholds_met, reason
    
    def get_eval_job(self, eval_job_id: int) -> Optional[EvalJob]:
        """Get eval job by ID."""
        return self.session.get(EvalJob, eval_job_id)
    
    def get_eval_job_for_run(self, run_id: str) -> Optional[EvalJob]:
        """Get eval job for a specific run."""
        query = select(EvalJob).where(EvalJob.run_id == run_id)
        return self.session.exec(query).first()
    
    def add_eval_result(
        self,
        eval_job_id: int,
        metric_name: str,
        metric_value: float,
        metric_unit: str = "",
    ) -> EvalResult:
        """Record individual eval result.
        
        Args:
            eval_job_id: Parent eval job
            metric_name: Metric name
            metric_value: Computed value
            metric_unit: Unit of measurement
            
        Returns:
            Created EvalResult
        """
        
        eval_result = EvalResult(
            eval_job_id=eval_job_id,
            metric_name=metric_name,
            metric_value=metric_value,
            metric_unit=metric_unit,
        )
        
        self.session.add(eval_result)
        self.session.commit()
        self.session.refresh(eval_result)
        
        return eval_result
    
    def get_eval_results(self, eval_job_id: int) -> list[EvalResult]:
        """Get all results for an eval job."""
        query = select(EvalResult).where(EvalResult.eval_job_id == eval_job_id)
        return self.session.exec(query).all()
