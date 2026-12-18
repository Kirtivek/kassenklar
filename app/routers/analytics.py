from datetime import datetime

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Expense as ExpenseModel

router = APIRouter()


@router.get("/analytics/monthly-spending")
def get_monthly_spending(
    year: int | None = None,
    db: Session = Depends(get_db)
):
    selected_year = year if year is not None else datetime.now().year

    monthly_data = (
        db.query(
            func.strftime(
                "%m",
                ExpenseModel.created_at
            ).label("month"),
            func.sum(
                ExpenseModel.gross_amount
            ).label("total_spending")
        )
        .filter(
            func.strftime(
                "%Y",
                ExpenseModel.created_at
            ) == str(selected_year)
        )
        .group_by(
            func.strftime(
                "%m",
                ExpenseModel.created_at
            )
        )
        .all()
    )

    spending_by_month = {
        int(month): float(total or 0)
        for month, total in monthly_data
    }

    month_names = [
        "Jan", "Feb", "Mar", "Apr",
        "May", "Jun", "Jul", "Aug",
        "Sep", "Oct", "Nov", "Dec"
    ]

    result = []

    for month_number, month_name in enumerate(
        month_names,
        start=1
    ):
        result.append({
            "month": f"{selected_year}-{month_number:02d}",
            "month_name": month_name,
            "amount": spending_by_month.get(
                month_number, 0
            )
        })

    return result


# --------------------------------------------------
# DASHBOARD SUMMARY ANALYTICS
# --------------------------------------------------

@router.get("/analytics/summary")
def get_dashboard_summary(
    db: Session = Depends(get_db)
):
    summary = db.query(
        func.sum(
            ExpenseModel.gross_amount
        ).label("total_expenses"),

        func.sum(
            ExpenseModel.vat_amount
        ).filter(
            ExpenseModel.vat_known == True
        ).label("total_vat"),

        func.count(
            ExpenseModel.id
        ).label("total_transactions")

    ).first()

    return {
        "total_expenses": float(
            summary.total_expenses or 0
        ),
        "total_vat": float(
            summary.total_vat or 0
        ),
        "total_transactions": (
            summary.total_transactions or 0
        )
    }




@router.get("/analytics/category-spending")
def get_category_spending(db: Session = Depends(get_db)):

    # All available expense categories
    all_categories = [
        "Food & Drinks",
        "Education",
        "Health",
        "Home & Bills",
        "Transport",
        "Other",
    ]

    # Fetch spending totals from the database
    category_data = (
        db.query(
            ExpenseModel.category.label("category"),
            func.sum(ExpenseModel.gross_amount).label("amount")
        )
        .group_by(ExpenseModel.category)
        .all()
    )

    # Convert database results into a dictionary
    spending_by_category = {
        category: float(amount or 0)
        for category, amount in category_data
    }

    # Return all six categories, including zero-spending categories
    result = [
        {
            "category": category,
            "amount": round(
                spending_by_category.get(category, 0),
                2
            )
        }
        for category in all_categories
    ]

    return result
