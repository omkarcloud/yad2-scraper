"""JSON -> clean dicts for every /yad2/* endpoint. Pure functions, no I/O.

Fixtures (fixtures/, raw answers of https://gw.yad2.co.il captured on
2026-12-02): one real estate result page per deal type, one ad of every
kind (private / agency, for sale / rent / commercial), a batch, an ad's
contact, an agency page, sold prices, the place lists, one vehicle result
page, an ad of every vehicle type, a dealer page, the car catalog, a
product result page, a private and a business product, the category tree.

What the site's values look like, and what is done with them:
  * a named value is {"id", "text"[, "textEng"]}: returned as
    {"id", "name", "name_en"} (name_en null where the site has no English).
  * prices are whole shekels; rent is per month. 0 (vehicles, products)
    and 1 (commercial real estate) stand for "no price": returned as null.
  * an ad's dates are Israel wall-clock times without an offset
    ("2026-12-02T11:42:13"): returned in UTC. A day ("2026-10-12T00:00:00"
    as a move-in date, a test date) stays that day. A product's dates are
    UTC already.
  * pictures and logos are links, a few of them protocol-relative
    ("//images.yad2.co.il/…"): returned as https links.
"""
import re

from scraper_utils.dates import iso_datetime, iso_day, wall_clock_utc
from scraper_utils.text import clean, multiline
from scraper_utils.values import as_dict, as_list, bool_or_none, g, number, to_int
from yad2 import refs

CURRENCY = "ILS"
ZONE = "Asia/Jerusalem"        # the clock the site writes an ad's times in
PROPERTY_PAGE_SIZE = 40        # ads on a real estate result page
VEHICLE_PAGE_SIZE = 40         # ads on a vehicle result page
AGENCY_PAGE_SIZE = 5           # ads on a page of an agency or a dealer
DEALER_LOGO_BASE = "https://images.yad2.co.il/Pic/TradeMiniSite/"    # a dealer page gives its logo as a file name

_DAYS = ("sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday")


# ---- value helpers ---------------------------------------------------------------------

def _text(value):
    return clean(value) if isinstance(value, str) else None


def _id(value):
    """An id as the site writes it: a number as an int, a text id (a city's
    "0070") as it is."""
    if isinstance(value, bool) or value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    return str(value).strip() or None


def _city_id(value):
    """A city id as its 4-character text ("5000", "0070", "691P"): a
    result row gives it as a number, which drops the leading zeros."""
    if isinstance(value, bool) or value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        return f"{int(value):04d}"
    return str(value).strip() or None


def _named(value, id_fn=_id):
    """{"id", "text"|"textHeb"|"title", "textEng"|"engTitle"} -> {"id", "name", "name_en"}; None when empty."""
    value = as_dict(value)
    name = _text(value.get("text")) or _text(value.get("textHeb")) or _text(value.get("title"))
    name_en = _text(value.get("textEng")) or _text(value.get("engTitle"))
    ident = id_fn(value.get("id"))
    if ident is None and not name and not name_en:
        return None
    return {"id": ident, "name": name, "name_en": name_en}


def _slim(value, id_fn=_id):
    """_named() for a value the site names in Hebrew only: {"id", "name"}."""
    named = _named(value, id_fn)
    return {"id": named["id"], "name": named["name"]} if named else None


def _region_named(value):
    """A region as {"id", "name", "name_en"}: the English name is the one
    this API uses for the region everywhere (the site's own is a short code)."""
    named = _named(value)
    if not named:
        return None
    known = refs.REGIONS.get(named["id"])
    return {"id": named["id"], "name": named["name"] or (known[2] if known else None),
            "name_en": known[1] if known else named["name_en"]}


def _place_named(value, id_fn=_id):
    """An area or top area: its English name with spaces ('sharon_area' -> 'sharon area')."""
    named = _named(value, id_fn)
    if named and named["name_en"]:
        named["name_en"] = named["name_en"].replace("_", " ")
    return named


def _price(value, none_below=1):
    """A price in whole shekels; the site's "no price" markers (0, and 1 on
    commercial ads) and junk -> None."""
    amount = number(value)
    if amount is None or amount < none_below:
        return None
    return amount


def _positive(value):
    amount = number(value)
    return amount if amount is not None and amount > 0 else None


def _moment(value):
    """An ad's wall-clock time -> UTC ('2026-12-02T11:42:13' -> '2026-12-02T09:42:13Z')."""
    return wall_clock_utc(value, ZONE) if isinstance(value, str) and value.strip() else None


def _images(values):
    out = []
    for value in as_list(values):
        link = refs.absolute(value.get("url") if isinstance(value, dict) else value)
        if link and link not in out:
            out.append(link)
    return out


def _tags(values):
    """[{"name", "id", "priority"}] or ["text"] -> the tag texts."""
    out = []
    for value in as_list(values):
        name = _text(value.get("name")) if isinstance(value, dict) else _text(value)
        if name and name not in out:
            out.append(name)
    return out


_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_FEATURE_NAMES = {
    "includeAirconditioner": "has_air_conditioning", "includeFurniture": "is_furnished",
    "includeSecurityRoom": "has_safe_room", "includeWarehouse": "has_storage",
    "includeTornado": "has_tornado_air_conditioner", "isHandicapped": "is_accessible",
    "isAssetExclusive": "is_exclusive", "isKitchenKosher": "has_kosher_kitchen",
    "isPillarBuilding": "is_on_pillars",
}


def snake(key):
    """camelCase -> snake_case ('squareMeterBuild' -> 'square_meter_build')."""
    return _CAMEL.sub("_", str(key)).replace("-", "_").lower()


def _feature_name(key):
    """A yes/no key of the site as a question: includeParking -> has_parking,
    isRenovated -> is_renovated, airConditioner -> has_air_conditioner."""
    if key in _FEATURE_NAMES:
        return _FEATURE_NAMES[key]
    name = snake(key)
    if name.startswith("include_"):
        return "has_" + name[len("include_"):]
    if name.startswith(("is_", "has_")):
        return name
    return "has_" + name


