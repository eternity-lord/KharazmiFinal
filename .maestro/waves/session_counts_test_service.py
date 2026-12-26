"""Pin only the report's clock in the isolated two-edition emulator fixture."""
from datetime import datetime

from main import app  # noqa: F401 -- Uvicorn entry point
from routers import session_counts
from today_summary import jalali_to_gregorian

session_counts.now_tehran = lambda: datetime.combine(jalali_to_gregorian(1404, 2, 3), datetime.min.time())
