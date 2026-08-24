import logging

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, UploadFile, File, Request, status
from fastapi.middleware.cors import CORSMiddleware
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from app.config import settings
from app.deps import get_current_user_id
from app.services import supabase as supabase_service
from app.workers.audit_worker import run_lease_audit

logger = logging.getLogger("leaseguard.api")

MAX_FILE_SIZE_BYTES = 32 * 1024 * 1024  # generous ceiling for a lease PDF; keeps uploads bounded
PDF_MAGIC_BYTES = b"%PDF-"

limiter = Limiter(key_func=get_remote_address, default_limits=["60/minute"])

app = FastAPI(title="LeaseGuard AI Backend")
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.post("/api/v1/audits", status_code=status.HTTP_202_ACCEPTED)
@limiter.limit("5/minute")
async def create_lease_audit(
    request: Request,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    user_id: str = Depends(get_current_user_id),
):
    if file.content_type != "application/pdf":
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")

    file_bytes = await file.read()

    if len(file_bytes) > MAX_FILE_SIZE_BYTES:
        raise HTTPException(status_code=400, detail="File exceeds the 32MB size limit.")

    if not file_bytes.startswith(PDF_MAGIC_BYTES):
        raise HTTPException(status_code=400, detail="File does not appear to be a valid PDF.")

    storage_path = supabase_service.upload_to_storage(file_bytes, user_id)
    document_id = supabase_service.create_document(user_id, file.filename or "lease.pdf", storage_path)

    background_tasks.add_task(run_lease_audit, document_id, file_bytes)

    return {"document_id": document_id, "status": "processing"}


@app.get("/api/v1/audits")
async def list_lease_audits(user_id: str = Depends(get_current_user_id)):
    return supabase_service.list_documents(user_id)


@app.get("/api/v1/audits/{document_id}")
async def get_lease_audit(document_id: str, user_id: str = Depends(get_current_user_id)):
    document = supabase_service.get_document(document_id, user_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    return document


@app.get("/api/v1/account/export")
async def export_account_data(user_id: str = Depends(get_current_user_id)):
    """Right-to-access export: everything this service holds about the user."""
    return {"documents": supabase_service.list_documents(user_id)}


@app.delete("/api/v1/account", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit("3/minute")
async def delete_account(request: Request, user_id: str = Depends(get_current_user_id)):
    """Right-to-erasure: deletes the user's files, documents, and auth account."""
    supabase_service.delete_account(user_id)
