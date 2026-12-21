"""Cookie authentication endpoints. Keep credential inputs out of error responses."""
from fastapi import APIRouter, Depends, Header, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, Field
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.auth_schemas import Credential, Customer, Login
from app.database import get_db
from app.models import utc_now
from app.registration_schemas import Result
from app.services import sessions
from app.services.csrf import Browser, Forbidden, LIFETIME
from app.services.diagnostics import CsrfFailure, Revocation, csrf_failed, revocation_summary
from app.services.login import authenticate, InvalidCredentials
from app.services.rate_limits import RequestLimited
from app.services.security import Unavailable, require_isolated_database, write


class SessionRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def safe_handler(request: Request):
            def error(status, message, headers=None):
                return JSONResponse({"message": message}, status, headers=headers)

            try:
                response = await handler(request)
            except RequestValidationError:
                response = error(422, "Invalid request details.")
            except Forbidden as exc:
                csrf_failed(exc.reason)
                response = error(403, "Request verification failed.")
            except InvalidCredentials:
                response = error(401, "Invalid email address or password.")
            except sessions.AuthenticationRequired:
                response = error(401, "Authentication required.")
            except sessions.ReauthenticationRequired:
                response = error(403, "Please confirm your password to continue.")
            except RequestLimited as exc:
                response = error(429, "Too many requests. Please try again later.",
                                 {"Retry-After": str(exc.retry_after)})
            except (SQLAlchemyError, Unavailable):
                response = error(503, "Authentication is temporarily unavailable.")
            response.headers["Cache-Control"] = "no-store"
            return response

        return safe_handler


class CsrfResult(BaseModel):
    csrf_token: str = Field(repr=False)
    expires_in: int


def browser(request: Request, db: Session = Depends(get_db)) -> Browser:
    require_isolated_database(db)
    return Browser.from_request(request)


def csrf_header(x_csrf_token: str = Header(
    description="Use GET /auth/csrf in this browser. Fetch again after login or rotation."
)) -> str:
    if not x_csrf_token:
        raise Forbidden(CsrfFailure.HEADER_MISSING)
    return x_csrf_token


router = APIRouter(
    prefix="/auth", tags=["Sessions"], route_class=SessionRoute,
    responses={code: {"model": Result} for code in (401, 403, 422, 429, 503)},
)


@router.get("/csrf")
def csrf(response: Response, client: Browser = Depends(browser), db: Session = Depends(get_db)) -> CsrfResult:
    """Get a short-lived CSRF proof. Never share it or copy generated curl commands."""
    with db.begin():
        now = utc_now()
        proof = client.issue(response, client.current(db, now), now)
    return CsrfResult(csrf_token=proof, expires_in=LIFETIME)


@router.post("/login")
def login(data: Login, response: Response, client: Browser = Depends(browser),
          proof: str = Depends(csrf_header), db: Session = Depends(get_db)) -> Result:
    """Use a disposable test password in Swagger. The browser manages the HttpOnly cookie."""
    token = authenticate(db, client, proof, data.password.get_secret_value(), data.identity)
    client.authenticated(response, token)
    return Result(message="Login successful.")


@router.get("/me")
def me(client: Browser = Depends(browser), db: Session = Depends(get_db)) -> Customer:
    with write(db, utc_now) as now:
        current = client.current(db, now)
        if current is None:
            raise sessions.AuthenticationRequired
        sessions.touch(current, now)
        user = current.user
        profile = user.profile
        return Customer(id=user.id, email=user.email, email_verified=True,
                        first_name=profile.first_name if profile else None,
                        last_name=profile.last_name if profile else None)


@router.post("/reauthenticate")
def reauthenticate(data: Credential, response: Response, client: Browser = Depends(browser),
                   proof: str = Depends(csrf_header), db: Session = Depends(get_db)) -> Result:
    """Confirm this account's password. Obtain a fresh CSRF proof after rotation."""
    token = authenticate(db, client, proof, data.password.get_secret_value())
    client.authenticated(response, token)
    return Result(message="Authentication confirmed.")


def _logout(response, client, proof, db, *, all_devices):
    with revocation_summary() as changes, write(db, utc_now) as now:
        current = client.current(db, now)
        if all_devices and current is None:
            raise sessions.AuthenticationRequired
        client.verify(proof, current, now)
        if all_devices:
            if now - current.created_at >= sessions.RECENT:
                raise sessions.ReauthenticationRequired
            count = sessions.revoke_all(db, current.user_id, now)
            if changes is not None and count > 0:
                changes[Revocation.LOGOUT_ALL] = count
        elif current:
            current.revoked_at = now
            if changes is not None:
                changes[Revocation.LOGOUT] = 1
    client.clear(response, client.session_name)
    client.clear(response, client.preauth_name)


@router.post("/logout", status_code=204)
def logout(response: Response, client: Browser = Depends(browser),
           proof: str = Depends(csrf_header), db: Session = Depends(get_db)):
    """Sign out this browser. Fetch a fresh CSRF proof even when already signed out."""
    _logout(response, client, proof, db, all_devices=False)


@router.post("/logout-all", status_code=204)
def logout_all(response: Response, client: Browser = Depends(browser),
               proof: str = Depends(csrf_header), db: Session = Depends(get_db)):
    """Requires authentication within the last 15 minutes."""
    _logout(response, client, proof, db, all_devices=True)
