import json
from datetime import datetime, timezone
from hashlib import sha256
from statistics import median

from sqlmodel import Session, select

from trainrail_api.models.decision_log_entry import DecisionLogEntry
from trainrail_api.models.environment_profile import EnvironmentProfile
from trainrail_api.models.environment_profile_version import EnvironmentProfileVersion
from trainrail_api.models.environment_validation_record import EnvironmentValidationRecord
from trainrail_api.schemas.environments import (
    EnvironmentCheckResult,
    EnvironmentProfileCreateRequest,
    EnvironmentProfileResponse,
    EnvironmentProfileVersionCreateRequest,
    EnvironmentProfileVersionResponse,
    EnvironmentValidationRecordListResponse,
    EnvironmentValidationRecordResponse,
    EnvironmentValidationSummaryResponse,
    EnvironmentValidationRequest,
    EnvironmentValidationResponse,
)


def create_environment_profile(
    session: Session,
    payload: EnvironmentProfileCreateRequest,
) -> EnvironmentProfileResponse:
    profile = EnvironmentProfile(
        name=payload.name,
        description=payload.description,
        promotion_state="draft",
        updated_at=datetime.now(timezone.utc),
    )
    session.add(profile)
    session.commit()
    session.refresh(profile)
    return EnvironmentProfileResponse(
        environment_profile_id=profile.id,
        name=profile.name,
        description=profile.description,
        promotion_state=profile.promotion_state,
        created_at=profile.created_at,
    )


def list_environment_profiles(session: Session) -> list[EnvironmentProfileResponse]:
    profiles = list(session.exec(select(EnvironmentProfile).order_by(EnvironmentProfile.created_at.desc())))
    return [
        EnvironmentProfileResponse(
            environment_profile_id=item.id,
            name=item.name,
            description=item.description,
            promotion_state=item.promotion_state,
            created_at=item.created_at,
        )
        for item in profiles
    ]


def update_environment_profile_promotion_state(
    session: Session,
    profile_id: str,
    state: str,
    actor_role: str = "admin",
    notes: str | None = None,
) -> EnvironmentProfileResponse | None:
    profile = session.exec(select(EnvironmentProfile).where(EnvironmentProfile.id == profile_id)).first()
    if not profile:
        return None
    profile.promotion_state = state
    profile.updated_at = datetime.now(timezone.utc)
    session.add(profile)
    session.add(
        DecisionLogEntry(
            entity_type="environment",
            entity_id=profile_id,
            action="promotion_state_update",
            actor_role=actor_role,
            notes=notes or f"Environment promotion state updated to {state}",
        )
    )
    session.commit()
    session.refresh(profile)
    return EnvironmentProfileResponse(
        environment_profile_id=profile.id,
        name=profile.name,
        description=profile.description,
        promotion_state=profile.promotion_state,
        created_at=profile.created_at,
    )


def create_environment_profile_version(
    session: Session,
    profile_id: str,
    payload: EnvironmentProfileVersionCreateRequest,
) -> EnvironmentProfileVersionResponse | None:
    profile = session.exec(select(EnvironmentProfile).where(EnvironmentProfile.id == profile_id)).first()
    if not profile:
        return None

    toolchain_json = json.dumps(payload.toolchain, sort_keys=True)
    content_hash = sha256(
        (
            f"{profile_id}|{payload.version_label}|{payload.framework}|"
            f"{payload.cuda_version}|{payload.python_version}|{toolchain_json}"
        ).encode("utf-8")
    ).hexdigest()[:16]

    version = EnvironmentProfileVersion(
        profile_id=profile_id,
        version_label=payload.version_label,
        framework=payload.framework,
        cuda_version=payload.cuda_version,
        python_version=payload.python_version,
        toolchain_json=toolchain_json,
        content_hash=content_hash,
    )
    session.add(version)
    session.commit()
    session.refresh(version)

    return _to_version_response(version)


def list_environment_profile_versions(
    session: Session,
    profile_id: str,
) -> list[EnvironmentProfileVersionResponse]:
    versions = list(
        session.exec(
            select(EnvironmentProfileVersion)
            .where(EnvironmentProfileVersion.profile_id == profile_id)
            .order_by(EnvironmentProfileVersion.created_at.desc())
        )
    )
    return [_to_version_response(item) for item in versions]


