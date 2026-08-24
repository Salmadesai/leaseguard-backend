from typing import List, Optional

from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel

from app.config import settings
from app.templates.prompts import LEASE_AUDIT_SYSTEM_PROMPT

MODEL = "gemini-3.6-flash"

_client = genai.Client(api_key=settings.gemini_api_key)


class LeaseAnalysisError(Exception):
    """Raised when Gemini fails to return a usable structured audit."""


class RentScheduleEntry(BaseModel):
    year: int
    amount_per_sqft: float


class TripleNetObligations(BaseModel):
    nnn_type: Optional[str] = None
    tenant_share_percentage: Optional[float] = None


class RenewalOptions(BaseModel):
    notice_period_days: Optional[int] = None
    deadline_date: Optional[str] = None


class LeaseAudit(BaseModel):
    tenant_name: Optional[str] = None
    landlord_name: Optional[str] = None
    commencement_date: Optional[str] = None
    base_rent_schedule: List[RentScheduleEntry]
    triple_net_obligations: TripleNetObligations
    renewal_options: RenewalOptions
    critical_liabilities: List[str]


async def analyze_lease_pdf(file_bytes: bytes, media_type: str = "application/pdf") -> dict:
    """Sends the lease PDF to Gemini and returns the structured audit plus token usage.

    Uses Gemini's schema-constrained JSON mode so the response is always valid
    structured data, never free text that has to be hand-parsed and hoped-for.
    """
    try:
        response = _client.models.generate_content(
            model=MODEL,
            contents=[
                types.Part.from_bytes(data=file_bytes, mime_type=media_type),
                "Please execute the lease audit on this document.",
            ],
            config=types.GenerateContentConfig(
                system_instruction=LEASE_AUDIT_SYSTEM_PROMPT,
                response_mime_type="application/json",
                response_schema=LeaseAudit,
            ),
        )
    except genai_errors.APIError as exc:
        raise LeaseAnalysisError(f"Gemini API request failed: {exc}") from exc

    parsed: Optional[LeaseAudit] = response.parsed
    if parsed is None:
        raise LeaseAnalysisError("Gemini did not return a parsable structured audit")

    usage = response.usage_metadata
    token_usage = usage.total_token_count if usage and usage.total_token_count else 0

    return {
        "extracted_data": parsed.model_dump(),
        "token_usage": token_usage,
    }
