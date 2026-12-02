"""Offline tests for yad2/parsers.py against the raw captures in fixtures/
(taken 2026-12-02, untrimmed; the large ones packed), plus the transport's
reading of the site's error bodies.

    python -m pytest yad2/test_parsers.py -q
"""
import gzip
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from yad2 import fetch, parsers  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def load(name):
    path = os.path.join(FIXTURES, name)
    opener = gzip.open if name.endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def data(name):
    return load(name)["data"]


class Resp:
    """The parts of a curl_cffi response the transport reads."""

    def __init__(self, status, body, content_type="application/json; charset=utf-8"):
        self.status_code = status
        self.headers = {"content-type": content_type}
        self.text = body if isinstance(body, str) else json.dumps(body)
        self._body = body

    def json(self):
        if isinstance(self._body, str):
            raise ValueError("not JSON")
        return self._body


# ---- real estate: one ad ---------------------------------------------------------------

def test_agency_property_for_sale_with_its_contact():
    ad = parsers.parse_property(data("property_agency_forsale.json"), data("property_contact_agency.json"))
    assert ad["id"] == "35jr2mdw" and ad["link"] == "https://www.yad2.co.il/realestate/item/35jr2mdw"
    assert ad["ad_number"] == 62463052
    assert ad["deal_type"] == "forsale" and ad["commercial_deal"] is None and ad["seller_type"] == "agency"
    assert ad["property_type"] == "house" and ad["property_type_name"] == "בית פרטי/ קוטג'"
    assert ad["property_group"] == "houses"
    assert ad["condition"] == "well_kept" and ad["condition_name"] == "במצב שמור"
    assert ad["price"] == 1890000 and ad["currency"] == "ILS" and ad["price_before"] is None
    assert ad["rooms"] == 3 and ad["size_sqm"] == 254 and ad["built_size_sqm"] == 254 and ad["garden_size_sqm"] == 254
    assert ad["floor"] == 0 and ad["parking_spaces"] == 1 and ad["balconies"] == 1
    assert ad["entrance_date"] == "2026-10-12" and ad["is_entrance_date_flexible"] is True
    assert ad["shelter_distance_m"] == 125
    assert ad["description"].startswith("254 מר בנוי") and "\n" in ad["description"]
    assert ad["features"] == {"has_balcony": True, "has_parking": True, "has_safe_room": False}
    assert ad["images"] == [ad["cover_image"]] and ad["cover_image"].startswith("https://img.yad2.co.il/Pic/")
    # Israel wall-clock times are returned in UTC (winter: two hours back)
    assert ad["created_at"] == "2026-10-12T10:23:22Z" and ad["updated_at"] == "2026-12-02T09:42:13Z"
    assert ad["bumped_at"] == "2026-12-02T09:42:13Z" and ad["expires_on"] == "2027-08-17"
    address = ad["address"]
    assert address["region"] == {"id": 1, "name": "מרכז והשרון", "name_en": "Center and Sharon"}
    assert address["top_area"] == {"id": 19, "name": "שרון", "name_en": "sharon area"}
    assert address["area"]["id"] == 17 and address["area"]["name_en"] == "netanya"
    assert address["city"] == {"id": "7400", "name": "נתניה", "name_en": None}
    assert address["neighborhood"] == {"id": 339, "name": "נאות גנים", "name_en": None}
    assert address["street"]["id"] == "0804"        # a street id keeps its leading zero
    assert address["latitude"] == 32.315617 and address["longitude"] == 34.884263
    seller = ad["seller"]
    assert seller["id"] == 6804575 and seller["type"] == "agency" and seller["name"] == "משה כחלון"
    assert seller["phone"] == "055-4364053" and seller["is_virtual_phone"] is True
    assert seller["agency_name"] == "רשבי הום" and seller["license_number"] == "317984"
    assert seller["agency_logo"].startswith("https://images.yad2.co.il/")   # '//images…' made absolute
    assert seller["agency_link"] == "https://www.yad2.co.il/realestate/agency/6804575/forsale"
    assert seller["brokers"] == [{"id": 745657, "name": "משה כחלון", "license_number": "317984",
                                  "phone": "055-4364053", "avatar": seller["brokers"][0]["avatar"]}]


def test_property_without_its_contact_has_no_phone():
    ad = parsers.parse_property(data("property_agency_forsale.json"))
    assert ad["seller"]["phone"] is None and ad["seller"]["name"] == "משה כחלון"
    assert ad["seller"]["brokers"][0]["phone"] is None and ad["seller"]["brokers"][0]["name"] == "משה כחלון"


def test_private_property_for_sale():
    ad = parsers.parse_property(data("property_private_forsale.json"), data("property_contact_private.json"))
    assert ad["id"] == "mzsc5rjb" and ad["seller_type"] == "private" and ad["deal_type"] == "forsale"
    seller = ad["seller"]
    assert seller["type"] == "private" and seller["name"] == "שעיו" and seller["phone"] == "055-2130342"
    assert seller["agency_name"] is None and seller["agency_link"] is None and seller["brokers"] == []


