import pytest

from app.locations import encode_countries, flag, parse_location


@pytest.mark.parametrize("text, countries, remote", [
    ("Hawthorne, CA", {"US"}, False),
    ("Santa Clara,CA", {"US"}, False),
    ("US, MA, Wilmington", {"US"}, False),
    ("US-CA-Menlo Park", {"US"}, False),
    ("Remote - USA", {"US"}, True),
    ("USA - Remote, CO", {"US"}, True),
    ("Remote in the US", {"US"}, True),
    ("Bangalore,IND", {"IN"}, False),
    ("Bengaluru, India", {"IN"}, False),
    ("Singapore,SGP", {"SG"}, False),
    ("Rehovot,ISR", {"IL"}, False),
    ("London, United Kingdom", {"GB"}, False),
    ("Remote - United Kingdom", {"GB"}, True),
    ("Toronto, CA", {"CA"}, False),
    ("Toronto, Ontario, Canada", {"CA"}, False),
    ("Remote Canada", {"CA"}, True),
    ("Vienna - MSO; Remote Austria", {"AT"}, True),
    ("CO-Colombia-Remote", {"CO"}, True),
    ("Philippines, Cavite (jp)", {"PH"}, False),
    ("Ireland, Limerick; United Kingdom, Edinburgh, SC, Freer", {"IE", "GB"}, False),
    ("Shanghai,CHN; Tokyo,JPN; Tainan,TWN; Bundang,KOR", {"CN", "JP", "TW", "KR"}, False),
    ("Mountain View, Ca, USA;Novi, Mi, USA", {"US"}, False),
    ("San Francisco, CA � New York, NY � United States", {"US"}, False),
    ("Albuquerque, New Mexico", {"US"}, False),
    ("Remote - Georgia", {"US"}, True),
    ("Minnesota", {"US"}, False),
    ("Hybrid - Sydney", {"AU"}, False),
    ("Dublin,IRL", {"IE"}, False),
    ("Berlin, Germany", {"DE"}, False),
    ("Hybrid", set(), False),
    ("Distributed", set(), True),
    ("2 Locations", set(), False),
    ("North America", set(), False),
    ("", set(), False),
    (None, set(), False),
])
def test_parse_location(text, countries, remote):
    found, is_remote = parse_location(text)
    assert set(found) == countries
    assert is_remote is remote


def test_encoding_round_trip_and_labels():
    assert encode_countries({"US", "DE"}) == ",DE,US,"
    assert encode_countries(set()) == ""
    assert flag("US") == "🇺🇸" and flag("??") == ""
