"""Find local businesses on Google Maps, with the contact address each one publishes on its own website.

Returns business details only. Named people's email addresses are left out, even when a site lists them.
"""

import argparse
import csv
import math
import os
import re
import sys
import unicodedata
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

import requests

import netguard

COST_PER_PLACE = 0.006  # dollars. The scraper listed $4 per 1,000 places in December 2026; this leaves some room
ACTOR = "https://api.apify.com/v2/acts/compass~crawler-google-places/run-sync-get-dataset-items"
SHARED_INBOXES = {
    "info", "contact", "contactus", "hello", "hi", "sales", "office", "admin", "enquiries", "enquiry",
    "inquiries", "inquiry", "support", "help", "team", "mail", "reception", "bookings", "booking",
    "service", "services", "customerservice", "care", "studio", "shop", "post", "reservations", "orders",
    # The same words in other languages. Left out: any that are also people's names.
    "kontakt", "contacto", "contato", "contatti", "contactenos", "hola", "bonjour", "hallo", "ventas", "vendas", "vendite", "verkauf",
    "vertrieb", "verkoop", "vente", "commercial", "comercial", "commerciale", "buero", "bureau", "oficina", "ufficio", "biuro",
    "kontor", "sekretariat", "secretariat", "segreteria", "secretaria", "accueil", "empfang", "rezeption", "recepcion", "recepcao",
    "reservas", "reservation", "reservierung", "prenotazioni", "rezervasyon", "informacion", "informacje", "informazioni", "bilgi",
    "iletisim", "atencion", "atendimento", "sac", "kundenservice", "klantenservice", "toiawase", "otoiawase", "tienda", "loja",
}
# Many businesses use a page on one of these as their website, so the address alone doesn't tell them apart.
SHARED_SITES = ("facebook.com", "instagram.com", "linktr.ee", "tiktok.com", "x.com", "twitter.com", "youtube.com", "wa.me", "whatsapp.com",
                "t.me", "line.me", "lin.ee", "vk.com", "sites.google.com", "goo.gl", "bit.ly",
                "g.page", "fb.com", "fb.me", "linkedin.com")
COLUMNS = ("name", "category", "address", "phone", "website", "email", "rating", "reviews", "maps")
_LINK = re.compile(r"""<a\s[^>]{0,500}?href=["']([^"'#]{1,500})["']""", re.I)
_CONTACT = re.compile("contact|kontakt|contat|impressum|iletisim|inquiry|enquir|toiawase|контакт|問い合わせ|联系|聯絡|聯繫|문의|اتصل|تواصل|संपर्क", re.I)


class Failed(Exception):
    """A failure whose message is written for the person running this."""


def _site(host: str) -> str:
    """One spelling for each site: "www.münchen.de" and "xn--mnchen-3ya.de" are the same."""
    host = host.lower().removeprefix("www.")
    try:
        return host.encode("idna").decode()
    except UnicodeError:
        return host


def _on_shared_site(host: str) -> bool:
    return any(host == site or host.endswith("." + site) for site in SHARED_SITES)


def shared_email(html: str, host: str) -> str:
    site = _site(host)
    try:
        native = site.encode().decode("idna")
    except UnicodeError:
        native = site
    # Not every language puts a space before or after an address. An accented letter just before one is part of it.
    letter = "0-9A-Za-zÀ-ÖØ-öø-ɏ"
    address = rf"(?<![{letter}])([{letter}][{letter}._%+-]{{0,63}})@((?:www\.)?(?:{re.escape(site)}|{re.escape(native)}))(?![.-]?[0-9A-Za-z])"
    for local, domain in re.findall(address, unquote(html), re.I):
        if local.lower() in SHARED_INBOXES:
            return f"{local}@{domain}".lower()
    return ""


def find_email(website: str) -> str:
    try:
        home = netguard.get(website, cap=600_000, seconds=10)
        html, host = home.body.decode("utf-8", "replace"), urlsplit(home.url).hostname or ""
        if _on_shared_site(_site(host)):
            return ""
        found = shared_email(html, host)
        if found:
            return found
        links = (urljoin(home.url, link) for link in _LINK.findall(html) if _CONTACT.search(unquote(link)))
        target = next((link for link in links if _site(urlsplit(link).hostname or "") == _site(host)), "")
        if not target:
            return ""
        return shared_email(netguard.get(target, cap=600_000, seconds=10).body.decode("utf-8", "replace"), host)
    except (netguard.Blocked, netguard.FetchError, ValueError):
        return ""


