from tests.conftest import register

IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148"
DESKTOP = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0 Safari/537.36"


def click(client, code, country=None, ua=DESKTOP, referer=None):
    headers = {"User-Agent": ua}
    if country:
        headers["CF-IPCountry"] = country
    if referer:
        headers["Referer"] = referer
    resp = client.get(f"/{code}", headers=headers)
    assert resp.status_code == 302


def test_stats_start_at_zero(client, auth_headers, make_link):
    link = make_link()
    stats = client.get(f"/links/{link['code']}/stats", headers=auth_headers).json()
    assert stats["total_clicks"] == 0
    assert stats["by_country"] == {}
    assert stats["last_7_days"] == []


def test_clicks_are_counted_by_country_and_device(client, auth_headers, make_link):
    link = make_link()
    click(client, link["code"], country="IN", ua=IPHONE)
    click(client, link["code"], country="IN", ua=DESKTOP)
    click(client, link["code"], country="us", ua=DESKTOP)  # header is normalised to upper case
    click(client, link["code"])  # no country header

    stats = client.get(f"/links/{link['code']}/stats", headers=auth_headers).json()
    assert stats["total_clicks"] == 4
    assert stats["by_country"] == {"IN": 2, "US": 1, "XX": 1}
    assert stats["by_device"] == {"mobile": 1, "desktop": 3}
    assert sum(day["clicks"] for day in stats["last_7_days"]) == 4


def test_invalid_country_header_becomes_unknown(client, auth_headers, make_link):
    link = make_link()
    click(client, link["code"], country="<script>")
    stats = client.get(f"/links/{link['code']}/stats", headers=auth_headers).json()
    assert stats["by_country"] == {"XX": 1}


def test_list_shows_click_counts(client, auth_headers, make_link):
    link = make_link()
    click(client, link["code"])
    click(client, link["code"])
    items = client.get("/links", headers=auth_headers).json()["items"]
    assert items[0]["clicks"] == 2


def test_stats_are_private_to_the_owner(client, make_link):
    link = make_link()
    other = register(client, "other@example.com")
    assert client.get(f"/links/{link['code']}/stats", headers=other).status_code == 404


def test_stats_for_unknown_link_is_404(client, auth_headers):
    assert client.get("/links/nope/stats", headers=auth_headers).status_code == 404
