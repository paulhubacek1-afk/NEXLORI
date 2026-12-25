"""Theme-aware Nexlori start page HTML, kept independent of Qt for unit testing."""
from __future__ import annotations

import json
from html import escape as html_escape

from .core.themes import Theme, relative_luminance
from .links import PROJECT_LINKS


def logo_svg(theme: Theme) -> str:
    """Das Nexlori-N, gemeinsam genutzt von Startseite, internen Seiten und Arcade."""
    return (
        '<svg viewBox="0 0 48 48" aria-hidden="true"><path d="M11 32V7l26 25V7" fill="none" stroke="currentColor" '
        'stroke-width="7" stroke-linejoin="round" stroke-linecap="round"/>'
        f'<rect x="5" y="40" width="38" height="5" rx="2.5" fill="{theme.accent}"/></svg>'
    )


def build_start_page(
    theme: Theme,
    search_url: str,
    pride_mode: bool = False,
    bookmarks: list[dict[str, str]] | None = None,
    motion: str = "full",
) -> str:
    """A polished, theme-aware private start page; its animations never affect normal websites."""
    # Die Animationsstufe aus den Einstellungen gilt auch hier, nicht nur für die Browserleisten.
    aurora = (
        '<div class="aurora" aria-hidden="true"><i></i><i></i><i></i></div>' if motion == "full" and not pride_mode else ""
    )
    motion_css = {
        "off": "*,*::before,*::after { animation:none !important; transition:none !important; }",
        "reduced": ".pride-glow { animation:none !important; }",
    }.get(motion, "")
    search_template = json.dumps(search_url, ensure_ascii=False)
    pride_visuals = (
        '<div class="pride-glow glow-a" aria-hidden="true"></div>'
        '<div class="pride-glow glow-b" aria-hidden="true"></div>'
        '<div class="pride-glow glow-c" aria-hidden="true"></div>'
        if pride_mode else ""
    )
    pride_css = """
.pride-glow { position:fixed; z-index:0; width:38vw; height:38vw; min-width:230px; min-height:230px;
  border-radius:50%; filter:blur(55px); opacity:.16; pointer-events:none; animation:pride-drift 17s ease-in-out infinite alternate; }
.glow-a { left:-13vw; top:10vh; background:#ff3b8d; }
.glow-b { right:-12vw; top:22vh; background:#35c8ff; animation-delay:-5s; }
.glow-c { left:34vw; bottom:-27vw; background:#a56bff; animation-delay:-9s; }
@keyframes pride-drift { from { transform:translate3d(0,-2vh,0) scale(.92); } to { transform:translate3d(2vw,3vh,0) scale(1.08); } }
""" if pride_mode else ""
    def tile(href: str, symbol: str, title: str, hint: str, css: str = "tile") -> str:
        return (
            f'<a class="{css}" href="{href}" title="{hint}"><span class="tile-icon">{symbol}</span>'
            f'<span class="tile-name">{title}</span></a>'
        )

    bookmark_items = []
    for item in (bookmarks or [])[:12]:
        url = str(item.get("url", "")).strip()
        if not url.lower().startswith(("https://", "http://")):
            continue
        title = str(item.get("title") or url)[:80]
        letter = next((char for char in title if char.isalnum()), "•").upper()
        bookmark_items.append(
            tile(html_escape(url, quote=True), html_escape(letter), html_escape(title), html_escape(url, quote=True))
        )
    bookmark_markup = (
        '<section class="bookmarks-section"><h2>Lesezeichen</h2><div class="tiles">' + "".join(bookmark_items) + "</div></section>"
        if bookmark_items else ""
    )
    shortcut_markup = "".join((
        tile("https://www.youtube.com/", "▶", "YouTube", "YouTube"),
        tile("https://www.wikipedia.org/", "W", "Wikipedia", "Wikipedia"),
        tile("https://github.com/", "&lt;/&gt;", "GitHub", "GitHub"),
        tile("nexlori://game", "●", "Arcade", "Snake spielen, auch offline"),
        tile("nexlori://home-network", "⌂", "Heimnetz", "Router, NAS, Drucker und Smart Home"),
        tile("nexlori://addons", "+", "Add-ons", "Erweiterungen entdecken und verwalten"),
        tile("nexlori://settings", "⚙", "Einstellungen", "Themes, Suchmaschine und Einstellungen"),
    ))
    project_markup = "".join(
        f'<a class="project-card" href="{html_escape(str(project["url"]), quote=True)}" target="_self">'
        f'<span class="project-icon">{html_escape(str(project.get("icon", "↗")))}</span>'
        f'<strong>{html_escape(str(project["title"]))}</strong>'
        f'<small>{html_escape(str(project.get("description", "")))}</small></a>'
        for project in PROJECT_LINKS
    )
    return f"""<!doctype html>
<html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Neuer Tab</title>
<style>
:root {{ color-scheme: {'light' if relative_luminance(theme.bg) >= 0.5 else 'dark'}; }}
* {{ box-sizing:border-box }}
body {{ margin:0; min-height:100vh; overflow-x:hidden; background:{theme.bg}; color:{theme.fg}; font:16px 'Segoe UI',sans-serif; }}
main {{ position:relative; z-index:1; width:min(780px,92vw); margin:0 auto; padding:max(48px,13vh) 0 70px; text-align:center; }}
.logo {{ display:flex; align-items:center; justify-content:center; gap:16px; margin:0 0 34px; font-size:46px; font-weight:700; letter-spacing:-.035em; line-height:1; animation:page-enter .5s cubic-bezier(.2,.8,.2,1) both; }}
.logo svg {{ width:52px; height:52px; }}
.bar {{ display:flex; align-items:center; gap:6px; width:min(720px,100%); margin:0 auto; height:54px; padding:0 6px 0 20px; background:{theme.surface}; border:1px solid {theme.fg}24; border-radius:27px; transition:border-color .2s ease,box-shadow .2s ease; animation:page-enter .5s .06s cubic-bezier(.2,.8,.2,1) backwards; }}
.bar:hover {{ box-shadow:0 3px 14px #0003; }}
.bar:focus-within {{ border-color:{theme.accent}; box-shadow:0 4px 20px {theme.accent}24; }}
.bar > svg {{ flex:none; width:20px; height:20px; opacity:.6; }}
input {{ flex:1; min-width:0; height:100%; border:0; outline:0; padding:0 8px; background:transparent; color:{theme.fg}; font:inherit; }}
button {{ width:42px; height:42px; flex:none; display:grid; place-items:center; background:transparent; color:{theme.accent}; border:0; border-radius:50%; cursor:pointer; transition:background .18s ease; }}
button svg {{ width:20px; height:20px; }}
button:hover {{ background:{theme.accent}26; }}
.tiles {{ display:grid; grid-template-columns:repeat(auto-fit,104px); justify-content:center; gap:6px; }}
.shortcuts {{ margin-top:34px; }}
.bookmarks-section {{ margin-top:26px; }}
h2 {{ margin:0 0 10px; font-size:13px; font-weight:600; opacity:.7; }}
a.tile {{ display:flex; flex-direction:column; align-items:center; gap:10px; padding:14px 6px 12px; border-radius:12px; color:{theme.fg}; text-decoration:none; transition:background .18s ease; animation:tile-enter .4s ease backwards; }}
a.tile:nth-child(2) {{ animation-delay:.03s; }} a.tile:nth-child(3) {{ animation-delay:.06s; }} a.tile:nth-child(4) {{ animation-delay:.09s; }} a.tile:nth-child(5) {{ animation-delay:.12s; }} a.tile:nth-child(6) {{ animation-delay:.15s; }} a.tile:nth-child(7) {{ animation-delay:.18s; }}
a.tile:hover {{ background:{theme.surface}; }}
.tile-icon {{ display:grid; place-items:center; width:50px; height:50px; border-radius:50%; background:{theme.surface}; color:{theme.accent}; font-size:19px; font-weight:700; transition:transform .2s ease,background .2s ease; }}
a.tile:hover .tile-icon {{ background:{theme.bg}; transform:scale(1.06); }}
.tile-name {{ max-width:92px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; font-size:13px; }}
a:focus-visible, button:focus-visible {{ outline:2px solid {theme.accent}; outline-offset:2px; }}
.foot {{ position:fixed; z-index:1; right:18px; bottom:14px; font-size:13px; }}
a.cta {{ color:{theme.fg}; opacity:.75; text-decoration:none; padding:7px 12px; border-radius:16px; transition:background .18s ease,opacity .18s ease; }}
a.cta:hover {{ background:{theme.surface}; opacity:1; }}
.projects-section {{ margin-top:29px; }}
.project-grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(190px,1fr)); gap:10px; }}
.project-card {{ display:block; color:{theme.fg}; background:{theme.surface}; border-radius:12px; padding:16px; text-decoration:none; }}
.project-icon,.project-card small {{ display:block; }}
@keyframes page-enter {{ from {{ opacity:0; transform:translateY(8px); }} to {{ opacity:1; transform:none; }} }}
@keyframes tile-enter {{ from {{ opacity:0; transform:translateY(8px); }} to {{ opacity:1; transform:none; }} }}
.aurora {{ position:fixed; inset:0; z-index:0; overflow:hidden; pointer-events:none; }}
.aurora i {{ position:absolute; width:46vw; height:46vw; border-radius:50%; opacity:.06; will-change:transform;
  background:radial-gradient(closest-side,{theme.accent},transparent); animation:aurora-drift 26s ease-in-out infinite alternate; }}
.aurora i:nth-child(1) {{ left:-14vw; top:-16vw; }}
.aurora i:nth-child(2) {{ right:-16vw; top:12vh; animation-delay:-9s; animation-duration:32s; }}
.aurora i:nth-child(3) {{ left:26vw; bottom:-30vw; animation-delay:-17s; animation-duration:38s; }}
@keyframes aurora-drift {{ from {{ transform:translate3d(-3vw,-2vh,0) scale(.92); }} to {{ transform:translate3d(5vw,5vh,0) scale(1.12); }} }}
{pride_css}
{motion_css}
@media (prefers-reduced-motion:reduce) {{ *,*::before,*::after {{ animation:none !important; transition:none !important; }} }}
</style></head><body>{aurora}{pride_visuals}<main>
<h1 class="logo">{logo_svg(theme)}Nexlori</h1>
<form class="bar" id="search"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5 21 21"/></svg><input id="query" autocomplete="off" autofocus placeholder="Suchen oder Webadresse eingeben" aria-label="Suchen oder Webadresse eingeben"><button type="submit" aria-label="Suchen" title="Suchen"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 12h16M13 5l7 7-7 7"/></svg></button></form>
<nav class="tiles shortcuts" aria-label="Schnellzugriffe">{shortcut_markup}</nav>
{bookmark_markup}{('<section class="projects-section"><h2>Meine Online-Projekte</h2><div class="project-grid">' + project_markup + '</div></section>') if project_markup else ''}
<div class="foot"><a class="cta" href="nexlori://community/discord" title="Nexlori-Community auf Discord">Discord-Community</a></div>
<script>
const template = {search_template};
document.getElementById('search').addEventListener('submit', function(e) {{
 e.preventDefault(); const q=document.getElementById('query').value.trim(); if(!q) return;
 const looksLikeUrl=/^(https?:\\/\\/|file:\\/\\/)/i.test(q) || (/^[^\\s]+\\.[^\\s]+$/.test(q) && !q.includes(' '));
 location.href=looksLikeUrl?(q.match(/^[a-z]+:\\/\\//i)?q:'https://'+q):template.replace("{{}}",encodeURIComponent(q));
}});
</script></main></body></html>"""
