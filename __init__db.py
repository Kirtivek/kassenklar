
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text

from app.core.config import PROJECT_ROOT
from app.database import engine

# Never run create_all against a legacy ledger. It would create unversioned
# account tables without adding the expense foreign key.
if not inspect(engine).has_table("expenses"):
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    if engine.url.database == ":memory:":
        with engine.connect() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
    else:
        command.upgrade(config, "head")

# Get the existing column names
inspector = inspect(engine)
columns = {
    column["name"]
    for column in inspector.get_columns("expenses")
}

# Add created_at if it is missing
if "created_at" not in columns:
    with engine.begin() as connection:
        connection.execute(
            text("ALTER TABLE expenses ADD COLUMN created_at DATETIME")
        )

        connection.execute(
            text(
                "UPDATE expenses "
                "SET created_at = CURRENT_TIMESTAMP "
                "WHERE created_at IS NULL"
            )
        )

    print("created_at column added successfully!")
else:
    print("created_at column already exists!")

# Verify the final table structure
inspector = inspect(engine)

print("Database location:", engine.url.database)
print("Expenses table columns:")

for column in inspector.get_columns("expenses"):
    print(column["name"])
