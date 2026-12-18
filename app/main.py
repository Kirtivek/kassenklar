from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.routers import analytics, auth, expenses
from app.services.email import create_mailer


def create_app() -> FastAPI:
    application = FastAPI(
        title="KassenKlar",
        description="Expense and VAT Tracking API",
        version="1.0.0",
    )
    application.state.mailer = create_mailer(settings)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.frontend_origin],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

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
    application.include_router(expenses.router)
    application.include_router(analytics.router)
    return application


app = create_app()
