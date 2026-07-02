import os

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field

from .. import models, auth as auth_utils
from ..email_utils import send_test_email_via_smtp
from ..rate_limit import limiter

router = APIRouter(prefix="/api/admin/email-test", tags=["admin-email-test"])

_IS_PRODUCTION = os.getenv("ENVIRONMENT", "development").lower() == "production"


class SmtpTestRequest(BaseModel):
    host: str = Field(..., min_length=1)
    port: int = Field(..., ge=1, le=65535)
    user: str = Field(..., min_length=1)
    password: str = Field(..., min_length=1)
    from_addr: EmailStr
    to_email: EmailStr
    use_ssl: bool = False


@router.post("/smtp")
@limiter.limit("10/hour")
def send_smtp_test(
    request: Request,
    body: SmtpTestRequest,
    _admin: models.User = Depends(auth_utils.require_admin),
):
    # Arbitrary-SMTP test endpoint — disabled in production so it can't be used
    # as an open mail relay even if an admin session is compromised.
    if _IS_PRODUCTION:
        raise HTTPException(404, "Not found")
    return send_test_email_via_smtp(
        host=body.host,
        port=body.port,
        user=body.user,
        password=body.password,
        from_addr=body.from_addr,
        to_email=body.to_email,
        use_ssl=body.use_ssl,
    )
