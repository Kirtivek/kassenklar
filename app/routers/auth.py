"""Public registration endpoints. No session or login is created here."""

from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import PROJECT_ROOT, settings
from app.database import get_db
from app.registration_schemas import (
    Accepted, CompleteRegistration, EmailVerified, Register, RegistrationReference, Result, VerifyEmail,
)
from app.services.email import deliver
from app.services.registration import AUTHORIZATION_LIFETIME, RegistrationService, RequestLimited

ACCEPTED = "If eligible, a verification code will be sent. Wait 60 seconds before requesting another."
UNAVAILABLE = "Registration is temporarily unavailable."


class RegistrationRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def safe_handler(request: Request):
            try:
                response = await handler(request)
            except RequestValidationError as exc:
                # FastAPI's default validation response includes the submitted input.
                messages = {
                    "email": "Enter a valid email address.",
                    "first_name": "Enter a first name of up to 80 characters.",
                    "last_name": "Enter a last name of up to 80 characters.",
                    "password": "Use 15–128 characters and avoid a single repeated character.",
                    "confirm_password": "Enter the same password twice.",
                    "otp": "Enter the six-digit verification code.",
                }
                error = exc.errors()[0]
                field = error["loc"][-1]
                if error["type"] == "extra_forbidden":
                    message = "Unexpected request field."
                else:
                    message = messages.get(field, "Invalid registration or verification details.")
                response = JSONResponse({"message": message}, 422)
            except RequestLimited:
                response = JSONResponse({"message": "Too many requests. Try again later."}, 429)
            except (SQLAlchemyError, RegistrationUnavailable):
                response = JSONResponse({"message": UNAVAILABLE}, 503)
            response.headers["Cache-Control"] = "no-store"
            return response

        return safe_handler


class RegistrationUnavailable(Exception):
    pass


def service(request: Request, db: Session = Depends(get_db)) -> RegistrationService:
    if not settings.otp_hmac_secret or (
        settings.app_env == "production" and settings.email_provider != "smtp"
    ):
        raise RegistrationUnavailable
    # Refuse the unmigrated original before even opening a connection.
    database = db.get_bind().engine.url.database
    if database != ":memory:":
        original = PROJECT_ROOT / "kassenklar.db"
        path = Path(database)
        if path.resolve() == original.resolve() or (
            path.exists() and original.exists() and path.samefile(original)
        ):
            raise RegistrationUnavailable
    key = bytes.fromhex(settings.otp_hmac_secret.get_secret_value())
    return RegistrationService(db, key, request.client.host if request.client else "unknown")


router = APIRouter(
    prefix="/auth", tags=["Registration"], route_class=RegistrationRoute,
    responses={code: {"model": Result} for code in (422, 429, 503)},
)


def _issue(data, request, tasks, registration):
    reference, message = registration.issue(data)
    if message:
        # Send only after commit, outside the response path and the SQLite write lock.
        tasks.add_task(deliver, request.app.state.mailer, message)
    return Accepted(message=ACCEPTED, registration_id=reference)


@router.post("/register", status_code=202)
def register(data: Register, request: Request, tasks: BackgroundTasks,
             registration: RegistrationService = Depends(service)) -> Accepted:
    return _issue(data, request, tasks, registration)


@router.post("/resend-verification", status_code=202)
def resend(data: RegistrationReference, request: Request, tasks: BackgroundTasks,
           registration: RegistrationService = Depends(service)) -> Accepted:
    return _issue(data, request, tasks, registration)


@router.post("/verify-email", response_model=EmailVerified, responses={400: {"model": Result}})
def verify(data: VerifyEmail, registration: RegistrationService = Depends(service)):
    """Exchange a valid OTP for a single-use registration token. Keep it private."""
    token = registration.verify(data)
    if token is None:
        return JSONResponse({"message": "Invalid or expired verification code."}, 400)
    return EmailVerified(message="Email verified. Create your password to activate your account.",
                         registration_token=token, expires_in=int(AUTHORIZATION_LIFETIME.total_seconds()))


@router.post("/complete-registration", response_model=Result, responses={400: {"model": Result}})
def complete_registration(data: CompleteRegistration, registration: RegistrationService = Depends(service)):
    """Set and confirm the password within ten minutes of email verification."""
    if not registration.complete(data):
        return JSONResponse({"message": "Invalid or expired registration authorization."}, 400)
    return Result(message="Registration complete. Your account is active.")