def test_rent_property_carries_its_running_costs():
    ad = parsers.parse_property(data("property_private_rent.json"))
    assert ad["id"] == "tk4jvoaz" and ad["deal_type"] == "rent" and ad["seller_type"] == "private"
    assert ad["price"] == 5300 and ad["rooms"] == 2
    assert ad["house_committee_fee"] == 540 and ad["property_tax"] == 560 and ad["payments_per_year"] == 12
    assert ad["condition"] == "new" and ad["floor"] == 2 and ad["building_floors"] == 6
    assert ad["entrance_date"] == "2026-11-24" and ad["expires_on"] == "2026-12-09"


def test_rent_agency_property_has_a_furniture_text():
    ad = parsers.parse_property(data("property_agency_rent.json"))
    assert ad["deal_type"] == "rent" and ad["seller_type"] == "agency"
    assert ad["furniture_description"].startswith("ריהוט חלקי")


def test_commercial_property():
    ad = parsers.parse_property(data("property_private_commercial.json"))
    assert ad["id"] == "2zuz7e20" and ad["deal_type"] == "commercial" and ad["commercial_deal"] == "rent"
    assert ad["property_type"] == "offices" and ad["property_type_name"] == "משרדים"
    assert ad["price"] is None                      # the site's "1" stands for no price
    assert ad["size_sqm"] == 1000 and ad["built_size_sqm"] == 700 and ad["parking_spaces"] == 3
    assert ad["condition"] is None and ad["rooms"] is None
    assert ad["divided_rooms"] == "ניתן לחלוקה" and ad["toilet_location"] == "בבניין"
    assert ad["features"]["has_meeting_room"] is True and ad["features"]["has_loading_ramp"] is True
    assert ad["features"]["is_accessible"] is True and ad["features"]["has_air_conditioning"] is True
    agency = parsers.parse_property(data("property_agency_commercial.json"))
    assert agency["deal_type"] == "commercial" and agency["seller_type"] == "agency"


def test_expiry_can_be_left_out():
    assert parsers.parse_property(data("property_private_rent.json"), expiry=False)["expires_on"] is None


def test_property_from_nothing_is_all_nulls():
    ad = parsers.parse_property({})
    assert ad["id"] is None and ad["link"] is None and ad["price"] is None and ad["images"] == []
    assert ad["features"] == {} and ad["seller"]["brokers"] == [] and ad["address"]["city"] is None


def test_properties_batch():
    batch = parsers.parse_properties(data("properties_batch_one_missing.json"), ["35jr2mdw", "zzzzzzzz"])
    assert [p["id"] for p in batch["properties"]] == ["35jr2mdw"] and batch["not_found"] == ["zzzzzzzz"]
    assert batch["properties"][0]["price"] == 1890000 and batch["properties"][0]["seller"]["phone"] is None
    rows = data("properties_batch_40.json.gz")
    tokens = [r["token"] for r in rows]
    full = parsers.parse_properties(rows, list(reversed(tokens)))
    assert len(full["properties"]) == 40 and full["not_found"] == []
    assert [p["id"] for p in full["properties"]] == list(reversed(tokens))     # the order asked
    assert all(p["deal_type"] == "forsale" and p["address"]["city"]["id"] == "5000" for p in full["properties"])


# ---- real estate: result pages ---------------------------------------------------------

def test_for_sale_result_page():
    page = parsers.parse_property_feed(data("properties_search_forsale.json.gz"), "forsale", 2)
    assert page["pagination"] == {"page": 2, "items_per_page": 40, "total_pages": 257, "total_count": 10251}
    rows = page["properties"]
    assert len(rows) == 40 and len({r["id"] for r in rows}) == 40
    assert {r["seller_type"] for r in rows} == {"private", "agency"}
    first = rows[0]
    assert first["id"] == "9vkr6opy" and first["link"] == "https://www.yad2.co.il/realestate/item/9vkr6opy"
    assert first["deal_type"] == "forsale" and first["property_type"] == "apartment"
    assert first["condition"] == "renovated" and first["price"] == 4975000 and first["rooms"] == 4.5
    assert first["size_sqm"] == 110 and first["floor"] == 4 and first["tags"][0] == "חניה"
    assert first["address"]["region"] == {"id": 3, "name": "תל אביב והסביבה", "name_en": "Tel Aviv area"}
    assert first["address"]["city"] == {"id": "5000", "name": "תל אביב יפו", "name_en": None}
    assert first["address"]["neighborhood"]["id"] == 481 and first["address"]["street"] == "חנה רובינא"
    assert first["address"]["house_number"] == 11 and first["address"]["latitude"] == 32.121558
    assert len(first["images"]) == 7 and first["cover_image"] == first["images"][0]
    assert all(r["currency"] == "ILS" for r in rows)
    agencies = [r for r in rows if r["seller_type"] == "agency"]
    assert agencies and all(r["agency_name"] for r in agencies)
    assert any(r["price_before"] for r in rows)