@dataclass(frozen=True)
class Search:
    terms: tuple[str, ...]
    where: str
    count: int = 20
    website: bool = False  # only places that have one
    min_reviews: int = 0
    max_reviews: int | None = None
    min_rating: float = 0
    skip: tuple[str, ...] = ()  # leave out names containing any of these
    language: str = "en"  # for the details Google Maps shows

    @property
    def filtering(self) -> bool:
        return bool(self.website or self.min_reviews or self.max_reviews is not None or self.min_rating or self.skip)

    @property
    def per_term(self) -> int:
        """Filters drop many places, so look at twice as many as were asked for."""
        return math.ceil(self.count * (2 if self.filtering else 1) / len(self.terms))

    @property
    def cost(self) -> float:
        return round(self.per_term * len(self.terms) * COST_PER_PLACE, 3)


def _plain(text: str) -> str:
    """So a name matches however it was typed: capitals, accents, wide letters and curly apostrophes."""
    return unicodedata.normalize("NFKC", text).casefold().replace("\u2019", "'")


def _why_not(item: dict, website: str, search: Search) -> str:
    if item.get("permanentlyClosed") or item.get("temporarilyClosed"):
        return "closed"
    if search.website and not website:
        return "without a website"
    name = _plain(str(item.get("title") or ""))
    if any(_plain(word) in name for word in search.skip):
        return "on your skip list"
    reviews = item.get("reviewsCount") or 0
    if reviews < search.min_reviews or (search.max_reviews is not None and reviews > search.max_reviews):
        return "outside your review range"
    if (item.get("totalScore") or search.min_rating) < search.min_rating:
        return f"rated under {search.min_rating:g}"
    return ""


def _web_link(value) -> str:
    """Listings are written by strangers: only plain web links get through."""
    value = str(value or "")
    try:
        parts = urlsplit(value)
        return value[:500] if parts.scheme in ("http", "https") and parts.hostname else ""
    except ValueError:
        return ""


def run(search: Search, token: str) -> dict:
    try:
        r = requests.post(ACTOR, timeout=280, headers={"Authorization": f"Bearer {token}"},
                          params={"maxTotalChargeUsd": search.cost, "timeout": 270},
                          json={"searchStringsArray": list(search.terms), "locationQuery": search.where, "language": search.language,
                                "maxCrawledPlacesPerSearch": search.per_term, "skipClosedPlaces": True,
                                "scrapePlaceDetailPage": False, "scrapeContacts": False})
        if r.status_code == 400:
            raise Failed("Apify couldn't do this search. Check --where and --language. Check your runs in Apify before trying again, as this one may have used credit.")
        if r.status_code == 401:
            raise Failed("Apify didn't accept your token. Check APIFY_TOKEN.")
        if r.status_code in (402, 403):
            raise Failed("Apify turned this down. Check in Apify that you have credit left and that your token may run Actors.")
        r.raise_for_status()
        items = r.json()
    except (requests.RequestException, ValueError) as exc:
        raise Failed("Apify didn't answer properly. Check your runs in Apify before trying again, as this one may have used credit.") from exc

    kept, left_out, seen = [], Counter(), set()
    for item in items:
        website = _web_link(item.get("website"))
        reason = _why_not(item, website, search)
        # The same place can turn up in several searches, and a chain's branches share a website.
        host = _site(urlsplit(website).hostname) if website else ""
        same = host if host and not _on_shared_site(host) else str(item.get("placeId") or item.get("url") or id(item))
        if not reason and same in seen:
            reason = "listed twice"
        if reason:
            left_out[reason] += 1
            continue
        seen.add(same)
        kept.append((item, website))

    rows = [{
        "name": str(item.get("title") or "")[:200], "category": str(item.get("categoryName") or "")[:100],
        "address": str(item.get("address") or "")[:300], "phone": str(item.get("phone") or "")[:40],
        "website": website, "email": find_email(website) if website else "",
        "rating": item.get("totalScore"), "reviews": item.get("reviewsCount") or 0,
        "maps": _web_link(item.get("url")),
    } for item, website in kept[:search.count]]
    return {"rows": rows, "left_out": dict(left_out.most_common())}


