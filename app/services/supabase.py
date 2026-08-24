from __future__ import annotations

import uuid

from supabase import Client, create_client

from app.config import settings

_client: Client = create_client(settings.supabase_url, settings.supabase_service_key)


def upload_to_storage(file_bytes: bytes, user_id: str) -> str:
    """Stores the PDF under a generated path — never derived from the user-supplied
    filename, so there is no path-traversal surface via a crafted filename."""
    storage_path = f"{user_id}/{uuid.uuid4()}.pdf"
    _client.storage.from_(settings.supabase_storage_bucket).upload(
        storage_path,
        file_bytes,
        {"content-type": "application/pdf"},
    )
    return storage_path


def create_document(user_id: str, file_name: str, storage_path: str) -> str:
    result = (
        _client.table("documents")
        .insert(
            {
                "user_id": user_id,
                "file_name": file_name,
                "storage_path": storage_path,
                "status": "uploaded",
            }
        )
        .execute()
    )
    return result.data[0]["id"]


def update_document_status(document_id: str, status: str, error_message: str | None = None) -> None:
    payload: dict = {"status": status}
    if error_message is not None:
        payload["error_message"] = error_message
    _client.table("documents").update(payload).eq("id", document_id).execute()


def save_audit_results(document_id: str, extracted_data: dict, token_usage: int) -> None:
    _client.table("audit_results").insert(
        {
            "document_id": document_id,
            "extracted_data": extracted_data,
            "token_usage": token_usage,
        }
    ).execute()


def list_documents(user_id: str) -> list[dict]:
    """Lists a user's documents, most recent first, scoped to the requesting user."""
    result = (
        _client.table("documents")
        .select("*, audit_results(*)")
        .eq("user_id", user_id)
        .order("created_at", desc=True)
        .execute()
    )
    return result.data or []


def delete_account(user_id: str) -> None:
    """Permanently deletes a user's storage files, then their auth account.

    Deleting the auth.users row cascades to documents -> audit_results via the
    foreign key ON DELETE CASCADE, so no separate table cleanup is needed here —
    but Storage objects aren't tied to that cascade, so they're removed explicitly
    first to avoid leaving orphaned files behind (this is a GDPR-erasure path).
    """
    docs = list_documents(user_id)
    storage_paths = [doc["storage_path"] for doc in docs if doc.get("storage_path")]
    if storage_paths:
        _client.storage.from_(settings.supabase_storage_bucket).remove(storage_paths)

    _client.auth.admin.delete_user(user_id)


def get_document(document_id: str, user_id: str) -> dict | None:
    """Fetches a document (with its audit results, if any), scoped to the requesting
    user. Filtering by user_id here is a deliberate second check alongside RLS."""
    result = (
        _client.table("documents")
        .select("*, audit_results(*)")
        .eq("id", document_id)
        .eq("user_id", user_id)
        .maybe_single()
        .execute()
    )
    return result.data if result else None
