"""Local safety helpers and self-contained HTML pages for Nexlori."""
from __future__ import annotations

import hashlib
import html
import ipaddress
import re
from urllib.parse import quote, urlsplit

from .core.themes import relative_luminance
from .start_page import logo_svg

# URL rules are stored as SHA-256 fingerprints so this protective filter does not publish adult URLs.
_BLOCKED_HOST_HASHES = {
    "f451a0ce975dbd22a62bd8204a25038ba485ac621a6f2fe2c605d7f3025c7a29",
    "fa5a46404fb6405a5107dd41215b6531cbf0c156c3c8d09aef8460453d5101b9",
    "702962ec26cb6add65eebab8e8ec9c1fa937ed45be43eaa066c2d344759259b2",
    "6eba6edf984bf767ab88553aed11872a8842cc576daee425e12fb16f6722ad06",
    "963b94895db566976842b60d68470314cd979a305236f0acbf26b4e79f8ca9bd",
    "ba3599f39957f1a964d65b05a918c3b0c9bd64e9bdfcb1f3b48b40322c781449",
    "7beb528080886e3d38c46de609f0f0ad4cb7a339bd6e481b7605f75bb706a0ad",
    "0eecab1c8a4bee409daa265178b82f9670cb3f9ff1f501514e5a4428aec082f7",
    "9c3ac886739d8082f36c7ff4aebfa90cdac43af0cc332a16a4d05829d1a792d7",
    "7620dd995ecc7f92f46ced87986711a7314bd1c1c8c34c836a1daddc629a4c19",
    "574cbb327570be709950a11ca67d412785ffa64724397f1d3d2ecca24ebf2685",
    "00a9e0b5a5eca3a4c5f308b1adb2a56e83993ba4c7d11caf083651243f1a703d",
    "61fa57c99de24326e6672e6be55ec05b832d476ef091433169bd7127174d6082",
    "4d13e80e6cd7863d836618a0ee08e9f4b66d28671b9ec942f2b648177e9f83e7",
    "fd48f662f2dede2af727058570e94c9078159b7de7f437113f44d8a5094f3906",
    "20f792540c24b15a3fae188dea9c2ce270e464578221abaafc6c8593bc23fa8a",
    "5bb896a5b7c0630c790724acde83a23c599076776cdb2b8ded7b0fa746b173a6",
    "3b3a641a4889558dce3b793971c66f4851970ae2485ee33045c7b0dbc0bb2cdf",
    "dae39b22e80aa4332bca37b5cda353c50a127e4994f54bde55f1d03de1d35c80",
    "f6ca1c7d5d00a2a3fb4ea2f7edfa0f96a6d09c11717f39facabad2d724f16fbb",
    "bdd57f59706828282d0776ec94909fba54e63e47d147dcecb4ccee2122a1df0c",
}
_BLOCKED_TOKEN_HASHES = {
    "8c5c04391361cbf4afd74c5ed8101ea4af881c4ee3b3df1d5b3716a19b1a834d",
    "6ccffa4977d4246ed9de8ad27693e9802b50d105aae43730d06f1dc840ca6df5",
    "c6603565c5159fbe846a53e991829d452a1546d41150c0d3c73ddbd7f476ee0d",
    "cd2eb0837c9b4c962c22d2ff8b5441b7b45805887f051d39bf133b583baf6860",
    "a3686065149555674b1b7a7d39e00f15d2f831a62b6a33d12f3a14b87c8d0c88",
    "f7996b82150661bf256d610980908773f5afdf48ea4bda18cf467d6a50e5651d",
    "a2f1be23c6705f8d24ff84fe5a0d0860b59bea93370af9880dc4abc3cd99efb4",
    "6a1434eef95646478ac638c61e8ffdc1d3aa77addafeba7490761026fb83b956",
    "c1ee0017af0a756518f3cb5488968eb15f424f80863bf4ea95b1fa9e0e60ef27",
    "83d112c07531d1db394b55a98956beadf08c383c108382fe57791092a8533a00",
    "796ee3d0b91c9715472cb5f982ee27c51fedfe5c6dd77502d1d82d423d9436b6",
    "774cdf7090cea5ec8cffd1461fa929bd200c501cb16997ebe6fb2c669763a015",
    "d516dbecbf6a8cb4d28185bdd60f8faf9c0ceb8e8eabfb987206795e87281310",
}

def _fingerprint(value: str) -> str:
    return hashlib.sha256(value.casefold().encode("utf-8", errors="ignore")).hexdigest()

