"""Cache TTL per /yad2/* surface (cache.py, keyed on the validated params).
yad2 is a classifieds board: ads are added and bumped all day, so result
pages stay fresh for minutes and a single ad for an hour.
"""
from datetime import timedelta

# properties/search, vehicles/search, products/search: new ads land on page 1
# every few minutes, and a caller walking pages should see one consistent list
SEARCH_CACHE = timedelta(minutes=15)
# properties/details, vehicles/details, products/details: an ad's price and
# text change when its owner edits it; the contact with it
DETAILS_CACHE = timedelta(hours=1)
# properties/batch, vehicles/batch: the same ads as details, asked together
BATCH_CACHE = timedelta(hours=1)
# agencies/properties, dealers/vehicles: a profile with one page of its ads
AGENCY_CACHE = timedelta(hours=1)
# deals/search: recorded sales arrive from the tax authority weeks after a sale
DEALS_CACHE = timedelta(hours=24)
# locations/search and the place lists behind every `location`: cities, areas
# and neighbourhoods change a few times a year
PLACES_CACHE = timedelta(days=7)
# makes/list, models/list: the catalog moves when a new model is launched
CATALOG_CACHE = timedelta(hours=24)
# categories/list and the handle lookup behind `category`
CATEGORIES_CACHE = timedelta(hours=24)
# products/suggestions: the suggestion index follows what people search
SUGGESTIONS_CACHE = timedelta(hours=12)
# sellers/products: a seller's own list
SELLER_CACHE = timedelta(hours=1)
