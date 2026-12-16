"""Vercel entry point: exposes the FastAPI app (backend/main.py) as a Python serverless function.

Vercel sends every request here (API and web screens; the built screens in frontend/dist are bundled with the
function and served by main.py). If the app cannot start, a plain page explains why instead of Vercel's bare
FUNCTION_INVOCATION_FAILED, so a missing setting is easy to spot. The message names the problem only; it never
contains setting values."""
import os, sys, traceback

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'backend'))

try:
    from main import app  # noqa: E402,F401  (Vercel looks for a module-level `app`)
except Exception as exc:  # show why the app could not start
    traceback.print_exc()   # full detail goes to the Vercel function log
    _reason = f'{type(exc).__name__}: {exc}'

    async def app(scope, receive, send):  # minimal ASGI app
        if scope['type'] != 'http':
            return
        body = ('MSB Ledger could not start.\n\n' + _reason +
                '\n\nCheck the Environment Variables in Vercel (Production): DATABASE_URL and MSB_SECRET, then redeploy.\n').encode()
        await send({'type': 'http.response.start', 'status': 500, 'headers': [(b'content-type', b'text/plain; charset=utf-8')]})
        await send({'type': 'http.response.body', 'body': body})
