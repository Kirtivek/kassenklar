"""Shared rolling rate events. Caller holds the SQLite write lock."""
import hmac
from datetime import timedelta
from math import ceil

from sqlalchemy import delete, select

from app.models import RegistrationRateEvent as Event

HOUR = timedelta(hours=1)
WINDOW = timedelta(minutes=15)


class RequestLimited(Exception):
    def __init__(self, retry_after=60):
        self.retry_after = retry_after


def prune(db, now):
    db.execute(delete(Event).where(Event.created_at <= now - HOUR))


def delay(db, bucket, limit, now, window):
    oldest = db.scalar(select(Event.created_at).where(
        Event.bucket == bucket, Event.created_at > now - window
    ).order_by(Event.created_at.desc()).offset(limit - 1).limit(1))
    return max(1, ceil((oldest + window - now).total_seconds())) if oldest else 0


def charge(db, bucket, limit, now):
    if delay(db, bucket, limit, now, HOUR):
        return False
    db.add(Event(bucket=bucket, created_at=now))
    return True


def reserve(db, key, ip, identity, now, *, reauth=False):
    """Charge IP attempts even if account-limited. Hold failure slots until success."""
    def bucket(purpose, data):
        return hmac.digest(key, f"limits:{purpose}\0{data}".encode(), "sha256")

    prune(db, now)
    address = bucket("ip", ip)
    retry = max(delay(db, address, 30, now, WINDOW), delay(db, address, 100, now, HOUR))
    if retry:
        return retry, []
    db.add(Event(bucket=address, created_at=now))
    buckets = ([bucket("reauth", identity)] if reauth else
               [bucket("login", identity), bucket("pair", f"{ip}\0{identity}")])
    retry = max(delay(db, item, 5, now, WINDOW) for item in buckets)
    if retry:
        return retry, []
    slots = [Event(bucket=item, created_at=now) for item in buckets]
    db.add_all(slots)
    db.flush()
    return 0, [(slot.id, slot.bucket, now) for slot in slots]


def release(db, slots):
    for event_id, bucket, created in slots:
        db.execute(delete(Event).where(Event.id == event_id, Event.bucket == bucket,
                                       Event.created_at == created))
