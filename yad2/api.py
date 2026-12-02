"""The /yad2/* endpoint functions (route_glue's route_table calls them with
the schema's loaded kwargs).

Caching (cache.cached_call) sits here, on the shared lookups as well as
on the answers:

  yad2.places         the site's cities and areas (two calls, a week):
                      every `location` is looked up in them
  yad2.neighborhoods  one city's neighbourhoods, for `neighborhood`
  yad2.makes / yad2.models   the vehicle catalog, for `make` and `model`
  yad2.categories     the market's category tree: categories/list answers
                      it, and `category` finds its handle in it

products/search, products/details and sellers/products are cached by the
route's website-contacts wrapper (routes.py), under the key the route
would have used, so they are plain calls here.

A place: yad2 lists real estate by region (8 of them), area, city and
neighbourhood, and its search refuses a call without a region. `location`
is matched against the cities, areas and regions by their Hebrew and
English names; a Hebrew text that matches none is given to the site's own
place suggestions, which also know neighbourhoods.
"""
import re
import threading

import config
from cache import cached_call
from scraper_utils import memo
from yad2 import cache_config as ttl
from yad2 import parsers
from yad2 import refs
from yad2.fetch import (Yad2BadRequest, Yad2NotFound, Yad2UpstreamError, fetch_agency, fetch_areas, fetch_categories,
                        fetch_cities, fetch_dealer, fetch_deals, fetch_neighborhoods, fetch_place_suggestions,
                        fetch_product, fetch_product_contact, fetch_product_search, fetch_product_suggestions,
                        fetch_properties, fetch_property, fetch_property_contact, fetch_property_feed,
                        fetch_seller_products, fetch_vehicle, fetch_vehicle_catalog, fetch_vehicle_contact,
                        fetch_vehicle_feed, fetch_vehicle_listing, fetch_vehicles)

MEMO_SECONDS = 3600         # how long a pod keeps a lookup list in its own memory before asking the cache again
MAX_LOCATION_ROWS = 20      # rows locations/search answers
LOCAL_LOCATION_ROWS = 10    # of them, the cities / areas / regions that start with the text, before the site's own suggestions

_memo = {}
_memo_lock = threading.Lock()

_PROPERTY_SORT_NAMES = {v: k for k, v in refs.PROPERTY_SORTS.items()}
_VEHICLE_SORT_NAMES = {v: k for k, v in refs.VEHICLE_SORTS.items()}
_PRODUCT_SORT_NAMES = {v: k for k, v in refs.PRODUCT_SORTS.items()}
_DEAL_SORT_NAMES = {v: k for k, v in refs.DEAL_SORTS.items()}


def _memoized(key, build):
    return memo.expiring(_memo, _memo_lock, key, MEMO_SECONDS, build)


# ---- places ----------------------------------------------------------------------------

_WORD = re.compile(r"[^\w]+", re.UNICODE)


def norm(value):
    """A name for matching: lower case, punctuation as spaces ('Tel Aviv-Yafo' -> 'tel aviv yafo')."""
    return " ".join(_WORD.sub(" ", str(value or "").replace("_", " ")).casefold().split())


def _fetch_places():
    return {"cities": [parsers.parse_city(r) for r in fetch_cities()],
            "areas": [parsers.parse_area(r) for r in fetch_areas()]}


def _places():
    """The site's cities and areas, plus the regions and top areas they name."""
    def build():
        raw = cached_call("yad2.places", {}, _fetch_places, ttl.PLACES_CACHE)
        regions = [{"type": "region", "id": rid, "name": names[2], "name_en": names[1], "slug": names[0]}
                   for rid, names in refs.REGIONS.items()]
        top_areas = {}
        for area in raw["areas"]:
            top = area.get("top_area") or {}
            if top.get("id") is not None:
                top_areas.setdefault(top["id"], {"type": "top_area", **top, "region": area.get("region")})
        return {"cities": raw["cities"], "areas": raw["areas"], "regions": regions,
                "top_areas": list(top_areas.values()),
                "city_by_id": {c["id"]: c for c in raw["cities"]},
                "area_by_id": {a["id"]: a for a in raw["areas"]}}
    return _memoized("places", build)


