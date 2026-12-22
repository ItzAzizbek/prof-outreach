"""Build the static demo into _site/: the real interface plus demo.js in place of the API."""

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "_site"
REPO_URL = "https://github.com/ItzAzizbek/prof-outreach"

NOTICE = f"""<div class="notice notice-warn" style="margin-bottom:var(--space-5)">
      This is a demo with made-up professors. No emails are sent, and a reload resets it.
      <a href="{REPO_URL}">Get the real app on GitHub</a></div>"""

# Saved keys can't be changed here, and empty key fields are hidden, so nobody pastes a real one.
DEMO_STYLE = """<style>
    .secret-actions, [data-secret][data-saved="false"] { display: none !important; }
  </style>"""

REPLACEMENTS = {
    "<title>Professor outreach</title>": "<title>Professor outreach demo</title>",
    'href="/static/app.css">': f'href="app.css">\n  {DEMO_STYLE}',
    '<div id="banner"': f'{NOTICE}\n    <div id="banner"',
    '<script src="/static/app.js" type="module"></script>':
        '<script src="demo.js" type="module"></script>\n  <script src="app.js" type="module"></script>',
}


def build() -> None:
    shutil.rmtree(SITE, ignore_errors=True)
    SITE.mkdir()
    page = (ROOT / "static/index.html").read_text()
    for old, new in REPLACEMENTS.items():
        if old not in page:
            raise SystemExit(f"static/index.html changed, update demo/build.py: {old!r} not found")
        page = page.replace(old, new)
    (SITE / "index.html").write_text(page)
    (SITE / ".nojekyll").touch()
    for source in ("static/app.css", "static/app.js", "demo/demo.js"):
        shutil.copy(ROOT / source, SITE)


if __name__ == "__main__":
    build()
    print(f"Demo built in {SITE}")
