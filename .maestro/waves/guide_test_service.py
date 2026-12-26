"""Inject one upstream error into the disposable guide journey, not the product."""
import os
from pathlib import Path

from starlette.responses import JSONResponse

from main import app as application

fault = Path(os.environ['RUNNER_TEMP']) / 'screens11-contacts-unavailable'


async def app(scope, receive, send):
    if (scope['type'] == 'http' and scope['method'] == 'GET'
            and scope['path'] == '/messages/contacts' and fault.exists()):
        await JSONResponse({'detail': 'Synthetic contacts outage'}, status_code=503)(scope, receive, send)
        return
    await application(scope, receive, send)
