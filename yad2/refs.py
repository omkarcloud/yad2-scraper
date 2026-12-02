"""Reference resolvers, link builders and the choice tables for /yad2/*.

ONE param per input: `property`, `vehicle` and `product` accept the ad's id
OR its yad2.co.il link; `agency`, `dealer` and `seller` an id OR a link;
`category` a category handle OR a market link; `location` a place name OR a
yad2 search link. Resolvers raise ValueError with a user-facing message
(RefField turns it into a 400).

Identifier shapes (www.yad2.co.il, 2026-12-02):
  * property / vehicle  a token of 8 letters and digits, case-sensitive
              (35jr2mdw, 1qyTKDGW: some tokens carry capitals, and the site
              answers 404 for the same token in lower case), the last
              segment of the ad's link
              (/realestate/item/<token>, which the site redirects to
              /realestate/item/<region>/<token>; /vehicles/item/<token>).
              The two kinds do not share tokens: a vehicle token is unknown
              to the property call and the other way round.
  * product   a number of 13-14 digits (15438254407740), the last segment
              of /market/item/<id>.
  * agency / dealer / seller  the customer number (9022978), as in
              /realestate/agency/<id>/forsale and /vehicles/agency/<id>/cars.
  * category  the market's own handle. The site keeps two per category, an
              English one for its links (furniture_living-room-and-
              hospitality-environment) and a Hebrew one for its data call;
              either is accepted here.
  * place     a region (8 of them, 1-8), inside it areas, cities (a
              4-character id that keeps its leading zeros: "5000", "0070",
              "691P") and neighbourhoods (a number).
"""
import re
from urllib.parse import parse_qs, quote, unquote, urlencode, urlparse

SITE = "https://www.yad2.co.il"
HOSTS = ("yad2.co.il",)

TOKEN_RE = re.compile(r"^[A-Za-z0-9]{6,16}$")     # 8 on every ad seen (2026-12-02); case-sensitive
PRODUCT_ID_RE = re.compile(r"^[0-9]{6,20}$")
CUSTOMER_ID_RE = re.compile(r"^[0-9]{1,12}$")
CITY_ID_RE = re.compile(r"^\d{3}[MPU\d]$")       # the site's own pattern (its 400 message, 2026-12-02)
HANDLE_RE = re.compile(r"^[^\s/?#]{1,200}$")

MAX_BATCH = 100         # the site's own cap: "tokens must contain less than or equal to 100 items" (2026-12-02)

_PROPERTY_HELP = ("Must be a yad2 property id (35jr2mdw) or a yad2.co.il property link "
                  "(https://www.yad2.co.il/realestate/item/35jr2mdw).")
_VEHICLE_HELP = ("Must be a yad2 vehicle id (7sqg9yk5) or a yad2.co.il vehicle link "
                 "(https://www.yad2.co.il/vehicles/item/7sqg9yk5).")
_PRODUCT_HELP = ("Must be a yad2 product id (15438254407740) or a yad2.co.il product link "
                 "(https://www.yad2.co.il/market/item/15438254407740).")
_AGENCY_HELP = ("Must be a real estate agency id (9022978) or a yad2.co.il agency link "
                "(https://www.yad2.co.il/realestate/agency/9022978/forsale).")
_DEALER_HELP = ("Must be a vehicle dealer id (4982084) or a yad2.co.il dealer link "
                "(https://www.yad2.co.il/vehicles/agency/4982084/cars).")
_SELLER_HELP = "Must be a seller id: the `seller.id` of a product (3667095)."
_CATEGORY_HELP = ("Must be a category handle from /yad2/categories/list (furniture) or a yad2.co.il "
                  "category link (https://www.yad2.co.il/market/collections/furniture).")

# ---- places ----------------------------------------------------------------------------

# The site's 8 regions, as its own scripts name them (2026-12-02): id ->
# (the slug of its search pages, English title, Hebrew title).
REGIONS = {
    1: ("center-and-sharon", "Center and Sharon", "מרכז והשרון"),
    2: ("south", "South", "דרום"),
    3: ("tel-aviv-area", "Tel Aviv area", "תל אביב והסביבה"),
    4: ("east", "Judea, Samaria and Jordan Valley", "יהודה, שומרון ובקעת הירדן"),
    5: ("coastal-north", "Coastal North", "מישור החוף הצפוני"),
    6: ("jerusalem-area", "Jerusalem area", "ירושלים והסביבה"),
    7: ("north-and-valleys", "North and Valleys", "צפון והעמקים"),
    8: ("jerusalem", "Jerusalem", "ירושלים"),
}
_REGION_BY_SLUG = {slug: rid for rid, (slug, _, _) in REGIONS.items()}