def get_environment_profile_version(
    session: Session,
    version_id: str,
) -> EnvironmentProfileVersionResponse | None:
    version = session.exec(
        select(EnvironmentProfileVersion).where(EnvironmentProfileVersion.id == version_id)
    ).first()
    if not version:
        return None
    return _to_version_response(version)


def validate_environment_profile_version(
    session: Session,
    version_id: str,
    payload: EnvironmentValidationRequest,
) -> EnvironmentValidationResponse | None:
    version = session.exec(
        select(EnvironmentProfileVersion).where(EnvironmentProfileVersion.id == version_id)
    ).first()
    if not version:
        return None

    checks: list[EnvironmentCheckResult] = []
    remediation: list[str] = []
    toolchain = json.loads(version.toolchain_json)

    runtime_python = payload.runtime_python_version or "unknown"
    runtime_cuda = payload.runtime_cuda_version or "unknown"
    checks.append(
        EnvironmentCheckResult(
            name="python_version",
            passed=_matches_version(runtime_python, version.python_version),
            detail=(
                f"expected={version.python_version}, actual={runtime_python}"
                if payload.runtime_python_version
                else f"expected={version.python_version}, actual=missing"
            ),
        )
    )
    if not checks[-1].passed:
        remediation.append(f"Use Python {version.python_version}.x for this profile.")

    checks.append(
        EnvironmentCheckResult(
            name="cuda_version",
            passed=_matches_version(runtime_cuda, version.cuda_version),
            detail=(
                f"expected={version.cuda_version}, actual={runtime_cuda}"
                if payload.runtime_cuda_version
                else f"expected={version.cuda_version}, actual=missing"
            ),
        )
    )
    if not checks[-1].passed:
        remediation.append(f"Use CUDA runtime {version.cuda_version}.")

    framework_pkg, framework_version = _framework_package(version.framework)
    installed_framework = payload.installed_packages.get(framework_pkg)
    framework_ok = installed_framework is not None and _matches_version(
        installed_framework,
        framework_version,
    )
    checks.append(
        EnvironmentCheckResult(
            name="framework_package",
            passed=framework_ok,
            detail=(
                f"expected={framework_pkg} {framework_version}, actual={installed_framework}"
                if installed_framework
                else f"expected={framework_pkg} {framework_version}, actual=missing"
            ),
        )
    )
    if not checks[-1].passed:
        remediation.append(
            f"Install compatible {framework_pkg} version {framework_version}.x for {version.framework}."
        )

    toolchain_failures = []
    for pkg, expected_version in toolchain.items():
        actual_version = payload.installed_packages.get(pkg)
        if actual_version is None or not _matches_version(actual_version, expected_version):
            toolchain_failures.append((pkg, expected_version, actual_version))

    checks.append(
        EnvironmentCheckResult(
            name="toolchain_packages",
            passed=len(toolchain_failures) == 0,
            detail=(
                "all expected packages are compatible"
                if len(toolchain_failures) == 0
                else f"mismatched packages={len(toolchain_failures)}"
            ),
        )
    )
    if toolchain_failures:
        for pkg, expected_version, actual_version in toolchain_failures:
            remediation.append(
                f"Pin {pkg} to {expected_version}.x (current={actual_version or 'missing'})."
            )

    passed = sum(1 for check in checks if check.passed)
    score = int((passed / len(checks)) * 100) if checks else 0
    result = "pass" if all(check.passed for check in checks) else "fail"

    validation_record = EnvironmentValidationRecord(
        environment_profile_version_id=version.id,
        result=result,
        score=score,
        checks_json=json.dumps([check.model_dump() for check in checks], sort_keys=True),
        remediation_json=json.dumps(remediation, sort_keys=True),
    )
    session.add(validation_record)
    session.commit()

    return EnvironmentValidationResponse(
        environment_profile_version_id=version.id,
        result=result,
        score=score,
        checks=checks,
        remediation=remediation,
    )


def has_passing_validation_for_version(session: Session, version_id: str) -> bool:
    latest = session.exec(
        select(EnvironmentValidationRecord)
        .where(EnvironmentValidationRecord.environment_profile_version_id == version_id)
        .order_by(EnvironmentValidationRecord.validated_at.desc())
    ).first()
    if not latest:
        return False
    return latest.result == "pass"