def _features(*sources):
    """Every true / false value of the given dicts, keyed as a question."""
    out = {}
    for source in sources:
        for key, value in as_dict(source).items():
            if isinstance(value, bool):
                out[_feature_name(key)] = value
    return dict(sorted(out.items()))


def _pagination(page, per_page, total, total_pages=None):
    total = to_int(total) or 0
    pages = to_int(total_pages)
    if pages is None:
        pages = -(-total // per_page) if per_page else 0
    return {"page": page, "items_per_page": per_page, "total_pages": pages, "total_count": total}


def _hours(value, open_key, close_key):
    """{"sunday": {open, close}, …} -> [{"day", "opens", "closes"}] in week order."""
    value = as_dict(value)
    rows = []
    for day in _DAYS:
        slot = as_dict(value.get(day))
        opens, closes = _text(slot.get(open_key)), _text(slot.get(close_key))
        if opens or closes:
            rows.append({"day": day, "opens": (opens or "")[:5] or None, "closes": (closes or "")[:5] or None})
    return rows


# ---- real estate: one ad ---------------------------------------------------------------

def _seller_type(ad_type):
    """adType: "private" stays, "commercial" is an agency (a dealer for vehicles)."""
    if ad_type == "private":
        return "private"
    return "business" if ad_type else None


def _property_address(address):
    address = as_dict(address)
    house = as_dict(address.get("house"))
    return {
        "region": _region_named(address.get("region")),
        "top_area": _place_named(address.get("topArea")),
        "area": _place_named(address.get("area")),
        "city": _named(address.get("city"), _city_id),
        "neighborhood": _named(address.get("neighborhood")),
        "street": _named(address.get("street")),
        "house_number": _id(house.get("number")),
        "floor": to_int(house.get("floor")),
        "latitude": number(g(address, "coords", "lat")),
        "longitude": number(g(address, "coords", "lon")),
    }


def _brokers(values, phones=None):
    """An agency ad's brokers; `phones` are the same brokers from the
    contact call, which adds each one's phone."""
    by_id = {b.get("id"): b for b in as_list(phones) if isinstance(b, dict)}
    rows = []
    for broker in as_list(values) or as_list(phones):
        if not isinstance(broker, dict):
            continue
        rows.append({
            "id": _id(broker.get("id")),
            "name": _text(broker.get("name")),
            "license_number": _text(broker.get("licenseNumber")),
            "phone": _text(as_dict(by_id.get(broker.get("id"))).get("phone")) or _text(broker.get("phone")),
            "avatar": refs.absolute(broker.get("avatar")),
        })
    return rows


def _property_seller(raw, contact):
    """Who placed the ad. `contact` is the contact call's answer (None when
    it was not asked for or failed): it adds the phones."""
    customer = {**as_dict(contact), **{k: v for k, v in as_dict(raw.get("customer")).items() if v is not None}}
    contact = as_dict(contact)
    return {
        "id": _id(customer.get("id")),
        "type": "agency" if raw.get("adType") == "commercial" else _seller_type(raw.get("adType")),
        "name": _text(customer.get("name")),
        "phone": _text(contact.get("phone")),
        "second_name": _text(customer.get("secondName")),
        "second_phone": _text(contact.get("secondPhone")),
        "is_virtual_phone": bool_or_none(customer.get("isVirtualPhoneNumber")),
        "is_number_hidden_on_weekend": bool_or_none(customer.get("hideNumberDuringWeekend")),
        "agency_name": _text(customer.get("agencyName")),
        "agency_about": multiline(customer.get("agencyAbout")) if isinstance(customer.get("agencyAbout"), str) else None,
        "agency_logo": refs.absolute(customer.get("agencyLogo")),
        "agency_link": refs.agency_link(_id(customer.get("id")), refs.SUBCATEGORY_DEALS.get(raw.get("subcategoryId")) or "forsale")
        if raw.get("adType") == "commercial" and g(raw, "packages", "hasMiniSite") else None,
        "license_number": _text(customer.get("licenseNumber")),
        "brokers": _brokers(as_dict(raw.get("customer")).get("brokers"), contact.get("brokers")),
    }


def parse_property(raw, contact=None, expiry=True):
    """One real estate ad (realestate-item/<token>, or a row of the batch
    call). `contact`: the answer of realestate-item/customer/<token>."""
    raw = as_dict(raw)
    details = as_dict(raw.get("additionalDetails"))
    meta = as_dict(raw.get("metaData"))
    dates = as_dict(raw.get("dates"))
    deal_type = refs.SUBCATEGORY_DEALS.get(raw.get("subcategoryId"))
    kind = as_dict(details.get("property"))
    condition = as_dict(details.get("propertyCondition"))
    token = _text(raw.get("token"))
    commercial_deal = {v: k for k, v in refs.COMMERCIAL_DEALS.items()}.get(g(details, "dealType", "id"))
    return {
        "id": token,
        "link": refs.property_link(token),
        "ad_number": to_int(raw.get("adNumber")),
        "deal_type": deal_type,
        "commercial_deal": commercial_deal,
        "seller_type": "agency" if raw.get("adType") == "commercial" else _seller_type(raw.get("adType")),
        "property_type": refs.property_type_name(kind.get("id"), kind.get("text"), deal_type),
        "property_type_name": _text(kind.get("text")),
        "property_group": _text(g(details, "propertyGroup", "textEng")),
        "condition": refs.CONDITION_NAMES.get(condition.get("id")),
        "condition_name": _text(condition.get("text")),
        "price": _price(raw.get("price"), none_below=2),
        "price_before": _price(raw.get("priceBeforeTag"), none_below=2),
        "currency": CURRENCY,
        "rooms": _positive(details.get("roomsCount")),
        "size_sqm": _positive(details.get("squareMeter")),
        "built_size_sqm": _positive(details.get("squareMeterBuild")),
        "garden_size_sqm": _positive(details.get("squareMeterGarden")),
        "floor": to_int(g(raw, "address", "house", "floor")),
        "building_floors": to_int(details.get("buildingTopFloor")),
        "building_entrance": _id(details.get("entranceToBuilding")),
        "parking_spaces": to_int(details.get("parkingSpacesCount")),
        "balconies": to_int(details.get("balconiesCount")),
        "big_room_size_sqm": _positive(details.get("bigRoomSize")),
        "small_room_size_sqm": _positive(details.get("smallRoomSize")),
        "entrance_date": iso_day(details.get("entranceDate")),
        "is_entrance_date_flexible": bool_or_none(details.get("isEnterDateFlexible")),
        "house_committee_fee": _positive(raw.get("houseCommittee")),
        "property_tax": _positive(raw.get("propertyTax")),
        "payments_per_year": to_int(raw.get("paymentsInYear")),
        "description": multiline(meta.get("description")) if isinstance(meta.get("description"), str) else None,
        "furniture_description": multiline(raw.get("furnitureInfo")) if isinstance(raw.get("furnitureInfo"), str) else None,
        "divided_rooms": _text(g(details, "dividedRooms", "text")),
        "safe_room_location": _text(g(details, "securityRoomLocation", "text")),
        "toilet_location": _text(g(details, "toiletLocation", "text")),
        "storage_location": _text(g(details, "warehouseLocation", "text")),
        "shelter_distance_m": to_int(meta.get("shelterDistance")),
        "features": _features(raw.get("inProperty"), {k: v for k, v in details.items() if k != "isEnterDateFlexible"}),
        "tags": _tags(raw.get("tags")),
        "cover_image": refs.absolute(meta.get("coverImage")),
        "images": _images(meta.get("images")),
        "video": refs.absolute(meta.get("video")),
        "address": _property_address(raw.get("address")),
        "seller": _property_seller(raw, contact),
        "created_at": _moment(dates.get("createdAt")),
        "updated_at": _moment(dates.get("updatedAt")),
        "bumped_at": _moment(dates.get("rebouncedAt")),
        "expires_on": iso_day(dates.get("endsAt")) if expiry else None,
    }


def parse_properties(rows, tokens):
    """The batch call's rows, in the order the tokens were asked ->
    {"properties", "not_found"}."""
    by_token = {r.get("token"): r for r in as_list(rows) if isinstance(r, dict)}
    return {
        "properties": [parse_property(by_token[t]) for t in tokens if t in by_token],
        "not_found": [t for t in tokens if t not in by_token],
    }


# ---- real estate: result rows ----------------------------------------------------------

def parse_property_row(raw, deal_type=None):
    """One ad of a result page (a row of the feed, or of an agency's page)."""
    raw = as_dict(raw)
    details = as_dict(raw.get("additionalDetails"))
    meta = as_dict(raw.get("metaData"))
    address = as_dict(raw.get("address"))
    house = as_dict(address.get("house"))
    deal_type = refs.SUBCATEGORY_DEALS.get(raw.get("subcategoryId")) or deal_type
    kind = as_dict(details.get("property"))
    token = _text(raw.get("token"))
    customer = as_dict(raw.get("customer"))
    return {
        "id": token,
        "link": refs.property_link(token),
        "deal_type": deal_type,
        "seller_type": "agency" if raw.get("adType") == "commercial" else _seller_type(raw.get("adType")),
        "property_type": refs.property_type_name(kind.get("id"), kind.get("text"), deal_type),
        "property_type_name": _text(kind.get("text")),
        "condition": refs.CONDITION_NAMES.get(g(details, "propertyCondition", "id")),
        "price": _price(raw.get("price"), none_below=2),
        "price_before": _price(raw.get("priceBeforeTag"), none_below=2),
        "currency": CURRENCY,
        "rooms": _positive(details.get("roomsCount")),
        "size_sqm": _positive(details.get("squareMeter")),
        "built_size_sqm": _positive(meta.get("squareMeterBuild")),
        "floor": to_int(house.get("floor")),
        "is_exclusive": bool(g(raw, "inProperty", "isAssetExclusive")),
        "is_new_from_contractor": bool(g(raw, "packages", "isNewFromContractor")),
        "tags": _tags(raw.get("tags")),
        "cover_image": refs.absolute(meta.get("coverImage")),
        "images": _images(meta.get("images")),
        "video": refs.absolute(meta.get("video")),
        "address": {
            "region": _region_named(address.get("region")),
            "area": _text(g(address, "area", "text")),
            "city": _named(address.get("city"), _city_id),
            "neighborhood": _named(address.get("neighborhood")),
            "street": _text(g(address, "street", "text")),
            "house_number": _id(house.get("number")),
            "latitude": number(g(address, "coords", "lat")),
            "longitude": number(g(address, "coords", "lon")),
        },
        "agency_name": _text(customer.get("agencyName")),
        "agency_logo": refs.absolute(customer.get("agencyLogo")),
        "approved_at": _moment(g(raw, "dates", "approvedAt")),
    }


def parse_property_feed(data, deal_type, page):
    """A feed-mix answer -> {"properties", "pagination"}. Only the page's
    own 40 ads (`yad2`) are returned: the promoted blocks around them
    (platinum, booster, new-project galleries, agency strips) are adverts
    that repeat on every page."""
    data = as_dict(data)
    rows = [parse_property_row(r, deal_type) for r in as_list(data.get("yad2")) if isinstance(r, dict)]
    paging = as_dict(data.get("pagination"))
    return {
        "pagination": _pagination(page, PROPERTY_PAGE_SIZE, paging.get("total"), paging.get("totalPages")),
        "properties": rows,
    }


# ---- real estate: agencies -------------------------------------------------------------

def parse_agency(data, agency_id, deal_type, page):
    """realestate-agency/agency/<id>/<deal> -> the agency, its brokers and
    one page of its ads."""
    data = as_dict(data)
    details = as_dict(data.get("details"))
    counts = as_dict(data.get("subCategoriesAdsCount"))
    paging = as_dict(data.get("pagination"))
    brokers = []
    for broker in as_list(data.get("brokers")):
        if isinstance(broker, dict):
            brokers.append({
                "id": _id(broker.get("id")),
                "name": _text(broker.get("name")),
                "license_number": _text(broker.get("licenseNumber")),
                "specialization": _text(broker.get("specialization")),
                "listings_count": to_int(broker.get("count")),
                "avatar": refs.absolute(broker.get("avatar")),
            })
    ident = _id(details.get("customerId")) or _id(agency_id)
    return {
        "agency": {
            "id": ident,
            "name": _text(details.get("officeName")),
            "link": refs.agency_link(ident, deal_type),
            "logo": refs.absolute(details.get("logo")),
            "description": multiline(details.get("description")) if isinstance(details.get("description"), str) else None,
            "address": _text(details.get("address")),
            "phone": _text(details.get("phone")),
            "license_number": _text(details.get("licenseNumber")),
            "specializations": _tags(details.get("specializations")),
            "opening_hours": _hours(details.get("openingHours"), "openHour", "closeHour"),
            "listings_count": {deal: to_int(counts.get(str(sub))) or 0 for deal, sub in refs.AGENCY_SUBCATEGORIES.items()},
            "brokers": brokers,
        },
        "deal_type": deal_type,
        "pagination": _pagination(page, AGENCY_PAGE_SIZE, paging.get("total"), paging.get("totalPages")),
        "properties": [parse_property_row(r, deal_type) for r in as_list(data.get("feed")) if isinstance(r, dict)],
    }


# ---- real estate: sold prices ----------------------------------------------------------

def parse_deal(raw):
    raw = as_dict(raw)
    address = as_dict(raw.get("address"))
    return {
        "sale_date": iso_day(raw.get("saleDate")),
        "price": _price(raw.get("price")),
        "currency": CURRENCY,
        "property_type_name": _text(raw.get("propertyType")),
        "rooms": _positive(raw.get("rooms")),
        "size_sqm": _positive(raw.get("buildingMR")),
        "floor": to_int(raw.get("floor")),
        "building_floors": to_int(raw.get("numberOfFloors")),
        "build_year": to_int(raw.get("buildYear")) or None,
        "address": {
            "city": _text(g(address, "city", "text")),
            "neighborhood": _text(g(address, "neighborhood", "text")),
            "street": _text(g(address, "street", "text")),
            "house_number": _id(address.get("houseNumber")),
        },
    }


def parse_deals(data, page, limit):
    data = as_dict(data)
    paging = as_dict(data.get("pagination"))
    return {
        "pagination": _pagination(page, limit, paging.get("total"), paging.get("totalPages")),
        "deals": [parse_deal(r) for r in as_list(data.get("results")) if isinstance(r, dict)],
    }


# ---- places ----------------------------------------------------------------------------

def _region(row):
    rid = to_int(row.get("region_id") if "region_id" in row else row.get("regionId"))
    known = refs.REGIONS.get(rid)
    if rid is None:
        return None
    return {"id": rid, "name": _text(row.get("region_heb")) or _text(row.get("regionHeb")) or (known[2] if known else None),
            "name_en": known[1] if known else _text(row.get("region_eng"))}


def _english(value):
    """An English place name as people write it: the site keeps areas as
    'ramat_hasharon_herzeliya' -> 'ramat hasharon herzeliya'."""
    value = _text(value)
    return value.replace("_", " ") if value else None


def parse_city(row):
    """A row of address-master/cities -> a compact place."""
    row = as_dict(row)
    return {
        "type": "city",
        "id": _city_id(row.get("city_id")),
        "name": _text(row.get("city_heb")),
        "name_en": _text(row.get("city_eng")),
        "area": {"id": to_int(row.get("area_id")), "name": _text(row.get("area_heb")), "name_en": _english(row.get("area_eng"))},
        "top_area": {"id": to_int(row.get("top_area_id")), "name": _text(row.get("top_area_heb")),
                     "name_en": _english(row.get("top_area_eng"))},
        "region": _region(row),
        "latitude": number(row.get("city_lat")),
        "longitude": number(row.get("city_lon")),
        "popularity": to_int(row.get("popularity")) or 0,
    }


def parse_area(row):
    """A row of address-master/areas -> a compact place."""
    row = as_dict(row)
    return {
        "type": "area",
        "id": to_int(row.get("area_id")),
        "name": _text(row.get("area_heb")),
        "name_en": _english(row.get("area_eng")),
        "top_area": {"id": to_int(row.get("top_area_id")), "name": _text(row.get("top_area_heb")),
                     "name_en": _english(row.get("top_area_eng"))},
        "region": _region(row),
        "latitude": number(row.get("area_lat")),
        "longitude": number(row.get("area_lon")),
        "popularity": to_int(row.get("popularity")) or 0,
    }


def parse_neighborhood(row):
    """A row of address-master/hoods -> a compact place."""
    row = as_dict(row)
    return {
        "type": "neighborhood",
        "id": to_int(row.get("hood_id")),
        "name": _text(row.get("hood_heb")),
        "name_en": _text(row.get("hood_eng")),
        "city": {"id": _city_id(row.get("city_id")), "name": _text(row.get("city_heb")), "name_en": _text(row.get("city_eng"))},
        "area": {"id": to_int(row.get("area_id")), "name": _text(row.get("area_heb")), "name_en": _english(row.get("area_eng"))},
        "region": _region(row),
        "latitude": number(row.get("hood_lat")),
        "longitude": number(row.get("hood_lon")),
        "popularity": to_int(row.get("popularity")) or 0,
    }


def parse_place_suggestions(payload):
    """address-autocomplete/realestate/v2 -> rows of every kind it answers
    (region, area, city, neighborhood, street), ids as the search takes them."""
    payload = as_dict(payload)
    kinds = (("regions", "region", None), ("topAreas", "top_area", "topAreaId"), ("areas", "area", "areaId"),
             ("cities", "city", "cityId"), ("hoods", "neighborhood", "hoodId"), ("streets", "street", "streetId"))
    rows = []
    for key, kind, id_key in kinds:
        for item in as_list(payload.get(key)):
            if not isinstance(item, dict):
                continue
            ident = item.get(id_key) if id_key else item.get("regionId")
            rows.append({
                "type": kind,
                "id": _city_id(ident) if kind == "city" else _id(ident) if kind == "street" else to_int(ident),
                "name": _text(item.get("fullTitleText")),
                "city_id": _city_id(item.get("cityId")),
                "area_id": to_int(item.get("areaId")),
                "top_area_id": to_int(item.get("topAreaId")),
                "region": _region(item),
            })
    return rows


# ---- vehicles --------------------------------------------------------------------------

def _hand(value):
    """{"id": 2, "text": "יד שניה"} -> (2, "יד שניה"): the id is the number
    of owners so far (0 = straight from the importer)."""
    value = as_dict(value)
    return to_int(value.get("id")), _text(value.get("text"))


def _vehicle_address(address):
    address = as_dict(address)
    return {
        "top_area": _place_named(address.get("topArea")),
        "area": _place_named(address.get("area")),
        "city": _named(address.get("city"), _city_id),
    }


def _vehicle_seller(raw, contact):
    customer = as_dict(raw.get("customer"))
    contact = as_dict(contact)
    ident = _id(customer.get("id")) or _id(contact.get("id"))
    is_dealer = raw.get("adType") == "commercial"
    vehicle_type = refs.VEHICLE_TYPE_NAMES.get(raw.get("subcategoryId")) or "cars"
    return {
        "id": ident,
        "type": "dealer" if is_dealer else _seller_type(raw.get("adType")),
        "client_type": _text(raw.get("clientType")),
        "name": _text(contact.get("name")) or _text(customer.get("displayName")),
        "phone": _text(contact.get("phone")),
        "second_name": _text(contact.get("secondName")),
        "second_phone": _text(contact.get("secondPhone")),
        "is_virtual_phone": bool_or_none(contact.get("isVirtualPhoneNumber")),
        "is_number_hidden_on_weekend": bool_or_none(customer.get("hideNumberDuringWeekend")),
        "member_since_year": to_int(customer.get("memberSinceYear")),
        "image": refs.absolute(customer.get("profileImage")),
        "dealer_name": _text(customer.get("agencyName")) or _text(contact.get("agencyName")),
        "dealer_logo": refs.absolute(customer.get("agencyLogo")) or refs.absolute(contact.get("agencyLogo")),
        "dealer_link": refs.dealer_link(ident, vehicle_type) if is_dealer and g(raw, "packages", "hasMiniSite") else None,
    }


def _specification(spec):
    """The equipment list of a car: every value keyed in snake_case, a yes/no
    one as a question (airConditioner -> has_air_conditioner); a named value
    ({"id", "text"}) is its text."""
    out = {}
    for key, value in as_dict(spec).items():
        if isinstance(value, bool):
            out[_feature_name(key)] = value
            continue
        if isinstance(value, dict):
            value = _text(value.get("text"))
        elif isinstance(value, str):
            value = _text(value)
        out[snake(key)] = value
    return out


def parse_vehicle(raw, contact=None, expiry=True):
    """One vehicle ad (vehicles-item/<token>, or a row of the batch call),
    of any type. A field a type does not have is null: a truck has no make
    and model (its `special_*` fields name it), a motorcycle no gearbox."""
    raw = as_dict(raw)
    meta = as_dict(raw.get("metaData"))
    dates = as_dict(raw.get("dates"))
    made = as_dict(raw.get("vehicleDates"))
    token = _text(raw.get("token"))
    hand, hand_name = _hand(raw.get("hand"))
    verified = as_dict(raw.get("isVerifiedByMt"))
    return {
        "id": token,
        "link": refs.vehicle_link(token),
        "ad_number": to_int(raw.get("adNumber")),
        "type": refs.VEHICLE_TYPE_NAMES.get(raw.get("subcategoryId")),
        "seller_type": "dealer" if raw.get("adType") == "commercial" else _seller_type(raw.get("adType")),
        "make": _named(raw.get("manufacturer")),
        "model": _named(raw.get("model")),
        "sub_model": _named(raw.get("subModel")),
        "special_category": _named(raw.get("specialCategory")),
        "special_type": _named(raw.get("specialType")),
        "special_model": _text(raw.get("specialModel")),
        "watercraft_category": _named(raw.get("waterCraftCategory")),
        "watercraft_type": _named(raw.get("waterCraftType")),
        "watercraft_size": _named(raw.get("waterCraftSubCategory")),
        "motorcycle_type": _named(raw.get("motorcycleType")),
        "license": _named(raw.get("license")),
        "year": to_int(made.get("yearOfProduction")),
        "month": to_int(g(made, "monthOfProduction", "id")),
        "price": _price(raw.get("price")),
        "price_before": _price(raw.get("priceBeforeTag") or meta.get("priceBeforeTag"), none_below=2),
        "monthly_payment": _price(g(raw, "paymentInstallments", "monthlyPayment")),
        "payments_count": to_int(g(raw, "paymentInstallments", "numberOfPayment")),
        "currency": CURRENCY,
        "km": to_int(raw.get("km")),
        "hand": hand,
        "hand_name": hand_name,
        "engine_type": _named(raw.get("engineType")),
        "engine_volume_cc": _positive(raw.get("engineVolume")),
        "horse_power": _positive(raw.get("horsePower")),
        "engine_hours": _text(g(raw, "engineHours", "text")),
        "gearbox": _named(raw.get("gearBox")),
        "powertrain": _text(g(raw, "powertrainArchitecture", "text")),
        "fuel_consumption_km_per_liter": _positive(raw.get("combinedFuelConsumption")),
        "color": _named(raw.get("color")),
        "body_type": _text(g(raw, "bodyType", "text")),
        "categories": [c for c in (_named(v) for v in as_list(raw.get("carFamilyType"))) if c],
        "seats": to_int(raw.get("seats")),
        "doors": to_int(raw.get("numberOfDoors")),
        "current_owner": _text(g(raw, "owner", "text")),
        "original_owner": _text(g(raw, "originalOwner", "text")),
        "previous_owner": _text(g(raw, "previousOwner", "text")),
        "test_valid_until": iso_day(made.get("testDate")),
        "last_test_date": iso_day(raw.get("lastTestDate")),
        "km_at_last_test": to_int(raw.get("kmInLastTest")),
        "has_changes_from_original": bool_or_none(raw.get("hasChangesFromOriginalModel")),
        "verified_fields": sorted(snake(k) for k, v in verified.items() if v is True),
        "description": multiline(meta.get("description")) if isinstance(meta.get("description"), str) else None,
        "equipment": [e for e in (_named(v) for v in as_list(raw.get("carTag"))) if e],
        "specification": _specification(raw.get("specification")),
        "tags": _tags(raw.get("tags")),
        "cover_image": refs.absolute(meta.get("coverImage")),
        "images": _images(meta.get("images")),
        "video": refs.absolute(meta.get("video")),
        "address": _vehicle_address(raw.get("address")),
        "seller": _vehicle_seller(raw, contact),
        "created_at": _moment(dates.get("createdAt")),
        "updated_at": _moment(dates.get("updatedAt")),
        "bumped_at": _moment(dates.get("rebouncedAt")),
        "expires_on": iso_day(dates.get("endsAt")) if expiry else None,
    }


def parse_vehicles(rows, tokens):
    """The batch call's rows, in the order the tokens were asked."""
    by_token = {r.get("token"): r for r in as_list(rows) if isinstance(r, dict)}
    return {
        "vehicles": [parse_vehicle(by_token[t]) for t in tokens if t in by_token],
        "not_found": [t for t in tokens if t not in by_token],
    }


def _insurances(values):
    """A dealer's warranties on a car: [{"name", "period"}] (the period as the site gives it, a number)."""
    rows = []
    for value in as_list(values):
        if isinstance(value, dict):
            name = _text(value.get("text")) or _text(value.get("name")) or _text(value.get("title"))
            rows.append({"name": name, "period": to_int(value.get("period"))})
        elif _text(value):
            rows.append({"name": _text(value), "period": None})
    return rows


def parse_vehicle_row(raw, vehicle_type=None):
    """One ad of a vehicle result page (either feed, a dealer's page). The
    row has the fields of every type: a truck or a tractor is named by its
    `special_*` fields, a boat by `watercraft_type`, and those are null on a car."""
    raw = as_dict(raw)
    meta = as_dict(raw.get("metaData"))
    customer = as_dict(raw.get("customer"))
    token = _text(raw.get("token"))
    hand, hand_name = _hand(raw.get("hand"))
    return {
        "id": token,
        "link": refs.vehicle_link(token),
        "type": refs.VEHICLE_TYPE_NAMES.get(raw.get("subcategoryId")) or vehicle_type,
        "seller_type": "dealer" if raw.get("adType") == "commercial" else _seller_type(raw.get("adType")),
        "client_type": _text(raw.get("clientType")),
        "make": _slim(raw.get("manufacturer")),
        "model": _slim(raw.get("model")),
        "sub_model": _slim(raw.get("subModel")),
        "special_type": _slim(raw.get("specialType")),
        "special_model": _text(raw.get("specialModel")),
        "watercraft_type": _slim(raw.get("waterCraftType")),
        "motorcycle_type": _slim(raw.get("motorcycleType")),
        "license": _slim(raw.get("license")),
        "year": to_int(g(raw, "vehicleDates", "yearOfProduction")),
        "price": _price(raw.get("price"), none_below=2),
        "price_before": _price(meta.get("priceBeforeTag"), none_below=2),
        "monthly_payment": _price(g(raw, "paymentInstallments", "monthlyPayment")),
        "payments_count": to_int(g(raw, "paymentInstallments", "numberOfPayment")),
        "currency": CURRENCY,
        "hand": hand,
        "hand_name": hand_name,
        "engine_type": _slim(raw.get("engineType")),
        "engine_volume_cc": _positive(raw.get("engineVolume")),
        "original_owner": _text(g(raw, "originalOwner", "text")),
        "tags": _tags(raw.get("tags")),
        "dealer_services": _tags(g(raw, "commitmentInfo", "services")) or (
            [] if raw.get("commitmentInfo") else _tags(raw.get("commitment"))),
        "dealer_maintenance": _tags(g(raw, "commitmentInfo", "maintenances")),
        "dealer_insurances": _insurances(g(raw, "commitmentInfo", "insurances")),
        "has_trade_in": bool_or_none(g(raw, "packages", "isTradeInButton")),
        "cover_image": refs.absolute(meta.get("coverImage")),
        "images": _images(meta.get("images")),
        "area": _slim(g(raw, "address", "area")),
        "created_at": _moment(raw.get("createdAt")),
        "seller_id": _id(customer.get("id")),
        "dealer_name": _text(customer.get("agencyName")),
        "dealer_logo": refs.absolute(customer.get("agencyLogo")),
    }


def parse_vehicle_feed(data, vehicle_type, page):
    data = as_dict(data)
    paging = as_dict(data.get("pagination"))
    return {
        "pagination": _pagination(page, VEHICLE_PAGE_SIZE, paging.get("total"), paging.get("totalPages")),
        "vehicles": [parse_vehicle_row(r, vehicle_type) for r in as_list(data.get("ads")) if isinstance(r, dict)],
    }


def parse_vehicle_listing(data, vehicle_type, page):
    """A feed-search-vehicles answer -> {"vehicles", "pagination"}: the
    page's dealer and private ads as one list, newest first. Its promoted
    blocks (platinum, boost, solo) are adverts that repeat on every page."""
    data = as_dict(data)
    paging = as_dict(data.get("pagination"))
    rows = [parse_vehicle_row(r, vehicle_type) for group in ("commercial", "private")
            for r in as_list(data.get(group)) if isinstance(r, dict)]
    rows.sort(key=lambda r: r["created_at"] or "", reverse=True)
    return {
        "pagination": _pagination(page, to_int(paging.get("perPage")) or VEHICLE_PAGE_SIZE, paging.get("total"),
                                  paging.get("pages")),
        "vehicles": rows,
    }


def is_dealer(data):
    """Whether a dealer page is of a dealer the site knows: an unknown id
    answers an empty profile, not a 404."""
    details = as_dict(as_dict(data).get("details"))
    return bool(_text(details.get("officeName")) or as_list(as_dict(data).get("feed")))


def parse_dealer(data, dealer_id, vehicle_type, page):
    """vehicles-agency/<id>/<type> -> the dealer and one page of its ads."""
    data = as_dict(data)
    details = as_dict(data.get("details"))
    paging = as_dict(data.get("pagination"))
    counts = as_dict(data.get("subCategoriesAdsCount"))
    logo = _text(details.get("logo"))
    ident = _id(details.get("customerId")) or _id(dealer_id)
    coords = as_dict(details.get("coordinates"))
    return {
        "dealer": {
            "id": to_int(ident) if str(ident).isdigit() else ident,
            "name": _text(details.get("officeName")),
            "link": refs.dealer_link(ident, vehicle_type),
            "logo": refs.absolute(logo) or (DEALER_LOGO_BASE + logo if logo else None),
            "description": multiline(details.get("description")) if isinstance(details.get("description"), str) else None,
            "address": _text(details.get("address")),
            "phone": _text(details.get("phone")),
            "founded_year": to_int(details.get("foundedYear")),
            "has_minisite": bool_or_none(details.get("hasMinisite")),
            "latitude": number(coords.get("lat")) if coords else None,
            "longitude": number(coords.get("lon") if "lon" in coords else coords.get("lng")) if coords else None,
            "opening_hours": _hours(details.get("operatingHours"), "open", "close"),
            "listings_count": {name: to_int(counts.get(str(sub))) or 0 for name, (_, _, sub) in refs.VEHICLE_TYPES.items()},
        },
        "type": vehicle_type,
        "pagination": _pagination(page, AGENCY_PAGE_SIZE, paging.get("total"), paging.get("totalPages")),
        "vehicles": [parse_vehicle_row(r, vehicle_type) for r in as_list(data.get("feed")) if isinstance(r, dict)],
    }


def parse_makes(data):
    """A vehicle catalog -> its makes [{"id", "name", "name_en"}]."""
    makes = [m for m in (_named(v) for v in as_list(as_dict(data).get("manufacturer"))) if m]
    return sorted(makes, key=lambda m: ((m["name_en"] or m["name"] or "").casefold(), m["id"] or 0))


def parse_models(data):
    """The car catalog asked with a make -> its models [{"id", "name"}]."""
    rows = []
    for model in as_list(as_dict(data).get("model")):
        if isinstance(model, dict) and model.get("id") is not None:
            rows.append({"id": to_int(model.get("id")), "name": _text(model.get("title"))})
    return rows


def parse_sub_models(data):
    """The car catalog asked with a make and a model -> the model's trims."""
    rows = []
    for sub in as_list(as_dict(data).get("subModel")):
        if isinstance(sub, dict) and sub.get("id") is not None:
            rows.append({"id": to_int(sub.get("id")), "name": _text(sub.get("title"))})
    return rows


def parse_range(value):
    """{"from", "to", "step"} -> {"min", "max"} (the site writes a
    descending range either way round)."""
    value = as_dict(value)
    low, high = number(value.get("from")), number(value.get("to"))
    if low is None or high is None:
        return None
    return {"min": min(low, high), "max": max(low, high)}


# ---- market ----------------------------------------------------------------------------

def _product_address(address):
    address = as_dict(address)
    return {"area": _place_named(address.get("area"), to_int), "city": _named(address.get("city"), _city_id)}


def _product_condition(value):
    value = as_dict(value)
    return refs.PRODUCT_CONDITION_NAMES.get(to_int(value.get("id"))), _text(value.get("textHeb"))


def parse_product_row(raw):
    """One product of a result page (a search, a category, a seller's list)."""
    raw = as_dict(raw)
    condition, condition_name = _product_condition(raw.get("condition"))
    ident = to_int(raw.get("id"))
    return {
        "id": ident,
        "link": refs.product_link(ident),
        "title": _text(raw.get("title")),
        "price": _price(raw.get("price")),
        "previous_price": _price(raw.get("previousPrice")),
        "currency": CURRENCY,
        "condition": condition,
        "condition_name": condition_name,
        "product_type": _slim(raw.get("productType"), to_int),
        "tags": _tags(raw.get("tags")),
        "is_business": bool(raw.get("isSMB")),
        "is_verified": bool(raw.get("isVerified")),
        "business_name": _text(raw.get("agencyName")),
        "seller_id": _id(raw.get("custId")),
        # a seller's list names the shop's site in `smbUrl` on every row and leaves `productUrl` empty on some
        "website": _text(raw.get("smbUrl")) or _text(raw.get("productUrl")),
        "cover_image": (_images(raw.get("images")) or [None])[0],
        "images": _images(raw.get("images")),
        "video": refs.absolute(raw.get("video")) if isinstance(raw.get("video"), str) else refs.absolute(g(raw, "video", "url")),
        "address": _product_address(raw.get("address")),
    }


def parse_seller_product(raw):
    """One product of a seller's list: the row of a result page plus what
    that call alone carries (the text, the dates, how it is handed over)."""
    raw = as_dict(raw)
    row = parse_product_row(raw)
    row.update({
        "description": multiline(raw.get("description")) if isinstance(raw.get("description"), str) else None,
        "shipping_types": [snake(s) for s in as_list(raw.get("shippingType")) if isinstance(s, str)],
        "published_at": iso_datetime(raw.get("publishedAt")),
        "created_at": iso_datetime(raw.get("createAt")),
        "updated_at": iso_datetime(raw.get("updatedAt")),
        "bumped_at": iso_datetime(raw.get("autoBounce")),
        "expires_on": iso_day(raw.get("endDate")),
    })
    return row


def parse_product_search(data, page, limit):
    data = as_dict(data)
    return {
        "pagination": _pagination(page, limit, data.get("totalItems"), data.get("totalPages")),
        "products": [parse_product_row(r) for r in as_list(data.get("items")) if isinstance(r, dict)],
    }


def _attributes(raw):
    """A product's attributes -> [{"name", "name_en", "value"}]."""
    rows = []
    for attribute in as_list(raw.get("attributeKeys")):
        if isinstance(attribute, dict):
            rows.append({"name": _text(attribute.get("attributeTextHeb")), "name_en": _text(attribute.get("attributeTextEng")),
                         "value": _text(attribute.get("optionText"))})
    return sorted(rows, key=lambda a: (a["name_en"] or a["name"] or ""))


def parse_product(raw, contact=None):
    """One product in full (recommerce-feed/product). `contact`: the
    answer of recommerce-item/<id>/customer, which holds the phone."""
    raw = as_dict(raw)
    customer = as_dict(raw.get("customer"))
    contact = as_dict(contact)
    condition, condition_name = _product_condition(raw.get("condition"))
    ident = to_int(raw.get("id"))
    is_business = bool(raw.get("isSMB"))
    images = _images(raw.get("images"))
    return {
        "id": ident,
        "link": refs.product_link(ident),
        "ad_id": _text(raw.get("adId")),
        "slug": _text(raw.get("urlIdentifier")),
        "title": _text(raw.get("title")),
        "description": multiline(raw.get("description")) if isinstance(raw.get("description"), str) else None,
        "long_description": multiline(raw.get("descriptionLong")) if isinstance(raw.get("descriptionLong"), str) else None,
        "price": _price(raw.get("price")),
        "previous_price": _price(raw.get("previousPrice")),
        "sale_price": _price(raw.get("salePrice")),
        "currency": CURRENCY,
        "is_free": bool(raw.get("giveAway")),
        "condition": condition,
        "condition_name": condition_name,
        "product_type": _slim(raw.get("productType"), to_int),
        "attributes": _attributes(raw),
        "tags": _tags(raw.get("tags")),
        "quantity": to_int(raw.get("quantity")) or None,
        "upc": _text(raw.get("upc")),
        "warranty_period": _text(raw.get("warrantyPeriod")) if isinstance(raw.get("warrantyPeriod"), str) else to_int(raw.get("warrantyPeriod")),
        "warranty_by": _text(raw.get("warrantyBy")),
        "shipping_types": [snake(s) for s in as_list(raw.get("shippingType")) if isinstance(s, str)],
        "delivery_options": [d for d in as_list(raw.get("deliveryOptions")) if d],
        "is_payment_online": bool(raw.get("isPaymentOnline")),
        "is_verified": bool(raw.get("isVerified")),
        "cover_image": images[0] if images else None,
        "images": images,
        "video": refs.absolute(raw.get("video")) if isinstance(raw.get("video"), str) else refs.absolute(g(raw, "video", "url")),
        "address": _product_address(raw.get("address")),
        "website": _text(customer.get("smbURL")) or _text(raw.get("productUrl")),
        "seller": {
            "id": _id(raw.get("custId")),
            "type": "business" if is_business else "private",
            "name": _text(customer.get("name")),
            "phone": _text(contact.get("phone")) or _text(customer.get("phone")) or _text(customer.get("officePhone")),
            "is_virtual_phone": bool_or_none(contact.get("isVirtualPhoneNumber")),
            "business_name": _text(customer.get("officeName")) or _text(raw.get("agencyName")),
            "business_phone": _text(customer.get("officePhone")),
            "email": _text(customer.get("email")),
            "address": _text(customer.get("address")),
            "company_number": _text(customer.get("companyNumber")),
            "minisite_link": _text(customer.get("minisiteURL")),
            "logo": refs.absolute(customer.get("logo")),
            "image": refs.absolute(customer.get("image")),
            "registered_year": to_int(customer.get("registrationYear")),
            "products_count": to_int(raw.get("productsCount")),
            "accepts_weekend_calls": bool_or_none(raw.get("isWeekendCallsAllowed")),
        },
        "published_at": iso_datetime(raw.get("publishedAt")),
        "created_at": iso_datetime(raw.get("createAt")),
        "updated_at": iso_datetime(raw.get("updatedAt")),
        "bumped_at": iso_datetime(raw.get("autoBounce")),
        "expires_on": iso_day(raw.get("endDate")),
    }


def parse_product_suggestions(data):
    """search/autocomplete -> {"suggestions": [text], "categories": [...]}."""
    data = as_dict(data)
    suggestions = []
    for item in as_list(data.get("searches")):
        name = _text(as_dict(item).get("name"))
        if name and name not in suggestions:
            suggestions.append(name)
    categories = []
    for item in as_list(data.get("categories")):
        if isinstance(item, dict):
            handle = _text(item.get("eHandle"))
            categories.append({"name": _text(item.get("heName")) or _text(item.get("name")), "name_en": _text(item.get("enName")),
                               "category": handle, "link": refs.category_link(handle),
                               "path": _text(item.get("catagoryPath"))})
    return {"suggestions": suggestions, "categories": categories}


def parse_category(raw, depth=0):
    """A node of the category tree with everything under it."""
    raw = as_dict(raw)
    handle = _text(raw.get("englishHandler"))
    return {
        "category": handle,
        "name": _text(raw.get("title")),
        "hebrew_handle": _text(raw.get("hebrewHandler")),
        "link": refs.category_link(handle),
        "image": refs.absolute(raw.get("imageUrl")),
        "subcategories": [parse_category(c, depth + 1) for c in as_list(raw.get("items")) if isinstance(c, dict)]
        if depth < 6 else [],
    }


def parse_categories(payload):
    return [parse_category(c) for c in as_list(payload) if isinstance(c, dict)]


def category_handles(tree):
    """{english or Hebrew handle (case-folded): Hebrew handle} over the
    whole tree: the data call takes the Hebrew one."""
    out = {}

    def walk(nodes):
        for node in nodes:
            hebrew = node.get("hebrew_handle")
            if hebrew:
                for key in (node.get("category"), hebrew):
                    if key:
                        out.setdefault(key.casefold(), (hebrew, node))
            walk(node.get("subcategories") or [])
    walk(tree)
    return out
