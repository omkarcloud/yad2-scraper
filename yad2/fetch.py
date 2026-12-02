"""yad2 transport: plain curl_cffi with chrome TLS on the JSON API the
site's own pages call (https://gw.yad2.co.il). No browser, no login, no
cookie and no token. One session per request thread on the exit
config.YAD2_EXIT names (the server's own IP in production); a retryable
failure drops the session, so the retry rides a fresh connection. An ad's
contact (the "show phone" call) has its own session per thread, on
config.YAD2_CONTACT_EXIT: the site refuses the pod's own IP after a few
dozen contacts, so those ride fresh Israeli datacenter exits.

Every call is a GET with the headers the site's pages send to that host
(API_HEADERS). The calls, each one service of the API (2026-12-02):

  real estate
    realestate-feed/<forsale|rent|commercial>/feed-mix?region=…&page=…
                  one result page: 40 ads in `yad2` (private and agency
                  ads interleaved) plus promoted blocks, and the total.
                  `region` is required (the site has no country-wide
                  search); an unknown param answers 400 "x is not allowed".
    realestate-item/<token>          one ad in full. Unknown: 404.
    realestate-item/?token=a,b,c     up to 100 ads in one call; unknown
                  tokens are left out.
    realestate-item/customer/<token> the ad's contact: name and phone.
    realestate-agency/agency/<id>/<deal>?page=…
                  an agency's profile, brokers and ads, 5 a page.
    latest-deals-completed/?city=…   recorded sale prices.
  places
    address-master/cities, /areas, /hoods?city_id=…
                  the site's place lists, Hebrew and English names.
    address-autocomplete/realestate/v2?text=…
                  place suggestions for a Hebrew text.
  vehicles
    feed-search-vehicles/<type>/transform?page=…
                  one page as the site's own page lists it: 40 ads, the
                  dealers' (`commercial`) and the private ones side by
                  side, each newest first. Used for the newest-first
                  search.
    vehicles-feed/<type>?page=…&Order=…
                  one result page as ONE sorted list of 40 ads and the
                  total. Used for the price, km and year sorts: without
                  one it lists every paid dealer ad before the first
                  private ad.
                  Both ignore an unknown param, so schemas.py refuses
                  what a type does not have. Past the 100,000th ad they
                  answer HTTP 500.
    vehicles-item/<token>, vehicles-item/?token=a,b,c,
    vehicles-item/customer/<token>   as for real estate.
    vehicles-agency/<id>/<type>?page=…  a dealer's profile and ads.
    vehicles-<type>-catalog[/base]   makes, models and filter values.
  market (second-hand products)
    recommerce-feed/search?q=…       one result page. scrollSessionId is
                  the time the listing was opened: products published
                  after it are left out, so it is "now" on every call.
    recommerce-feed/search/<Hebrew handle>   a category's products.
    recommerce-feed/product?shopifyId=…      one product in full.
    recommerce-feed/recommerce-item/<id>/customer   the seller's phone.
    recommerce-feed/search/autocomplete, /menu-items, /product/seller/<id>

Failure taxonomy (scraper_errors, mapped to HTTP by route_glue):
  Yad2UpstreamError  transport failure / 5xx / unexpected body   retryable
  Yad2Blocked        401 / 403 / 429 / a page where JSON was expected  retryable
  Yad2BadRequest     the site rejected the parameters (400)       never retried
  Yad2NotFound       unknown ad / agency / category               never retried
"""
import threading
from datetime import datetime, timezone
from urllib.parse import quote

import config
import egress
from scraper_errors import BadRequest, Blocked, NotFound, UpstreamError
from scraper_utils import retry, sessions
from yad2.refs import SITE

IMPERSONATE = "chrome"
API_TIMEOUT = 25
API = "https://gw.yad2.co.il"

# What the site's pages send with every call to the API host (samples/calls/*.request.json).
API_HEADERS = {
    "accept": "application/json, text/plain, */*",
    "origin": SITE,
    "referer": SITE + "/",
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "same-site",
}

CITIES_LIMIT = 2000     # the whole list is 1,454 cities and comes in one call
PLACES_LIMIT = 1000     # areas (54) and one city's neighbourhoods (Tel Aviv: 73)


class Yad2UpstreamError(UpstreamError):
    """Transport failure, 5xx or an unexpected payload — retryable."""


class Yad2Blocked(Yad2UpstreamError, Blocked):
    """401 / 403 / 429, or a page where JSON was expected — retryable."""


class Yad2BadRequest(BadRequest):
    """The site rejected the parameters (HTTP 400) — never retried."""


class Yad2NotFound(NotFound):
    """No such ad, agency, dealer or category — never retried."""


# ---- sessions ------------------------------------------------------------------------

# One curl session per request thread (a curl handle must not be shared
# across threads). The calls are stateless: no cookie or token is carried.
_local = threading.local()


# The contact calls have sessions of their own, on their own exit.
_contact_local = threading.local()


def _local_of(contact):
    return _contact_local if contact else _local