# ---- real estate -----------------------------------------------------------------------

DEAL_TYPES = ("forsale", "rent", "commercial")

# property type -> the site's id. Residential types serve forsale and rent
# (realestate-search-options/forsale/base and /rent/base); the two marked
# rent-only exist on rent alone. Commercial types are their own list.
RESIDENTIAL_TYPES = {
    "apartment": 1, "garden_apartment": 3, "house": 5, "penthouse": 6, "land": 33, "duplex": 7,
    "vacation": 25, "semi_detached": 39, "basement": 49, "triplex": 51, "housing_unit": 11, "farm": 32,
    "auxiliary_farm": 55, "assisted_living": 61, "residential_building": 44, "studio": 4, "storage": 45,
    "parking": 30, "purchase_group": 50, "general": 41,
    "apartment_swap": 31, "sublet": 43,
}
RENT_ONLY_TYPES = ("apartment_swap", "sublet")
COMMERCIAL_TYPES = {
    "offices": 12, "shops": 13, "coworking": 62, "halls": 20, "industrial": 19, "warehouses": 16, "land": 18,
    "office_building": 35, "parking_lot": 38, "basement": 58, "general": 24, "studio": 59, "clinics": 14,
    "hotel": 60,
}
PROPERTY_TYPE_NAMES = {**{v: k for k, v in RESIDENTIAL_TYPES.items()}, **{v: k for k, v in COMMERCIAL_TYPES.items()}}

# A result row names its property type in Hebrew only; these are the titles
# of the site's own type lists (realestate-search-options, 2026-12-02), so a
# row gets the same type name as the `property_type` filter takes.
_RESIDENTIAL_TITLES = {
    "דירה": 1, "דירת גן": 3, "בית פרטי/ קוטג'": 5, "גג/ פנטהאוז": 6, "מגרשים": 33, "דופלקס": 7,
    "תיירות ונופש": 25, "דו משפחתי": 39, "מרתף/ פרטר": 49, "טריפלקס": 51, "יחידת דיור": 11,
    "משק חקלאי/ נחלה": 32, "משק עזר": 55, "החלפת דירות": 31, "דיור מוגן": 61, "סאבלט": 43,
    "בניין מגורים": 44, "סטודיו/ לופט": 4, "מחסן": 45, "חניה": 30, "קב' רכישה/ זכות לנכס": 50, "כללי": 41,
}
_COMMERCIAL_TITLES = {
    "משרדים": 12, "חנויות/ שטח מסחרי": 13, "חלל עבודה משותף": 62, "אולמות": 20, "מבני תעשיה": 19,
    "מחסנים": 16, "מגרשים": 18, "בניין משרדים": 35, "חניון": 38, "מרתף": 58, "כללי": 24, "סטודיו": 59,
    "קליניקות": 14, "בית מלון": 60,
}


def property_type_name(type_id=None, title=None, deal_type=None):
    """The property type as the `property_type` filter names it: by the
    site's id, else by its Hebrew title within the deal type. None when
    the site added a type this table does not have."""
    if type_id is None and title:
        titles = _COMMERCIAL_TITLES if deal_type == "commercial" else _RESIDENTIAL_TITLES
        type_id = titles.get(" ".join(str(title).split()))
    try:
        return PROPERTY_TYPE_NAMES.get(int(type_id))
    except (TypeError, ValueError):
        return None

# the state of a property (forsale and rent; the commercial feed refuses the param)
CONDITIONS = {"new_from_contractor": 1, "renovated": 2, "well_kept": 3, "needs_renovation": 5, "new": 6}
CONDITION_NAMES = {v: k for k, v in CONDITIONS.items()}

PROPERTY_SORTS = {"newest": None, "price_asc": "price-asc", "price_desc": "price-desc"}

