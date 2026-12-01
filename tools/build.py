#!/usr/bin/env python3
"""Build feed.xml and the site (pages, robots.txt, sitemap.xml) from podcast.json + episodes.json.

Usage: python3 tools/build.py            (run from the repo root or anywhere)

Only the standard library is used, so it runs the same in the cloud session,
on a GitHub runner or on a laptop.
"""
import html
import json
import re
import sys
import uuid
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import seo  # noqa: E402  (tools/seo.py)
PODCAST_NS_GUID = uuid.UUID("ead4c236-bf58-58c6-a2c6-a6b28d128cb6")  # Podcasting 2.0 namespace

TR_MONTHS = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz",
             "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]


def load():
    show = json.loads((ROOT / "podcast.json").read_text(encoding="utf-8"))
    episodes = json.loads((ROOT / "episodes.json").read_text(encoding="utf-8"))
    episodes.sort(key=lambda e: e["date"], reverse=True)
    for ep in episodes:
        ep["play_url"] = play_url(show, ep["audio_url"])
    return show, episodes


def podcast_guid(show):
    feed_url = f"{show['site_url'].rstrip('/')}/{show['feed_path']}"
    return uuid.uuid5(PODCAST_NS_GUID, feed_url.split("://", 1)[1])


def play_url(show, audio_url):
    """Audio URL as listeners fetch it: through the OP3 measurement prefix (op3.dev/setup).

    OP3 counts every download whatever the app, without an account; the file itself
    still comes from GitHub. The pg= parameter ties the URL to the show's podcast:guid.
    """
    prefix = show.get("stats_prefix")
    if not prefix:
        return audio_url
    target = audio_url[len("https://"):] if audio_url.startswith("https://") else audio_url
    return f"{prefix},pg={podcast_guid(show)}/{target}"


def tr_date(iso):
    d = datetime.fromisoformat(iso)
    return f"{d.day} {TR_MONTHS[d.month - 1]} {d.year}"


