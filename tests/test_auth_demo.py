from datetime import timedelta

from app.models import User, utc_now
from app.services import sessions as service
from registration_demo import status_rows


def test_private_status_counts(sessions, customer):
    customer()
    now = utc_now()
    with sessions.begin() as db:
        user = db.query(User).one()
        connection = db.connection().connection.driver_connection
        assert status_rows(connection, now)[0][-5:] == (0, 0, 0, 0, 0)
        for minutes in (0, 10, 20):
            service.issue(db, b"x" * 32, user.id, now + timedelta(minutes=minutes))
            db.flush()
        max(user.sessions, key=lambda row: row.created_at).revoked_at = now + timedelta(minutes=21)
        db.flush()
        rows = status_rows(connection, now + timedelta(minutes=30))
        assert rows[0][-5:] == (1, 1, 1, 0, 3)
        user.status = "disabled"
        db.flush()
        assert status_rows(connection, now + timedelta(minutes=30))[0][-5:] == (0, 1, 1, 1, 3)
