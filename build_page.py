"""Makes page/index.html: the practice version as one self contained file.

Some hosts show a page in a sealed frame that blocks separate script, font and data files, so everything goes inside.
"""
import base64
import json
import re
from pathlib import Path

root = Path(__file__).parent
static = root / "static"
read = lambda path: path.read_text(encoding="utf-8")
ORDER = ("words", "ui", "scene", "practice", "server", "desks", "staff", "worker", "trace", "main")


def wrap(name):
    """One module becomes one function that returns what the module exported."""
    code = read(static / "js" / f"{name}.js")
    code = re.sub(r"^import (\{[^}]*\}) from '\./(\w+)\.js';$", r"const \1 = from_\2;", code, flags=re.M)
    out = re.findall(r"^export (?:async )?(?:const|class|function) ([\w$]+)", code, flags=re.M)
    code = re.sub(r"^export ", "", code, flags=re.M)
    assert not re.search(r"^(import|export)\b", code, flags=re.M), name
    return f"const from_{name} = (() => {{\n{code}\nreturn {{ {', '.join(out)} }};\n}})();"


def font(match):
    return f"url(data:font/woff2;base64,{base64.b64encode((static / match.group(1)).read_bytes()).decode()})"


style = re.sub(r"url\((fonts/[^)]+)\)", font, read(static / "wusul.css"))
data = {name: json.loads(read(root / "data" / f"{name}.json")) for name in ("clinics", "red_flags", "visit_words")}
script = f"const WUSUL_DATA = {json.dumps(data, ensure_ascii=False)};\n" + "\n\n".join(map(wrap, ORDER))
script = script.replace("</script", "<\\/script").replace("<!--", "<\\!--")
picture = base64.b64encode((static / "icon.svg").read_bytes()).decode()

page = read(static / "index.html").replace('<html lang="en" dir="ltr">', '<html lang="en" dir="ltr" data-engine="practice">')
page = re.sub(r'<link rel="(manifest|apple-touch-icon)"[^>]*>\n', "", page)
page = page.replace('href="icon.svg"', f'href="data:image/svg+xml;base64,{picture}"')
page = page.replace('<link rel="stylesheet" href="wusul.css">', f"<style>\n{style}\n</style>")
page = page.replace('<script type="module" src="js/main.js"></script>', f"<script>\n'use strict';\n{script}\n</script>")
assert "src=" not in page.split("<script>")[0] and 'href="' in page
(root / "page").mkdir(exist_ok=True)
(root / "page" / "index.html").write_text(page, encoding="utf-8")
print(f"page/index.html, {len(page) // 1024} KB")
