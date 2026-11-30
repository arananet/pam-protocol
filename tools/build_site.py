#!/usr/bin/env python3
"""Render SPEC.md into site/index.html so the published page cannot drift.

Keeps the head and the two architecture diagrams of the existing page and
regenerates everything else from SPEC.md. Handles exactly the Markdown the
specification uses: headings, paragraphs, flat lists and tables.
With --check, exits 1 when the page is out of date.
"""
import html, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "site" / "index.html"
TABLE_CSS = ("table{border-collapse:collapse;margin:1em 0;font-size:.93em;display:block;overflow-x:auto}"
             "th,td{border:1px solid #8886;padding:.35em .6em;text-align:left;vertical-align:top}\n")

def render(md):
    out, lines, i = [], md.splitlines(), 0
    esc = html.escape
    def is_item(s):
        return re.match(r"(- |\d+\. )", s)
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
        elif line.startswith("#"):
            level = len(line) - len(line.lstrip("#"))
            out.append(f"<h{level}>{esc(line[level:].strip())}</h{level}>")
            i += 1
        elif line.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            head, body = rows[0], rows[2:]
            out.append("<table><thead><tr>" + "".join(f"<th>{esc(c)}</th>" for c in head) + "</tr></thead><tbody>")
            out += ["<tr>" + "".join(f"<td>{esc(c)}</td>" for c in r) + "</tr>" for r in body]
            out.append("</tbody></table>")
        elif is_item(line):
            tag = "ul" if line.startswith("- ") else "ol"
            items = []
            while i < len(lines) and (is_item(lines[i]) or (lines[i].startswith(" ") and lines[i].strip())):
                if is_item(lines[i]):
                    items.append(re.sub(r"^(- |\d+\. )", "", lines[i]))
                else:
                    items[-1] += "\n" + lines[i].strip()
                i += 1
            out.append(f"<{tag}>\n" + "\n".join(f"<li>{esc(t)}</li>" for t in items) + f"\n</{tag}>")
        else:
            para = []
            while i < len(lines) and lines[i].strip() and not lines[i].startswith(("#", "|")) and not is_item(lines[i]):
                para.append(lines[i])
                i += 1
            out.append("<p>" + esc("\n".join(para)) + "</p>")
    return out

def build():
    page, spec = PAGE.read_text(), (ROOT / "SPEC.md").read_text()
    title = spec.splitlines()[0].lstrip("# ").strip()
    version = re.search(r"Specification (v[0-9.]+)", title).group(1)
    head = page[:page.index("<body>") + len("<body>")]
    head = re.sub(r"<title>.*?</title>", f"<title>{html.escape(title.replace(' (Draft)', ''))}</title>", head)
    if "border-collapse" not in head:
        head = head.replace("</style>", TABLE_CSS + "</style>")
    start = page.index("<h2>Architecture: where the protocol fits</h2>")
    diagrams = page[start:page.index("<h2>2. ", start)].rstrip()
    body = render(spec)
    cut = next(n for n, block in enumerate(body) if block.startswith("<h2>2. "))
    full, date = re.search(r"version ([0-9.]+), ([0-9-]+)\.", spec).groups()
    footer = (f"<footer>PAM: Draft specification {full}, {date}. Eduardo Arana (Arananet). "
              "Specification text CC BY 4.0, reference tooling Apache 2.0. Schemas: "
              f"<code>https://pam.arananet.net/schemas/{version}/&lt;object&gt;.schema.json</code>. Made with ANVIL, "
              'an open source software factory: <a href="https://anvil.arananet.net">anvil.arananet.net</a></footer>')
    return "\n".join([head, *body[:cut], "", diagrams, *body[cut:], "", footer, "</body></html>"]) + "\n"

if __name__ == "__main__":
    new = build()
    if "--check" in sys.argv:
        ok = PAGE.read_text() == new
        print("site/index.html is " + ("up to date" if ok else "OUT OF DATE: run python3 tools/build_site.py"))
        sys.exit(0 if ok else 1)
    PAGE.write_text(new)
    print("site/index.html rebuilt from SPEC.md")
