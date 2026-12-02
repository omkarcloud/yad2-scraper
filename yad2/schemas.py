"""Marshmallow request schemas for every /yad2/* route.

ONE param per input (never a sibling `url` / `id` pair):

    property / vehicle / product   the ad's id OR its yad2.co.il link
    properties / vehicles          up to 100 of those, comma-separated
    agency / dealer                the id OR a yad2.co.il agency link
    seller                         a product seller's id
    category                       a market category handle OR a category link
    location                       a place name in Hebrew or English (a city,
                                   an area, a region; in Hebrew also a
                                   neighbourhood) OR a yad2 search link
    make                           a name (Toyota, טויוטה) OR the site's id
    model                          a Hebrew name (קורולה) OR the site's id: the
                                   site's catalog names models in Hebrew only

A filter a search does not have is refused here: the site answers an
unknown real estate param with a 400 of its own, and silently ignores an
unknown vehicle param, which would hand back the unfiltered list.
"""
from datetime import date

from marshmallow import ValidationError, fields, validates_schema

from schema_fields import (BaseSchema, ChoiceField, CommaListField, LimitField, NonNegativeNumber, PageField,
                           PositiveInt, QueryField, RefField, StrippedString, TrueOnlyFlag)
from scraper_utils.schema import max_length as _max_length
from yad2 import refs

MAX_PROPERTY_PAGE = 2000        # 40 ads a page; the largest region lists about 440 pages (2026-12-02)
MAX_VEHICLE_PAGE = 2500         # 40 ads a page; all cars are 1,711 pages. The site pages a list to its 100,000th ad: page 2,999 answered HTTP 500 (2026-12-02)
MAX_PRODUCT_PAGE = 5000
MAX_AGENCY_PAGE = 2000          # 5 ads a page
MAX_DEALS_LIMIT = 1000          # the largest page the sold-prices call was asked for (2026-12-02)
MAX_SELLER_PRODUCTS = 100
FIRST_DEAL_YEAR = 2015          # the site's own range of sale years starts here
MAX_DEAL_ROOMS = 17             # the site's own cap: "minRooms must be less than or equal to 17"
MAX_PRICE = 10 ** 10


class PropertyRefField(RefField):
    resolver = staticmethod(refs.resolve_property)


class PropertiesRefField(RefField):
    """'35jr2mdw, mzsc5rjb, <link>' -> the tokens, in order, repeats dropped."""
    resolver = staticmethod(refs.resolve_properties)


class VehicleRefField(RefField):
    resolver = staticmethod(refs.resolve_vehicle)


class VehiclesRefField(RefField):
    resolver = staticmethod(refs.resolve_vehicles)


class ProductRefField(RefField):
    resolver = staticmethod(refs.resolve_product)


class AgencyRefField(RefField):
    resolver = staticmethod(refs.resolve_agency)


class DealerRefField(RefField):
    resolver = staticmethod(refs.resolve_dealer)


class SellerRefField(RefField):
    resolver = staticmethod(refs.resolve_seller)


class CategoryRefField(RefField):
    resolver = staticmethod(refs.resolve_category)


class LocationRefField(RefField):
    """A place name -> {"text"}; a yad2 search link -> {"region", "area", "city", "neighborhood"}."""
    resolver = staticmethod(refs.resolve_location)


class DefaultedChoice(ChoiceField):
    """A choice whose empty value means its default, as a missing one does
    (StrippedString hands back None for `?sort=`)."""

    def _deserialize(self, value, attr, data, **kwargs):
        value = super()._deserialize(value, attr, data, **kwargs)
        return self.load_default if value is None else value


class Whole(fields.Integer):
    """An optional whole number that may be zero or negative (a floor: -1 is a basement)."""

    def __init__(self, **kwargs):
        kwargs.setdefault("load_default", None)
        super().__init__(strict=False, **kwargs)


def _flag(text):
    return TrueOnlyFlag(metadata={"description": f"true: only {text}"})


def _name(text, length=80):
    return StrippedString(load_default=None, validate=_max_length(length), metadata={"description": text})


