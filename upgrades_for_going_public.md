1. The recommend endpoint now accepts dataset_file_path and the service reads from the server filesystem (os.path.getsize / ZipFile). Even with API-key auth, this is a local file disclosure surface (attackers can probe existence/sizes of arbitrary paths). Prefer removing this from the public API, or strictly sandbox/allowlist the path (e.g., only within a configured dataset staging directory) and fail closed when outside the sandbox.

2. Also, querying one link per run is an N+1 pattern; prefer bulk fetching links (and validations) for all run_ids in the window.

3. create_run() only injects a default container_image when executor_backend == "container", but the worker dispatcher routes executor_backend="distributed" through the container executor as well. This means distributed runs will fail at execution time due to missing container_image unless callers always set it. Consider either (a) defaulting container_image for distributed too, or (b) implementing a real distributed executor path that doesn’t require container_image, and tightening validation accordingly.

4. dispatcher.execute_training() now allows executor_backend="local", but it falls through to the synthetic executor for anything other than {container, distributed}. This makes "local" silently behave like "synthetic" (potentially contradicting guardrails/UX expectations). Either add a local executor implementation/mapping, or reject "local" until it’s supported to avoid silent behavior changes.

5.Stop-loss enforcement (max_duration_minutes / max_budget_usd) and the actual_cost_usd heuristic are new behavior gates that can force a run to fail after execution. There don’t appear to be worker-level tests covering duration/budget stop-loss triggering or the recorded metadata fields. Adding targeted tests in test_worker_run_processing.py would help prevent regressions (e.g., ensure runs fail with failure_category=stop_loss when limits are exceeded).

6. weekly_kpi_snapshot creates a new SQLModel engine directly. For SQLite this bypasses the engine-level PRAGMA foreign_keys=ON setup in trainrail_api.db (and may use different connect_args), which can lead to different constraint behavior than the app/worker. Consider importing/reusing trainrail_api.db.engine or applying the same SQLite connect configuration here for consistent behavior.

7.The Run model adds new persisted columns (eval_job_id, promotion_blocked, promotion_blocked_reason), but there is no migration script in this PR that alters the existing run table (SQLite create_all() won’t add columns). On an existing DB this will cause schema drift and runtime errors when the ORM tries to read/write these fields. Add a migration for the run table (and any indexes/FKs needed) or document that the DB must be rebuilt.

8. _dataset_bytes_from_path() reads arbitrary server-local paths provided by the API client (os.path.getsize() / ZipFile(...)). Even with API-key auth, this enables filesystem probing (existence/size) and can unintentionally access sensitive paths. Consider restricting reads to a configured safe directory, rejecting absolute paths / path traversal, or changing the API to accept dataset size directly (or an uploaded file) instead of a server file path.

9. The metrics snapshot calculations execute per-run queries inside loops (e.g. _calculate_m1_metrics selects RunDatasetLink for each run; _calculate_m2_metrics selects RunEnvironmentLink for each run). For non-trivial windows this will be slow and can overload the DB. Consider batching with IN queries (or joins) to compute counts in a small number of queries, and reusing pre-fetched link rows across metrics calculations.

10. execute_training currently treats executor_backend == "local" the same as "synthetic" (falls through to execute_synthetic_training). Since the API now advertises local as a supported backend, this is misleading and can cause runs intended for local execution to be silently simulated. Either implement/route a real local executor, or reject local here (and in dry validation) until it is actually supported.

11. process_next_queued_run loads all queued runs and then calls is_run_approved_for_execution (which executes its own SELECT) for each run. This creates an N+1 query pattern and will scale poorly with many queued runs. Prefer a single query that selects the oldest queued run that is either (a) has no approval gate row or (b) has an approval gate with status='approved', or prefetch approval gates for the candidate run IDs in one query.