def _unused_hms(seconds):
    seconds = int(round(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


# ---------- tiny markdown → html (enough for the bulletin format) ----------

def _inline(text):
    text = seo.unescape_md(text)
    out, pos = [], 0
    for m in re.finditer(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", text):
        out.append(_fmt(text[pos:m.start()]))
        out.append(f'<a href="{html.escape(m.group(2), quote=True)}">{_fmt(m.group(1))}</a>')
        pos = m.end()
    out.append(_fmt(text[pos:]))
    return "".join(out)


def _fmt(t):
    t = html.escape(t, quote=False)
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"`([^`]+)`", r"<code>\1</code>", t)
    return t


def md_to_html(md, drop_h2=True):
    parts, in_list = [], False
    for raw in md.strip().splitlines():
        line = raw.rstrip()
        if not line:
            continue
        if line.startswith("- "):
            if not in_list:
                parts.append("<ul>")
                in_list = True
            parts.append(f"<li>{_inline(line[2:])}</li>")
            continue
        if in_list:
            parts.append("</ul>")
            in_list = False
        if line.startswith("## "):
            if not drop_h2:
                parts.append(f"<h2>{_fmt(line[3:])}</h2>")
        elif line.startswith("### "):
            parts.append(f"<h3>{_fmt(line[4:])}</h3>")
        else:
            parts.append(f"<p>{_inline(line)}</p>")
    if in_list:
        parts.append("</ul>")
    return "\n".join(parts)


def notes_html(ep):
    path = ROOT / ep["notes_md"]
    if not path.exists():
        return ""
    # the "Günün öne çıkanı" line is shown separately as the episode summary
    md = "\n".join(l for l in path.read_text(encoding="utf-8").splitlines()
                   if not l.startswith("**Günün öne çıkanı:**"))
    return md_to_html(md)


# ---------- feed ----------

# YouTube trims an RSS-ingested description past 5,000 characters; stay well under it,
# measured in UTF-8 bytes of the HTML string so every count YouTube might use is lower
# still (issues #40, #69). YouTube reads <content:encoded>, so the item carries this fitted
# text there too; the full notes stay on the episode page.
DESCRIPTION_CAP = 4800
NOTES_DROPPED = "<p>Tüm notlar bölüm sayfasında.</p>"


def size(text):
    return len(text.encode("utf-8"))


def fit_description(head, notes, tail, cap=DESCRIPTION_CAP):
    """head + as many whole show-note blocks as fit + tail, at most `cap` UTF-8 bytes.

    `notes` is md_to_html output: one block (<p>, <h3>, <li>, <ul>, </ul>) per line.
    Blocks are kept in order and cut only between them; an open list is closed, a heading
    left without content is dropped, and NOTES_DROPPED marks the cut.
    """
    lines = notes.splitlines()
    full = head + notes + tail
    if size(full) <= cap:
        return full
    kept, in_list = [], False
    for line in lines:
        if line == "</ul>":
            kept.append(line)
            in_list = False
            continue
        opening = line == "<ul>"
        closer = "\n</ul>" if in_list or opening else ""
        if size(head + "\n".join(kept + [line]) + closer + NOTES_DROPPED + tail) > cap:
            break
        kept.append(line)
        in_list = in_list or opening
    if in_list:
        kept.append("</ul>")
    while kept and (kept[-1].startswith("<h3>") or kept[-1] == "<ul>"):
        kept.pop()
    while len(kept) >= 2 and kept[-2] == "<ul>" and kept[-1] == "</ul>":
        del kept[-2:]
        while kept and kept[-1].startswith("<h3>"):
            kept.pop()
    return head + "\n".join(kept) + NOTES_DROPPED + tail


def build_feed(show, episodes, extras=None):
    site = show["site_url"].rstrip("/")
    feed_url = f"{site}/{show['feed_path']}"
    cover_url = f"{site}/{show['cover_path']}"
    pod_guid = podcast_guid(show)
    last = episodes[0]["pub_date"] if episodes else datetime.now(timezone.utc).isoformat()
    x = []
    x.append('<?xml version="1.0" encoding="UTF-8"?>')
    x.append('<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd" '
             'xmlns:content="http://purl.org/rss/1.0/modules/content/" '
             'xmlns:atom="http://www.w3.org/2005/Atom" '
             'xmlns:podcast="https://podcastindex.org/namespace/1.0">')
    x.append("<channel>")
    x.append(f"<title>{escape(show['title'])}</title>")
    x.append(f"<link>{escape(site)}/</link>")
    x.append(f'<atom:link href="{escape(feed_url)}" rel="self" type="application/rss+xml"/>')
    x.append(f"<language>{show['language']}</language>")
    x.append(f"<copyright>{escape(show['copyright'])}</copyright>")
    x.append(f"<description><![CDATA[{show['description']}]]></description>")
    x.append(f"<itunes:summary><![CDATA[{show['description']}]]></itunes:summary>")
    x.append(f"<itunes:author>{escape(show['author'])}</itunes:author>")
    x.append("<itunes:owner>"
             f"<itunes:name>{escape(show['owner_name'])}</itunes:name>"
             f"<itunes:email>{escape(show['owner_email'])}</itunes:email>"
             "</itunes:owner>")
    # some directories (Spotify) also look for the contact address in the RSS 2.0 fields
    x.append(f"<managingEditor>{escape(show['owner_email'])} ({escape(show['owner_name'])})</managingEditor>")
    x.append(f"<webMaster>{escape(show['owner_email'])} ({escape(show['owner_name'])})</webMaster>")
    x.append(f'<itunes:image href="{escape(cover_url)}"/>')
    x.append(f"<image><url>{escape(cover_url)}</url><title>{escape(show['title'])}</title>"
             f"<link>{escape(site)}/</link></image>")
    x.append(f'<itunes:category text="{escape(show["category"])}">'
             f'<itunes:category text="{escape(show["subcategory"])}"/></itunes:category>')
    x.append(f"<itunes:explicit>{'true' if show['explicit'] else 'false'}</itunes:explicit>")
    x.append(f"<itunes:type>{show['type']}</itunes:type>")
    x.append(f"<podcast:guid>{pod_guid}</podcast:guid>")
    x.append(f'<podcast:locked owner="{escape(show["owner_email"])}">no</podcast:locked>')
    x.append(f"<podcast:medium>podcast</podcast:medium>")
    x.append(f"<lastBuildDate>{format_datetime(datetime.fromisoformat(last))}</lastBuildDate>")
    x.append("<generator>Derinbay Labs halimiz-podcast</generator>")
    for ep in episodes:
        page = f"{site}/bolum/{ep['date']}/"
        head = f"<p>{html.escape(ep['summary'])}</p>"
        notes = notes_html(ep)
        tail = (f"<p><em>{html.escape(show['ai_disclosure'])}</em></p>"
                f'<p>Bölüm sayfası ve kaynaklar: <a href="{page}">{page}</a><br>'
                f'Tüm dinleme platformları: <a href="{site}/">{site.split("//")[-1]}</a></p>')
        description = fit_description(head, notes, tail)
        x.append("<item>")
        x.append(f"<title>{escape(ep['title'])}</title>")
        x.append(f"<link>{escape(page)}</link>")
        x.append(f'<guid isPermaLink="false">{escape(ep["guid"])}</guid>')
        x.append(f"<pubDate>{format_datetime(datetime.fromisoformat(ep['pub_date']))}</pubDate>")
        x.append(f"<description><![CDATA[{description}]]></description>")
        x.append(f"<content:encoded><![CDATA[{description}]]></content:encoded>")
        x.append(f'<enclosure url="{escape(ep["play_url"])}" length="{ep["audio_bytes"]}" type="audio/mpeg"/>')
        x.append(f"<itunes:duration>{int(round(ep['duration_seconds']))}</itunes:duration>")
        x.append("<itunes:episodeType>full</itunes:episodeType>")
        x.append("<itunes:explicit>false</itunes:explicit>")
        x.append(f'<itunes:image href="{escape(cover_url)}"/>')
        ex = (extras or {}).get(ep["date"])
        if ex and ex["segments"]:
            x.append(f'<podcast:transcript url="{escape(page)}transkript.srt" type="application/x-subrip" language="tr"/>')
        if ex and ex["chapters"]:
            x.append(f'<podcast:chapters url="{escape(page)}chapters.json" type="application/json+chapters"/>')
        x.append("</item>")
    x.append("</channel></rss>")
    (ROOT / show["feed_path"]).write_text("\n".join(x) + "\n", encoding="utf-8")


# ---------- pages (see tools/pages.py for the design) ----------

def notes_md(ep):
    path = ROOT / ep["notes_md"]
    return path.read_text(encoding="utf-8") if path.exists() else ""


def build_pages(show, episodes, extras):
    import pages as _site_pages  # tools/pages.py
    return _site_pages.build_pages(ROOT, show, episodes, notes_md, notes_html, extras)


def main():
    show, episodes = load()
    extras = {ep["date"]: seo.episode_extras(ROOT, ep, notes_md(ep)) for ep in episodes}
    build_feed(show, episodes, extras)
    urls = build_pages(show, episodes, extras)
    print(f"built feed + pages for {len(episodes)} episode(s); sitemap has {len(urls)} url(s)")


if __name__ == "__main__":
    main()
