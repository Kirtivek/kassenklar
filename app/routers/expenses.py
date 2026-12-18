from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.calculations import calculate_vat
from app.database import get_db
from app.models import Expense as ExpenseModel
from app.schemas import Expense

router = APIRouter()


@router.post("/expenses")
def add_expense(
    expense: Expense,
    db: Session = Depends(get_db)
):
    # The user enters the total amount paid, including VAT
    total_amount = expense.total_amount

    new_expense = ExpenseModel(
        description=expense.description,
        category=expense.category,
        category_detail=(
            expense.description
            if expense.category == "Other"
            else None
        ),
        net_amount=total_amount,
        vat_rate=0,
        vat_amount=0,
        vat_known=False,
        gross_amount=total_amount
    )

    db.add(new_expense)
    db.commit()
    db.refresh(new_expense)

    return {
        "message": "Expense saved successfully",
        "id": new_expense.id,
        "description": new_expense.description,
        "category": new_expense.category,
        "category_detail": new_expense.category_detail,
        "total_amount": str(new_expense.gross_amount),
        "gross_amount": str(new_expense.gross_amount),
        "created_at": (
            new_expense.created_at.isoformat()
            if new_expense.created_at
            else None
        )
    }

# --------------------------------------------------
# GET ALL EXPENSES
# --------------------------------------------------

@router.get("/expenses")
def get_expenses(
    category: str | None = None,
    db: Session = Depends(get_db)
):
    query = db.query(ExpenseModel)

    if category:
        query = query.filter(
            ExpenseModel.category.ilike(category)
        )

    expenses = query.order_by(
        ExpenseModel.created_at.desc()
    ).all()

    result = []

    for expense in expenses:
        result.append({
            "id": expense.id,
            "description": expense.description,
            "category": expense.category,
            "category_detail": expense.category_detail,
            "net_amount": str(expense.net_amount),
            "vat_rate": str(expense.vat_rate),
            "vat_amount": str(expense.vat_amount),
            "gross_amount": str(expense.gross_amount),
            "created_at": (
                expense.created_at.isoformat()
                if expense.created_at
                else None
            )
        })

    return result


# --------------------------------------------------
# UPDATE EXPENSE
# --------------------------------------------------

@router.put("/expenses/{expense_id}")
def update_expense(
    expense_id: int,
    updated_data: Expense,
    db: Session = Depends(get_db)
):
    expense = db.query(ExpenseModel).filter(
        ExpenseModel.id == expense_id
    ).first()

    if expense is None:
        raise HTTPException(
            status_code=404,
            detail="Expense not found"
        )

    calculation = calculate_vat(
        updated_data.net_amount,
        updated_data.vat_rate
    )

    expense.description = updated_data.description
    expense.category = updated_data.category
    expense.net_amount = calculation["net_amount"]
    expense.vat_rate = calculation["vat_rate"]
    expense.vat_amount = calculation["vat_amount"]
    expense.gross_amount = calculation["gross_amount"]

    db.commit()
    db.refresh(expense)

    return {
        "message": "Expense updated successfully",
        "id": expense.id,
        "description": expense.description,
        "category": expense.category,
        "net_amount": str(expense.net_amount),
        "vat_rate": str(expense.vat_rate),
        "vat_amount": str(expense.vat_amount),
        "gross_amount": str(expense.gross_amount),
        "created_at": (
            expense.created_at.isoformat()
            if expense.created_at
            else None
        )
    }


# --------------------------------------------------
# DELETE EXPENSE
# --------------------------------------------------

@router.delete("/expenses/{expense_id}")
def delete_expense(
    expense_id: int,
    db: Session = Depends(get_db)
):
    expense = db.query(ExpenseModel).filter(
        ExpenseModel.id == expense_id
    ).first()

    if expense is None:
        raise HTTPException(
            status_code=404,
            detail="Expense not found"
        )

    db.delete(expense)
    db.commit()

    return {
        "message": "Expense deleted successfully",
        "id": expense_id
    }
