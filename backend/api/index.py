import os
import sys

# Ensure backend root is importable on Vercel Python Functions
BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

# Guarantee writable storage directories in serverless environments
if os.environ.get("VERCEL"):
    os.environ.setdefault("STORAGE_DIR", "/tmp/storage")
    os.environ.setdefault("CACHE_DIR", "/tmp/cache")

from app.main import app  # noqa: E402, F401