def test_rent_and_commercial_result_pages():
    rent = parsers.parse_property_feed(data("properties_search_rent.json.gz"), "rent", 1)
    assert rent["pagination"]["total_count"] == 4244 and rent["pagination"]["total_pages"] == 107
    assert [(r["id"], r["price"], r["property_type"]) for r in rent["properties"][:2]] == [
        ("tk4jvoaz", 5300, "apartment"), ("ohxh28ir", 19800, "penthouse")]
    assert all(r["deal_type"] == "rent" for r in rent["properties"])
    commercial = parsers.parse_property_feed(data("properties_search_commercial.json"), "commercial", 1)
    assert commercial["pagination"]["total_count"] == 1965 and len(commercial["properties"]) == 40
    assert commercial["properties"][0]["property_type"] == "offices"
    assert commercial["properties"][1]["price"] is None             # "1" = no price
    assert all(r["deal_type"] == "commercial" for r in commercial["properties"])
    assert any(r["video"] for r in commercial["properties"])


def test_result_page_with_no_result_and_past_the_end():
    for name, deal in (("properties_search_no_result.json", "commercial"), ("properties_search_past_end.json.gz", "forsale")):
        page = parsers.parse_property_feed(data(name), deal, 3)
        assert page["properties"] == []
        assert page["pagination"] == {"page": 3, "items_per_page": 40, "total_pages": 0, "total_count": 0}


def test_agency_page():
    page = parsers.parse_agency(data("agency_forsale.json"), "9022978", "forsale", 1)
    agency = page["agency"]
    assert agency["id"] == 9022978 and agency["name"] == 'RDA נועם זגורי שיווק נדל"ן'
    assert agency["link"] == "https://www.yad2.co.il/realestate/agency/9022978/forsale"
    assert agency["phone"] == "055-4560261" and agency["license_number"] == "3232854"
    assert agency["address"] == "וייצמן 65 נהריה" and "\n" in agency["description"]
    assert agency["opening_hours"][0] == {"day": "sunday", "opens": "09:00", "closes": "20:00"}
    assert agency["opening_hours"][-1] == {"day": "friday", "opens": "09:00", "closes": "16:00"}
    assert agency["listings_count"] == {"forsale": 40, "rent": 8, "commercial": 8}
    assert [(b["id"], b["listings_count"]) for b in agency["brokers"]] == [(770645, 39), (1111114686, 17)]
    assert page["deal_type"] == "forsale"
    assert page["pagination"] == {"page": 1, "items_per_page": 5, "total_pages": 8, "total_count": 40}
    assert [p["id"] for p in page["properties"]] == ["7cq0hugp", "opuz1jim", "i8k1zwns", "9e6cqtec", "rm4l8tcp"]
    row = page["properties"][0]
    assert row["price"] == 1650000 and row["rooms"] == 4 and row["size_sqm"] == 124 and row["deal_type"] == "forsale"
    assert row["property_type"] == "apartment" and row["address"]["city"]["name"] == "נהריה"


def test_sold_prices():
    page = parsers.parse_deals(data("deals_tel_aviv.json"), 1, 8)
    assert page["pagination"] == {"page": 1, "items_per_page": 8, "total_pages": 1250, "total_count": 10000}
    assert len(page["deals"]) == 8
    assert page["deals"][0] == {
        "sale_date": "2024-08-01", "price": 5620000, "currency": "ILS", "property_type_name": "דירה בבית קומות",
        "rooms": 5, "size_sqm": 108, "floor": 5, "building_floors": 7, "build_year": 2034,
        "address": {"city": "תל אביב יפו", "neighborhood": "הדר יוסף", "street": "מינץ", "house_number": 16}}
    assert parsers.parse_deals({"results": [], "pagination": {"total": 0, "totalPages": 0}}, 1, 100)["deals"] == []


# ---- places ----------------------------------------------------------------------------

def test_cities_areas_and_neighborhoods():
    cities = [parsers.parse_city(r) for r in data("cities.json.gz")["data"]]
    assert len(cities) == 1454
    tel_aviv = next(c for c in cities if c["id"] == "5000")
    assert tel_aviv["name"] == "תל אביב יפו" and tel_aviv["name_en"] == "Tel Aviv-Yafo" and tel_aviv["type"] == "city"
    assert tel_aviv["area"] == {"id": 1, "name": "אזור תל אביב יפו", "name_en": "tel aviv"}
    assert tel_aviv["region"] == {"id": 3, "name": "תל אביב והסביבה", "name_en": "Tel Aviv area"}
    assert tel_aviv["latitude"] == 32.087667 and tel_aviv["popularity"] > 0
    assert any(c["id"] == "0070" for c in cities)            # leading zeros kept
    assert all(c["region"] and c["region"]["id"] in range(1, 9) for c in cities)
    areas = [parsers.parse_area(r) for r in data("areas.json")["data"]]
    assert len(areas) == 54 and areas[0]["id"] == 83 and areas[0]["name_en"] == "hagolan"
    assert areas[0]["region"]["name_en"] == "North and Valleys" and areas[0]["top_area"]["id"] == 25
    hoods = [parsers.parse_neighborhood(r) for r in data("neighborhoods_tel_aviv.json.gz")["data"]]
    assert len(hoods) == 73
    lev = next(h for h in hoods if h["id"] == 1520)
    assert lev["name_en"] == "Lev Tel Aviv, Lev Hair North" and lev["city"]["id"] == "5000" and lev["region"]["id"] == 3