def _names(place):
    names = [norm(place.get("name")), norm(place.get("name_en"))]
    if place.get("slug"):
        names.append(norm(place["slug"]))
    return [n for n in names if n]


def _match(places, text, limit=1):
    """The places whose Hebrew or English name is `text`, else starts with
    it, else contains it; within a rank the more searched place first."""
    wanted = norm(text)
    if not wanted:
        return []
    ranked = []
    for place in places:
        best = None
        for name in _names(place):
            rank = 0 if name == wanted else 1 if name.startswith(wanted) else 2 if wanted in name else None
            if rank is not None and (best is None or rank < best):
                best = rank
        if best is not None:
            ranked.append((best, -(place.get("popularity") or 0), place))
    ranked.sort(key=lambda r: r[:2])
    return [(rank, place) for rank, _, place in ranked[:limit]]


# Which list wins a name, best first: (kind, rank) with rank 0 = the name
# itself, 1 = starts with it, 2 = contains it. A city that starts with the
# text beats an area named exactly so ("Tel Aviv" is the city Tel Aviv-Yafo,
# not the area "tel aviv"), and a region's own name beats both ("south").
_NAME_ORDER = (("city", 0), ("region", 0), ("city", 1), ("area", 0), ("top_area", 0), ("area", 1), ("region", 1),
               ("top_area", 1))
_LOOSE_ORDER = (("city", 2), ("area", 2), ("region", 2), ("top_area", 2))
_LISTS = {"city": "cities", "area": "areas", "region": "regions", "top_area": "top_areas"}


def _first(text, kinds, order):
    """The place of one of `kinds` that `order` ranks first for the text, or None."""
    places = _places()
    found = {kind: _match(places[_LISTS[kind]], text) for kind in kinds if kind in _LISTS}
    for kind, rank in order:
        matches = found.get(kind)
        if matches and matches[0][0] == rank:
            return matches[0][1]
    return None


def _region_of(place):
    return (place.get("region") or {}).get("id")


def _place_from_suggestion(row, places):
    """A row of the site's place suggestions as a place of ours."""
    city = places["city_by_id"].get(row.get("city_id")) or {}
    if row["type"] == "city" and city:
        return city
    if row["type"] == "area" and places["area_by_id"].get(row.get("id")):
        return places["area_by_id"][row["id"]]
    if row["type"] == "neighborhood":
        return {"type": "neighborhood", "id": row["id"], "name": row["name"], "name_en": None,
                "city": {"id": city.get("id") or row.get("city_id"), "name": city.get("name"), "name_en": city.get("name_en")},
                "area": city.get("area") or {"id": row.get("area_id"), "name": None, "name_en": None},
                "region": row.get("region") or city.get("region")}
    return None