def list_environment_validation_records(
    session: Session,
    version_id: str,
    result: str | None = None,
    sort: str = "desc",
    limit: int | None = None,
    offset: int = 0,
    since: datetime | None = None,
    until: datetime | None = None,
) -> EnvironmentValidationRecordListResponse | None:
    version = session.exec(
        select(EnvironmentProfileVersion).where(EnvironmentProfileVersion.id == version_id)
    ).first()
    if not version:
        return None

    records = list(
        session.exec(
            select(EnvironmentValidationRecord)
            .where(EnvironmentValidationRecord.environment_profile_version_id == version_id)
            .order_by(EnvironmentValidationRecord.validated_at.desc())
        )
    )
    if result is not None:
        records = [record for record in records if record.result == result]
    if since is not None:
        since_cmp = _as_naive_utc(since)
        records = [record for record in records if _as_naive_utc(record.validated_at) >= since_cmp]
    if until is not None:
        until_cmp = _as_naive_utc(until)
        records = [record for record in records if _as_naive_utc(record.validated_at) <= until_cmp]
    if sort == "asc":
        records = list(reversed(records))
    total = len(records)
    if offset > 0:
        records = records[offset:]
    if limit is not None:
        records = records[:limit]

    items = [
        EnvironmentValidationRecordResponse(
            validation_id=record.id,
            environment_profile_version_id=record.environment_profile_version_id,
            result=record.result,
            score=record.score,
            checks=[EnvironmentCheckResult.model_validate(item) for item in json.loads(record.checks_json)],
            remediation=json.loads(record.remediation_json),
            validated_at=record.validated_at,
        )
        for record in records
    ]

    next_offset = None
    if limit is not None and (offset + len(items)) < total:
        next_offset = offset + len(items)

    return EnvironmentValidationRecordListResponse(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        next_offset=next_offset,
    )


def get_environment_validation_summary(
    session: Session,
    version_id: str,
) -> EnvironmentValidationSummaryResponse | None:
    version = session.exec(
        select(EnvironmentProfileVersion).where(EnvironmentProfileVersion.id == version_id)
    ).first()
    if not version:
        return None

    records = list(
        session.exec(
            select(EnvironmentValidationRecord)
            .where(EnvironmentValidationRecord.environment_profile_version_id == version_id)
            .order_by(EnvironmentValidationRecord.validated_at.desc())
        )
    )
    total = len(records)
    pass_count = len([record for record in records if record.result == "pass"])
    fail_count = len([record for record in records if record.result == "fail"])
    scores = [record.score for record in records]

    return EnvironmentValidationSummaryResponse(
        environment_profile_version_id=version_id,
        total_validations=total,
        pass_count=pass_count,
        fail_count=fail_count,
        latest_result=records[0].result if records else None,
        latest_validated_at=records[0].validated_at if records else None,
        average_score=(sum(scores) / len(scores)) if scores else None,
        median_score=float(median(scores)) if scores else None,
    )


def _framework_package(framework: str) -> tuple[str, str]:
    normalized = framework.lower()
    if normalized.startswith("pytorch-"):
        return "torch", framework.split("-", 1)[1]
    if normalized.startswith("tensorflow-"):
        return "tensorflow", framework.split("-", 1)[1]
    return framework.split("-", 1)[0], framework.split("-", 1)[1] if "-" in framework else framework


def _matches_version(actual: str, expected: str) -> bool:
    if actual == "unknown":
        return False
    actual_parts = actual.split(".")
    expected_parts = expected.split(".")
    return actual_parts[: len(expected_parts)] == expected_parts


def _as_naive_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def _to_version_response(version: EnvironmentProfileVersion) -> EnvironmentProfileVersionResponse:
    return EnvironmentProfileVersionResponse(
        environment_profile_version_id=version.id,
        environment_profile_id=version.profile_id,
        version_label=version.version_label,
        framework=version.framework,
        cuda_version=version.cuda_version,
        python_version=version.python_version,
        toolchain=json.loads(version.toolchain_json),
        content_hash=version.content_hash,
        created_at=version.created_at,
    )