def is_nsfw_url(url: str) -> bool:
    """Block known adult-domain fingerprints and explicit marker tokens in URLs."""
    try:
        parts = urlsplit(str(url).strip())
        host = (parts.hostname or "").casefold().rstrip(".")
    except ValueError:
        return False
    if not host:
        return False
    labels = host.split('.')
    for index in range(len(labels)):
        if _fingerprint(".".join(labels[index:])) in _BLOCKED_HOST_HASHES:
            return True
    markers = re.split(r"[^a-z0-9-]+", host + "/" + parts.path + "?" + parts.query)
    return any(marker and _fingerprint(marker) in _BLOCKED_TOKEN_HASHES for marker in markers)

_KNOWN_LOCAL_HOSTS = {
    "fritz.box", "router.lan", "router.home", "homeassistant.local",
    "home-assistant.local", "nas.local", "synology.local", "printer.local",
}



def normalize_home_target(value: str) -> str:
    """Validate and normalize a LAN device address without allowing credentials or public hosts."""
    value = str(value).strip()
    if not value or len(value) > 320 or any(ch.isspace() for ch in value):
        raise ValueError("Bitte eine lokale Geräteadresse ohne Leerzeichen eingeben.")
    if "://" not in value:
        value = "http://" + value
    parts = urlsplit(value)
    if parts.scheme not in {"http", "https"}:
        raise ValueError("Nur lokale HTTP- oder HTTPS-Geräteadressen sind erlaubt.")
    if parts.username or parts.password or not parts.hostname:
        raise ValueError("Die Geräteadresse ist ungültig.")
    host = parts.hostname.casefold().rstrip(".")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    if address is not None:
        if not (address.is_private or address.is_loopback or address.is_link_local):
            raise ValueError("Die IP-Adresse ist nicht als lokales Heimnetz-Ziel erkennbar.")
    elif host not in _KNOWN_LOCAL_HOSTS and not host.endswith((".local", ".lan", ".home", ".internal")):
        raise ValueError("Erlaubt sind private IP-Adressen sowie .local, .lan, .home oder bekannte Router-Namen.")
    if parts.port is not None and not 1 <= parts.port <= 65535:
        raise ValueError("Der Port muss zwischen 1 und 65535 liegen.")
    netloc = host + (f":{parts.port}" if parts.port else "")
    path = parts.path or "/"
    return parts._replace(netloc=netloc, path=path, fragment="").geturl()


def _shell(theme, title: str, body: str, *, animation: bool = True) -> str:
    """Gemeinsamer Rahmen der eingebauten Seiten, im selben Stil wie die Startseite."""
    animation_css = """
@keyframes rise { from { opacity:0; transform:translateY(8px) } to { opacity:1; transform:none } }
main > * { animation:rise .32s ease-out both; }
a,button,.tile,.tile-icon { transition:background .18s ease,border-color .18s ease,transform .18s ease; }
.tile:hover .tile-icon { transform:scale(1.06); }
""" if animation else "*,*::before,*::after { animation:none !important; transition:none !important; }"
    return f"""<!doctype html>
<html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)} · Nexlori</title>
<style>
:root {{ color-scheme:{'light' if relative_luminance(theme.bg) >= 0.5 else 'dark'}; }}
* {{ box-sizing:border-box }}
body {{ margin:0; min-height:100vh; overflow-x:hidden; background:{theme.bg}; color:{theme.fg}; font:15px/1.6 'Segoe UI',sans-serif; }}
.head {{ display:flex; align-items:center; gap:10px; width:min(860px,92vw); margin:0 auto; padding:22px 0 0; }}
.head a {{ display:flex; align-items:center; gap:10px; color:{theme.fg}; text-decoration:none; font-size:18px; font-weight:700; letter-spacing:-.02em; }}
.head svg {{ width:24px; height:24px; }}
main {{ width:min(860px,92vw); margin:0 auto; padding:34px 0 60px; }}
h1 {{ margin:0 0 8px; font-size:34px; line-height:1.15; letter-spacing:-.03em; overflow-wrap:anywhere; }}
h2 {{ margin:34px 0 12px; font-size:19px; letter-spacing:-.01em; }}
p {{ margin:0 0 10px; max-width:68ch; }}
.lead {{ font-size:16px; opacity:.82; }}
.card {{ background:{theme.surface}; border-radius:14px; padding:20px 22px; margin:22px 0 0; }}
.card h2 {{ margin:0 0 6px; }}
.card p:last-child {{ margin-bottom:0; }}
.grid {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(255px,1fr)); gap:10px; margin-top:22px; }}
h2 + .grid {{ margin-top:0; }}
.grid.two {{ grid-template-columns:repeat(auto-fill,minmax(min(100%,340px),1fr)); }}
.tile {{ display:flex; align-items:center; gap:14px; padding:14px 16px; border-radius:14px; color:{theme.fg}; background:{theme.surface}; text-decoration:none; }}
.tile:hover {{ background:{theme.accent}26; }}
.tile-icon {{ flex:none; display:grid; place-items:center; width:42px; height:42px; border-radius:50%; background:{theme.bg}; color:{theme.accent}; font-size:18px; font-weight:700; }}
.tile strong,.tile small {{ display:block; line-height:1.4; }}
.row {{ display:flex; flex-wrap:wrap; gap:8px; margin-top:18px; }}
a.button,button {{ display:inline-flex; align-items:center; justify-content:center; min-height:40px; padding:8px 20px; border:0; border-radius:20px; background:{theme.accent}; color:{theme.bg}; text-decoration:none; font:600 14px 'Segoe UI',sans-serif; cursor:pointer; }}
a.button:hover,button:hover {{ filter:brightness(1.08); }}
a.secondary,button.secondary {{ background:transparent; color:{theme.fg}; box-shadow:inset 0 0 0 1px {theme.fg}40; }}
a.secondary:hover,button.secondary:hover {{ background:{theme.fg}14; filter:none; }}
input,select {{ width:100%; min-width:0; height:42px; padding:0 14px; border-radius:10px; border:1px solid {theme.fg}38; color:{theme.fg}; background:{theme.bg}; font:inherit; }}
input:focus,select:focus {{ outline:2px solid {theme.accent}; outline-offset:-1px; border-color:transparent; }}
a:focus-visible,button:focus-visible,summary:focus-visible {{ outline:2px solid {theme.accent}; outline-offset:2px; }}
label {{ display:block; font-size:13px; margin:0 0 5px; }}
.fields {{ display:grid; grid-template-columns:130px 1fr 170px; gap:12px; margin-bottom:16px; }}
@media (max-width:640px) {{ .fields {{ grid-template-columns:1fr; }} }}
.muted,small {{ opacity:.72; font-size:13px; }}
{animation_css}
@media (prefers-reduced-motion:reduce) {{ *,*::before,*::after {{ animation:none !important; transition:none !important; }} }}
</style></head><body><header class="head"><a href="nexlori://browser/home" title="Zur Startseite">{logo_svg(theme)}Nexlori</a></header>
<main>{body}</main></body></html>"""