def _amount(text):
    return PositiveInt(max_value=MAX_PRICE, metadata={"description": text})


def _ordered(data, low, high, label):
    if data.get(low) is not None and data.get(high) is not None and data[low] > data[high]:
        raise ValidationError(f"{low} must not be larger than {high}.", low)


# ---- real estate ---------------------------------------------------------------------

_LOCATION_TEXT = ("a city, area or region in Hebrew or English (Tel Aviv, חיפה, Sharon), in Hebrew also a "
                  "neighbourhood (פלורנטין), or a yad2.co.il real estate search link")


class PropertiesSearchSchema(BaseSchema):
    location = LocationRefField(metadata={"description": _LOCATION_TEXT + ". yad2 has no country-wide search"})
    neighborhood = _name("a neighbourhood of the city, in Hebrew or English (Florentin); needs a city in `location`")
    deal_type = DefaultedChoice(list(refs.DEAL_TYPES), load_default="forsale",
                                metadata={"description": "forsale (default), rent or commercial"})
    commercial_deal = ChoiceField(dict(refs.COMMERCIAL_DEALS),
                                  metadata={"description": "with deal_type=commercial: sale or rent (default: both)"})
    page = PageField(max_page=MAX_PROPERTY_PAGE, metadata={"description": "page number, from 1 (40 properties a page)"})
    sort = DefaultedChoice(list(refs.PROPERTY_SORTS), load_default="newest",
                           metadata={"description": "newest (default), price_asc or price_desc"})
    property_type = CommaListField(
        allowed=sorted({*refs.RESIDENTIAL_TYPES, *refs.COMMERCIAL_TYPES}), upper=False, max_items=20,
        metadata={"description": "one or more, comma-separated. For sale and rent: " + ", ".join(refs.RESIDENTIAL_TYPES)
                                 + " (the last two on rent only). Commercial: " + ", ".join(refs.COMMERCIAL_TYPES)})
    condition = CommaListField(allowed=list(refs.CONDITIONS), upper=False, max_items=5,
                               metadata={"description": "one or more of " + ", ".join(refs.CONDITIONS)
                                                        + " (for sale and rent)"})
    min_price = _amount("lowest price in shekels (rent: per month)")
    max_price = _amount("highest price in shekels (rent: per month)")
    min_rooms = NonNegativeNumber(metadata={"description": "fewest rooms (halves allowed: 3.5)"})
    max_rooms = NonNegativeNumber(metadata={"description": "most rooms"})
    min_size = _amount("smallest size in square metres")
    max_size = _amount("largest size in square metres")
    min_floor = Whole(metadata={"description": "lowest floor (0 = ground, -1 = basement)"})
    max_floor = Whole(metadata={"description": "highest floor"})
    query = _name("free text the ad must contain (נוף לים)", 100)
    has_parking = _flag("with parking")
    has_elevator = _flag("with an elevator")
    has_balcony = _flag("with a balcony")
    has_air_conditioning = _flag("with air conditioning")
    with_photos = _flag("ads with photos")
    with_price = _flag("ads that state a price")
    price_dropped = _flag("ads whose price was lowered")
    new_from_contractor = _flag("new properties sold by the contractor")
    has_safe_room = _flag("with a safe room (ממ\"ד); for sale and rent")
    has_bars = _flag("with window bars; for sale and rent")
    has_storage = _flag("with a storage room; for sale and rent")
    is_accessible = _flag("wheelchair accessible; for sale and rent")
    is_renovated = _flag("renovated; for sale and rent")
    is_furnished = _flag("furnished; for sale and rent")
    is_exclusive = _flag("an agency's exclusive listings; for sale and rent")
    has_floor_shelter = _flag("with a shelter on the floor; for sale and rent")
    has_building_shelter = _flag("with a shelter in the building; for sale and rent")
    agencies_only = _flag("ads placed by agencies; for sale and rent")
    pets_allowed = _flag("where pets are allowed; rent")
    for_roommates = _flag("suitable for roommates; rent")
    has_high_ceiling = _flag("with a high ceiling; commercial")
    has_kitchenette = _flag("with a kitchenette; commercial")
    has_alarm = _flag("with an alarm; commercial")
    has_meeting_room = _flag("with a meeting room; commercial")
    has_cameras = _flag("with security cameras; commercial")
    has_communication_room = _flag("with a communication room; commercial")
    has_loading_ramp = _flag("with a loading ramp; commercial")
    has_cooling_room = _flag("with a cooling room; commercial")

    @validates_schema
    def _fits_the_deal_type(self, data, **kwargs):
        deal = data.get("deal_type") or "forsale"
        allowed = refs.PROPERTY_FLAGS[deal]
        for name in refs.ALL_PROPERTY_FLAGS:
            if data.get(name) and name not in allowed:
                where = ", ".join(d for d in refs.DEAL_TYPES if name in refs.PROPERTY_FLAGS[d])
                raise ValidationError(f"Not a filter of deal_type={deal} (it is one of: {where}).", name)
        types = refs.COMMERCIAL_TYPES if deal == "commercial" else refs.RESIDENTIAL_TYPES
        for name in data.get("property_type") or []:
            if name not in types or (deal == "forsale" and name in refs.RENT_ONLY_TYPES):
                raise ValidationError(f"'{name}' is not a property type of deal_type={deal}.", "property_type")
        if deal == "commercial" and data.get("condition"):
            raise ValidationError("Not a filter of deal_type=commercial.", "condition")
        if deal != "commercial" and data.get("commercial_deal") is not None:
            raise ValidationError("Only with deal_type=commercial.", "commercial_deal")
        for low, high in (("min_price", "max_price"), ("min_rooms", "max_rooms"), ("min_size", "max_size"),
                          ("min_floor", "max_floor")):
            _ordered(data, low, high, low)