# yes/no filters: request param -> the site's param. A feed refuses the ones
# it does not have with "x is not allowed", so each deal type has its own set
# (measured one by one on 2026-12-02).
_COMMON_FLAGS = {"has_parking": "parking", "has_elevator": "elevator", "has_balcony": "balcony",
                 "has_air_conditioning": "airConditioner", "with_photos": "imageOnly", "with_price": "priceOnly",
                 "price_dropped": "priceDropped", "new_from_contractor": "newFromContractor"}
_RESIDENTIAL_FLAGS = {"has_safe_room": "shelter", "has_bars": "bars", "has_storage": "warehouse",
                      "is_accessible": "accessibility", "is_renovated": "renovated", "is_furnished": "furniture",
                      "is_exclusive": "assetExclusive", "has_floor_shelter": "floorShelter",
                      "has_building_shelter": "buildingShelter", "agencies_only": "brokerage"}
_RENT_FLAGS = {"pets_allowed": "pets", "for_roommates": "forPartners"}
_COMMERCIAL_FLAGS = {"has_high_ceiling": "highCeiling", "has_kitchenette": "kitchenette", "has_alarm": "alarm",
                     "has_meeting_room": "meetingRoom", "has_cameras": "cameras",
                     "has_communication_room": "communicationRoom", "has_loading_ramp": "loadingRamp",
                     "has_cooling_room": "coolingRoom"}
PROPERTY_FLAGS = {
    "forsale": {**_COMMON_FLAGS, **_RESIDENTIAL_FLAGS},
    "rent": {**_COMMON_FLAGS, **_RESIDENTIAL_FLAGS, **_RENT_FLAGS},
    "commercial": {**_COMMON_FLAGS, **_COMMERCIAL_FLAGS},
}
ALL_PROPERTY_FLAGS = sorted({name for flags in PROPERTY_FLAGS.values() for name in flags})

COMMERCIAL_DEALS = {"sale": 0, "rent": 1}

# an ad's subcategory id -> its deal type (private seller, agency)
SUBCATEGORY_DEALS = {1: "forsale", 5: "forsale", 2: "rent", 6: "rent", 4: "commercial", 7: "commercial"}
# an agency's ad counts are keyed by the agency subcategory of each deal type
AGENCY_SUBCATEGORIES = {"forsale": 5, "rent": 6, "commercial": 7}

# sold prices: sort field -> the site's sortBy (its own list, minus distance,
# which needs a point on the map)
DEAL_SORTS = {"sale_date": "saleDate", "price": "price", "rooms": "rooms", "floor": "floor",
              "build_year": "buildYear", "size": "buildingMR", "property_type": "propertyType"}
DEALS_MAX_ROWS = 10000      # the site pages a search to its 10,000th row; a page past it answers HTTP 500

# ---- vehicles --------------------------------------------------------------------------

# vehicle type -> (the feed's path, the name the catalog call and a dealer's
# page use, the subcategory id): "other" is "specials" on vehicles-feed and
# "other" on vehicles-<type>-catalog and vehicles-agency/<id>/<type> (2026-12-02)
VEHICLE_TYPES = {
    "cars": ("cars", "cars", 21), "motorcycles": ("motorcycles", "motorcycles", 4),
    "scooters": ("scooters", "scooters", 5), "trucks": ("trucks", "trucks", 9),
    "watercraft": ("watercraft", "watercraft", 13), "other": ("specials", "other", 6),
}
VEHICLE_TYPE_NAMES = {sub: name for name, (_, _, sub) in VEHICLE_TYPES.items()}
VEHICLE_SORTS = {"newest": 1, "price_asc": 3, "price_desc": 4, "km_asc": 5, "year_desc": 6}

# car-only filters (vehicles-cars-catalog/base, 2026-12-02)
GEARBOXES = {"automatic": 102, "manual": 101}
# (the site's list also has LPG, 1106, and the range-extender EV, 6101: neither finds a car, 0 of
# 68,488 on 2026-12-02, so they are left out; owner, 2026-12-02)
ENGINE_TYPES = {"petrol": 1101, "diesel": 1102, "hybrid_petrol": 2101, "hybrid_diesel": 2102,
                "plug_in_petrol": 5104, "plug_in_diesel": 5105, "electric": 6103}
COLORS = {"red": 5, "gray": 7, "pink": 4, "brown": 6, "green": 2, "blue": 9, "orange": 3, "white": 10,
          "purple": 8, "yellow": 11, "black": 1}