def test_place_suggestions():
    rows = parsers.parse_place_suggestions(load("place_suggestions_tel_aviv.json"))
    assert [r["type"] for r in rows] == ["region", "area", "city", "neighborhood", "neighborhood", "neighborhood",
                                         "neighborhood", "street", "street"]
    city = next(r for r in rows if r["type"] == "city")
    assert city["id"] == "5000" and city["name"] == "תל אביב יפו" and city["region"]["id"] == 3
    hood = next(r for r in rows if r["type"] == "neighborhood")
    assert hood["id"] == 312 and hood["city_id"] == "5000" and hood["area_id"] == 1
    assert parsers.parse_place_suggestions(load("place_suggestions_none.json")) == []


# ---- vehicles --------------------------------------------------------------------------

def test_private_car_with_its_contact():
    car = parsers.parse_vehicle(data("vehicle_car_private.json"), data("vehicle_contact_private.json"))
    assert car["id"] == "7sqg9yk5" and car["link"] == "https://www.yad2.co.il/vehicles/item/7sqg9yk5"
    assert car["type"] == "cars" and car["seller_type"] == "private" and car["ad_number"] == 49788447
    assert car["make"] == {"id": 7, "name": "ב מ וו", "name_en": "BMW"}
    assert car["model"] == {"id": 10118, "name": "X6", "name_en": "X6"} and car["sub_model"]["id"] == 135183
    assert car["year"] == 2025 and car["month"] == 11
    assert car["price"] is None and car["currency"] == "ILS"       # 0 = no price stated
    assert car["km"] == 42000 and car["hand"] == 1 and car["hand_name"] == "יד ראשונה"
    assert car["engine_type"]["name_en"] == "Hybrid Petrol" and car["engine_volume_cc"] == 2998
    assert car["horse_power"] == 375 and car["gearbox"]["name_en"] == "Automatic"
    assert car["color"] == {"id": 34, "name": "לבן פנינה", "name_en": "Pearl White"}
    assert car["seats"] == 5 and car["doors"] == 5 and car["fuel_consumption_km_per_liter"] == 10.42
    assert car["categories"] == [{"id": 5, "name": "ג׳יפים", "name_en": "Jeep"}]
    assert car["current_owner"] == "פרטית" and car["original_owner"] == "פרטית"
    assert car["test_valid_until"] == "2027-11-01" and car["last_test_date"] == "2025-11-01"
    assert car["km_at_last_test"] == 1750 and car["has_changes_from_original"] is False
    assert car["verified_fields"] == ["hand", "km", "original_owner", "owner", "year"]
    spec = car["specification"]
    assert spec["has_air_conditioner"] is True and spec["has_adaptive_cruise_control"] is False
    assert spec["air_bags"] == 6 and spec["ignition"] == "4X4" and spec["is_turbo"] is True
    assert {"id": 10, "name": "סאן-רוף", "name_en": "Sunroof"} in car["equipment"]
    assert car["tags"] == ["יד ראשונה", "היברידי", "בקרת שמירת מרחק"] and len(car["images"]) == 10
    assert car["description"].startswith("BMW X6 2025/11")
    assert car["address"]["city"] == {"id": "7400", "name": "נתניה", "name_en": "Netanya"}
    assert car["address"]["top_area"]["name_en"] == "sharon area"
    assert car["created_at"] == "2026-11-29T11:23:42Z" and car["expires_on"] == "2027-01-13"
    seller = car["seller"]
    assert seller["id"] == 9248195 and seller["type"] == "private" and seller["name"] == "ארקדי"
    assert seller["phone"] == "073-7583656" and seller["is_virtual_phone"] is True
    assert seller["member_since_year"] == 2026 and seller["dealer_name"] is None and seller["dealer_link"] is None


def test_dealer_car_with_its_contact():
    car = parsers.parse_vehicle(data("vehicle_car_dealer.json"), data("vehicle_contact_dealer.json"))
    assert car["id"] == "l9hbk842" and car["seller_type"] == "dealer" and car["hand"] == 0 and car["km"] == 0
    assert car["make"]["name_en"] == "GMC" and car["year"] == 2026
    seller = car["seller"]
    assert seller["type"] == "dealer" and seller["dealer_name"] == "רכב אטמור" and seller["name"] == "אלירן"
    assert seller["phone"] == "055-4537453" and seller["second_name"] == "שי" and seller["second_phone"] == "053-6853147"
    assert seller["dealer_link"] == "https://www.yad2.co.il/vehicles/agency/4982084/cars"


