"""Against pretend services. Nothing here spends money."""

import csv
import http.server
import threading

import httpcore
import pytest

import lead_finder as leads
import netguard


@pytest.mark.parametrize("ip", ["127.0.0.1", "10.0.0.1", "172.16.0.1", "192.168.1.1", "169.254.169.254", "0.0.0.0",
                                "100.64.0.1", "224.0.0.1", "::1", "fe80::1%en0", "fc00::1", "fd00:ec2::254", "::ffff:127.0.0.1",
                                "::ffff:169.254.169.254", "64:ff9b::a9fe:a9fe", "2002:7f00:1::", "2001::1"])
def test_private_addresses_are_never_public(ip):
    assert not netguard.is_public(ip)


def test_ordinary_addresses_are_public():
    assert netguard.is_public("93.184.216.34") and netguard.is_public("2606:4700::1111")


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "http://2130706433/", "http://0x7f.1/", "http://localhost/", "http://127.1/",
                                 "http://[::1]/", "http://[::ffff:169.254.169.254]/", "file:///etc/passwd", "gopher://example.com/",
                                 "http://user:pw@example.com/", "http://example.com:22/", "http://localtest.me/", "http://", "ftp://example.com"])
def test_internal_and_odd_urls_are_blocked(url):
    with pytest.raises((netguard.Blocked, netguard.FetchError)):
        netguard.get(url, seconds=5)


@pytest.fixture
def site(monkeypatch):
    """A local server that stands in for the public web on port 80."""
    pages = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            status, headers, body = pages.get(self.path, (404, {}, b""))
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            self.end_headers()
            try:
                self.wfile.write(body)
            except OSError:
                pass

        def log_message(self, *_):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    dialled, real = [], httpcore.SyncBackend.connect_tcp

    def connect(self, host, port, *args, **kw):
        dialled.append(host)
        return real(self, "127.0.0.1", server.server_port, *args, **kw)

    monkeypatch.setattr(httpcore.SyncBackend, "connect_tcp", connect)
    lookup = netguard.socket.getaddrinfo
    monkeypatch.setattr(netguard.socket, "getaddrinfo", lambda host, port, *a, **kw: [(0, 0, 0, "", ("93.184.216.34", port))]
                        if host.endswith("example.com") else lookup(host, port, *a, **kw))
    pages["dialled"] = dialled
    yield pages
    server.shutdown()


def test_connects_to_the_address_it_checked(site):
    """Not to the name, which could resolve differently the second time."""
    site["/"] = (200, {}, b"hi")
    assert netguard.get("http://example.com/").body == b"hi"
    assert site["dialled"] == ["93.184.216.34"]


@pytest.mark.parametrize("target", ["http://169.254.169.254/latest/meta-data/", "http://127.0.0.1/", "http://localhost/", "file:///etc/passwd"])
def test_redirects_inside_are_blocked(site, target):
    site["/"] = (302, {"Location": target}, b"")
    with pytest.raises(netguard.Blocked):
        netguard.get("http://example.com/")


def test_endless_redirects_and_huge_pages_stop(site):
    import gzip
    site["/loop"] = (302, {"Location": "/loop"}, b"")
    with pytest.raises(netguard.FetchError):
        netguard.get("http://example.com/loop")
    site["/bomb"] = (200, {"Content-Encoding": "gzip"}, gzip.compress(b"a" * 50_000_000))
    assert len(netguard.get("http://example.com/bomb", cap=1000).body) == 1000


class Reply:
    def __init__(self, items, status=200):
        self.items, self.status_code = items, status

    def raise_for_status(self):
        pass

    def json(self):
        return self.items


@pytest.fixture
def apify(monkeypatch):
    """A pretend Apify. Set `.items`; what was asked is kept in `.calls`."""
    class Fake:
        items, status, calls = [], 200, []
    fake = Fake()
    fake.calls = []
    monkeypatch.setattr(leads.requests, "post", lambda *a, **kw: fake.calls.append(kw) or Reply(fake.items, fake.status))
    return fake


def place(name, site="x", reviews=120, score=4.7, **more):
    return {"title": name, "website": f"https://{site}.example/" if site else None, "reviewsCount": reviews, "totalScore": score, **more}


def test_only_shared_inboxes_on_the_businesses_own_site_are_kept(site, apify):
    site["/"] = (200, {}, b"jane.doe@example.com info@example.com sales@other.org")
    apify.items = [{"title": "A", "website": "http://example.com"}, {"title": "B", "website": "javascript:alert(1)"}]
    rows = leads.run(leads.Search(("cafes",), "Leeds", 20), "secret-token")["rows"]
    assert rows[0]["email"] == "info@example.com" and rows[1]["website"] == "" and "jane" not in str(rows)
    asked = apify.calls[0]
    assert asked["params"]["maxTotalChargeUsd"] == 0.12 and "secret-token" not in str(asked["params"])