def _resolve_place(location, kinds, what):
    """A `location` value -> a place of one of `kinds` ("region", "area",
    "top_area", "city", "neighborhood"). NotFound when nothing matches."""
    places = _places()
    if "text" not in location:
        city = places["city_by_id"].get(location.get("city")) if location.get("city") else None
        if location.get("neighborhood"):
            place = {"type": "neighborhood", "id": int(location["neighborhood"]), "name": None, "name_en": None,
                     "city": {"id": location.get("city"), "name": (city or {}).get("name"), "name_en": (city or {}).get("name_en")},
                     "area": (city or {}).get("area"), "region": {"id": location["region"]}}
        elif location.get("city"):
            place = city or {"type": "city", "id": location["city"], "name": None, "name_en": None,
                             "area": {"id": int(location["area"])} if location.get("area") else None}
            place = {**place, "region": {"id": location["region"]}}
        elif location.get("area"):
            place = {**(places["area_by_id"].get(int(location["area"]))
                        or {"type": "area", "id": int(location["area"]), "name": None, "name_en": None}),
                     "region": {"id": location["region"]}}
        else:
            known = refs.REGIONS[location["region"]]
            place = {"type": "region", "id": location["region"], "name": known[2], "name_en": known[1]}
    else:
        text = location["text"]
        place = _first(text, kinds, _NAME_ORDER)
        if place is None and not text.isascii():
            # the site's own suggestions know neighbourhoods and match Hebrew only
            rows = parsers.parse_place_suggestions(fetch_place_suggestions(text))
            for kind in ("city", "neighborhood", "area"):
                for row in rows:
                    if place is None and row["type"] == kind and kind in kinds:
                        place = _place_from_suggestion(row, places)
        if place is None:
            place = _first(text, kinds, _LOOSE_ORDER)
        if place is None:
            raise Yad2NotFound(f"location '{text}' not found: give {what} "
                               "(see /yad2/locations/search for the names yad2 knows)")
    if place["type"] not in kinds:
        raise ValueError(f"location: a {place['type'].replace('_', ' ')} cannot be searched here; give {what}.")
    return place


def _fetch_neighborhoods(city):
    return [parsers.parse_neighborhood(r) for r in fetch_neighborhoods(city)]


def _neighborhood(city_id, name):
    """A neighbourhood of a city by its Hebrew or English name."""
    hoods = cached_call("yad2.neighborhoods", {"city": city_id}, _fetch_neighborhoods, ttl.PLACES_CACHE)
    found = _match(hoods, name)
    if not found:
        raise Yad2NotFound(f"neighborhood '{name}' not found in that city")
    return found[0][1]


def _place_ids(place):
    """The ids the searches take for a place: region, top area, area, city, neighbourhood."""
    kind = place["type"]
    ids = {"region": _region_of(place) if kind != "region" else place["id"], "top_area": None, "area": None,
           "city": None, "neighborhood": None}
    if kind == "top_area":
        ids["top_area"] = place["id"]
    elif kind == "area":
        ids["area"] = place["id"]
        ids["top_area"] = (place.get("top_area") or {}).get("id")
    elif kind == "city":
        ids["city"] = place["id"]
        ids["area"] = (place.get("area") or {}).get("id")
        ids["top_area"] = (place.get("top_area") or {}).get("id")
    elif kind == "neighborhood":
        ids["neighborhood"] = place["id"]
        ids["city"] = (place.get("city") or {}).get("id")
        ids["area"] = (place.get("area") or {}).get("id")
    return ids


def _place_view(place, deal_type="forsale"):
    """A resolved place as an answer shows it."""
    ids = _place_ids(place)
    region = refs.REGIONS.get(ids["region"])
    city = place.get("city") if place["type"] == "neighborhood" else place if place["type"] == "city" else None
    return {
        "type": place["type"],
        "id": place.get("id"),
        "name": place.get("name"),
        "name_en": place.get("name_en"),
        "city": {"id": city.get("id"), "name": city.get("name"), "name_en": city.get("name_en")} if city and place["type"] != "city" else None,
        "region": {"id": ids["region"], "name": region[2], "name_en": region[1]} if region else None,
        "link": refs.search_link(deal_type, ids["region"], ids["area"] if place["type"] == "area" else None,
                                 ids["city"], ids["neighborhood"]),
    }


# ---- real estate -----------------------------------------------------------------------

def _range_params(data, pairs):
    return {site: data.get(ours) for ours, site in pairs}