def _tile(href: str, symbol: str, title: str, hint: str) -> str:
    return (
        f'<a class="tile" href="{href}"><span class="tile-icon" aria-hidden="true">{symbol}</span>'
        f"<span><strong>{title}</strong><small>{hint}</small></span></a>"
    )


def error_page_html(theme, kind: str, url: str, detail: str = "", *, animation: bool = True) -> str:
    """Eigene Fehlerseiten; ohne Verbindung mit Link zum eingebauten Spiel."""
    target = html.escape(url, quote=True)
    encoded_target = quote(url, safe="")
    detail_html = f"<p class='muted'>{html.escape(detail[:320])}</p>" if detail else ""
    pages = {
        "offline": ("Keine Verbindung", "Du bist offline", "Nexlori erreicht das Internet gerade nicht. Deine offenen Tabs bleiben erhalten."),
        "dns": ("Adresse nicht gefunden", "Diese Adresse wurde nicht gefunden", "Der Domainname konnte nicht aufgelöst werden. Prüfe die Schreibweise oder deine Verbindung."),
        "certificate": ("Sicherheitsprüfung fehlgeschlagen", "Verbindung nicht sicher", "Das Zertifikat der Website konnte nicht sicher bestätigt werden. Öffne die Seite nicht, wenn du dem Zertifikat nicht vertraust."),
        "not-found": ("Seite nicht gefunden", "Diese Seite existiert nicht", "Der Server hat die angeforderte Seite nicht gefunden (HTTP 404)."),
        "server": ("Serverfehler", "Die Website hat ein Problem", "Der Server konnte die Anfrage nicht bearbeiten. Versuche es später erneut."),
        "blocked": ("Inhalt blockiert", "Nexlori hat diese Adresse blockiert", "Diese Adresse passt zu Nexloris lokalem NSFW-Schutz. Du kannst zurück oder zur Startseite gehen."),
        "connection": ("Verbindung fehlgeschlagen", "Website nicht erreichbar", "Die Verbindung wurde abgebrochen oder der Server antwortet nicht."),
        "generic": ("Seitenfehler", "Die Seite konnte nicht geladen werden", "Nexlori konnte den Seiteninhalt nicht öffnen."),
    }
    title, heading, desc = pages.get(kind, pages["generic"])
    game = '<a class="button secondary" href="nexlori://game">Solange Snake spielen</a>' if kind == "offline" else ""
    body = f"""<h1>{html.escape(heading)}</h1><p class="lead">{html.escape(desc)}</p>{detail_html}
<div class="card"><small>Adresse</small><p style="overflow-wrap:anywhere"><strong>{target}</strong></p></div>
<div class="row"><a class="button" href="nexlori://browser/home">Zur Startseite</a>
<a class="button secondary" href="nexlori://browser/retry?url={encoded_target}">Erneut versuchen</a>{game}</div>"""
    return _shell(theme, title, body, animation=animation)