12. This report claims enabling PRAGMA foreign_keys=ON in SQLite “activates CHECK constraints”. SQLite CHECK (and UNIQUE) constraints are enforced independently of the foreign_keys pragma; the pragma only affects FK enforcement. Please correct this wording to avoid misleading operational guidance.

13. For the file upload protection, i have limiited the allowed files to be 100MB for any feild, now for datases this number needs to increase and also for some models as well. 

14. The “double extension” check rejects any filename containing a dot in the stem (e.g., my.data.csv), which is a common and previously-acceptable naming pattern. If the intent is to block extension confusion (e.g., shell.php.jpg), consider a narrower rule (e.g., reject only when the stem ends with a known dangerous extension) to avoid unnecessary false positives / backwards incompatibility.
---

## ✅ Recent Security Fixes (April 14, 2026)

### 1. Memory DoS Prevention via Streaming Reads (CRITICAL)
**Issue:** Endpoint read entire upload into memory via `await file.read()` before enforcing `MAX_UPLOAD_SIZE_BYTES`. Even with subsequent rejection, this allowed memory exhaustion if Content-Length was omitted/spoofed.

**Fix:** Changed to 1MB-chunked streaming reads that enforce size limits immediately:
```python
# BEFORE: Vulnerable to memory DoS if Content-Length is false/missing
data = await file.read()
if len(data) > MAX_UPLOAD_SIZE_BYTES:
    raise HTTPException(413, ...)

# AFTER: Safe streaming with immediate rejection
data = b""
chunk_size = 1024 * 1024  # 1MB chunks
while True:
    chunk = await file.read(chunk_size)
    if not chunk:
        break
    data += chunk
    if len(data) > MAX_UPLOAD_SIZE_BYTES:
        raise HTTPException(413, ...)  # Reject immediately
```

**Impact:** Malicious actors can no longer trigger OOM by spoofing Content-Length or omitting it entirely. Server rejects oversized uploads mid-stream.

**Testing:** All 32 upload security tests pass with no regressions.

### 2. Structured Logging for Security Events
**Issue:** Used `print()` statements for sandbox warnings/errors, which bypass structured logging and leak noisy output in production.

**Fix:** Replaced with `log_structured()` calls that respect logging configuration:
```python
# BEFORE: Unstructured print() bypasses logging config
print(f"⚠️  SANDBOX WARNING for {file.filename}:\n{recommendation}")

# AFTER: Structured JSON logging with context
log_structured(
    logger,
    "warning",
    "upload_sandbox_warning",
    filename=file.filename or "unknown",
    upload_id=request.state.upload_id if hasattr(request.state, "upload_id") else "",
    threat_level=sandbox_result.threat_level.value,
    threat_category=sandbox_result.threat_category.value,
    warnings=sandbox_result.warnings,
    recommendation=recommendation,
)
```

**Impact:** Security events now integrate with centralized logging and monitoring. Operators can filter/query upload threat patterns without console noise.

### 3. Robust Directory Initialization (HIGH)
**Issue:** `save_upload()` called `shutil.disk_usage(root)` before ensuring directory exists, causing `FileNotFoundError` on first run if `TRAINRAIL_UPLOAD_DIR` pointed to a non-existent path.

**Fix:** Moved `root.mkdir(parents=True, exist_ok=True)` BEFORE `disk_usage()` call:
```python
# BEFORE: Fails if directory doesn't exist
root = Path(os.getenv(UPLOAD_DIR_ENV, DEFAULT_UPLOAD_DIR))
stat = shutil.disk_usage(root)  # FileNotFoundError if root doesn't exist

# AFTER: Safe initialization
root = Path(os.getenv(UPLOAD_DIR_ENV, DEFAULT_UPLOAD_DIR))
root.mkdir(parents=True, exist_ok=True)  # Create if missing
stat = shutil.disk_usage(root)  # Now safe
```

**Impact:** Upload service now initializes gracefully on first run. Eliminates path-not-found race condition.

**Commit:** `b5a0068` on `File_upload_denial`

---


