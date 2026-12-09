"""Start command for a single-container deploy (Render): apply the database migrations, then start the API.

    python -m app.render_start
"""
import os
import subprocess
import sys

subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)
port = os.environ.get("PORT", "8000")
os.execvp(sys.executable, [sys.executable, "-m", "uvicorn", "app.api.main:app", "--host", "0.0.0.0", "--port", port])
