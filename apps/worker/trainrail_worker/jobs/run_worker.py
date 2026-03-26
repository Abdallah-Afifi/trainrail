from sqlmodel import Session, select

from trainrail_api.services.failure_classifier import classify_failure
from trainrail_api.models.run import Run
from trainrail_worker.executors.synthetic_executor import execute_training
from trainrail_worker.state_machine import transition_run


def process_next_queued_run(session: Session) -> bool:
    run = session.exec(select(Run).where(Run.status == "queued").order_by(Run.created_at)).first()
    if not run:
        return False

    transition_run(run, "provisioning")
    session.add(run)
    session.commit()

    transition_run(run, "running")
    session.add(run)
    session.commit()

    ok, category, fix = execute_training(run)
    if ok:
        transition_run(run, "succeeded")
        run.failure_category = None
        run.suggested_fix = None
    else:
        transition_run(run, "failed")
        fallback_category, fallback_fix = classify_failure([str(category), str(fix)])
        run.failure_category = category or fallback_category
        run.suggested_fix = fix or fallback_fix

    session.add(run)
    session.commit()
    return True