@pytest.mark.parametrize("name, kind, filled, empty", [
    ("vehicle_motorcycle.json", "motorcycles", ("make", "motorcycle_type", "license"), ("gearbox", "special_category")),
    ("vehicle_scooter.json", "scooters", ("make", "previous_owner"), ("gearbox", "sub_model", "seats")),
    ("vehicle_truck.json", "trucks", ("special_category", "special_type", "special_model"), ("make", "model", "gearbox")),
    ("vehicle_watercraft.json", "watercraft", ("make", "watercraft_type", "watercraft_category", "engine_hours"), ("model", "gearbox")),
    ("vehicle_other.json", "other", ("special_category", "special_type", "special_model"), ("make", "model")),
])
def test_every_vehicle_type(name, kind, filled, empty):
    vehicle = parsers.parse_vehicle(data(name))
    assert vehicle["type"] == kind and vehicle["id"] and vehicle["year"] and vehicle["seller_type"] == "dealer"
    for key in filled:
        assert vehicle[key], key
    for key in empty:
        assert vehicle[key] is None, key
    assert vehicle["seller"]["dealer_name"] and vehicle["seller"]["phone"] is None
    assert vehicle["address"]["city"]["name_en"] and vehicle["images"]


def test_vehicle_values_by_type():
    assert parsers.parse_vehicle(data("vehicle_motorcycle.json"))["price"] == 59000
    truck = parsers.parse_vehicle(data("vehicle_truck.json"))
    assert truck["special_category"] == {"id": 3, "name": "משאיות", "name_en": "Trucks"} and truck["km"] == 400000
    boat = parsers.parse_vehicle(data("vehicle_watercraft.json"))
    assert boat["watercraft_type"]["name_en"] == "Motorboat" and boat["engine_hours"] == "20-100 שעות"
    assert boat["price"] == 650000


def test_vehicle_from_nothing_is_all_nulls():
    vehicle = parsers.parse_vehicle({})
    assert vehicle["id"] is None and vehicle["make"] is None and vehicle["images"] == [] and vehicle["specification"] == {}


def test_vehicles_batch():
    batch = parsers.parse_vehicles(data("vehicles_batch.json"), ["l9hbk842", "zzzzzzzz", "7sqg9yk5"])
    assert [v["id"] for v in batch["vehicles"]] == ["l9hbk842", "7sqg9yk5"] and batch["not_found"] == ["zzzzzzzz"]


def test_car_result_page():
    page = parsers.parse_vehicle_feed(data("vehicles_search_cars.json"), "cars", 1)
    assert page["pagination"] == {"page": 1, "items_per_page": 40, "total_pages": 1710, "total_count": 68397}
    rows = page["vehicles"]
    assert len(rows) == 40 and len({r["id"] for r in rows}) == 40
    first = rows[0]
    assert first["id"] == "3brdld2g" and first["type"] == "cars" and first["seller_type"] == "dealer"
    assert first["make"] == {"id": 46, "name": "פיג'ו"} and first["model"] == {"id": 10669, "name": "5008"}
    assert first["year"] == 2018 and first["price"] == 39900 and first["hand"] == 3
    assert first["engine_type"] == {"id": 1101, "name": "בנזין"} and first["engine_volume_cc"] == 1598
    assert first["area"] == {"id": 1, "name": "אזור תל אביב יפו"} and first["seller_id"] == 3585982
    assert first["dealer_name"] == "בלו סקאי" and first["dealer_logo"].startswith("https://images.yad2.co.il/")
    assert first["dealer_services"] == ["אספקה מיידית", "אפשרויות מימון", "טרייד אין עתידי"]
    assert any(r["price_before"] for r in rows) and any(r["monthly_payment"] for r in rows)
    assert any(r["dealer_insurances"] and r["dealer_insurances"][0]["name"] for r in rows)
    assert any(r["price"] is None for r in rows)            # ads without a price
    assert first["created_at"] is None                      # the sorted list carries no posting time


def test_car_listing_newest_first():
    page = parsers.parse_vehicle_listing(data("vehicles_listing_cars.json"), "cars", 1)
    assert page["pagination"] == {"page": 1, "items_per_page": 40, "total_pages": 1710, "total_count": 68397}
    rows = page["vehicles"]
    assert len(rows) == 40 and len({r["id"] for r in rows}) == 40
    assert sum(r["seller_type"] == "dealer" for r in rows) == 23 and sum(r["seller_type"] == "private" for r in rows) == 17
    stamps = [r["created_at"] for r in rows]
    assert all(stamps) and stamps == sorted(stamps, reverse=True)
    assert all(r["type"] == "cars" and r["make"] and r["model"] and r["year"] for r in rows)
    assert any(r["dealer_services"] for r in rows) and any(r["dealer_name"] for r in rows)
    past = parsers.parse_vehicle_listing(data("vehicles_listing_past_end.json"), "cars", 1720)
    assert past["vehicles"] == [] and past["pagination"]["total_pages"] == 1710 and past["pagination"]["page"] == 1720


