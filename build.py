"""Builds index.html from two Notion databases. Needs NOTION_TOKEN."""
import html, json, os, sys, time, urllib.error, urllib.request

MODS = "4392cd93-868d-81cf-93a3-000b22cc7d82"
REQUESTS = "4392cd93-868d-81ce-975b-000ba84216fb"
CATEGORIES = ["Create", "Cities and trade", "Magic", "Dragons and races",
              "Bosses and difficulty", "Dungeons and dimensions", "Cooking and cozy",
              "Terrain and biomes", "Everyday tools", "Smooth gameplay"]
INSTALL = {"Server only": "On the server, nothing to install", "Optional": "Optional",
           "Optional for players": "Optional, for your own game"}


def value(prop):
    v = prop.get(prop["type"])
    if prop["type"] in ("title", "rich_text"):
        return "".join(t["plain_text"] for t in v).strip()
    if prop["type"] == "select":
        return v["name"] if v else ""
    return "" if v is None else v


def post(url, body, token):
    req = urllib.request.Request(url, json.dumps(body).encode(), {
        "Authorization": f"Bearer {token}", "Notion-Version": "2025-09-03",
        "Content-Type": "application/json"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 404):
                sys.exit(f"Notion answered {e.code}: check the NOTION_TOKEN secret and that "
                         "the integration has access to both databases.")
            error = f"HTTP {e.code}"
        except (urllib.error.URLError, TimeoutError) as e:
            error = type(e).__name__
        time.sleep(5 * (attempt + 1))
    sys.exit(f"Notion did not answer properly ({error}). The page stays as it was.")


def rows(database, token):
    out, body = [], {"page_size": 100}
    while True:
        d = post(f"https://api.notion.com/v1/data_sources/{database}/query", body, token)
        out += [{k: value(p) for k, p in r["properties"].items()} for r in d["results"]]
        if not d["has_more"]:
            return out
        body["start_cursor"] = d["next_cursor"]


def item(m, tag=""):
    e = html.escape
    link = m.get("Link") or ""
    name = e(m["Mod"])
    if link.startswith("https://"):
        name = f'<a href="{e(link)}">{name}</a>'
    small = " · ".join(x for x in (tag, INSTALL.get(m.get("Installed on"), "")) if x)
    return (f'<li><h3>{name}</h3><p>{e(m.get("Description") or "")}</p>'
            + (f"<small>{small}</small>" if small else "") + "</li>")


def section(title, items):
    return f'<section><h2>{html.escape(title)}</h2><ul>{"".join(items)}</ul></section>' if items else ""


def render(mods, requests, template):
    mods = [m for m in mods if m["Mod"]]
    # The planning list can contain older Maybe rows for mods already tracked
    # by the server inventory. Prefer the installed/removed record, without
    # deleting planning notes from Notion.
    def identity(m):
        return "".join(c for c in m["Mod"].casefold() if c.isalnum())
    canonical = {identity(m) for m in mods
                 if m["Status"] == "In" or m.get("Server mod key")}
    mods = [m for m in mods if not (
        m["Status"] == "Maybe" and not m.get("Server mod key")
        and identity(m) in canonical)]
    known = {m["Mod"].lower() for m in mods} | {m["Link"].rstrip("/") for m in mods if m["Link"]}
    pending = []
    for r in requests:
        name, link = r["Which mod do you want?"], r["Link to the mod"] or ""
        if not name or name.lower() in known or (link and link.rstrip("/") in known):
            continue  # already on the list
        m = {"Mod": name, "Link": link, "Category": r.get("Category") or "Newly accepted",
             "Description": r["Why do you want it?"], "Order": None}
        if r["Status"] in ("Checking", "Maybe"):
            pending.append(item(m, "Requested"))
        elif r["Status"] in ("Accepted", "Declined"):
            m["Description"] = r["Verdict"] or m["Description"]
            mods.append({**m, "Status": "In" if r["Status"] == "Accepted" else "Out"})
        # New or empty: not shown until someone has read it
    mods.sort(key=lambda m: (m["Order"] if isinstance(m["Order"], (int, float)) else 1e9, m["Mod"].lower()))
    by = lambda s: [m for m in mods if m["Status"] == s]
    groups = {}
    for m in by("In"):
        groups.setdefault(m["Category"] or "Other", []).append(item(m))
    order = [c for c in CATEGORIES if c in groups] + sorted(c for c in groups if c not in CATEGORIES)
    body = section("Waiting for a decision", pending + [item(m, "Maybe") for m in by("Maybe")])
    body += "".join(section(c, groups[c]) for c in order)
    body += section("Looked at and left out", [item(m) for m in by("Out")])
    return template.replace("{{COUNT}}", str(len(by("In")))).replace("{{LIST}}", body), len(by("In"))


if __name__ == "__main__":
    token = os.environ.get("NOTION_TOKEN", "").strip()
    if not token:
        sys.exit("NOTION_TOKEN is missing; refusing to publish stale data.")
    mods, requests = rows(MODS, token), rows(REQUESTS, token)
    print(f"Fetched {len(mods)} mod rows and {len(requests)} request rows")
    page, count = render(mods, requests, open("template.html", encoding="utf-8").read())
    if count < 10:
        sys.exit(f"Only {count} accepted mods came back. That looks wrong, so the page stays as it was.")
    open("index.html", "w", encoding="utf-8").write(page)
    print(f"{count} mods")