class PropertyDetailsSchema(BaseSchema):
    property = PropertyRefField(metadata={"description": "property id (35jr2mdw) or a yad2.co.il property link"})


class PropertiesBatchSchema(BaseSchema):
    properties = PropertiesRefField(metadata={"description": "up to 100 property ids or links, comma-separated"})


class AgencyPropertiesSchema(BaseSchema):
    agency = AgencyRefField(metadata={"description": "agency id (9022978) or a yad2.co.il agency link"})
    deal_type = DefaultedChoice(list(refs.DEAL_TYPES), load_default="forsale",
                                metadata={"description": "which of the agency's listings: forsale (default), rent "
                                                         "or commercial"})
    page = PageField(max_page=MAX_AGENCY_PAGE, metadata={"description": "page number, from 1 (5 properties a page)"})


class DealsSearchSchema(BaseSchema):
    location = LocationRefField(required=False, load_default=None,
                                metadata={"description": "a city or an area in Hebrew or English (Tel Aviv, חיפה); "
                                                         "without it, the whole country"})
    page = PageField(max_page=refs.DEALS_MAX_ROWS, metadata={"description": "page number, from 1"})
    limit = LimitField(default=100, max_size=MAX_DEALS_LIMIT,
                       metadata={"description": "sales per page, up to 1000; a search is paged to its 10,000th sale"})
    sort_by = DefaultedChoice(dict(refs.DEAL_SORTS), load_default=refs.DEAL_SORTS["sale_date"],
                              metadata={"description": "sale_date (default), price, rooms, floor, build_year, size "
                                                       "or property_type"})
    order = DefaultedChoice(["desc", "asc"], load_default="desc", metadata={"description": "desc (default) or asc"})
    min_rooms = NonNegativeNumber(metadata={"description": "fewest rooms (up to 17)"})
    max_rooms = NonNegativeNumber(metadata={"description": "most rooms (up to 17)"})
    min_year = PositiveInt(metadata={"description": "earliest year of sale, from 2015"})
    max_year = PositiveInt(metadata={"description": "latest year of sale"})

    @validates_schema
    def _within_the_site(self, data, **kwargs):
        if data["page"] * data["limit"] > refs.DEALS_MAX_ROWS:
            raise ValidationError(f"The site pages a search to its {refs.DEALS_MAX_ROWS:,}th sale: "
                                  "page x limit must not pass it. Narrow the search instead.", "page")
        this_year = date.today().year
        for name in ("min_year", "max_year"):
            if data.get(name) is not None and not FIRST_DEAL_YEAR <= data[name] <= this_year:
                raise ValidationError(f"Must be between {FIRST_DEAL_YEAR} and {this_year}.", name)
        for name in ("min_rooms", "max_rooms"):
            if data.get(name) is not None and data[name] > MAX_DEAL_ROOMS:
                raise ValidationError(f"Must be {MAX_DEAL_ROOMS} or less.", name)
        _ordered(data, "min_rooms", "max_rooms", "min_rooms")
        _ordered(data, "min_year", "max_year", "min_year")