def test_other_vehicle_result_pages():
    bikes = parsers.parse_vehicle_feed(data("vehicles_search_motorcycles.json"), "motorcycles", 1)
    assert bikes["pagination"]["total_count"] == 2689 and bikes["vehicles"][0]["type"] == "motorcycles"
    assert bikes["vehicles"][0]["make"]["name"] == "ימאהה" and bikes["vehicles"][0]["price"] == 26000
    trucks = parsers.parse_vehicle_feed(data("vehicles_search_trucks.json"), "trucks", 1)
    assert trucks["vehicles"][0]["type"] == "trucks" and trucks["vehicles"][0]["make"] is None
    assert trucks["vehicles"][0]["special_type"] == {"id": 16, "name": "דאף"}
    assert trucks["vehicles"][0]["special_model"] == "12.210 טון"
    assert bikes["vehicles"][0]["motorcycle_type"] == {"id": 3, "name": "ספורט/כביש"} and bikes["vehicles"][0]["license"]["id"] == 3
    past = parsers.parse_vehicle_feed(data("vehicles_search_past_end.json"), "cars", 1800)
    assert past["vehicles"] == [] and past["pagination"]["total_pages"] == 1711 and past["pagination"]["page"] == 1800
    none = parsers.parse_vehicle_feed(data("vehicles_search_no_result.json"), "cars", 1)
    assert none["vehicles"] == [] and none["pagination"]["total_count"] == 0


def test_dealer_page():
    raw = data("dealer_cars.json")
    assert parsers.is_dealer(raw) is True and parsers.is_dealer(data("dealer_unknown.json")) is False
    page = parsers.parse_dealer(raw, "4982084", "cars", 1)
    dealer = page["dealer"]
    assert dealer["id"] == 4982084 and dealer["name"] == "רכב אטמור" and dealer["phone"] == "053-6289469"
    assert dealer["link"] == "https://www.yad2.co.il/vehicles/agency/4982084/cars"
    assert dealer["logo"] == "https://images.yad2.co.il/Pic/TradeMiniSite/e6f364b7-268b-4e91-894d-7f08efcff247.png"
    assert dealer["address"] == "ההדרים 40, אשדוד" and dealer["has_minisite"] is True
    assert dealer["opening_hours"][0] == {"day": "sunday", "opens": "08:30", "closes": "17:30"}
    assert dealer["listings_count"]["cars"] == 44 and dealer["listings_count"]["trucks"] == 0
    assert page["pagination"] == {"page": 1, "items_per_page": 5, "total_pages": 9, "total_count": 44}
    assert len(page["vehicles"]) == 5 and page["vehicles"][0]["id"] == "l9hbk842"
    assert page["vehicles"][0]["make"]["name"] == "ג'י.אם.סי" and page["vehicles"][0]["type"] == "cars"


def test_catalog():
    makes = parsers.parse_makes(data("catalog_cars.json"))
    assert len(makes) == 127 and makes[0] == {"id": 53, "name": "אבארט", "name_en": "Abarth"}
    assert {"id": 19, "name": "טויוטה", "name_en": "Toyota"} in makes
    assert parsers.parse_range(data("catalog_cars.json")["year"]) == {"min": 1971, "max": 2027}
    models = parsers.parse_models(data("catalog_cars_models.json"))
    assert len(models) == 45 and {"id": 10226, "name": "קורולה"} in models
    trims = parsers.parse_sub_models(data("catalog_cars_sub_models.json"))
    assert len(trims) == 173 and trims[0]["id"] == 138053
    assert len(parsers.parse_makes(data("catalog_motorcycles.json"))) == 85
    assert parsers.parse_range(None) is None and parsers.parse_models({}) == []


# ---- market ----------------------------------------------------------------------------

def test_business_product_with_its_contact():
    product = parsers.parse_product(data("product_business.json")["data"], data("product_contact.json"))
    assert product["id"] == 15438254407740
    assert product["link"] == "https://www.yad2.co.il/market/item/15438254407740"
    assert product["title"] == "כורסאות מתצוגה" and product["slug"] == "כורסאות-מתצוגה-1"
    assert product["price"] is None and product["currency"] == "ILS"        # 0 = no price stated
    assert product["condition"] == "like_new" and product["condition_name"] == "כמו חדש"
    assert product["product_type"] == {"id": 6499, "name": "כורסאות"} and product["shipping_types"] == ["pickup"]
    assert product["website"] == "https://www.sofa4u.co.il/"
    assert len(product["images"]) == 5 and product["cover_image"] == product["images"][0]
    assert product["address"]["city"] == {"id": "8300", "name": "ראשון לציון", "name_en": "Rishon le-Tsiyon"}
    assert product["address"]["area"]["name_en"] == "rishon leziion area"
    assert product["published_at"] == "2026-11-02T06:58:25Z" and product["expires_on"] == "2027-10-18"
    seller = product["seller"]
    assert seller["id"] == 3667095 and seller["type"] == "business" and seller["name"] == "מיקי"
    assert seller["phone"] == "03-5505354" and seller["is_virtual_phone"] is False
    assert seller["business_name"] == 'מ.הרהיט שלי בע"מ' and seller["products_count"] == 17
    assert seller["registered_year"] == 2020


