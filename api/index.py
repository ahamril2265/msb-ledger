"""Vercel entry point: exposes the FastAPI app (backend/main.py) as a Python serverless function.
Every /api/* request is routed here by vercel.json; the web screens are served as static files."""
import os, sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'backend'))

from main import app  # noqa: E402,F401  (Vercel looks for a module-level `app`)