def test_filters_say_what_they_left_out(monkeypatch, apify):
    monkeypatch.setattr(leads, "find_email", lambda _: "")
    apify.items = [place("Blue Door", "bluedoor"), place("Blue Door East", "www.bluedoor"), place("MegaCoffee Leeds", "mega"), place("No Site", None),
                   place("New", "new", reviews=9), place("Huge", "huge", reviews=900), place("Rough", "rough", score=3.1),
                   place("Shut", "shut", permanentlyClosed=True), place("Unrated", "unrated", score=None)]
    found = leads.run(leads.Search(("coffee shop", "tea room", "bakery"), "Leeds", 10, True, 50, 300, 4, ("megacoffee",)), "t")
    assert [r["name"] for r in found["rows"]] == ["Blue Door", "Unrated"]
    assert found["left_out"] == {"outside your review range": 2, "listed twice": 1, "on your skip list": 1, "without a website": 1, "rated under 4": 1, "closed": 1}
    # 20 places wanted across three searches is seven each, and the spending limit sent matches what was shown.
    assert apify.calls[0]["json"]["maxCrawledPlacesPerSearch"] == 7 and apify.calls[0]["params"]["maxTotalChargeUsd"] == 0.126


def test_never_more_than_were_asked_for(monkeypatch, apify):
    monkeypatch.setattr(leads, "find_email", lambda _: "")
    apify.items = [place(f"G{i}", f"g{i}") for i in range(30)]
    assert len(leads.run(leads.Search(("cafes",), "Leeds", 5), "t")["rows"]) == 5


def test_only_real_web_links_survive_from_listings():
    assert leads._web_link("https://a.com/x") == "https://a.com/x"
    assert [leads._web_link(v) for v in ("a.com", "javascript:alert(1)", "https://", "http://[bad", None, 7)] == [""] * 6


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("APIFY_TOKEN", raising=False)
    return tmp_path


def test_from_command_to_spreadsheet(folder, monkeypatch, apify):
    monkeypatch.setenv("APIFY_TOKEN", "t")
    apify.items = [place("=HYPERLINK(1)", None, phone="+44 1")]
    assert leads.main(["cafes", "--where", "Leeds", "--yes"]) == 0
    rows = list(csv.DictReader(open("leads.csv", encoding="utf-8-sig")))
    assert rows[0]["name"] == "'=HYPERLINK(1)" and rows[0]["phone"] == "'+44 1"
    assert leads.main(["cafes", "--where", "Leeds", "--yes"]) == 1 and len(apify.calls) == 1  # never overwrites, never pays for nothing


def test_no_token_and_no_yes_spend_nothing(folder, monkeypatch, apify, capsys):
    assert leads.main(["cafes", "--where", "Leeds", "--yes"]) == 1 and "APIFY_TOKEN" in capsys.readouterr().err
    monkeypatch.setenv("APIFY_TOKEN", "t")
    monkeypatch.setattr("builtins.input", lambda _: "")
    assert leads.main(["cafes", "--where", "Leeds"]) == 0 and apify.calls == []


@pytest.mark.parametrize("status, words", [(400, "--language"), (401, "token"), (402, "credit")])
def test_apifys_refusals_are_explained(folder, monkeypatch, apify, capsys, status, words):
    monkeypatch.setenv("APIFY_TOKEN", "t")
    apify.status = status
    assert leads.main(["cafes", "--where", "Leeds", "--yes"]) == 1 and words in capsys.readouterr().err


@pytest.mark.parametrize("page, host, found", [
    ("邮箱info@example.com电话", "example.com", "info@example.com"),
    ("メール：Info@example.com。", "www.example.com", "info@example.com"),
    ("kontakt@münchen.example", "xn--mnchen-3ya.example", "kontakt@münchen.example"),
    ("ventas@xn--mnchen-3ya.example", "münchen.example", "ventas@xn--mnchen-3ya.example"),
    ("info@xn--e1afmkfd.xn--p1ai", "xn--e1afmkfd.xn--p1ai", "info@xn--e1afmkfd.xn--p1ai"),
    ("jane.info@example.com josé.info@example.com andrésales@example.com", "example.com", ""),
    ("info@example.com.au info@example.community info@example.com-shop.org info@notexample.com", "example.com", "")])
def test_addresses_are_read_in_any_script(page, host, found):
    assert leads.shared_email(page, host) == found


