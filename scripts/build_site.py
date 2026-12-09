#!/usr/bin/env python3
"""Build the published site into _site/, with a Markdown copy of each content page.

Run by .github/workflows/pages.yml on every merge to main. Nothing it generates is committed.
Each page.html gets a page.html.md next to it, a <link rel="alternate"> and a footer link pointing to that file,
and an entry in the published llms.txt. New .html pages are picked up automatically.
"""
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from markdownify import markdownify

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "_site"
BASE = "https://sabuj000.github.io/Portfolio/"
# Interactive tools: no Markdown copy.
SKIP_MARKDOWN = {"fit.html", "arena-api.html"}
# Repo-only files: not published.
SKIP_PUBLISH = ("scripts/", "CLAUDE.md")
# Page furniture that carries no content.
DROP = ("nav, footer, script, style, noscript, svg, button, [aria-hidden=true], "
        ".back-link, .page-nav, .car-ctrl, .rec-filters")


def tracked_files():
    names = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT, text=True).split("\0")
    return [n for n in names
            if n and not any(part.startswith(".") for part in n.split("/"))
            and not n.startswith(SKIP_PUBLISH)]


def to_markdown(name, html):
    soup = BeautifulSoup(html, "html.parser")
    title = soup.title.get_text(strip=True)
    meta = soup.find("meta", attrs={"name": "description"})
    body = soup.body
    for el in body.select(DROP):
        el.decompose()

    for frame in body.select("iframe[src]"):
        if body.find("a", href=frame["src"]):  # the page already links to it
            frame.decompose()
            continue
        link = soup.new_tag("a", href=frame["src"])
        link.string = frame.get("title") or "Video"
        frame.replace_with(link)
    # The animated process diagram becomes a list built from its step captions.
    for figure in body.select("figure.flow"):
        ul = soup.new_tag("ul")
        for step in figure.select("[data-cap]"):
            li = soup.new_tag("li")
            li.string = step["data-cap"] + (" (not built yet)" if "proposed" in step["data-cap"] else "")
            ul.append(li)
        if not ul.find("li"):
            sys.exit(f"{name}: a diagram has no data-cap captions to describe it")
        figure.replace_with(ul)
    for note in body.select(".muted-note"):
        if note.get_text(strip=True).startswith("Dashed items"):
            note.decompose()
    for a in body.select("a[href]"):
        a["href"] = urljoin(BASE + name, a["href"])
    for img in body.select("img[src]"):
        img["src"] = urljoin(BASE + name, img["src"])

    # Clickable cards: keep the content, then give the link its own line.
    for a in body.select("a[href]"):
        if not a.find(["h2", "h3", "h4", "p", "div"]):
            continue
        last = a.find_all(recursive=False)[-1]
        link = soup.new_tag("a", href=a["href"])
        link.string = last.get_text(" ", strip=True)
        p = soup.new_tag("p")
        p.append(link)
        last.replace_with(p)
        a.name = "div"
        del a["href"]
    # Rows of chips become one comma-separated line.
    for box in body.select(".chips, .pills"):
        p = soup.new_tag("p")
        p.string = ", ".join(c.get_text(" ", strip=True) for c in box.find_all(recursive=False))
        box.replace_with(p)
    # Headline numbers become a list.
    for box in body.select(".metrics"):
        ul = soup.new_tag("ul")
        for m in box.select(".metric"):
            li = soup.new_tag("li")
            li.string = f'{m.select_one(".num").get_text(strip=True)}: {m.select_one(".lbl").get_text(strip=True)}'
            ul.append(li)
        box.replace_with(ul)
    # "Built", "Result" and similar labels get a colon.
    for b in body.select("p.line > b, p.kv > b, p.proof > b, p.proves > b"):
        if not b.get_text(strip=True).endswith(":"):
            b.append(":")
        b.insert_after(" ")
    for el in body.select(".tl-role, .rec-name"):
        el.name = "h3"
    # Keep adjacent inline labels from running together.
    for el in body.select("span.tag, span.ext, span.nav-note"):
        el.insert_before(" ")

    text = markdownify(str(body), heading_style="ATX", bullets="-", escape_underscores=False)
    text = "\n".join(line.rstrip() for line in text.splitlines())
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    head = [f"<!-- Generated from {BASE}{name} -->", f"# {title}"]
    if meta:
        head.append(f'> {meta["content"]}')
    head.append(f"Web page: {BASE}{name}")
    return title, "\n\n".join(head) + "\n\n" + text + "\n"


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    files = tracked_files()
    for name in files:
        target = OUT / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / name, target)

    pages = sorted(
        (n for n in files
         if "/" not in n and n.endswith(".html") and n not in SKIP_MARKDOWN and not n.startswith("google")),
        key=lambda n: (n != "index.html", n),
    )
    entries = []
    for name in pages:
        html = (ROOT / name).read_text(encoding="utf-8")
        title, md = to_markdown(name, html)
        if len(md) < 500:
            sys.exit(f"{name}: Markdown copy is almost empty; check the page or the build script")
        (OUT / f"{name}.md").write_text(md, encoding="utf-8")
        entries.append(f"- [{title}]({BASE}{name}.md)")
        link = f'<link rel="alternate" type="text/markdown" href="{name}.md">\n'
        page = html.replace("</head>", link + "</head>", 1)
        # Visible footer link, so people can find the Markdown copy too.
        page, found = re.subn(r"\s*</div>\s*</footer>",
                              lambda m: f' · <a href="{name}.md">View this page as Markdown</a>' + m.group(0),
                              page, count=1)
        if not found:
            sys.exit(f"{name}: no footer found for the Markdown link")
        (OUT / name).write_text(page, encoding="utf-8")

    llms = (ROOT / "llms.txt").read_text(encoding="utf-8").rstrip()
    llms += "\n\n## Markdown versions of the pages\n" + "\n".join(entries) + "\n"
    (OUT / "llms.txt").write_text(llms, encoding="utf-8")

    for target in re.findall(re.escape(BASE) + r"([\w./-]+\.md)\b", llms):
        if not (OUT / target).is_file():
            sys.exit(f"llms.txt links to a missing file: {target}")
    print(f"Built {len(files)} files and {len(pages)} Markdown pages into _site/")


if __name__ == "__main__":
    main()
