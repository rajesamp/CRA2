"""Signed-in document response for an existing chat cooldown."""
from base64 import b64encode
from hashlib import sha256

from starlette.datastructures import Headers
from starlette.responses import HTMLResponse


def is_workspace_navigation(scope):
    """Fetch metadata chooses the presentation only. IAP has already verified the user."""
    if scope["method"] != "GET" or scope["path"] != "/":
        return False
    headers = Headers(scope=scope)
    if (headers.get("sec-fetch-mode") != "navigate"
            or headers.get("sec-fetch-dest") != "document"
            or any(key in headers for key in ("sec-purpose", "purpose", "x-moz", "x-purpose"))):
        return False
    for item in headers.get("accept", "").lower().split(","):
        media, *params = item.split(";")
        if media.strip() == "text/html":
            for param in params:
                name, _, value = param.partition("=")
                if name.strip() == "q":
                    try:
                        return 0 < float(value) <= 1
                    except ValueError:
                        return False
            return True
    return False


_STYLE = """
body { margin: 0; background: #1b2235; color: #e6edfb; font: 1rem/1.55 system-ui, sans-serif; }
main { max-width: 32rem; margin: 16vh auto 0; padding: 1.5rem; }
h1 { margin: 0; font-size: clamp(1.75rem, 5vw, 2.5rem); line-height: 1.15; }
p { color: #c2cfe4; }
a { display: inline-block; padding: .75rem 1.25rem; color: #162036; background: #a6cbff;
    font-weight: 600; border-radius: .5rem; }
a:focus-visible { outline: 3px solid white; outline-offset: 4px; }
"""
_STYLE_HASH = b64encode(sha256(_STYLE.encode()).digest()).decode()


def cooldown_page(seconds: int):
    unit = "second" if seconds == 1 else "seconds"
    return HTMLResponse(f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>CRA2 · Rate limit</title>
  <style>{_STYLE}</style>
</head>
<body>
  <main>
    <h1>You've been rate limited by CRA2 app</h1>
    <p>Wait {seconds} {unit}, then try again.</p>
    <a href="/">Try again</a>
  </main>
</body>
</html>""", status_code=541, headers={
        "Retry-After": str(seconds),
        "Cache-Control": "private, no-store",
        "Content-Security-Policy": (
            f"default-src 'none'; style-src 'sha256-{_STYLE_HASH}'; "
            "base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
        ),
        "Referrer-Policy": "no-referrer",
        "X-Content-Type-Options": "nosniff",
    })
