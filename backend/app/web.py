"""Same-origin React and FastAPI routes for the single-container host."""

from collections import deque
from pathlib import Path
from time import monotonic

from fastapi import Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.ingestion import MAX_BYTES
from app.main import app

STATIC = Path(__file__).resolve().parents[1] / "static"
attempts: deque[float] = deque()


@app.middleware("http")
async def web_limits(request: Request, call_next):
    if request.method == "POST":
        length = request.headers.get("content-length", "")
        if not length.isdecimal():
            return JSONResponse({"detail": "Content length required."}, status_code=411)
        if int(length) > MAX_BYTES + 1024 * 1024:
            return JSONResponse({"detail": "Upload exceeds the server limit."}, status_code=413)
        if request.url.path.rstrip("/") == "/api/v1/auth/login":
            now = monotonic()
            while attempts and attempts[0] <= now - 60:
                attempts.popleft()
            if len(attempts) >= 12:
                return JSONResponse(
                    {"detail": "Too many sign-in attempts. Wait one minute."},
                    status_code=429,
                    headers={"Retry-After": "60"},
                )
            attempts.append(now)
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@app.get("/ready", include_in_schema=False)
def ready():
    # Startup verifies both DB roles. Avoid waking a sleeping database on every probe.
    return {"status": "ready"}


def index():
    return FileResponse(STATIC / "index.html")


for path in (
    "/",
    "/sources",
    "/datasets",
    "/quality",
    "/matching",
    "/approvals",
    "/analytics",
    "/operations",
    "/members",
):
    app.add_api_route(path, index, methods=["GET", "HEAD"], include_in_schema=False)
app.mount("/assets", StaticFiles(directory=STATIC / "assets"), name="assets")