def _exit_of(contact):
    return (config.YAD2_CONTACT_EXIT or config.YAD2_EXIT) if contact else config.YAD2_EXIT


def _session(contact=False):
    return sessions.thread_session(
        _local_of(contact), lambda: egress.exit_session(_exit_of(contact), impersonate=IMPERSONATE))


def _drop_session(contact=False):
    """Close the thread's session so the retry rides a fresh connection / exit."""
    sessions.drop(_local_of(contact))


def _retrying(fn, contact=False):
    """fn() under the shared retry policy: only Yad2UpstreamError (Blocked
    included) is retried; NotFound and BadRequest surface at once."""
    return retry.run(fn, config, Yad2UpstreamError, lambda e: _drop_session(contact))


# ---- one request ---------------------------------------------------------------------

def _message(resp):
    """What the API says about a refusal: `message`, or the text in `data`."""
    try:
        body = resp.json()
    except Exception:
        return ""
    if not isinstance(body, dict):
        return ""
    data = body.get("data")
    if isinstance(data, str) and data.strip():
        return data.strip()[:200]
    if isinstance(data, dict) and isinstance(data.get("message"), str):
        return data["message"].strip()[:200]
    return str(body.get("message") or "")[:200]


def _is_json(resp):
    return "json" in (resp.headers.get("content-type") or "")


def _classify(resp, label):
    """A 200 passes. A JSON 404 -> NotFound; 400 -> BadRequest with the
    site's message; 401 / 403 / 429 -> Blocked (the site's bot manager
    answers a small HTML 403); anything else, the HTML 404 of an unknown
    API path included -> upstream error."""
    status = resp.status_code
    if status == 200:
        return
    if status == 404 and _is_json(resp):
        raise Yad2NotFound(f"{label} not found")
    if status == 400 and _is_json(resp):
        raise Yad2BadRequest(_message(resp) or f"the site rejected {label}")
    if status in (401, 403, 429):
        raise Yad2Blocked(f"HTTP {status} for {label}")
    raise Yad2UpstreamError(f"HTTP {status} for {label}")


def _get(path, params, label, contact=False):
    """GET <API>/<path> -> the decoded JSON (a dict, or a list for the calls
    that answer one). `contact`: on the contact calls' session and exit."""
    def once():
        try:
            resp = _session(contact).get(f"{API}/{path}", params=params or None, headers=API_HEADERS,
                                         timeout=API_TIMEOUT)
        except Exception as e:
            raise Yad2UpstreamError(f"request failed for {label}: {type(e).__name__}: {e}")
        _classify(resp, label)
        try:
            return resp.json()
        except Exception:
            raise Yad2Blocked(f"non-JSON answer for {label}: {resp.text[:120]!r}")
    return _retrying(once, contact)


def _data(path, params, label, kind=dict, contact=False):
    """The `data` of a {"data": …, "message": "OK"} answer, of the kind expected."""
    payload = _get(path, params, label, contact)
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, kind):
        raise Yad2UpstreamError(f"unexpected payload for {label}: {str(payload)[:160]!r}")
    return data


def _clean(params):
    return {k: v for k, v in params.items() if v is not None}


# ---- real estate ---------------------------------------------------------------------

def fetch_property_feed(deal_type, params):
    """One result page of a deal type's search (params are the site's own)."""
    data = _data(f"realestate-feed/{deal_type}/feed-mix", _clean(params), f"{deal_type} search")
    if "pagination" not in data:
        raise Yad2UpstreamError(f"{deal_type} search answered no pagination: {str(data)[:120]!r}")
    return data


def fetch_property(token):
    """One real estate ad in full. Unknown token -> Yad2NotFound."""
    return _data(f"realestate-item/{token}", None, f"property {token}")


def fetch_properties(tokens):
    """Up to 100 real estate ads in one call -> the ads the site knows
    (unknown tokens are simply absent)."""
    return _data("realestate-item/", {"token": ",".join(tokens)}, f"properties {','.join(tokens)[:60]}", kind=list)


def fetch_property_contact(token):
    """The contact of a real estate ad: name, phone, brokers."""
    return _data(f"realestate-item/customer/{token}", None, f"contact of property {token}", contact=True)


def fetch_agency(agency_id, deal_type, page):
    """A real estate agency's profile, brokers and one page of its ads."""
    return _data(f"realestate-agency/agency/{agency_id}/{deal_type}", {"page": page}, f"agency {agency_id}")


def fetch_deals(params):
    """One page of recorded sale prices (params are the site's own)."""
    data = _data("latest-deals-completed/", _clean(params), "sold prices")
    if not isinstance(data.get("results"), list):
        raise Yad2UpstreamError(f"sold prices answered no results: {str(data)[:120]!r}")
    return data


# ---- places --------------------------------------------------------------------------

def _place_rows(path, params, label):
    data = _data(path, params, label)
    rows = data.get("data")
    if not isinstance(rows, list):
        raise Yad2UpstreamError(f"unexpected payload for {label}: {str(data)[:160]!r}")
    return rows


def fetch_cities():
    """Every city the site knows, with its area, top area and region."""
    return _place_rows("address-master/cities", {"limit": CITIES_LIMIT, "result_type": "extended"}, "cities")


