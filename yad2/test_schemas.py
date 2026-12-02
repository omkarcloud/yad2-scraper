"""Offline tests for the /yad2/* request schemas and the reference resolvers.

    python -m pytest yad2/test_schemas.py -q
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from yad2 import refs, schemas  # noqa: E402
from schema_fields import load_query  # noqa: E402

PROPERTY_LINK = "https://www.yad2.co.il/realestate/item/center-and-sharon/35jr2mdw"
SEARCH_LINK = "https://www.yad2.co.il/realestate/forsale/tel-aviv-area?area=1&city=5000"


def ok(schema, query):
    data, errors = load_query(schema, query)
    assert errors is None, errors
    return data


def bad(schema, query, field):
    data, errors = load_query(schema, query)
    assert data is None and field in errors["errors"], errors
    return errors["errors"][field][0]


# ---- refs --------------------------------------------------------------------------

@pytest.mark.parametrize("value, expected", [
    ("35jr2mdw", "35jr2mdw"), (" 35jr2mdw ", "35jr2mdw"), ("1qyTKDGW", "1qyTKDGW"),
    ("https://www.yad2.co.il/vehicles/item/1qyTKDGW".replace("vehicles", "realestate"), "1qyTKDGW"),
    ("https://www.yad2.co.il/realestate/item/35jr2mdw", "35jr2mdw"),
    (PROPERTY_LINK, "35jr2mdw"), (PROPERTY_LINK + "?opened-from=feed#x", "35jr2mdw"),
    ("www.yad2.co.il/realestate/item/35jr2mdw", "35jr2mdw"), ("//www.yad2.co.il/realestate/item/35jr2mdw/", "35jr2mdw"),
])
def test_resolve_property(value, expected):
    assert refs.resolve_property(value) == expected


@pytest.mark.parametrize("value", [
    "", "abc", "35jr-mdw", "35jr2mdw35jr2mdw1", "https://www.yad2.co.il/vehicles/item/7sqg9yk5",
    "https://www.zillow.com/realestate/item/35jr2mdw", "https://www.yad2.co.il/realestate/forsale",
])
def test_resolve_property_refuses(value):
    with pytest.raises(ValueError):
        refs.resolve_property(value)


def test_resolve_vehicle_and_product():
    assert refs.resolve_vehicle("https://www.yad2.co.il/vehicles/item/7sqg9yk5?x=1") == "7sqg9yk5"
    assert refs.resolve_vehicle("1qyTKDGW") == "1qyTKDGW"           # a token keeps its case: the site's are case-sensitive
    assert refs.resolve_vehicle("https://www.yad2.co.il/vehicles/item/MkAjEFpX") == "MkAjEFpX"
    with pytest.raises(ValueError):
        refs.resolve_vehicle(PROPERTY_LINK)
    assert refs.resolve_product("15438254407740") == "15438254407740"
    assert refs.resolve_product("https://www.yad2.co.il/market/item/15438254407740?spot=3") == "15438254407740"
    for value in ("abc", "12", "https://www.yad2.co.il/market/collections/furniture", "https://example.com/market/item/1234567"):
        with pytest.raises(ValueError):
            refs.resolve_product(value)


def test_resolve_many():
    assert refs.resolve_properties("35jr2mdw, mzsc5rjb,35jr2mdw, " + PROPERTY_LINK) == ["35jr2mdw", "mzsc5rjb"]
    assert refs.resolve_vehicles("7sqg9yk5,l9hbk842") == ["7sqg9yk5", "l9hbk842"]
    with pytest.raises(ValueError, match="at least one"):
        refs.resolve_properties(" , ")
    tokens = [f"{n:08d}" for n in range(101)]
    assert len(refs.resolve_properties(",".join(tokens[:100]))) == 100
    with pytest.raises(ValueError, match="At most 100"):
        refs.resolve_properties(",".join(tokens))
    with pytest.raises(ValueError):
        refs.resolve_vehicles("7sqg9yk5,abc")


def test_resolve_agency_dealer_seller_category():
    assert refs.resolve_agency("9022978") == "9022978"
    assert refs.resolve_agency("https://www.yad2.co.il/realestate/agency/9022978/forsale") == "9022978"
    assert refs.resolve_dealer("https://www.yad2.co.il/vehicles/agency/4982084/cars?page=2") == "4982084"
    assert refs.resolve_seller(" 3667095 ") == "3667095"
    for resolve, value in ((refs.resolve_agency, "abc"), (refs.resolve_agency, "https://www.yad2.co.il/vehicles/agency/1/cars"),
                           (refs.resolve_dealer, "https://www.yad2.co.il/realestate/agency/1/forsale"),
                           (refs.resolve_seller, "x1"), (refs.resolve_category, "a b"), (refs.resolve_category, "")):
        with pytest.raises(ValueError):
            resolve(value)
    assert refs.resolve_category("furniture") == "furniture"
    assert refs.resolve_category("https://www.yad2.co.il/market/collections/furniture_childrens-room?x=1") == "furniture_childrens-room"
    assert refs.resolve_category("ריהוט_סלון-וסביבת-אירוח") == "ריהוט_סלון-וסביבת-אירוח"


def test_resolve_location():
    assert refs.resolve_location(" Tel Aviv ") == {"text": "Tel Aviv"}
    assert refs.resolve_location("חיפה") == {"text": "חיפה"}
    assert refs.resolve_location(SEARCH_LINK) == {"region": 3, "area": "1", "city": "5000", "neighborhood": None}
    assert refs.resolve_location("https://www.yad2.co.il/realestate/rent/south") == {
        "region": 2, "area": None, "city": None, "neighborhood": None}
    assert refs.resolve_location("https://www.yad2.co.il/realestate/forsale/coastal-north?city=0070&neighborhood=12")["city"] == "0070"
    for value in ("", "https://www.yad2.co.il/realestate/forsale", "https://www.yad2.co.il/vehicles/cars",
                  "https://www.yad2.co.il/realestate/forsale/atlantis", "https://www.zillow.com/x", "x" * 101,
                  "https://www.yad2.co.il/realestate/forsale/south?city=99999"):
        with pytest.raises(ValueError):
            refs.resolve_location(value)


def test_links_and_tables():
    assert refs.search_link("rent", 3, None, "5000") == "https://www.yad2.co.il/realestate/rent/tel-aviv-area?city=5000"
    assert refs.search_link("forsale", 1) == "https://www.yad2.co.il/realestate/forsale/center-and-sharon"
    assert refs.search_link("forsale", 99) is None
    assert refs.resolve_location(refs.search_link("forsale", 3, 1, "5000", 1520)) == {
        "region": 3, "area": "1", "city": "5000", "neighborhood": "1520"}
    assert refs.absolute("//images.yad2.co.il/a.png") == "https://images.yad2.co.il/a.png"
    assert refs.absolute("a.png") is None and refs.absolute(None) is None and refs.absolute("") is None
    assert refs.property_type_name(5) == "house" and refs.property_type_name(title="משרדים", deal_type="commercial") == "offices"
    assert refs.property_type_name(title="מגרשים", deal_type="commercial") == "land"
    assert refs.property_type_name(title="מגרשים", deal_type="forsale") == "land"
    assert refs.property_type_name(title="משהו חדש") is None and refs.property_type_name(9999) is None
    assert set(refs.PROPERTY_FLAGS) == set(refs.DEAL_TYPES)
    assert "pets_allowed" in refs.PROPERTY_FLAGS["rent"] and "pets_allowed" not in refs.PROPERTY_FLAGS["forsale"]
    assert "is_accessible" not in refs.PROPERTY_FLAGS["commercial"]
    assert len(refs.REGIONS) == 8 and refs.VEHICLE_TYPES["other"][0] == "specials"


# ---- real estate schemas -----------------------------------------------------------

def test_properties_search_defaults_and_forms():
    data = ok(schemas.PropertiesSearchSchema, {"location": "Tel Aviv"})
    assert data["location"] == {"text": "Tel Aviv"} and data["deal_type"] == "forsale"
    assert data["page"] == 1 and data["sort"] == "newest" and data["property_type"] is None
    assert data["has_parking"] is None and data["commercial_deal"] is None
    link = ok(schemas.PropertiesSearchSchema, {"location": SEARCH_LINK, "page": "3", "sort": "PRICE_ASC", "deal_type": ""})
    assert link["location"]["city"] == "5000" and link["page"] == 3 and link["sort"] == "price_asc"
    assert link["deal_type"] == "forsale"
    full = ok(schemas.PropertiesSearchSchema, {
        "location": "חיפה", "deal_type": "rent", "property_type": "Apartment, sublet", "condition": "new,renovated",
        "min_price": "3000", "max_price": "6000", "min_rooms": "2.5", "max_rooms": "4", "min_size": "50",
        "min_floor": "-1", "max_floor": "3", "query": " נוף  לים ", "pets_allowed": "true", "is_furnished": "1",
        "neighborhood": "Hadar"})
    assert full["property_type"] == ["apartment", "sublet"] and full["condition"] == ["new", "renovated"]
    assert full["min_rooms"] == 2.5 and full["min_floor"] == -1 and full["query"] == "נוף לים"
    assert full["pets_allowed"] is True and full["is_furnished"] is True and full["neighborhood"] == "Hadar"
    commercial = ok(schemas.PropertiesSearchSchema, {"location": "Tel Aviv", "deal_type": "commercial",
                                                    "commercial_deal": "sale", "property_type": "offices,land",
                                                    "has_meeting_room": "true", "has_parking": "true"})
    assert commercial["commercial_deal"] == 0 and commercial["property_type"] == ["offices", "land"]
    assert ok(schemas.PropertiesSearchSchema, {"location": "x", "deal_type": "commercial", "commercial_deal": "rent"})["commercial_deal"] == 1


@pytest.mark.parametrize("query, field", [
    ({}, "location"),
    ({"location": ""}, "location"),
    ({"location": "https://www.zillow.com/x"}, "location"),
    ({"location": "Tel Aviv", "deal_type": "auction"}, "deal_type"),
    ({"location": "Tel Aviv", "sort": "cheapest"}, "sort"),
    ({"location": "Tel Aviv", "page": "0"}, "page"),
    ({"location": "Tel Aviv", "page": "2001"}, "page"),
    ({"location": "Tel Aviv", "pets_allowed": "true"}, "pets_allowed"),
    ({"location": "Tel Aviv", "has_parking": "false"}, "has_parking"),
    ({"location": "Tel Aviv", "deal_type": "commercial", "is_accessible": "true"}, "is_accessible"),
    ({"location": "Tel Aviv", "deal_type": "rent", "has_meeting_room": "true"}, "has_meeting_room"),
    ({"location": "Tel Aviv", "deal_type": "commercial", "property_type": "apartment"}, "property_type"),
    ({"location": "Tel Aviv", "property_type": "offices"}, "property_type"),
    ({"location": "Tel Aviv", "property_type": "sublet"}, "property_type"),
    ({"location": "Tel Aviv", "property_type": "castle"}, "property_type"),
    ({"location": "Tel Aviv", "deal_type": "commercial", "condition": "new"}, "condition"),
    ({"location": "Tel Aviv", "condition": "shiny"}, "condition"),
    ({"location": "Tel Aviv", "commercial_deal": "rent"}, "commercial_deal"),
    ({"location": "Tel Aviv", "min_price": "5", "max_price": "2"}, "min_price"),
    ({"location": "Tel Aviv", "min_rooms": "5", "max_rooms": "2"}, "min_rooms"),
    ({"location": "Tel Aviv", "min_price": "-1"}, "min_price"),
    ({"location": "Tel Aviv", "city": "5000"}, "city"),
])
def test_properties_search_refuses(query, field):
    bad(schemas.PropertiesSearchSchema, query, field)


def test_a_flag_names_where_it_belongs():
    message = bad(schemas.PropertiesSearchSchema, {"location": "Tel Aviv", "pets_allowed": "true"}, "pets_allowed")
    assert "deal_type=forsale" in message and "rent" in message


def test_property_details_batch_agency():
    assert ok(schemas.PropertyDetailsSchema, {"property": PROPERTY_LINK}) == {"property": "35jr2mdw"}
    bad(schemas.PropertyDetailsSchema, {}, "property")
    assert "property link" in bad(schemas.PropertyDetailsSchema, {"property": "abc"}, "property")
    assert ok(schemas.PropertiesBatchSchema, {"properties": "35jr2mdw, mzsc5rjb"}) == {"properties": ["35jr2mdw", "mzsc5rjb"]}
    bad(schemas.PropertiesBatchSchema, {"properties": "abc"}, "properties")
    agency = ok(schemas.AgencyPropertiesSchema, {"agency": "https://www.yad2.co.il/realestate/agency/9022978/rent"})
    assert agency == {"agency": "9022978", "deal_type": "forsale", "page": 1}
    bad(schemas.AgencyPropertiesSchema, {"agency": "9022978", "deal_type": "lease"}, "deal_type")
    bad(schemas.AgencyPropertiesSchema, {"agency": "abc"}, "agency")


def test_deals_search():
    data = ok(schemas.DealsSearchSchema, {})
    assert data["location"] is None and data["page"] == 1 and data["limit"] == 100
    assert data["sort_by"] == "saleDate" and data["order"] == "desc"
    data = ok(schemas.DealsSearchSchema, {"location": "Tel Aviv", "sort_by": "size", "order": "ASC", "limit": "1000",
                                          "page": "10", "min_rooms": "3", "max_rooms": "4", "min_year": "2020", "max_year": "2026"})
    assert data["sort_by"] == "buildingMR" and data["order"] == "asc" and data["limit"] == 1000 and data["page"] == 10
    for query, field in (({"sort_by": "distance"}, "sort_by"), ({"order": "up"}, "order"), ({"limit": "1001"}, "limit"),
                         ({"page": "11", "limit": "1000"}, "page"), ({"page": "101"}, "page"),
                         ({"min_year": "2014"}, "min_year"), ({"max_year": "2999"}, "max_year"),
                         ({"min_rooms": "18"}, "min_rooms"), ({"min_rooms": "5", "max_rooms": "2"}, "min_rooms"),
                         ({"min_year": "2024", "max_year": "2020"}, "min_year")):
        bad(schemas.DealsSearchSchema, query, field)
    assert "10,000" in bad(schemas.DealsSearchSchema, {"page": "200", "limit": "100"}, "page")


def test_locations_search():
    assert ok(schemas.LocationsSearchSchema, {"query": " תל "}) == {"query": "תל"}
    bad(schemas.LocationsSearchSchema, {}, "query")
    bad(schemas.LocationsSearchSchema, {"query": "x" * 61}, "query")


# ---- vehicle schemas ---------------------------------------------------------------

def test_vehicles_search_defaults_and_forms():
    data = ok(schemas.VehiclesSearchSchema, {})
    assert data["type"] == "cars" and data["page"] == 1 and data["sort"] == 1 and data["make"] is None
    data = ok(schemas.VehiclesSearchSchema, {
        "make": "Toyota", "model": "קורולה", "min_year": "2019", "max_year": "2023", "sort": "price_asc",
        "min_price": "30000", "max_km": "90000", "max_hand": "2", "gearbox": "Automatic", "engine_type": "hybrid_petrol",
        "color": "white", "body_type": "jeep", "seats": "7", "location": "Tel Aviv", "with_price": "true"})
    assert data["sort"] == 3 and data["gearbox"] == 102 and data["engine_type"] == 2101 and data["color"] == 10
    assert data["body_type"] == 5 and data["seats"] == 7 and data["location"] == {"text": "Tel Aviv"}
    assert data["with_price"] is True and data["make"] == "Toyota" and data["model"] == "קורולה"
    bikes = ok(schemas.VehiclesSearchSchema, {"type": "motorcycles", "make": "Honda", "max_km": "20000", "sort": "km_asc"})
    assert bikes["type"] == "motorcycles" and bikes["sort"] == 5
    assert ok(schemas.VehiclesSearchSchema, {"type": "watercraft", "min_year": "2015"})["min_year"] == 2015
    assert ok(schemas.VehiclesSearchSchema, {"type": "other", "max_km": "5"})["max_km"] == 5


@pytest.mark.parametrize("query, field", [
    ({"type": "planes"}, "type"),
    ({"sort": "relevance"}, "sort"),
    ({"type": "trucks", "make": "Toyota"}, "make"),
    ({"type": "watercraft", "make": "Yamaha"}, "make"),
    ({"type": "motorcycles", "gearbox": "manual"}, "gearbox"),
    ({"type": "scooters", "model": "X"}, "model"),
    ({"type": "trucks", "color": "white"}, "color"),
    ({"type": "watercraft", "max_km": "5"}, "max_km"),
    ({"type": "watercraft", "max_hand": "1"}, "max_hand"),
    ({"model": "קורולה"}, "model"),
    ({"gearbox": "cvt"}, "gearbox"),
    ({"engine_type": "steam"}, "engine_type"),
    ({"seats": "12"}, "seats"),
    ({"min_year": "2022", "max_year": "2020"}, "min_year"),
    ({"min_price": "9", "max_price": "1"}, "min_price"),
    ({"page": "2501"}, "page"),
    ({"with_photos": "no"}, "with_photos"),
])
def test_vehicles_search_refuses(query, field):
    bad(schemas.VehiclesSearchSchema, query, field)


def test_vehicle_details_batch_dealer_catalog():
    assert ok(schemas.VehicleDetailsSchema, {"vehicle": "https://www.yad2.co.il/vehicles/item/7sqg9yk5"}) == {"vehicle": "7sqg9yk5"}
    bad(schemas.VehicleDetailsSchema, {"vehicle": PROPERTY_LINK}, "vehicle")
    assert ok(schemas.VehiclesBatchSchema, {"vehicles": "7sqg9yk5,l9hbk842"})["vehicles"] == ["7sqg9yk5", "l9hbk842"]
    dealer = ok(schemas.DealerVehiclesSchema, {"dealer": "4982084", "type": "motorcycles", "page": "2"})
    assert dealer == {"dealer": "4982084", "type": "motorcycles", "page": 2}
    bad(schemas.DealerVehiclesSchema, {"dealer": "4982084", "type": "planes"}, "type")
    assert ok(schemas.MakesListSchema, {}) == {"type": "cars"}
    bad(schemas.MakesListSchema, {"type": "trucks"}, "type")
    assert ok(schemas.ModelsListSchema, {"make": "19"}) == {"make": "19", "model": None}
    bad(schemas.ModelsListSchema, {}, "make")


# ---- market schemas ----------------------------------------------------------------

def test_products_search():
    data = ok(schemas.ProductsSearchSchema, {"query": "ספה"})
    assert data["query"] == "ספה" and data["category"] is None and data["page"] == 1 and data["limit"] == 20
    assert data["sort"] == "relevance" and data["condition"] is None and data["business_only"] is None
    data = ok(schemas.ProductsSearchSchema, {
        "category": "https://www.yad2.co.il/market/collections/furniture", "sort": "price_desc", "limit": "100",
        "page": "4", "min_price": "100", "max_price": "900", "condition": "like_new", "location": "חיפה", "business_only": "true"})
    assert data["category"] == "furniture" and data["sort"] == "priceDesc" and data["limit"] == 100
    assert data["condition"] == 2 and data["business_only"] is True and data["location"] == {"text": "חיפה"}
    for query, field in (({}, "query"), ({"query": "ספה", "category": "furniture"}, "query"),
                         ({"query": "ספה", "sort": "popularity"}, "sort"), ({"query": "ספה", "limit": "101"}, "limit"),
                         ({"query": "ספה", "condition": "broken"}, "condition"), ({"query": "x" * 101}, "query"),
                         ({"query": "ספה", "min_price": "9", "max_price": "1"}, "min_price"),
                         ({"category": "a b"}, "category"), ({"query": "ספה", "business_only": "false"}, "business_only")):
        bad(schemas.ProductsSearchSchema, query, field)


def test_product_details_suggestions_categories_seller():
    assert ok(schemas.ProductDetailsSchema, {"product": "https://www.yad2.co.il/market/item/15438254407740"}) == {
        "product": "15438254407740"}
    assert "product link" in bad(schemas.ProductDetailsSchema, {"product": "abc"}, "product")
    assert ok(schemas.ProductsSuggestionsSchema, {"query": "ספ"}) == {"query": "ספ"}
    bad(schemas.ProductsSuggestionsSchema, {}, "query")
    assert ok(schemas.CategoriesListSchema, {}) == {}
    bad(schemas.CategoriesListSchema, {"category": "x"}, "category")
    assert ok(schemas.SellerProductsSchema, {"seller": "3667095"}) == {"seller": "3667095", "limit": 20}
    bad(schemas.SellerProductsSchema, {"seller": "abc"}, "seller")
    bad(schemas.SellerProductsSchema, {"seller": "1", "limit": "500"}, "limit")


def test_every_field_is_described():
    for name in dir(schemas):
        schema = getattr(schemas, name)
        if isinstance(schema, type) and issubclass(schema, schemas.BaseSchema) and schema is not schemas.BaseSchema:
            for field_name, field in schema().fields.items():
                assert field.metadata.get("description"), f"{name}.{field_name}"
