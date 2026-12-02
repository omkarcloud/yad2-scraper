"""Offline tests for yad2/api.py: how a `location`, a `make` and a
`category` are looked up, and which params each search sends upstream.
Every upstream call is answered from fixtures/.

    python -m pytest yad2/test_api.py -q
"""
import gzip
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from yad2 import api, fetch, refs  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def load(name):
    opener = gzip.open if name.endswith(".gz") else open
    with opener(os.path.join(FIXTURES, name), "rt", encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture
def site(monkeypatch):
    """api.py with the cache bypassed and every upstream call answered from
    a fixture; `calls` records what was asked."""
    calls = []

    def record(name, answer):
        def fake(*args, **kwargs):
            calls.append((name, args, kwargs))
            return answer(*args, **kwargs) if callable(answer) else answer
        monkeypatch.setattr(api, name, fake)

    monkeypatch.setattr(api, "cached_call", lambda namespace, data, fn, ttl, **kw: fn(**data))
    monkeypatch.setattr(api.config, "YAD2_CONTACTS", True, raising=False)
    api._memo.clear()
    record("fetch_cities", load("cities.json.gz")["data"]["data"])
    record("fetch_areas", load("areas.json")["data"]["data"])
    record("fetch_neighborhoods", load("neighborhoods_tel_aviv.json.gz")["data"]["data"])
    record("fetch_place_suggestions", lambda text: load("place_suggestions_tel_aviv.json") if "תל" in text
           else load("place_suggestions_none.json"))
    record("fetch_property_feed", load("properties_search_forsale.json.gz")["data"])
    record("fetch_property", load("property_agency_forsale.json")["data"])
    record("fetch_property_contact", load("property_contact_agency.json")["data"])
    record("fetch_deals", load("deals_tel_aviv.json")["data"])
    record("fetch_vehicle_feed", load("vehicles_search_cars.json")["data"])
    record("fetch_vehicle_listing", load("vehicles_listing_cars.json")["data"])
    record("fetch_vehicle_catalog", lambda catalog, params=None, base=False:
           load("catalog_motorcycles.json")["data"] if base
           else load("catalog_cars_sub_models.json")["data"] if (params or {}).get("model")
           else load("catalog_cars_models.json")["data"] if (params or {}).get("manufacturer")
           else load("catalog_cars.json")["data"])
    record("fetch_dealer", lambda dealer, feed, page: load("dealer_unknown.json")["data"] if dealer == "1"
           else load("dealer_cars.json")["data"])
    record("fetch_categories", load("categories.json.gz"))
    record("fetch_product_search", load("products_search.json")["data"])
    record("fetch_product", load("product_business.json")["data"]["data"])
    record("fetch_product_contact", load("product_contact.json")["data"])
    record("fetch_seller_products", lambda seller, limit: [] if seller == "1" else load("seller_products.json")["data"])
    yield calls
    api._memo.clear()


def sent(calls, name):
    return [c for c in calls if c[0] == name][-1][1]


def search(**over):
    data = {"location": {"text": "Tel Aviv"}, "neighborhood": None, "deal_type": "forsale", "commercial_deal": None,
            "page": 1, "sort": "newest", "property_type": None, "condition": None, "query": None}
    data.update({k: None for k in ("min_price", "max_price", "min_rooms", "max_rooms", "min_size", "max_size",
                                   "min_floor", "max_floor", *refs.ALL_PROPERTY_FLAGS)})
    data.update(over)
    return api._properties_search(**data)


# ---- places --------------------------------------------------------------------------

@pytest.mark.parametrize("text, kind, ident", [
    ("Tel Aviv", "city", "5000"),               # the city Tel Aviv-Yafo, not the area "tel aviv"
    ("tel aviv-yafo", "city", "5000"),
    ("תל אביב", "city", "5000"),
    ("תל אביב יפו", "city", "5000"),
    ("Jerusalem", "city", "3000"),
    ("netanya", "city", "7400"),
    ("hagolan", "area", 83),
    ("Tel Aviv area", "region", 3),
    ("south", "region", 2),
    ("center-and-sharon", "region", 1),
])
def test_a_location_by_name(site, text, kind, ident):
    place = api._resolve_place({"text": text}, ("region", "area", "city", "neighborhood"), "a place")
    assert (place["type"], place["id"]) == (kind, ident)


def test_a_hebrew_name_the_lists_do_not_have_asks_the_sites_suggestions(site, monkeypatch):
    answer = load("place_suggestions_tel_aviv.json")
    hoods_only = {**{k: [] for k in answer}, "hoods": answer["hoods"]}     # what the site answers for a neighbourhood's name

    def suggestions(text):
        site.append(("fetch_place_suggestions", (text,), {}))
        return hoods_only
    monkeypatch.setattr(api, "fetch_place_suggestions", suggestions)
    place = api._resolve_place({"text": "תל ברוך"}, ("region", "area", "city", "neighborhood"), "a place")
    assert place["type"] == "neighborhood" and place["id"] == 312 and place["city"]["id"] == "5000"
    assert sent(site, "fetch_place_suggestions") == ("תל ברוך",)


def test_an_unknown_location_is_not_found(site):
    with pytest.raises(fetch.Yad2NotFound, match="Atlantis"):
        api._resolve_place({"text": "Atlantis qqq"}, ("city", "area"), "a city or an area")
    assert not [c for c in site if c[0] == "fetch_place_suggestions"]      # an English text is not sent to the Hebrew matcher
    with pytest.raises(fetch.Yad2NotFound):
        api._resolve_place({"text": "קקקקק"}, ("city", "area"), "a city or an area")


def test_a_location_of_the_wrong_kind_is_a_bad_request(site):
    with pytest.raises(ValueError, match="a city or an area"):
        api._resolve_place({"region": 3, "area": None, "city": None, "neighborhood": None}, ("city", "area"),
                           "a city or an area")


def test_a_location_from_a_link(site):
    place = api._resolve_place(refs.resolve_location(
        "https://www.yad2.co.il/realestate/forsale/tel-aviv-area?area=1&city=5000"), ("region", "area", "city"), "x")
    assert place["type"] == "city" and place["name_en"] == "Tel Aviv-Yafo" and api._place_ids(place)["region"] == 3
    hood = api._resolve_place({"region": 3, "area": "1", "city": "5000", "neighborhood": "1520"},
                              ("city", "neighborhood"), "x")
    assert api._place_ids(hood) == {"region": 3, "top_area": None, "area": 1, "city": "5000", "neighborhood": 1520}
    region = api._resolve_place({"region": 2, "area": None, "city": None, "neighborhood": None}, ("region",), "x")
    assert region["type"] == "region" and region["name_en"] == "South"


def test_place_view_links_back_into_location(site):
    place = api._resolve_place({"text": "Tel Aviv"}, ("city",), "x")
    view = api._place_view(place, "rent")
    assert view["type"] == "city" and view["id"] == "5000" and view["name_en"] == "Tel Aviv-Yafo"
    assert view["region"] == {"id": 3, "name": "תל אביב והסביבה", "name_en": "Tel Aviv area"}
    assert view["link"] == "https://www.yad2.co.il/realestate/rent/tel-aviv-area?city=5000"
    assert refs.resolve_location(view["link"])["city"] == "5000"


# ---- real estate ---------------------------------------------------------------------

def test_properties_search_sends_the_region_and_the_city(site):
    out = search()
    deal, params = sent(site, "fetch_property_feed")
    assert deal == "forsale"
    assert {k: v for k, v in params.items() if v is not None} == {"region": 3, "city": "5000"}
    assert out["location"]["id"] == "5000" and out["deal_type"] == "forsale" and out["sort"] == "newest"
    assert out["pagination"]["total_count"] == 10251 and len(out["properties"]) == 40


def test_properties_search_filters(site):
    search(deal_type="rent", page=3, sort="price_asc", property_type=["apartment", "sublet"], condition=["new"],
           min_price=3000, max_price=6000, min_rooms=2.0, max_rooms=3.5, min_size=40, max_floor=4, query="נוף",
           has_parking=True, pets_allowed=True, is_furnished=True)
    deal, params = sent(site, "fetch_property_feed")
    assert deal == "rent"
    assert {k: v for k, v in params.items() if v is not None} == {
        "region": 3, "city": "5000", "page": 3, "sort": "price-asc", "property": "1,43", "propertyCondition": "6",
        "text": "נוף", "minPrice": 3000, "maxPrice": 6000, "minRooms": 2, "maxRooms": 3.5, "minSquaremeter": 40,
        "maxFloor": 4, "parking": 1, "pets": 1, "furniture": 1}


def test_commercial_search_uses_its_own_types_and_deal(site):
    search(deal_type="commercial", commercial_deal=0, property_type=["offices", "land"], has_meeting_room=True)
    deal, params = sent(site, "fetch_property_feed")
    assert deal == "commercial" and params["dealType"] == 0 and params["property"] == "12,18"
    assert params["meetingRoom"] == 1


def test_neighborhood_is_found_in_its_city(site):
    out = search(neighborhood="Lev Tel Aviv")
    _, params = sent(site, "fetch_property_feed")
    assert params["neighborhood"] == 1520 and params["city"] == "5000" and params["region"] == 3
    assert out["location"]["type"] == "neighborhood" and out["location"]["city"]["id"] == "5000"
    with pytest.raises(fetch.Yad2NotFound, match="neighborhood"):
        search(neighborhood="Nowhere qq")
    with pytest.raises(ValueError, match="needs a city"):
        search(location={"text": "south"}, neighborhood="Lev Tel Aviv")


def test_an_area_is_sent_as_an_area(site):
    search(location={"text": "hagolan"})
    _, params = sent(site, "fetch_property_feed")
    assert params["region"] == 7 and params["area"] == 83 and params["city"] is None


def test_property_details_adds_the_contact(site):
    out = api._property_details("35jr2mdw")
    assert out["seller"]["phone"] == "055-4364053" and sent(site, "fetch_property_contact") == ("35jr2mdw",)


def test_contacts_can_be_switched_off(site, monkeypatch):
    monkeypatch.setattr(api.config, "YAD2_CONTACTS", False, raising=False)
    out = api._property_details("35jr2mdw")
    assert out["seller"]["phone"] is None and not [c for c in site if c[0] == "fetch_property_contact"]


def test_a_failed_contact_call_does_not_cost_the_ad(site, monkeypatch):
    def refuse(token):
        raise fetch.Yad2Blocked("HTTP 403")
    monkeypatch.setattr(api, "fetch_property_contact", refuse)
    out = api._property_details("35jr2mdw")
    assert out["id"] == "35jr2mdw" and out["seller"]["phone"] is None


def test_deals_search_place_and_params(site):
    out = api._deals_search(location={"text": "Tel Aviv"}, page=2, limit=50, sort_by="saleDate", order="desc",
                            min_rooms=3, max_rooms=None, min_year=2024, max_year=None)
    params = sent(site, "fetch_deals")[0]
    assert {k: v for k, v in params.items() if v is not None} == {
        "limit": 50, "page": 2, "sortBy": "saleDate", "order": "desc", "city": "5000", "minRooms": 3, "minSaleYear": 2024}
    assert out["sort_by"] == "sale_date" and out["location"]["id"] == "5000" and len(out["deals"]) == 8
    api._deals_search(location={"text": "hagolan"}, page=1, limit=100, sort_by="price", order="asc")
    assert sent(site, "fetch_deals")[0]["area"] == 83
    api._deals_search(location=None, page=1, limit=100, sort_by="price", order="asc")
    assert "city" not in sent(site, "fetch_deals")[0]
    api._deals_search(location={"text": "hamerkaz area"}, page=1, limit=100, sort_by="price", order="asc")
    assert sent(site, "fetch_deals")[0]["topArea"] == 2
    with pytest.raises(ValueError, match="a city or an area"):       # a region link: sold prices have no region
        api._deals_search(location={"region": 2, "area": None, "city": None, "neighborhood": None}, page=1, limit=100,
                          sort_by="price", order="asc")


def test_locations_search(site):
    out = api._locations_search("tel")
    assert out["count"] == len(out["locations"]) > 0
    first = out["locations"][0]
    assert first["type"] == "city" and first["name_en"].lower().startswith("tel") and first["link"].startswith(refs.SITE)
    tel_aviv = api._locations_search("tel aviv")["locations"]
    assert [(r["type"], r["id"]) for r in tel_aviv[:3]] == [("city", "5000"), ("area", 1), ("region", 3)]
    hebrew = api._locations_search("תל")
    assert any(row["type"] == "neighborhood" and row["city"]["id"] == "5000" for row in hebrew["locations"])
    assert api._locations_search("qqqzzz") == {"query": "qqqzzz", "count": 0, "locations": []}


# ---- vehicles ------------------------------------------------------------------------

def vehicles(**over):
    data = {"type": "cars", "page": 1, "sort": 1}
    data.update({k: None for k in ("make", "model", "location", "min_year", "max_year", "min_price", "max_price",
                                   "min_km", "max_km", "max_hand", "gearbox", "engine_type", "color", "body_type",
                                   "seats", "query", "with_photos", "with_price", "price_dropped")})
    data.update(over)
    return api._vehicles_search(**data)


def test_newest_vehicles_come_from_the_sites_own_listing(site):
    out = vehicles(seats=7)
    kind, params = sent(site, "fetch_vehicle_listing")
    assert kind == "cars" and {k: v for k, v in params.items() if v is not None} == {"seats": "7-7"}
    assert out["sort"] == "newest" and len(out["vehicles"]) == 40 and out["vehicles"][0]["created_at"]
    assert not [c for c in site if c[0] == "fetch_vehicle_feed"]


def test_a_sorted_vehicle_search_sends_ranges_and_ids(site):
    out = vehicles(sort=3, page=2, make="toyota", model="קורולה", min_year=2019, max_year=2023, max_price=90000,
                   min_km=10000, max_hand=2, gearbox=102, seats=7, location={"text": "Tel Aviv"}, with_price=True,
                   query="שמור")
    feed, params = sent(site, "fetch_vehicle_feed")
    assert feed == "cars"
    assert {k: v for k, v in params.items() if v is not None} == {
        "page": 2, "Order": 3, "manufacturer": 19, "model": 10226, "year": "2019-2023", "price": "-1-90000",
        "km": "10000--1", "hand": "0-2", "area": 1, "gearBox": 102, "seats": 7, "info": "שמור", "priceOnly": 1}
    assert out["make"] == {"id": 19, "name": "טויוטה", "name_en": "Toyota"} and out["model"] == {"id": 10226, "name": "קורולה"}
    assert out["sort"] == "price_asc" and out["location"]["id"] == "5000" and "link" not in out["location"]


def test_other_vehicle_types_use_their_own_feed_and_catalog(site):
    vehicles(type="other", sort=4)
    assert sent(site, "fetch_vehicle_feed")[0] == "specials"
    vehicles(type="motorcycles", sort=4, make="AJP")
    assert sent(site, "fetch_vehicle_feed")[1]["manufacturer"] == 240
    assert [c for c in site if c[0] == "fetch_vehicle_catalog"][-1][1:] == (("motorcycles",), {"base": True})


def test_unknown_make_and_model(site):
    with pytest.raises(fetch.Yad2NotFound, match="make 'Zzqq'"):
        vehicles(make="Zzqq")
    with pytest.raises(fetch.Yad2NotFound, match="model 'Nomodel'"):
        vehicles(make="19", model="Nomodel")
    assert api._make("cars", "טויוטה")["id"] == 19 and api._make("cars", "19")["name_en"] == "Toyota"
    with pytest.raises(fetch.Yad2NotFound):
        api._make("cars", "99999")


def test_a_model_named_by_a_number_is_found_by_its_name():
    # Peugeot's 5008 as vehicles_search_cars.json has it; the 508 row is made up in the same shape
    rows = [{"id": 10668, "name": "508"}, {"id": 10669, "name": "5008"}]
    assert api._by_name_or_id(rows, "5008", "model", "")["id"] == 10669
    assert api._by_name_or_id(rows, "10668", "model", "")["name"] == "508"       # an id still wins
    with pytest.raises(fetch.Yad2NotFound, match="model '50'"):
        api._by_name_or_id(rows, "50", "model", "")                             # digits match a whole name only


def test_span():
    assert api._span(None, None) is None and api._span(2019, 2023) == "2019-2023"
    assert api._span(None, 5) == "-1-5" and api._span(5, None) == "5--1"


def test_unknown_dealer_is_not_found(site):
    with pytest.raises(fetch.Yad2NotFound, match="dealer 1"):
        api._dealers_vehicles("1", "cars", 1)
    out = api._dealers_vehicles("4982084", "other", 1)
    assert out["dealer"]["name"] == "רכב אטמור" and sent(site, "fetch_dealer") == ("4982084", "other", 1)


def test_makes_and_models_list(site):
    makes = api.makes_list(type="cars")
    assert makes["count"] == 127 and makes["years"] == {"min": 1971, "max": 2027}
    models = api.models_list(make="Toyota", model=None)
    assert models["count"] == 45 and models["make"]["id"] == 19 and models["sub_models"] == []
    trims = api.models_list(make="19", model="10226")
    assert trims["model"] == {"id": 10226, "name": "קורולה"} and trims["count"] == 173 and len(trims["sub_models"]) == 173


# ---- market --------------------------------------------------------------------------

def products(**over):
    data = {"query": "ספה", "category": None, "page": 1, "limit": 20, "sort": "relevance", "min_price": None,
            "max_price": None, "condition": None, "location": None, "business_only": None}
    data.update(over)
    return api._products_search(**data)


def test_products_search_params(site):
    out = products(page=2, limit=50, sort="priceAsc", min_price=100, condition=2, business_only=True,
                   location={"text": "Tel Aviv"})
    params, handle = sent(site, "fetch_product_search")
    assert handle is None and {k: v for k, v in params.items() if v is not None} == {
        "q": "ספה", "pageNumber": 2, "itemsPerPage": 50, "sortOption": "priceAsc", "minPrice": 100, "conditions": 2,
        "cities": "5000", "isSMB": "true"}
    assert out["sort"] == "price_asc" and out["query"] == "ספה" and out["category"] is None
    assert out["pagination"]["page"] == 2 and out["pagination"]["items_per_page"] == 50
    products(location={"text": "hagolan"})
    assert sent(site, "fetch_product_search")[0]["areas"] == 83


def test_a_category_is_listed_by_its_hebrew_handle(site):
    out = products(query=None, category="furniture_living-room-and-hospitality-environment")
    params, handle = sent(site, "fetch_product_search")
    assert handle == "ריהוט_סלון-וסביבת-אירוח" and params["q"] is None and params["sortOption"] is None
    assert out["category"]["category"] == "furniture_living-room-and-hospitality-environment"
    assert out["category"]["link"].endswith("/market/collections/furniture_living-room-and-hospitality-environment")
    products(query=None, category="ריהוט")
    assert sent(site, "fetch_product_search")[1] == "ריהוט"
    with pytest.raises(fetch.Yad2NotFound, match="no-such"):
        products(query=None, category="no-such")


def test_product_details_and_seller(site):
    out = api.products_details("15438254407740")
    assert out["website"] == "https://www.sofa4u.co.il/" and out["seller"]["phone"] == "03-5505354"
    seller = api._sellers_products("3667095", 20)
    assert seller["seller_id"] == 3667095 and seller["count"] == 10 and seller["products"][0]["description"]
    with pytest.raises(fetch.Yad2NotFound, match="seller 1"):
        api._sellers_products("1", 20)


def test_categories_list(site):
    out = api.categories_list()
    assert len(out["categories"]) == 25 and out["count"] == 478
