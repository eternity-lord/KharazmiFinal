"""Route-specific temporary failures, only for the disposable focused UI fixture."""
import os
from pathlib import Path
from urllib.parse import parse_qs

from starlette.responses import JSONResponse

from main import app as application

root = Path(os.environ['RUNNER_TEMP'])


async def app(scope, receive, send):
    if scope['type'] == 'http':
        method, path = scope['method'], scope['path']
        search = parse_qs(scope['query_string'].decode()).get('search')
        marker = None
        if method == 'GET' and path == '/admin/transactions/list' and search == ['FocusRetryPayment']:
            marker = 'transaction'
        elif method == 'POST' and path == '/attendance/get_history':
            marker = 'history'
        if marker and (root / f'focused-{marker}-outage').exists():
            await JSONResponse({'detail': 'Synthetic upstream outage'}, status_code=503)(scope, receive, send)
            return
    await application(scope, receive, send)