def _properties_search(**data):
    deal = data["deal_type"]
    place = _resolve_place(data["location"], ("region", "area", "city", "neighborhood"),
                           "a city, an area or a region")
    if data.get("neighborhood"):
        if place["type"] != "city":
            raise ValueError("neighborhood: needs a city in `location`.")
        hood = _neighborhood(place["id"], data["neighborhood"])
        place = {**hood, "region": place.get("region") or hood.get("region")}
    ids = _place_ids(place)
    if not ids["region"]:
        raise Yad2NotFound("location: yad2 lists no region for that place")
    types = refs.COMMERCIAL_TYPES if deal == "commercial" else refs.RESIDENTIAL_TYPES
    params = {
        "region": ids["region"],
        "area": ids["area"] if place["type"] == "area" else None,
        "city": ids["city"],
        "neighborhood": ids["neighborhood"],
        "page": data["page"] if data["page"] > 1 else None,
        "sort": refs.PROPERTY_SORTS[data["sort"]],
        "property": ",".join(str(types[t]) for t in data["property_type"]) if data.get("property_type") else None,
        "propertyCondition": ",".join(str(refs.CONDITIONS[c]) for c in data["condition"]) if data.get("condition") else None,
        "text": data.get("query"),
        "dealType": data.get("commercial_deal"),
        **_range_params(data, (("min_price", "minPrice"), ("max_price", "maxPrice"), ("min_rooms", "minRooms"),
                               ("max_rooms", "maxRooms"), ("min_size", "minSquaremeter"),
                               ("max_size", "maxSquaremeter"), ("min_floor", "minFloor"), ("max_floor", "maxFloor"))),
    }
    for name, site in refs.PROPERTY_FLAGS[deal].items():
        if data.get(name):
            params[site] = 1
    for key in ("minRooms", "maxRooms"):
        if isinstance(params.get(key), float) and params[key].is_integer():
            params[key] = int(params[key])
    listing = parsers.parse_property_feed(fetch_property_feed(deal, params), deal, data["page"])
    return {"location": _place_view(place, deal), "deal_type": deal, "sort": data["sort"], **listing}


def properties_search(**data):
    return cached_call("yad2.properties_search", data, _properties_search, ttl.SEARCH_CACHE)


def _contact(fetch, ident):
    """An ad's contact, when contacts are on. It only adds to the ad: when
    the call fails, the ad is answered without its phone."""
    if not config.YAD2_CONTACTS:
        return None
    try:
        return fetch(ident)
    except (Yad2UpstreamError, Yad2NotFound, Yad2BadRequest) as e:
        print(f"yad2: contact of {ident} skipped: {type(e).__name__}: {e}")
        return None


def _property_details(property):
    raw = fetch_property(property)
    return parsers.parse_property(raw, _contact(fetch_property_contact, property))


def properties_details(**data):
    return cached_call("yad2.property", data, _property_details, ttl.DETAILS_CACHE)


def _properties_batch(properties):
    batch = parsers.parse_properties(fetch_properties(properties), properties)
    return {"requested_count": len(properties), "found_count": len(batch["properties"]),
            "not_found": batch["not_found"], "properties": batch["properties"]}


def properties_batch(**data):
    return cached_call("yad2.properties_batch", data, _properties_batch, ttl.BATCH_CACHE)


def _agencies_properties(agency, deal_type, page):
    try:
        raw = fetch_agency(agency, deal_type, page)
    except Yad2NotFound:
        raise Yad2NotFound(f"agency {agency} not found")
    return parsers.parse_agency(raw, agency, deal_type, page)


def agencies_properties(**data):
    return cached_call("yad2.agency", data, _agencies_properties, ttl.AGENCY_CACHE)


def _deals_search(**data):
    place = None
    where = {}
    if data.get("location"):
        place = _resolve_place(data["location"], ("city", "area", "top_area"), "a city or an area")
        ids = _place_ids(place)
        where = {"city": ids["city"]} if place["type"] == "city" else \
            {"area": ids["area"]} if place["type"] == "area" else {"topArea": ids["top_area"]}
    params = {
        "limit": data["limit"], "page": data["page"], "sortBy": data["sort_by"], "order": data["order"], **where,
        "minRooms": data.get("min_rooms"), "maxRooms": data.get("max_rooms"),
        "minSaleYear": data.get("min_year"), "maxSaleYear": data.get("max_year"),
    }
    listing = parsers.parse_deals(fetch_deals(params), data["page"], data["limit"])
    return {"location": _place_view(place) if place else None,
            "sort_by": _DEAL_SORT_NAMES.get(data["sort_by"], data["sort_by"]), "order": data["order"], **listing}