def fetch_areas():
    """Every area, with its top area and region."""
    return _place_rows("address-master/areas", {"result_type": "extended", "limit": PLACES_LIMIT, "sort": "nts"},
                       "areas")


def fetch_neighborhoods(city_id):
    """The neighbourhoods of one city."""
    return _place_rows("address-master/hoods", {"result_type": "extended", "limit": PLACES_LIMIT, "city_id": city_id},
                       f"neighbourhoods of {city_id}")


def fetch_place_suggestions(text):
    """Place suggestions for a text (the site matches Hebrew only)."""
    payload = _get("address-autocomplete/realestate/v2", {"text": text}, f"places {text!r}")
    if not isinstance(payload, dict):
        raise Yad2UpstreamError(f"unexpected payload for places {text!r}: {str(payload)[:160]!r}")
    return payload


# ---- vehicles ------------------------------------------------------------------------

def fetch_vehicle_feed(feed, params):
    """One result page of a vehicle type (`feed` is the type's path)."""
    data = _data(f"vehicles-feed/{feed}", _clean(params), f"{feed} search")
    if not isinstance(data.get("ads"), list):
        raise Yad2UpstreamError(f"{feed} search answered no ads: {str(data)[:120]!r}")
    return data


def fetch_vehicle_listing(kind, params):
    """One page of a vehicle type as the site's own page lists it: dealer
    and private ads side by side, newest first within each (`kind` is the
    type's name)."""
    data = _data(f"feed-search-vehicles/{kind}/transform", _clean(params), f"{kind} listing")
    if "pagination" not in data:
        raise Yad2UpstreamError(f"{kind} listing answered no pagination: {str(data)[:120]!r}")
    return data


def fetch_vehicle(token):
    """One vehicle ad in full. Unknown token -> Yad2NotFound."""
    return _data(f"vehicles-item/{token}", None, f"vehicle {token}")


def fetch_vehicles(tokens):
    """Up to 100 vehicle ads in one call -> the ads the site knows."""
    return _data("vehicles-item/", {"token": ",".join(tokens)}, f"vehicles {','.join(tokens)[:60]}", kind=list)


def fetch_vehicle_contact(token):
    """The contact of a vehicle ad: name and phone."""
    return _data(f"vehicles-item/customer/{token}", None, f"contact of vehicle {token}", contact=True)


def fetch_dealer(dealer_id, kind, page):
    """A vehicle dealer's profile and one page of its ads of one type
    (`kind`: cars, motorcycles, scooters, trucks, watercraft or other)."""
    return _data(f"vehicles-agency/{dealer_id}/{kind}", {"page": page}, f"dealer {dealer_id}")


def fetch_vehicle_catalog(catalog, params=None, base=False):
    """A vehicle type's catalog: makes (with `manufacturer`: its models,
    with `model`: its sub-models), or with base=True its filter values."""
    path = f"vehicles-{catalog}-catalog" + ("/base" if base else "")
    return _data(path, _clean(params or {}), f"{catalog} catalog")


# ---- market --------------------------------------------------------------------------

def scroll_session():
    """The time a listing is opened, as the site's pages write it: products
    published after it are left out of the listing."""
    now = datetime.now(timezone.utc)
    return now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}Z"


def fetch_product_search(params, handle=None):
    """One page of products: a text search, or with `handle` (the
    category's Hebrew handle) a category's products."""
    path = "recommerce-feed/search" + (f"/{quote(handle, safe='')}" if handle else "")
    data = _data(path, {**_clean(params), "scrollSessionId": scroll_session()}, "product search")
    if not isinstance(data.get("items"), list):
        raise Yad2UpstreamError(f"product search answered no items: {str(data)[:120]!r}")
    return data


def fetch_product(product_id):
    """One product in full. Unknown id -> Yad2NotFound."""
    data = _data("recommerce-feed/product", {"shopifyId": product_id}, f"product {product_id}")
    product = data.get("data")
    if not isinstance(product, dict) or "id" not in product:
        raise Yad2UpstreamError(f"product {product_id} answered no product: {str(data)[:120]!r}")
    return product


def fetch_product_contact(product_id):
    """The seller's phone for a product."""
    return _data(f"recommerce-feed/recommerce-item/{product_id}/customer", None, f"contact of product {product_id}",
                 contact=True)


def fetch_product_suggestions(term):
    return _data("recommerce-feed/search/autocomplete", {"searchTerm": term}, f"suggestions {term!r}")


def fetch_categories():
    """The market's category tree (a list of top groups)."""
    payload = _get("recommerce-feed/menu-items", None, "categories")
    if not isinstance(payload, list):
        raise Yad2UpstreamError(f"unexpected payload for categories: {str(payload)[:160]!r}")
    return payload


def fetch_seller_products(seller_id, limit):
    """Products of one seller (the newest `limit`)."""
    return _data(f"recommerce-feed/product/seller/{seller_id}", {"itemsCount": limit}, f"seller {seller_id}", kind=list)