BODY_TYPES = {"mini": 1, "family": 2, "executive": 3, "sport": 4, "jeep": 5, "pickup": 6, "commercial": 7,
              "minivan": 9, "crossover": 10}
MAKE_TYPES = ("cars", "motorcycles", "scooters")       # the types whose ads carry a make
KM_TYPES = ("cars", "motorcycles", "scooters", "trucks", "other")   # every type but watercraft

# ---- products --------------------------------------------------------------------------

PRODUCT_SORTS = {"relevance": "relevance", "newest": "newest", "oldest": "oldest", "price_asc": "priceAsc",
                 "price_desc": "priceDesc"}
PRODUCT_CONDITIONS = {"new": 1, "like_new": 2, "used": 3, "needs_repair": 4, "not_relevant": 5}
PRODUCT_CONDITION_NAMES = {v: k for k, v in PRODUCT_CONDITIONS.items()}
PRODUCTS_MAX_LIMIT = 100    # the site's own cap: "Items per page must be between 1 and 100"


# ---- links -----------------------------------------------------------------------------

def property_link(token):
    return f"{SITE}/realestate/item/{token}" if token else None


def vehicle_link(token):
    return f"{SITE}/vehicles/item/{token}" if token else None


def product_link(product_id):
    return f"{SITE}/market/item/{product_id}" if product_id else None


def agency_link(agency_id, deal_type="forsale"):
    return f"{SITE}/realestate/agency/{agency_id}/{deal_type}" if agency_id else None


def dealer_link(dealer_id, vehicle_type="cars"):
    return f"{SITE}/vehicles/agency/{dealer_id}/{vehicle_type}" if dealer_id else None


def category_link(handle):
    return f"{SITE}/market/collections/{quote(handle, safe='_-')}" if handle else None


def search_link(deal_type, region_id, area_id=None, city_id=None, neighborhood_id=None):
    """The site's own search page for a place (what `location` accepts back)."""
    region = REGIONS.get(region_id)
    if not region:
        return None
    params = [(k, v) for k, v in (("area", area_id), ("city", city_id), ("neighborhood", neighborhood_id))
              if v not in (None, "")]
    link = f"{SITE}/realestate/{deal_type}/{region[0]}"
    return link + ("?" + urlencode(params) if params else "")


def absolute(link):
    """A picture or logo link as an https link ('//images.yad2…' -> 'https://images.yad2…')."""
    if not isinstance(link, str) or not link.strip():
        return None
    link = link.strip()
    if link.startswith("//"):
        return "https:" + link
    return link if link.startswith(("http://", "https://")) else None


# ---- resolvers -------------------------------------------------------------------------

def _site_url(value):
    """The parsed yad2.co.il link (None when the value is not a link); a
    link to another host raises ValueError."""
    if not value.startswith(("http://", "https://", "//", "www.yad2.co.il/", "yad2.co.il/")):
        return None
    url = value
    if url.startswith("//"):
        url = "https:" + url
    elif not url.startswith("http"):
        url = "https://" + url
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if not any(host == h or host.endswith("." + h) for h in HOSTS):
        raise ValueError("Must be a yad2.co.il link.")
    return parsed


def _segments(parsed):
    return [unquote(s) for s in (parsed.path or "").split("/") if s]


def _token(value, section, help_text):
    """A token, or the last segment of a /<section>/item/... link."""
    value = (value or "").strip()
    parsed = _site_url(value)
    if parsed is not None:
        parts = _segments(parsed)
        if len(parts) >= 3 and parts[0] == section and parts[1] == "item" and TOKEN_RE.match(parts[-1]):
            return parts[-1]
        raise ValueError(help_text)
    if TOKEN_RE.match(value):
        return value
    raise ValueError(help_text)


def resolve_property(value):
    """Property token or property link -> the token."""
    return _token(value, "realestate", _PROPERTY_HELP)


def resolve_vehicle(value):
    """Vehicle token or vehicle link -> the token."""
    return _token(value, "vehicles", _VEHICLE_HELP)