@pytest.mark.parametrize("link", ["/kontakt", "contacto.html", "/%E3%81%8A%E5%95%8F%E3%81%84%E5%90%88%E3%82%8F%E3%81%9B", "/контакты", "/اتصل-بنا"])
def test_contact_pages_are_found_in_other_languages(site, link):
    path = netguard.clean_url(netguard.urljoin("http://example.com/", link)).removeprefix("http://example.com")
    site["/"] = (200, {}, f'<link href="/contact-form/style.css"><a href="mailto:contact@other.org">x</a><a class="b" href="{link}">x</a>'.encode())
    site[path] = (200, {}, b"info@example.com")
    assert leads.find_email("http://example.com/") == "info@example.com"


def test_businesses_whose_website_is_a_social_page_are_not_duplicates(monkeypatch, apify):
    monkeypatch.setattr(leads, "find_email", lambda _: "")
    apify.items = [{"title": n, "placeId": n, "website": f"https://{host}/{n}"} for n, host in
                   (("a", "www.facebook.com"), ("b", "www.facebook.com"), ("b", "m.facebook.com"), ("c", "www.facebook.com"))]
    found = leads.run(leads.Search(("cafes",), "Manila"), "t")
    assert [r["name"] for r in found["rows"]] == ["a", "b", "c"] and found["left_out"] == {"listed twice": 1}


def test_a_social_sites_own_address_is_not_the_businesses(monkeypatch):
    monkeypatch.setattr(leads.netguard, "get", lambda url, **kw: netguard.Fetched(url, 200, {}, b"support@facebook.com"))
    assert leads.find_email("https://www.facebook.com/a") == ""


def test_other_scripts_from_command_to_spreadsheet(folder, monkeypatch, apify):
    # As Notepad and TextEdit save them: with an invisible mark at the start, and a curly apostrophe.
    monkeypatch.setattr(leads.os, "environ", {})
    (folder / ".env").write_text("APIFY_TOKEN=t\n", encoding="utf-8-sig")
    (folder / "除外.txt").write_text("スターバックス\nJoe\u2019s\n", encoding="utf-8-sig")
    apify.items = [place("喫茶店 さくら", None, address="大阪市"), place("ｽﾀｰﾊﾞｯｸｽ 梅田", None), place("JOE'S", None), place("مقهى", None)]
    assert leads.main(["カフェ", "--where", "大阪", "--language", "ja", "--skip", "除外.txt", "--out", "結果.csv", "--yes"]) == 0
    rows = list(csv.DictReader(open("結果.csv", encoding="utf-8-sig")))
    assert [r["name"] for r in rows] == ["喫茶店 さくら", "مقهى"] and rows[0]["address"] == "大阪市"
    asked = apify.calls[0]["json"]
    assert (asked["searchStringsArray"], asked["locationQuery"], asked["language"]) == (["カフェ"], "大阪", "ja")


@pytest.mark.parametrize("extra", [["--language", "Japanese"], ["--out", "missing/leads.csv"]])
def test_mistakes_are_caught_before_paying(folder, monkeypatch, apify, extra):
    monkeypatch.setenv("APIFY_TOKEN", "t")
    with pytest.raises(SystemExit):
        leads.main(["cafes", "--where", "Leeds", "--yes", *extra])
    assert apify.calls == []


def test_an_unreadable_token_file_is_explained(folder, apify):
    (folder / ".env").write_text("APIFY_TOKEN=t\n", encoding="utf-16")
    with pytest.raises(SystemExit, match="UTF-8"):
        leads.main(["cafes", "--where", "Leeds", "--yes"])


def test_only_a_person_can_say_yes(folder, monkeypatch, apify, capsys):
    monkeypatch.setenv("APIFY_TOKEN", "t")
    def nobody(_):
        raise EOFError
    monkeypatch.setattr("builtins.input", nobody)
    assert leads.main(["cafes", "--where", "Leeds"]) == 0 and apify.calls == [] and "Nothing was spent" in capsys.readouterr().out
    monkeypatch.setattr("builtins.input", lambda _: "Yes")
    assert leads.main(["cafes", "--where", "Leeds"]) == 0 and len(apify.calls) == 1


def test_a_broken_contact_link_doesnt_lose_an_address_already_found(site):
    site["/"] = (200, {}, b'info@example.com <a href="http://[contact-url]">x</a>')
    assert leads.find_email("http://example.com/") == "info@example.com"


def test_a_rejected_search_still_warns_about_credit(folder, monkeypatch, apify, capsys):
    monkeypatch.setenv("APIFY_TOKEN", "t")
    apify.status = 400
    assert leads.main(["cafes", "--where", "Leeds", "--yes"]) == 1 and "may have used credit" in capsys.readouterr().err