class LocationsSearchSchema(BaseSchema):
    query = QueryField(max_length=60, metadata={"description": "the start of a place name, in Hebrew or English "
                                                               "(tel, חיפ); neighbourhoods and streets match in "
                                                               "Hebrew only"})


# ---- vehicles ------------------------------------------------------------------------

def _vehicle_type(text):
    return DefaultedChoice(list(refs.VEHICLE_TYPES), load_default="cars", metadata={"description": text})


class VehiclesSearchSchema(BaseSchema):
    type = _vehicle_type("cars (default), motorcycles, scooters, trucks, watercraft or other")
    page = PageField(max_page=MAX_VEHICLE_PAGE, metadata={"description": "page number, from 1 (40 vehicles a page)"})
    sort = DefaultedChoice(dict(refs.VEHICLE_SORTS), load_default=refs.VEHICLE_SORTS["newest"],
                           metadata={"description": "newest (default), price_asc, price_desc, km_asc or year_desc"})
    make = _name("a make by name or id (Toyota, טויוטה, 19); cars, motorcycles and scooters")
    model = _name("a model of the make by its Hebrew name or id from /yad2/models/list (קורולה, 10226); cars")
    location = LocationRefField(required=False, load_default=None,
                                metadata={"description": "a city or an area in Hebrew or English: vehicles are "
                                                         "listed by area, so a city selects its area"})
    min_year = PositiveInt(max_value=2100, metadata={"description": "earliest model year"})
    max_year = PositiveInt(max_value=2100, metadata={"description": "latest model year"})
    min_price = _amount("lowest price in shekels")
    max_price = _amount("highest price in shekels")
    min_km = _amount("fewest kilometres driven; every type but watercraft")
    max_km = _amount("most kilometres driven; every type but watercraft")
    max_hand = PositiveInt(max_value=20, metadata={"description": "most owners so far (1 = first hand); every type "
                                                                  "but watercraft"})
    gearbox = ChoiceField(dict(refs.GEARBOXES), metadata={"description": "automatic or manual; cars"})
    engine_type = ChoiceField(dict(refs.ENGINE_TYPES),
                              metadata={"description": ", ".join(refs.ENGINE_TYPES) + "; cars"})
    color = ChoiceField(dict(refs.COLORS), metadata={"description": ", ".join(refs.COLORS) + "; cars"})
    body_type = ChoiceField(dict(refs.BODY_TYPES), metadata={"description": ", ".join(refs.BODY_TYPES) + "; cars"})
    seats = PositiveInt(max_value=11, metadata={"description": "number of seats (1-11); cars"})
    query = _name("free text the ad must contain", 100)
    with_photos = _flag("ads with photos")
    with_price = _flag("ads that state a price")
    price_dropped = _flag("ads whose price was lowered")

    @validates_schema
    def _fits_the_type(self, data, **kwargs):
        kind = data.get("type") or "cars"
        if kind != "cars":
            for name in ("model", "gearbox", "engine_type", "color", "body_type", "seats"):
                if data.get(name) is not None:
                    raise ValidationError(f"Only with type=cars ({kind} are not listed by it).", name)
        if kind not in refs.MAKE_TYPES and data.get("make") is not None:
            raise ValidationError(f"Only with type {', '.join(refs.MAKE_TYPES)}.", "make")
        if kind not in refs.KM_TYPES:
            for name in ("min_km", "max_km", "max_hand"):
                if data.get(name) is not None:
                    raise ValidationError(f"Not a filter of type={kind}.", name)
        if data.get("model") is not None and data.get("make") is None:
            raise ValidationError("A model needs its make.", "model")
        for low, high in (("min_year", "max_year"), ("min_price", "max_price"), ("min_km", "max_km")):
            _ordered(data, low, high, low)