def addons_page_html(theme, *, animation: bool = True) -> str:
    body = f"""<h1>Add-ons</h1>
<p class="lead">Erweitere Nexlori mit eingebauten Add-ons oder eigenen Chromium-Erweiterungen (Manifest V3).</p>
<div class="grid two">
{_tile("nexlori://addons/builtin", "✦", "Nexlori-Add-ons", "Dunkle Seiten, Lesemodus, Saubere Links")}
{_tile("nexlori://addons/manage", "⚙", "Installierte Add-ons", "Aktivieren, ausschalten, entfernen")}
{_tile("nexlori://addons/install-zip", "+", "ZIP installieren", "Paket vom Computer auswählen")}
{_tile("nexlori://addons/install-folder", "▤", "Ordner installieren", "Entpackter Ordner mit manifest.json")}
</div>
<h2>Bekannte Projekte</h2>
<p>Die Links öffnen die Downloadseite des Projekts. Lade dort das Paket herunter und installiere es danach hier als ZIP.</p>
<div class="row"><a class="button secondary" href="https://github.com/darkreader/darkreader/releases">Dark Reader</a>
<a class="button secondary" href="https://github.com/ajayyy/SponsorBlock/releases">SponsorBlock</a>
<a class="button secondary" href="https://github.com/ClearURLs/Addon/releases">ClearURLs</a></div>
<div class="card"><h2>Vor dem Installieren</h2><p>Erweiterungen können geöffnete Websites lesen und verändern. Installiere nur Pakete, denen du vertraust, und prüfe die angeforderten Berechtigungen. Manche Erweiterungen aus dem Chrome Web Store funktionieren in Nexlori nicht.</p></div>"""
    return _shell(theme, "Add-ons", body, animation=animation)


def home_network_page_html(theme, *, animation: bool = True) -> str:
    def device(address: str, symbol: str, title: str, hint: str) -> str:
        return _tile("nexlori://home-network/open?target=" + quote(f"http://{address}/", safe=""), symbol, title, hint)

    body = f"""<h1>Heimnetz</h1>
<p class="lead">Öffne die Oberfläche von Router, NAS, Drucker oder Smart Home. Nexlori durchsucht dein Netzwerk nicht.</p>
<div class="card"><form id="device-form"><div class="fields">
<div><label for="scheme">Verbindung</label><select id="scheme"><option value="http://">HTTP</option><option value="https://">HTTPS</option></select></div>
<div><label for="host">Adresse im Heimnetz</label><input id="host" autocomplete="off" placeholder="192.168.178.1 oder nas.local" required></div>
<div><label for="port">Port (optional)</label><input id="port" inputmode="numeric" placeholder="Standard"></div></div>
<button type="submit">Gerät öffnen</button> <span id="feedback" class="muted" role="status"></span></form></div>
<h2>Häufige Geräte</h2><div class="grid">
{device("fritz.box", "F", "FRITZ!Box", "fritz.box")}
{device("192.168.178.1", "⌂", "Router", "192.168.178.1")}
{device("192.168.0.1", "⌂", "Router", "192.168.0.1")}
{device("homeassistant.local", "H", "Home Assistant", "homeassistant.local")}
{device("nas.local", "▤", "NAS", "nas.local")}
{device("printer.local", "▧", "Drucker", "printer.local")}
</div><div class="card"><h2>Gerät nicht erreichbar?</h2><p>Dein Computer muss im selben WLAN oder LAN sein. Manche Geräte haben einen anderen Namen, eine andere IP-Adresse oder brauchen HTTPS. Die richtige Adresse steht meist in der Router-Oberfläche.</p></div>
<script>
document.getElementById('device-form').addEventListener('submit',e=>{{
 e.preventDefault();let h=document.getElementById('host').value.trim(),p=document.getElementById('port').value.trim(),s=document.getElementById('scheme').value;
 if(!h||/\\s|@|\\/|#/.test(h)){{document.getElementById('feedback').textContent='Bitte nur IP-Adresse oder lokalen Hostnamen eingeben.';return;}}
 if(p && (!/^\\d{{1,5}}$/.test(p)||+p<1||+p>65535)){{document.getElementById('feedback').textContent='Der Port muss zwischen 1 und 65535 liegen.';return;}}
 const target=s+h+(p?':'+p:'')+'/';
 location.href='nexlori://home-network/open?target='+encodeURIComponent(target);
}});
</script>"""
    return _shell(theme, "Heimnetz", body, animation=animation)
