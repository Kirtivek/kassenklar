from datetime import datetime, timezone
from decimal import Decimal

import pytest

from app.models import Expense


@pytest.mark.anyio
async def test_empty_workspace(client):
    assert (await client.get("/expenses")).json() == []
    assert (await client.get("/analytics/summary")).json() == {
        "total_expenses": 0, "total_vat": 0, "total_transactions": 0,
    }
    categories = (await client.get("/analytics/category-spending")).json()
    assert len(categories) == 6
    assert all(item["amount"] == 0 for item in categories)


@pytest.mark.anyio
async def test_create_filter_and_delete(client):
    data = {"description": "Notebook", "category": "Other", "total_amount": 12.50}
    response = await client.post("/expenses", json=data)
    assert response.status_code == 200
    created = response.json()
    assert created["category_detail"] == "Notebook"
    assert created["total_amount"] == created["gross_amount"] == "12.50"
    assert (await client.get("/expenses?category=Transport")).json() == []
    row, = (await client.get("/expenses?category=other")).json()
    assert row["id"] == created["id"]
    assert row["description"] == "Notebook"
    assert row["created_at"]
    assert Decimal(row["vat_amount"]) == 0
    assert (await client.get("/analytics/summary")).json()["total_expenses"] == 12.50
    assert (await client.delete(f"/expenses/{row['id']}")).status_code == 200
    assert (await client.get("/expenses")).json() == []


@pytest.mark.anyio
async def test_validation_and_missing_expense(client):
    data = {"description": "Coffee", "category": "Food & Drinks", "total_amount": 0}
    assert (await client.post("/expenses", json=data)).status_code == 422
    assert (await client.put("/expenses/999", json={**data, "total_amount": 1})).status_code == 404
    assert (await client.delete("/expenses/999")).status_code == 404


@pytest.mark.anyio
async def test_analytics_across_years_and_vat_status(client, sessions):
    # Synthetic fixtures only. No records are copied from the application database.
    with sessions() as db:
        for year, known in [(2024, True), (2025, False)]:
            db.add(Expense(
                description="Example", category="Education",
                net_amount=10, vat_rate=0.1, vat_amount=1, vat_known=known,
                gross_amount=11, created_at=datetime(year, 3, 10, tzinfo=timezone.utc),
            ))
        db.commit()

    assert (await client.get("/analytics/summary")).json() == {
        "total_expenses": 22, "total_vat": 1, "total_transactions": 2,
    }
    monthly = (await client.get("/analytics/monthly-spending?year=2024")).json()
    assert len(monthly) == 12
    assert monthly[2] == {"month": "2024-03", "month_name": "Mar", "amount": 11}
    assert sum(item["amount"] for item in monthly) == 11
    categories = (await client.get("/analytics/category-spending")).json()
    assert {"category": "Education", "amount": 22} in categories