def deals_search(**data):
    return cached_call("yad2.deals", data, _deals_search, ttl.DEALS_CACHE)


def _locations_search(query):
    places = _places()
    rows, seen = [], set()

    def add(place):
        key = (place["type"], place.get("id"))
        if key in seen or len(rows) >= MAX_LOCATION_ROWS:
            return
        seen.add(key)
        view = _place_view(place)
        rows.append({**view, "latitude": place.get("latitude"), "longitude": place.get("longitude")})

    found = []
    for kind in ("cities", "areas", "regions"):
        found += _match(places[kind], query, limit=MAX_LOCATION_ROWS)
    # the order `location` resolves names in (_NAME_ORDER): the first row is
    # the place a search with location=<query> lists ("tel aviv": the city
    # Tel Aviv-Yafo before the area named exactly so)
    order = {(kind, rank): i for i, (kind, rank) in enumerate(_NAME_ORDER + _LOOSE_ORDER)}
    found.sort(key=lambda r: (order.get((r[1]["type"], r[0]), len(order)), -(r[1].get("popularity") or 0)))
    for rank, place in found:
        if rank < 2 and len(rows) < LOCAL_LOCATION_ROWS:
            add(place)
    if not query.isascii():
        for row in parsers.parse_place_suggestions(fetch_place_suggestions(query)):
            place = _place_from_suggestion(row, places) if row["type"] in ("city", "area", "neighborhood") else None
            if place:
                add(place)
    for _, place in found:
        add(place)
    return {"query": query, "count": len(rows), "locations": rows}


def locations_search(**data):
    return cached_call("yad2.locations", data, _locations_search, ttl.PLACES_CACHE)


# ---- vehicles --------------------------------------------------------------------------

def _span(low, high):
    """The site's range value: 'low-high', -1 for an open side; None when both are open."""
    if low is None and high is None:
        return None
    return f"{-1 if low is None else low}-{-1 if high is None else high}"


def _fetch_makes(type):
    catalog = refs.VEHICLE_TYPES[type][1]
    data = fetch_vehicle_catalog(catalog, base=(type != "cars"))
    return {"makes": parsers.parse_makes(data), "years": parsers.parse_range(data.get("year"))}


def _makes(vehicle_type):
    return cached_call("yad2.makes", {"type": vehicle_type}, _fetch_makes, ttl.CATALOG_CACHE)


def _by_name_or_id(rows, value, noun, hint):
    """A catalog row by its id (digits) or its Hebrew / English name. A
    name can be digits too (Peugeot's 5008, Fiat's 500): digits that are no
    row's id are looked up as a name, and only the whole name counts ("50"
    is not the 5008)."""
    value = str(value).strip()
    if value.isdigit():
        for row in rows:
            if row["id"] == int(value):
                return row
    found = _match(rows, value)
    if found and found[0][0] < (1 if value.isdigit() else 2):
        return found[0][1]
    raise Yad2NotFound(f"{noun} '{value}' not found{hint}")


def _make(vehicle_type, value):
    return _by_name_or_id(_makes(vehicle_type)["makes"], value, "make", " (see /yad2/makes/list)")


def _fetch_models(make):
    return parsers.parse_models(fetch_vehicle_catalog("cars", {"manufacturer": make}))


def _models(make_id):
    return cached_call("yad2.models", {"make": make_id}, _fetch_models, ttl.CATALOG_CACHE)


def _model(make, value):
    return _by_name_or_id(_models(make["id"]), value, "model", f" for {make['name_en'] or make['name']} "
                                                              "(see /yad2/models/list)")


