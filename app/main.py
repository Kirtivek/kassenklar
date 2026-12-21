from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.routers import analytics, auth, expenses, sessions
from app.services.diagnostics import AuthenticationDiagnostics, History
from app.services.email import create_mailer


def create_app(*, demo_port: int | None = None) -> FastAPI:
    application = FastAPI(
        title="KassenKlar",
        description="Expense and VAT Tracking API",
        version="1.0.0",
    )
    application.state.session_settings = settings
    application.state.cookie_names = settings.cookie_names(demo_port=demo_port)
    application.state.mailer = create_mailer(settings)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.frontend_origin],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Content-Type", "X-CSRF-Token"],
    )

    if settings.app_env == "development":
        application.state.auth_history = History()
        application.add_middleware(AuthenticationDiagnostics, history=application.state.auth_history)

    if settings.app_env == "production":
        from fastapi.responses import JSONResponse

        @application.middleware("http")
        async def https_only(request, call_next):
            if request.url.scheme != "https":
                return JSONResponse({"message": "HTTPS required."}, 403, headers={"Cache-Control": "no-store"})
            return await call_next(request)

    @application.get("/")
    def home():
        return {
            "message": "Welcome to KassenKlar!",
            "status": "Application is running",
        }

    @application.get("/health")
    def health_check():
        return {"status": "healthy"}

    application.include_router(auth.router)
    application.include_router(sessions.router)
    application.include_router(expenses.router)
    application.include_router(analytics.router)
    return application


app = create_app()
