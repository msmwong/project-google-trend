"""Static dashboard HTML builder injecting presets_payload.json safely into templates/dashboard.html."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from google_trends.config import (
    DASHBOARD_TEMPLATE_PATH,
    DIST_DIR,
    PRESETS_PAYLOAD_PATH,
)

PAYLOAD_TOKEN = "__PRESETS_PAYLOAD_JSON__"
ALT_PAYLOAD_TOKEN = "/*__PRESETS_PAYLOAD_JSON__*/"

_SCRIPT_TAG_RE = re.compile(
    r'(<script\s+[^>]*id=["\']presets-payload["\'][^>]*>)(.*?)(</script>)',
    flags=re.IGNORECASE | re.DOTALL,
)

_BOOTSTRAP_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Project Google Trend — Dashboard</title>
</head>
<body>
  <main style="font-family: system-ui, sans-serif; max-width: 960px; margin: 2rem auto; padding: 0 1rem;">
    <h1>Project Google Trend</h1>
    <p>Dashboard template bootstrap (awaiting full <code>templates/dashboard.html</code>).</p>
    <pre id="summary"></pre>
  </main>
  <script id="presets-payload" type="application/json">__PRESETS_PAYLOAD_JSON__</script>
  <script>
    const payload = JSON.parse(document.getElementById("presets-payload").textContent);
    document.getElementById("summary").textContent = JSON.stringify({
      generated_at_utc: payload.generated_at_utc,
      presets: (payload.presets || []).map(p => ({ id: p.id, title: p.title, keywords: p.keywords }))
    }, null, 2);
  </script>
</body>
</html>
"""


def serialize_safe_json_for_script(payload: dict[str, Any]) -> str:
    """Serialize payload strictly (no NaN/Inf) and escape closing script / HTML comment tokens."""
    raw = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return (
        raw.replace("</", "<\\/")
        .replace("<!--", "\\u003c!--")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def inject_payload_into_html(template_html: str, payload: dict[str, Any]) -> str:
    """Inject `payload` into `template_html` safely via presets-payload script tag or single placeholder."""
    safe_json = serialize_safe_json_for_script(payload)

    def _replace_script(match: re.Match[str]) -> str:
        return f"{match.group(1)}{safe_json}{match.group(3)}"

    replaced, count = _SCRIPT_TAG_RE.subn(_replace_script, template_html, count=1)
    if count > 0:
        return replaced

    if PAYLOAD_TOKEN in template_html:
        return template_html.replace(PAYLOAD_TOKEN, safe_json, 1)
    if ALT_PAYLOAD_TOKEN in template_html:
        return template_html.replace(ALT_PAYLOAD_TOKEN, safe_json, 1)

    # Fallback: inject before </body>
    script_block = (
        f'<script id="presets-payload" type="application/json">{safe_json}</script>'
    )
    if "</body>" in template_html:
        return template_html.replace("</body>", f"{script_block}\n</body>", 1)
    return template_html + "\n" + script_block


def load_presets_payload(payload_path: Path | None = None) -> dict[str, Any]:
    """Load `presets_payload.json` from disk."""
    path = Path(payload_path) if payload_path is not None else PRESETS_PAYLOAD_PATH
    if not path.exists():
        raise FileNotFoundError(
            f"Presets payload not found at {path}. Run `gtrends-dash build-presets` first."
        )
    return json.loads(path.read_text(encoding="utf-8"))


def render_dashboard_html(
    payload: dict[str, Any] | None = None,
    payload_path: Path | None = None,
    template_path: Path | None = None,
) -> str:
    """Render the complete HTML dashboard string with embedded presets payload."""
    data = payload if payload is not None else load_presets_payload(payload_path)
    tpl_path = Path(template_path) if template_path is not None else DASHBOARD_TEMPLATE_PATH
    if tpl_path.exists():
        template_html = tpl_path.read_text(encoding="utf-8")
    else:
        template_html = _BOOTSTRAP_TEMPLATE
    return inject_payload_into_html(template_html, data)


def build_dashboard(
    payload: dict[str, Any] | None = None,
    payload_path: Path | None = None,
    template_path: Path | None = None,
    dist_dir: Path | None = None,
) -> tuple[Path, Path]:
    """Render and write both `dist/google_trends_dashboard.html` and `dist/index.html`."""
    html = render_dashboard_html(
        payload=payload,
        payload_path=payload_path,
        template_path=template_path,
    )
    out_dir = Path(dist_dir) if dist_dir is not None else DIST_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    main_path = out_dir / "google_trends_dashboard.html"
    index_path = out_dir / "index.html"
    main_path.write_text(html, encoding="utf-8")
    index_path.write_text(html, encoding="utf-8")
    return main_path, index_path
