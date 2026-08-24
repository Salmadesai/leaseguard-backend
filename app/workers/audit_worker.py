import logging

from app.services import supabase as supabase_service
from app.services.gemini import LeaseAnalysisError, analyze_lease_pdf

logger = logging.getLogger("leaseguard.worker")


async def run_lease_audit(document_id: str, file_bytes: bytes) -> None:
    """Runs as a FastAPI background task after upload — never raises, always leaves
    the document in a terminal status ('completed' or 'failed') so pollers don't hang."""
    supabase_service.update_document_status(document_id, "processing")

    try:
        result = await analyze_lease_pdf(file_bytes)
    except LeaseAnalysisError:
        logger.exception("Lease audit failed for document %s", document_id)
        supabase_service.update_document_status(
            document_id, "failed", error_message="Analysis failed. Please try again."
        )
        return
    except Exception:
        logger.exception("Unexpected error auditing document %s", document_id)
        supabase_service.update_document_status(
            document_id, "failed", error_message="Analysis failed. Please try again."
        )
        return

    supabase_service.save_audit_results(
        document_id, result["extracted_data"], result["token_usage"]
    )
    supabase_service.update_document_status(document_id, "completed")
