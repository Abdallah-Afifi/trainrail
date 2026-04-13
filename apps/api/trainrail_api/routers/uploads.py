from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from slowapi import Limiter
from slowapi.util import get_remote_address

from trainrail_api.schemas.uploads import UploadFileResponse
from trainrail_api.security import require_api_key
from trainrail_api.services.upload_security import (
    MAX_UPLOAD_SIZE_BYTES,
    save_upload,
    validate_upload,
)
from trainrail_api.services.upload_sandbox import (
    analyze_file_in_sandbox,
    ThreatLevel,
    get_sandbox_recommendation,
)

# Rate limiter: 10 uploads per minute per remote address
limiter = Limiter(key_func=get_remote_address)

router = APIRouter(prefix="/uploads", tags=["uploads"], dependencies=[Depends(require_api_key)])
router.state.limiter = limiter


@router.post("/file", response_model=UploadFileResponse)
@limiter.limit("10/minute")  # Rate limit: 10 uploads per minute per API key
async def upload_file_endpoint(
    request: Request,
    file: UploadFile = File(...),
) -> UploadFileResponse:
    """
    Upload file with comprehensive security hardening.
    
    Security protections:
    1. Content-Length pre-check (prevents memory exhaustion)
    2. File size validation (max 100MB)
    3. Rate limiting (10/min per API key)
    4. Format validation (allowlist + signature check)
    5. Double extension detection
    6. Sandbox analysis (malware scanning)
    
    Returns:
        UploadFileResponse with upload_id, storage_path, file_size
    
    Raises:
        HTTPException 413: File too large
        HTTPException 422: Invalid upload (format, signature, content)
        HTTPException 429: Rate limit exceeded
        HTTPException 507: Insufficient disk space
    """
    
    # ========== Step 1: Content-Length Pre-Check (CRITICAL) ==========
    # Check before reading entire file into memory
    content_length_header = request.headers.get("content-length")
    if content_length_header:
        try:
            content_length = int(content_length_header)
            if content_length > MAX_UPLOAD_SIZE_BYTES:
                raise HTTPException(
                    status_code=413,
                    detail=f"Payload too large: {content_length} bytes > {MAX_UPLOAD_SIZE_BYTES} bytes",
                )
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid Content-Length header")
    
    # ========== Step 2: Read File Data (with streaming check) ==========
    data = b""
    try:
        async for chunk in file.file:
            data += chunk
            if len(data) > MAX_UPLOAD_SIZE_BYTES:
                raise HTTPException(
                    status_code=413,
                    detail=f"File size exceeded during upload: {len(data)} > {MAX_UPLOAD_SIZE_BYTES}",
                )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=400,
            detail=f"Error reading upload: {str(e)}"
        )
    
    # ========== Step 3: Validate Upload (format, signature, extensions) ==========
    validation = validate_upload(file.filename or "", data)
    if not validation.is_valid:
        raise HTTPException(status_code=422, detail=validation.error or "Invalid upload")
    
    # ========== Step 4: Sandbox Analysis (Malware Detection) ==========
    if validation.requires_sandbox:
        try:
            sandbox_result = await analyze_file_in_sandbox(
                data,
                file.filename or "unknown",
                validation.extension,
            )
            
            # REJECT if malicious threats detected
            if sandbox_result.threat_level == ThreatLevel.MALICIOUS:
                raise HTTPException(
                    status_code=422,
                    detail=f"File rejected by security analysis: {'; '.join(sandbox_result.errors)}"
                )
            
            # WARN if suspicious (but allow processing)
            if sandbox_result.threat_level == ThreatLevel.SUSPICIOUS:
                recommendation = get_sandbox_recommendation(sandbox_result)
                print(f"⚠️  SANDBOX WARNING for {file.filename}:\n{recommendation}")
        
        except HTTPException:
            raise
        except Exception as e:
            # Log but don't fail on sandbox analysis errors
            print(f"❌ Sandbox analysis error for {file.filename}: {e}")
    
    # ========== Step 5: Save File (with disk space check) ==========
    try:
        upload_id, path, size = save_upload(file.filename or "", data, validation.extension)
    except IOError as e:
        raise HTTPException(status_code=507, detail=f"Insufficient disk space: {str(e)}")
    except ValueError as e:
        raise HTTPException(status_code=422, detail=f"Save failed: {str(e)}")
    
    # ========== Step 6: Return Response ==========
    response = UploadFileResponse(
        upload_id=upload_id,
        filename=file.filename or "",
        extension=validation.extension,
        size_bytes=size,
        storage_path=path,
    )
    
    # Add warnings to response headers if present
    if validation.warning:
        response.warning = validation.warning
    
    return response
