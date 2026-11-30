#!/usr/bin/env python3
"""Build the published site from the repository, so it cannot drift.

  site/index.html      from SPEC.md
  site/changelog.html  from CHANGELOG.md

Keeps the head and the two architecture diagrams of the existing index
page and regenerates everything else. Handles exactly the Markdown those
two files use: headings, paragraphs, flat lists and tables.
With --check, exits 1 when a page is out of date.
"""
import html, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "site" / "index.html"
NAV_CSS = (".nav{font-size:.95em;margin:.2em 0 1.6em;padding-bottom:.9em;border-bottom:1px solid #8884}"
           ".nav a{margin-right:1.1em;text-decoration:none}.nav a.here{font-weight:600;color:inherit}\n")
SOURCE = "https://github.com/arananet/pam-protocol"

def nav(here):
    items = [("./", "Specification", "spec"), ("changelog.html", "Changelog", "changelog"), (SOURCE, "Source", "")]
    return '<p class="nav">' + "".join(
        f'<a href="{href}"{' class="here"' if key == here else ""}>{label}</a>' for href, label, key in items) + "</p>"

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
    """Returns {file name under site/: content}."""
    page, spec = PAGE.read_text(), (ROOT / "SPEC.md").read_text()
    title = spec.splitlines()[0].lstrip("# ").strip()
    version = re.search(r"Specification (v[0-9.]+)", title).group(1)
    head = page[:page.index("<body>") + len("<body>")]
    head = re.sub(r"<title>.*?</title>", f"<title>{html.escape(title.replace(' (Draft)', ''))}</title>", head)
    if "border-collapse" not in head:
        head = head.replace("</style>", TABLE_CSS + "</style>")
    if ".nav{" not in head:
        head = head.replace("</style>", NAV_CSS + "</style>")
    start = page.index("<h2>Architecture: where the protocol fits</h2>")
    diagrams = page[start:page.index("<h2>2. ", start)].rstrip()
    body = render(spec)
    cut = next(n for n, block in enumerate(body) if block.startswith("<h2>2. "))
    full, date = re.search(r"version ([0-9.]+), ([0-9-]+)\.", spec).groups()
    footer = (f"<footer>Physical Action Mandate Protocol (PAM): draft specification {full}, {date}. Eduardo Arana (Arananet). "
              "Specification text CC BY 4.0, reference tooling Apache 2.0. Schemas: "
              f"<code>https://pam.arananet.net/schemas/{version}/&lt;object&gt;.schema.json</code>. Made with ANVIL, "
              'an open source software factory: <a href="https://anvil.arananet.net">anvil.arananet.net</a></footer>')
    index = "\n".join([head, body[0], nav("spec"), *body[1:cut], "", diagrams, *body[cut:], "",
                       footer, "</body></html>"]) + "\n"

    log = render((ROOT / "CHANGELOG.md").read_text())
    log = [re.sub(r"^<p>([A-Z][a-z]+)</p>$", r"<h3>\1</h3>", block) for block in log]
    log = [re.sub(r"^<h2>([0-9.]+)", lambda m: f'<h2 id="v{m.group(1)}">{m.group(1)}', block) for block in log]
    log_head = re.sub(r"<title>.*?</title>", "<title>Physical Action Mandate Protocol (PAM), Changelog</title>", head)
    intro = (f"<p>Every release of the Physical Action Mandate Protocol (PAM): specification, schemas and reference code. The current version is "
             f"{full}. Schemas for {version} resolve under "
             f"<code>https://pam.arananet.net/schemas/{version}/</code>.</p>")
    changelog = "\n".join([log_head, "<h1>Physical Action Mandate Protocol: changelog</h1>", nav("changelog"), intro, *log[1:], "",
                           footer, "</body></html>"]) + "\n"
    return {"index.html": index, "changelog.html": changelog}

if __name__ == "__main__":
    pages = build()
    site = PAGE.parent
    if "--check" in sys.argv:
        stale = [name for name, content in pages.items()
                 if not (site / name).is_file() or (site / name).read_text() != content]
        for name in pages:
            print(f"site/{name} is " + ("OUT OF DATE: run python3 tools/build_site.py" if name in stale else "up to date"))
        sys.exit(1 if stale else 0)
    for name, content in pages.items():
        (site / name).write_text(content)
        print(f"site/{name} rebuilt")