class VehicleDetailsSchema(BaseSchema):
    vehicle = VehicleRefField(metadata={"description": "vehicle id (7sqg9yk5) or a yad2.co.il vehicle link"})


class VehiclesBatchSchema(BaseSchema):
    vehicles = VehiclesRefField(metadata={"description": "up to 100 vehicle ids or links, comma-separated"})


class DealerVehiclesSchema(BaseSchema):
    dealer = DealerRefField(metadata={"description": "dealer id (4982084) or a yad2.co.il dealer link"})
    type = _vehicle_type("which of the dealer's vehicles: cars (default), motorcycles, scooters, trucks, "
                         "watercraft or other")
    page = PageField(max_page=MAX_AGENCY_PAGE, metadata={"description": "page number, from 1 (5 vehicles a page)"})


class MakesListSchema(BaseSchema):
    type = DefaultedChoice(list(refs.MAKE_TYPES), load_default="cars",
                           metadata={"description": "cars (default), motorcycles or scooters"})


class ModelsListSchema(BaseSchema):
    make = StrippedString(required=True, validate=_max_length(80),
                          metadata={"description": "a car make by name or id (Toyota, טויוטה, 19)"})
    model = _name("a model of the make by its Hebrew name or id (קורולה, 10226): answers its trims as well")


# ---- market --------------------------------------------------------------------------

class ProductsSearchSchema(BaseSchema):
    query = QueryField(required=False, load_default=None, validate=_max_length(100),
                       metadata={"description": "search keywords (ספה, iphone); `query` or `category` is required"})
    category = CategoryRefField(required=False, load_default=None,
                                metadata={"description": "a category handle from /yad2/categories/list (furniture) "
                                                         "or a yad2.co.il category link: lists the category"})
    page = PageField(max_page=MAX_PRODUCT_PAGE, metadata={"description": "page number, from 1"})
    limit = LimitField(default=20, max_size=refs.PRODUCTS_MAX_LIMIT,
                       metadata={"description": "products per page, up to 100"})
    sort = DefaultedChoice(dict(refs.PRODUCT_SORTS), load_default=refs.PRODUCT_SORTS["relevance"],
                           metadata={"description": "relevance (default), newest, oldest, price_asc or price_desc"})
    min_price = _amount("lowest price in shekels")
    max_price = _amount("highest price in shekels")
    condition = ChoiceField(dict(refs.PRODUCT_CONDITIONS),
                            metadata={"description": ", ".join(refs.PRODUCT_CONDITIONS)})
    location = LocationRefField(required=False, load_default=None,
                                metadata={"description": "a city or an area in Hebrew or English (Tel Aviv, חיפה)"})
    business_only = _flag("products sold by businesses")

    @validates_schema
    def _one_listing(self, data, **kwargs):
        if bool(data.get("query")) == bool(data.get("category")):
            raise ValidationError("Give `query` or `category` (one of them).", "query")
        _ordered(data, "min_price", "max_price", "min_price")


class ProductDetailsSchema(BaseSchema):
    product = ProductRefField(metadata={"description": "product id (15438254407740) or a yad2.co.il product link"})


class ProductsSuggestionsSchema(BaseSchema):
    query = QueryField(max_length=60, metadata={"description": "the start of a search term (ספ)"})


class CategoriesListSchema(BaseSchema):
    pass


class SellerProductsSchema(BaseSchema):
    seller = SellerRefField(metadata={"description": "seller id: the `seller.id` of a product (3667095)"})
    limit = LimitField(default=20, max_size=MAX_SELLER_PRODUCTS,
                       metadata={"description": "products to return, newest first, up to 100"})