def test_private_product():
    product = parsers.parse_product(data("product_private.json")["data"])
    assert product["id"] == 15504686776380 and product["title"] == "פלאפון"
    assert product["price"] == 2300 and product["previous_price"] == 2600 and product["condition"] == "used"
    assert {"name": "יצרן", "name_en": "manufacture", "value": "Apple - אפל"} in product["attributes"]
    assert len(product["attributes"]) == 4 and product["tags"] == ["בהזדמנות", "חבל לפספס"]
    assert product["website"] is None and product["seller"]["type"] == "private"
    assert product["seller"]["phone"] is None and product["seller"]["accepts_weekend_calls"] is True
    assert product["seller"]["business_name"] is None


def test_product_result_pages():
    page = parsers.parse_product_search(data("products_search.json"), 1, 10)
    assert page["pagination"] == {"page": 1, "items_per_page": 10, "total_pages": 370, "total_count": 3700}
    assert len(page["products"]) == 10
    first = page["products"][0]
    assert first["id"] == 15475552092220 and first["link"].endswith("/market/item/15475552092220")
    assert first["price"] == 1000 and first["condition"] == "used" and first["seller_id"] == 7866534
    assert first["product_type"] == {"id": 6348, "name": "סט ספות"} and first["is_business"] is False
    assert first["address"]["city"]["name_en"] == "Jerusalem" and len(first["images"]) == 5
    none = parsers.parse_product_search(data("products_search_no_result.json"), 1, 10)
    assert none["products"] == [] and none["pagination"]["total_count"] == 0
    past = parsers.parse_product_search(data("products_search_past_end.json"), 372, 10)
    assert past["products"] == [] and past["pagination"]["total_pages"] == 371 and past["pagination"]["page"] == 372


def test_seller_products():
    rows = [parsers.parse_seller_product(r) for r in data("seller_products.json")]
    assert len(rows) == 10 and all(r["seller_id"] == 3667095 and r["is_business"] for r in rows)
    first = rows[0]
    assert first["id"] == 7786659938364 and first["price"] == 980 and first["condition"] == "new"
    assert first["description"].startswith("מספר ספות דו מושביות") and first["shipping_types"] == ["pickup"]
    assert first["created_at"] == "2024-09-11T08:14:23Z" and first["expires_on"] == "2027-10-18"
    # the first three rows have an empty `productUrl`; the shop's site is in `smbUrl` on all ten
    assert all(r["website"] == "https://www.sofa4u.co.il/" for r in rows)


def test_product_suggestions():
    out = parsers.parse_product_suggestions(data("product_suggestions.json"))
    assert out["suggestions"][:3] == ["ספסל", "ספורט", "ספה"] and len(out["suggestions"]) == 12
    assert all("<" not in s for s in out["suggestions"])
    assert out["categories"][0] == {
        "name": "ספרים וכתבי עת", "name_en": "Books & Magazines", "category": "books-media_books-and-magazines",
        "link": "https://www.yad2.co.il/market/collections/books-media_books-and-magazines", "path": "מדיה ספרים"}
    assert parsers.parse_product_suggestions({}) == {"suggestions": [], "categories": []}


def test_category_tree():
    tree = parsers.parse_categories(load("categories.json.gz"))
    assert len(tree) == 25
    furniture = next(c for c in tree if c["category"] == "furniture")
    assert furniture["name"] == "ריהוט" and furniture["hebrew_handle"] == "ריהוט"
    assert furniture["link"] == "https://www.yad2.co.il/market/collections/furniture"
    assert len(furniture["subcategories"]) == 9 and furniture["subcategories"][0]["subcategories"]
    handles = parsers.category_handles(tree)
    assert handles["furniture"][0] == "ריהוט"
    assert handles["furniture_living-room-and-hospitality-environment"][0] == "ריהוט_סלון-וסביבת-אירוח"
    assert handles["ריהוט_סלון-וסביבת-אירוח"][0] == "ריהוט_סלון-וסביבת-אירוח"       # the Hebrew handle is accepted too


# ---- helpers ---------------------------------------------------------------------------

def test_value_helpers():
    assert parsers.snake("squareMeterBuild") == "square_meter_build"
    assert parsers._feature_name("includeParking") == "has_parking"
    assert parsers._feature_name("isRenovated") == "is_renovated"
    assert parsers._feature_name("includeSecurityRoom") == "has_safe_room"
    assert parsers._price(0) is None and parsers._price(1, none_below=2) is None and parsers._price(1) == 1
    assert parsers._price("12,500") == 12500 and parsers._price(None) is None and parsers._price("x") is None
    assert parsers._city_id(70) == "0070" and parsers._city_id("691P") == "691P" and parsers._city_id(None) is None
    assert parsers._moment("2026-07-01T12:00:00") == "2026-07-01T09:00:00Z"     # summer time: three hours back
    assert parsers._moment("") is None and parsers._moment(None) is None
    assert parsers._images(["//images.yad2.co.il/a.png", "https://x/y.jpg", "", None, "https://x/y.jpg"]) == [
        "https://images.yad2.co.il/a.png", "https://x/y.jpg"]
    assert parsers._pagination(2, 40, 81) == {"page": 2, "items_per_page": 40, "total_pages": 3, "total_count": 81}


