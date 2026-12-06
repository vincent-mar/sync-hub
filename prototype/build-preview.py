"""Generate the self-contained, open-in-browser M0 prototype."""
import json
from pathlib import Path

root = Path(__file__).resolve().parent
template = (root / "index.html").read_text(encoding="utf-8")
style = (root / "styles.css").read_text(encoding="utf-8")
shared = (root / "folder-drag.js").read_text(encoding="utf-8").removeprefix("export ")
script = (root / "app.js").read_text(encoding="utf-8")
script = shared + script.removeprefix('import { bindFolderDrag } from "./folder-drag.js";')
resources = {
    path.stem: json.loads(path.read_text(encoding="utf-8"))
    for path in sorted((root / "locales").glob("*.json"))
}
embedded = json.dumps(resources, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
html = template.replace('<link rel="stylesheet" href="styles.css">', f"<style>\n{style}</style>")
html = html.replace(
    '<script type="module" src="app.js"></script>',
    f'<script type="application/json" data-locales>{embedded}</script>\n'
    f'  <script type="module">\n{script}</script>',
)
(root / "preview.html").write_text(html, encoding="utf-8")
