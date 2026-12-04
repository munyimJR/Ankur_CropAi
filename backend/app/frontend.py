"""Serve the built React app from the API process (single-container deployment).

Enabled only when FRONTEND_DIST points at a Vite `dist` folder. Rules:
  * API, docs and health routes are registered first and always win.
  * Unknown /api/... paths stay JSON 404s; they are never answered with the HTML shell.
  * A missing file with an extension (a stale /assets/x.js) is a 404, never HTML posing as JS.
  * Anything else is a client-side route, so index.html is returned (React Router takes over).
  * Paths are resolved and must stay inside the dist folder (no traversal, no symlink escape).
"""
import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import Response

logger = logging.getLogger(__name__)

# The shell loads only same-origin scripts, styles, fonts and images. Inline style attributes are
# used by the UI libraries, hence 'unsafe-inline' for styles only (never for scripts).
CONTENT_SECURITY_POLICY = "; ".join([
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob:",
    "font-src 'self' data:",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
])

# Never answered with the SPA shell, even though they have no matching route.
RESERVED_FIRST_SEGMENTS = {"api", "health", "uploads"}

_CONTENT_TYPES = {
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".json": "application/json",
    ".svg": "image/svg+xml",
    ".webp": "image/webp",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".ico": "image/x-icon",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
    ".txt": "text/plain; charset=utf-8",
    ".map": "application/json",
}


def mount_frontend(app: FastAPI, dist: Path) -> bool:
    """Register the catch-all that serves the SPA. Returns False (and warns) if `dist` is unusable."""
    root = Path(dist).resolve()
    index_path = root / "index.html"
    if not index_path.is_file():
        logger.warning("FRONTEND_DIST=%s has no index.html; the web app will not be served.", root)
        return False
    index_html = index_path.read_bytes()

    def respond_file(path: Path, relative: str) -> Response:
        # Vite fingerprints everything under assets/, so it can be cached forever.
        cache = "public, max-age=31536000, immutable" if relative.startswith("assets/") else "public, max-age=86400"
        return Response(
            path.read_bytes(),
            media_type=_CONTENT_TYPES.get(path.suffix.lower(), "application/octet-stream"),
            headers={"Cache-Control": cache},
        )

    @app.api_route("/{full_path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def serve_frontend(full_path: str):
        if full_path.split("/", 1)[0] in RESERVED_FIRST_SEGMENTS:
            raise HTTPException(status_code=404, detail="Not found")
        if full_path:
            candidate = (root / full_path).resolve()
            if root in candidate.parents and candidate.is_file():
                return respond_file(candidate, full_path)
            if Path(full_path).suffix:
                raise HTTPException(status_code=404, detail="Not found")
        return Response(
            index_html,
            media_type="text/html; charset=utf-8",
            headers={
                "Cache-Control": "no-cache",
                "Content-Security-Policy": CONTENT_SECURITY_POLICY,
            },
        )

    logger.info("Serving the web app from %s", root)
    return True