# ---- the transport's reading of the site's answers ---------------------------------------

def test_not_found_answers():
    for name in ("property_not_found.json", "vehicle_not_found.json", "product_not_found.json", "agency_not_found.json"):
        with pytest.raises(fetch.Yad2NotFound):
            fetch._classify(Resp(404, load(name)), "the ad")


def test_bad_request_carries_the_sites_message():
    with pytest.raises(fetch.Yad2BadRequest, match="foo is not allowed"):
        fetch._classify(Resp(400, load("properties_search_bad_param.json")), "search")
    with pytest.raises(fetch.Yad2BadRequest, match="Sort option must be one of"):
        fetch._classify(Resp(400, load("products_search_bad_sort.json")), "search")
    with pytest.raises(fetch.Yad2BadRequest, match="sortBy must be one of"):
        fetch._classify(Resp(400, load("deals_bad_sort.json")), "sold prices")
    with pytest.raises(fetch.Yad2BadRequest, match="Order must be one of"):
        fetch._classify(Resp(400, load("vehicles_search_bad_sort.json")), "search")


def test_block_page_is_blocked():
    with open(os.path.join(FIXTURES, "blocked_403.html"), encoding="utf-8") as f:
        page = f.read()
    assert "403 Forbidden" in page
    with pytest.raises(fetch.Yad2Blocked):
        fetch._classify(Resp(403, page, "text/html"), "search")
    with pytest.raises(fetch.Yad2Blocked):
        fetch._classify(Resp(429, "slow down", "text/plain"), "search")


def test_other_failures_are_upstream_errors():
    for status, body, kind in ((500, {"message": "Internal Server Error"}, "application/json"),
                               (404, "<html>Error</html>", "text/html"), (502, "bad gateway", "text/html")):
        with pytest.raises(fetch.Yad2UpstreamError) as caught:
            fetch._classify(Resp(status, body, kind), "search")
        assert not isinstance(caught.value, fetch.Yad2Blocked)
    assert fetch._classify(Resp(200, {"data": {}, "message": "OK"}), "search") is None


def test_contact_calls_ride_their_own_exit_and_a_refusal_a_fresh_one(monkeypatch):
    """The site refuses the pod's own IP after a few dozen contacts: a contact
    call rides config.YAD2_CONTACT_EXIT on a session of its own, the retry of
    a refused one a new exit; every other call keeps config.YAD2_EXIT."""
    built = []
    answers = [Resp(403, "<html>403 Forbidden</html>", "text/html"),
               Resp(200, {"data": {"phone": "050-1234567"}, "message": "OK"}),
               Resp(200, {"data": {"phone": "050-7654321"}, "message": "OK"}),
               Resp(200, {"data": [], "message": "OK"})]

    class Session:
        def __init__(self, exit):
            self.exit = exit

        def get(self, url, **kwargs):
            return answers.pop(0)

        def close(self):
            pass

    monkeypatch.setattr(fetch.egress, "exit_session",
                        lambda exit, impersonate: built.append(exit) or Session(exit))
    monkeypatch.setattr(fetch.config, "YAD2_EXIT", "direct")
    monkeypatch.setattr(fetch.config, "YAD2_CONTACT_EXIT", "datacenter:il")
    monkeypatch.setattr(fetch.config, "RETRY_BACKOFF", 0)
    fetch._drop_session()
    fetch._drop_session(contact=True)
    assert fetch.fetch_property_contact("ycwkw39t") == {"phone": "050-1234567"}
    assert built == ["datacenter:il", "datacenter:il"]       # refused, then a fresh exit
    assert fetch.fetch_vehicle_contact("duja8adz") == {"phone": "050-7654321"}
    assert built == ["datacenter:il", "datacenter:il"]       # the thread keeps an exit that answers
    assert fetch.fetch_properties(["ycwkw39t"]) == []
    assert built[-1] == "direct"                             # an ad itself stays on YAD2_EXIT
    monkeypatch.setattr(fetch.config, "YAD2_CONTACT_EXIT", None)
    fetch._drop_session(contact=True)
    answers.append(Resp(200, {"data": {"phone": None}, "message": "OK"}))
    fetch.fetch_product_contact("7786659938364")
    assert built[-1] == "direct"                             # None: the contact calls ride YAD2_EXIT
    fetch._drop_session()
    fetch._drop_session(contact=True)


def test_scroll_session_is_a_utc_time_as_the_pages_write_it():
    import re
    assert re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$", fetch.scroll_session())
