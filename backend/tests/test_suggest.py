from services.external_apis import _format_suggestion


def test_house_address():
    s = _format_suggestion({
        "type": "house", "street": "Lindenstraße", "housenumber": "27",
        "postcode": "12345", "city": "Musterstadt", "state": "Nordrhein-Westfalen",
    }, 7.86, 52.19)
    assert s.label == "Lindenstraße 27"
    assert s.detail == "12345 Musterstadt, Nordrhein-Westfalen"
    assert (s.lat, s.lng) == (52.19, 7.86)


def test_named_house_keeps_name():
    s = _format_suggestion({
        "type": "house", "name": "Musterstadt (Westf)", "street": "Bahnhofstraße",
        "housenumber": "193", "postcode": "12345", "city": "Musterstadt",
    }, 7.86, 52.19)
    assert s.label == "Musterstadt (Westf), Bahnhofstraße 193"


def test_city():
    s = _format_suggestion({
        "type": "city", "name": "Musterstadt", "postcode": "12345",
        "county": "Kreis Steinfurt", "state": "Nordrhein-Westfalen",
    }, 7.86, 52.19)
    assert s.label == "Musterstadt"
    assert s.detail == "Kreis Steinfurt · PLZ 12345"


def test_district_shows_its_town():
    s = _format_suggestion({
        "type": "locality", "name": "Nauen", "city": "St. Tönis", "county": "Kreis Viersen",
    }, 6.5, 51.3)
    assert s.detail == "St. Tönis · Kreis Viersen"


def test_suggest_endpoint_offline_returns_empty_list(client):
    res = client.get("/api/geocode/suggest", params={"q": "Musterstadt"})
    assert res.status_code == 200
    assert res.json() == {"suggestions": []}