def _cell(value) -> str:
    """Stops a spreadsheet from running a listing's text as a formula."""
    text = "" if value is None else str(value)
    return "'" + text if text.lstrip()[:1] in ("=", "+", "-", "@") or text[:1] in ("\t", "\r", "\n") else text


def save(rows: list[dict], path: str) -> None:
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(COLUMNS)
        w.writerows([_cell(row[c]) for c in COLUMNS] for row in rows)


def _lines(path: str) -> list[str]:
    try:
        return Path(path).read_text(encoding="utf-8-sig").splitlines()
    except UnicodeDecodeError:
        sys.exit(f"Can't read {path}. Save it again as plain text, with the encoding set to UTF-8.")


def load_env(path: str = ".env") -> None:
    if Path(path).exists():
        for line in _lines(path):
            name, mark, value = line.partition("=")
            if mark and not name.lstrip().startswith("#") and value.strip():
                os.environ.setdefault(name.strip(), value.strip().strip("\"'"))


def _agreed(question: str) -> bool:
    try:
        return input(question).strip().lower() in ("y", "yes")
    except EOFError:  # run by a program, so there's nobody to answer
        print("\nThis question needs a person. Run the same command in your own terminal and answer it there.")
        return False


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Find local businesses and save them as a spreadsheet.")
    p.add_argument("what", nargs="+", help='one or more kinds of business, for example "coffee shop" "tea room"')
    p.add_argument("--where", required=True, help='for example "Austin, Texas"')
    p.add_argument("--language", default="en", metavar="CODE", help='language for the results, for example "es" or "pt-BR" (default: en)')
    p.add_argument("--count", type=int, default=20, help="how many you want, 1 to 200 (default: 20)")
    p.add_argument("--need-website", action="store_true", help="only businesses with a website")
    p.add_argument("--min-reviews", type=int, default=0, help="leave out businesses with fewer reviews, for example 50")
    p.add_argument("--max-reviews", type=int, help="leave out businesses with more reviews, for example 300")
    p.add_argument("--min-rating", type=float, default=0, help="leave out businesses rated lower, for example 4.5")
    p.add_argument("--skip", metavar="FILE", help="a text file of names to leave out, one per line, such as big chains")
    p.add_argument("--out", default="leads.csv", help="file to write (default: leads.csv)")
    p.add_argument("--yes", action="store_true", help="don't ask before spending")
    a = p.parse_args(argv)
    if not 1 <= a.count <= 200:
        p.error("--count must be between 1 and 200")
    if not re.fullmatch(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{2,4})?", a.language):
        p.error("--language must be a short code, such as es or pt-BR")
    if not Path(a.out).absolute().parent.is_dir():
        p.error(f"there's no folder to put {a.out} in. Make it first, or choose another name with --out")
    if a.skip and not Path(a.skip).exists():
        p.error(f"there's no file called {a.skip}")
    skip = tuple(x.strip() for x in _lines(a.skip) if x.strip()) if a.skip else ()
    load_env()
    token = os.environ.get("APIFY_TOKEN", "")
    if not token:
        print("No Apify token found. Put APIFY_TOKEN in a file called .env (see README).", file=sys.stderr)
        return 1
    if Path(a.out).exists():
        print(f"{a.out} already exists. Choose another name with --out.", file=sys.stderr)
        return 1
    search = Search(tuple(a.what), a.where, a.count, a.need_website, a.min_reviews, a.max_reviews, a.min_rating, skip, a.language)
    if not a.yes and not _agreed(f"This can use up to US${search.cost:.2f} of your Apify credit. Carry on? [y/N] "):
        print("Nothing was spent.")
        return 0
    print("Searching. This can take a few minutes.")
    try:
        found = run(search, token)
    except Failed as exc:
        print(exc, file=sys.stderr)
        return 1
    save(found["rows"], a.out)
    print(f"Saved {len(found['rows'])} businesses to {a.out}.")
    for reason, n in found["left_out"].items():
        print(f"  Left out {n}: {reason}")
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")  # on Windows, other scripts can stop the program without this
    sys.exit(main())