def _vehicles_search(**data):
    kind = data["type"]
    feed = refs.VEHICLE_TYPES[kind][0]
    make = _make(kind, data["make"]) if data.get("make") else None
    model = _model(make, data["model"]) if data.get("model") else None
    place = None
    where = {}
    if data.get("location"):
        place = _resolve_place(data["location"], ("city", "area", "top_area"), "a city or an area")
        ids = _place_ids(place)
        where = {"topArea": ids["top_area"]} if place["type"] == "top_area" else {"area": ids["area"]}
        if place["type"] == "city" and not ids["area"]:
            raise Yad2NotFound("location: yad2 lists no area for that city")
    newest = data["sort"] == refs.VEHICLE_SORTS["newest"]
    params = {
        "page": data["page"] if data["page"] > 1 else None,
        "Order": None if newest else data["sort"],
        "manufacturer": make["id"] if make else None,
        "model": model["id"] if model else None,
        "year": _span(data.get("min_year"), data.get("max_year")),
        "price": _span(data.get("min_price"), data.get("max_price")),
        "km": _span(data.get("min_km"), data.get("max_km")),
        "hand": f"0-{data['max_hand']}" if data.get("max_hand") else None,
        **where,
        "gearBox": data.get("gearbox"), "engineType": data.get("engine_type"), "group_color": data.get("color"),
        "carFamilyType": data.get("body_type"),
        "seats": (f"{data['seats']}-{data['seats']}" if newest else data["seats"]) if data.get("seats") else None,
        "info": data.get("query"),
        "imgOnly": 1 if data.get("with_photos") else None,
        "priceOnly": 1 if data.get("with_price") else None,
        "isPriceDropped": 1 if data.get("price_dropped") else None,
    }
    if newest:
        # the site's own page list: dealer and private ads side by side
        listing = parsers.parse_vehicle_listing(fetch_vehicle_listing(kind, params), kind, data["page"])
    else:
        # one list in the order asked for
        listing = parsers.parse_vehicle_feed(fetch_vehicle_feed(feed, params), kind, data["page"])
    view = _place_view(place) if place else None
    if view:
        view.pop("link", None)
    return {"type": kind, "sort": _VEHICLE_SORT_NAMES.get(data["sort"], data["sort"]), "make": make, "model": model,
            "location": view, **listing}


def vehicles_search(**data):
    return cached_call("yad2.vehicles_search", data, _vehicles_search, ttl.SEARCH_CACHE)


def _vehicle_details(vehicle):
    raw = fetch_vehicle(vehicle)
    return parsers.parse_vehicle(raw, _contact(fetch_vehicle_contact, vehicle))


def vehicles_details(**data):
    return cached_call("yad2.vehicle", data, _vehicle_details, ttl.DETAILS_CACHE)


def _vehicles_batch(vehicles):
    batch = parsers.parse_vehicles(fetch_vehicles(vehicles), vehicles)
    return {"requested_count": len(vehicles), "found_count": len(batch["vehicles"]),
            "not_found": batch["not_found"], "vehicles": batch["vehicles"]}


def vehicles_batch(**data):
    return cached_call("yad2.vehicles_batch", data, _vehicles_batch, ttl.BATCH_CACHE)


def _dealers_vehicles(dealer, type, page):
    raw = fetch_dealer(dealer, refs.VEHICLE_TYPES[type][1], page)      # a dealer page names the type as the catalog does ("other")
    if not parsers.is_dealer(raw):
        raise Yad2NotFound(f"dealer {dealer} not found")
    return parsers.parse_dealer(raw, dealer, type, page)


def dealers_vehicles(**data):
    return cached_call("yad2.dealer", data, _dealers_vehicles, ttl.AGENCY_CACHE)


def makes_list(**data):
    catalog = _makes(data["type"])
    return {"type": data["type"], "count": len(catalog["makes"]), "years": catalog["years"], "makes": catalog["makes"]}


