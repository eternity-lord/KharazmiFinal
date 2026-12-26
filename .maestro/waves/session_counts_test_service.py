"""Pin the report clock and simulate an outage only in the throwaway emulator service."""
import asyncio
import os
from datetime import datetime
from pathlib import Path

from starlette.responses import JSONResponse

from main import app as application
from routers import session_counts
from today_summary import jalali_to_gregorian

session_counts.now_tehran = lambda: datetime.combine(jalali_to_gregorian(1404, 2, 3), datetime.min.time())
fault = Path(os.environ['RUNNER_TEMP']) / 'session-counts-unavailable'


async def app(scope, receive, send):
    if (scope['type'] == 'http' and scope['method'] == 'GET'
            and scope['path'] == '/reports/session-counts' and fault.exists()):
        await asyncio.sleep(12)  # Give UIAutomator time to observe the loading state.
        await JSONResponse({'detail': 'Synthetic report outage'}, status_code=503)(scope, receive, send)
        return
    await application(scope, receive, send)
