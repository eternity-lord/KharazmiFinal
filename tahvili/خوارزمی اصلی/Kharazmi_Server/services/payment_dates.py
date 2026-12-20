"""Shared date policy for creating and correcting received-payment receipts."""
import datetime

from fastapi import HTTPException

from today_summary import parse_project_date


def validate_payment_date(value: str) -> None:
    day = parse_project_date(value)
    if day is None:
        raise HTTPException(status_code=400, detail="فرمت تاریخ پرداخت معتبر نیست (yyyy/MM/dd)")
    # Keep the existing one-day tolerance for client/server timezone differences.
    if day > datetime.date.today() + datetime.timedelta(days=1):
        raise HTTPException(status_code=400, detail="تاریخ پرداخت نمی‌تواند در آینده باشد")