def _fetch_sub_models(make, model):
    return parsers.parse_sub_models(fetch_vehicle_catalog("cars", {"manufacturer": make, "model": model}))


def models_list(**data):
    make = _make("cars", data["make"])
    models = _models(make["id"])
    if not data.get("model"):
        return {"make": make, "model": None, "count": len(models), "models": models, "sub_models": []}
    model = _model(make, data["model"])
    subs = cached_call("yad2.sub_models", {"make": make["id"], "model": model["id"]}, _fetch_sub_models,
                       ttl.CATALOG_CACHE)
    return {"make": make, "model": model, "count": len(subs), "models": [model], "sub_models": subs}


# ---- market ----------------------------------------------------------------------------

def _fetch_category_tree():
    return parsers.parse_categories(fetch_categories())


def _category_tree():
    return _memoized("categories", lambda: cached_call("yad2.categories", {}, _fetch_category_tree,
                                                       ttl.CATEGORIES_CACHE))


def _category(handle):
    """A category of the tree by its English or Hebrew handle -> (Hebrew handle, node)."""
    index = _memoized("category_handles", lambda: parsers.category_handles(_category_tree()))
    found = index.get(handle.casefold())
    if not found:
        raise Yad2NotFound(f"category '{handle}' not found (see /yad2/categories/list)")
    return found


def _products_search(**data):
    category = None
    handle = None
    if data.get("category"):
        handle, node = _category(data["category"])
        category = {"category": node["category"], "name": node["name"], "link": node["link"]}
    place = None
    where = {}
    if data.get("location"):
        place = _resolve_place(data["location"], ("city", "area"), "a city or an area")
        ids = _place_ids(place)
        where = {"cities": ids["city"]} if place["type"] == "city" else {"areas": ids["area"]}
    params = {
        "q": data.get("query"),
        "pageNumber": data["page"],
        "itemsPerPage": data["limit"],
        "sortOption": data["sort"] if data["sort"] != "relevance" else None,
        "minPrice": data.get("min_price"), "maxPrice": data.get("max_price"),
        "conditions": data.get("condition"),
        **where,
        "isSMB": "true" if data.get("business_only") else None,
    }
    listing = parsers.parse_product_search(fetch_product_search(params, handle), data["page"], data["limit"])
    view = _place_view(place) if place else None
    if view:
        view.pop("link", None)
    return {"query": data.get("query"), "category": category,
            "sort": _PRODUCT_SORT_NAMES.get(data["sort"], data["sort"]), "location": view, **listing}


def products_search(**data):
    """One page of products. Not cached here: the route's website-contacts
    wrapper caches this answer (routes.py)."""
    return _products_search(**data)


def products_details(product):
    """One product with its seller's phone. Not cached here: the route's
    website-contacts wrapper caches this answer (routes.py)."""
    raw = fetch_product(product)
    return parsers.parse_product(raw, _contact(fetch_product_contact, product))


def _products_suggestions(query):
    return {"query": query, **parsers.parse_product_suggestions(fetch_product_suggestions(query))}


def products_suggestions(**data):
    return cached_call("yad2.suggestions", data, _products_suggestions, ttl.SUGGESTIONS_CACHE)


def categories_list(**data):
    tree = _category_tree()

    def count(nodes):
        return sum(1 + count(n["subcategories"]) for n in nodes)
    return {"count": count(tree), "categories": tree}


def _sellers_products(seller, limit):
    rows = fetch_seller_products(seller, limit)
    if not rows:
        raise Yad2NotFound(f"seller {seller} has no products on yad2")
    products = [parsers.parse_seller_product(r) for r in rows if isinstance(r, dict)]
    return {"seller_id": int(seller), "count": len(products), "products": products}


def sellers_products(**data):
    """A seller's products. Not cached here: the route's website-contacts
    wrapper caches this answer (routes.py)."""
    return _sellers_products(**data)