def _many(value, resolve_one, noun):
    tokens = []
    for raw in str(value or "").split(","):
        item = raw.strip()
        if not item:
            continue
        token = resolve_one(item)
        if token not in tokens:
            tokens.append(token)
    if not tokens:
        raise ValueError(f"Give at least one {noun}.")
    if len(tokens) > MAX_BATCH:
        raise ValueError(f"At most {MAX_BATCH} {noun}s in one call.")
    return tokens


def resolve_properties(value):
    """'35jr2mdw, mzsc5rjb, <link>' -> the tokens in the order given, repeats dropped."""
    return _many(value, resolve_property, "property")


def resolve_vehicles(value):
    """'7sqg9yk5, l9hbk842, <link>' -> the tokens in the order given, repeats dropped."""
    return _many(value, resolve_vehicle, "vehicle")


def resolve_product(value):
    """Product id or /market/item/<id> link -> the id (a string of digits)."""
    value = (value or "").strip()
    parsed = _site_url(value)
    if parsed is not None:
        parts = _segments(parsed)
        if len(parts) >= 3 and parts[0] == "market" and parts[1] == "item" and PRODUCT_ID_RE.match(parts[2]):
            return parts[2]
        raise ValueError(_PRODUCT_HELP)
    if PRODUCT_ID_RE.match(value):
        return value
    raise ValueError(_PRODUCT_HELP)


def _customer(value, section, help_text):
    value = (value or "").strip()
    parsed = _site_url(value)
    if parsed is not None:
        parts = _segments(parsed)
        if len(parts) >= 3 and parts[0] == section and parts[1] == "agency" and CUSTOMER_ID_RE.match(parts[2]):
            return parts[2]
        raise ValueError(help_text)
    if CUSTOMER_ID_RE.match(value):
        return value
    raise ValueError(help_text)


def resolve_agency(value):
    """Agency id or /realestate/agency/<id>/... link -> the id."""
    return _customer(value, "realestate", _AGENCY_HELP)


def resolve_dealer(value):
    """Dealer id or /vehicles/agency/<id>/... link -> the id."""
    return _customer(value, "vehicles", _DEALER_HELP)


def resolve_seller(value):
    """A product seller's id (digits)."""
    value = (value or "").strip()
    if CUSTOMER_ID_RE.match(value):
        return value
    raise ValueError(_SELLER_HELP)


def resolve_category(value):
    """Category handle (English or Hebrew) or /market/collections/<handle>
    link -> the handle as written; api.py finds it in the category tree."""
    value = (value or "").strip()
    parsed = _site_url(value)
    if parsed is not None:
        parts = _segments(parsed)
        if len(parts) >= 3 and parts[0] == "market" and parts[1] == "collections" and HANDLE_RE.match(parts[2]):
            return parts[2]
        raise ValueError(_CATEGORY_HELP)
    if HANDLE_RE.match(value):
        return value
    raise ValueError(_CATEGORY_HELP)


def resolve_location(value):
    """A place name, or a yad2 real estate search link.

    A link -> {"region": id, "area": id|None, "city": id|None,
    "neighborhood": id|None} (the place its path and query name; the link's
    filters are not read). Anything else -> {"text": the name}, which
    api.py looks up in the site's own place lists."""
    value = (value or "").strip()
    if not value:
        raise ValueError("Give a place: a city, an area or a region, or a yad2 search link.")
    parsed = _site_url(value)
    if parsed is None:
        if len(value) > 100:
            raise ValueError("Longer than maximum length 100.")
        return {"text": value}
    parts = _segments(parsed)
    region = None
    if len(parts) >= 3 and parts[0] == "realestate" and parts[1] in DEAL_TYPES:
        region = _REGION_BY_SLUG.get("/".join(parts[2:]).replace("partnership/", "")) or _REGION_BY_SLUG.get(parts[2])
    if not region:
        raise ValueError("A yad2 search link must name a region "
                         "(https://www.yad2.co.il/realestate/forsale/tel-aviv-area?area=1&city=5000).")
    query = parse_qs(parsed.query)

    def one(name, pattern):
        raw = (query.get(name) or [""])[0].strip()
        if not raw:
            return None
        if not pattern.match(raw):
            raise ValueError(f"The link's {name} is not a yad2 id.")
        return raw

    digits = re.compile(r"^[0-9]{1,6}$")
    return {"region": region, "area": one("area", digits), "city": one("city", CITY_ID_RE),
            "neighborhood": one("neighborhood", digits)}
