"""Use the scraper straight from Python, no server needed.

    python main.py

Each call validates its params with the same schema the API uses (so the
defaults apply) and returns the same JSON the API does, except that a list
keeps its `pagination` block instead of next / previous links. The results
are written to output/*.json.
"""
import json
import os

from yad2 import api, schemas
from schema_fields import load_query

os.makedirs("output", exist_ok=True)


def run(schema_cls, impl, **params):
    data, error = load_query(schema_cls, {k: str(v) for k, v in params.items()})
    if error:
        raise ValueError(error)
    return impl(**data)


def save(name, data):
    path = os.path.join("output", name)
    with open(path, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"saved {path}")


if __name__ == "__main__":
    # a property by its yad2 id or link: price, rooms, size, floor, condition, 20+ features,
    # photos, GPS and the agent's name and phone
    save("properties_details.json", run(schemas.PropertyDetailsSchema, api.properties_details, property='ycwkw39t'))

    # the city, area and region named "tel aviv", each with the search link and GPS
    save("locations_search.json", run(schemas.LocationsSearchSchema, api.locations_search, query='tel aviv'))

    # homes for sale in Tel Aviv, 40 a page, newest first, with the total count
    save("properties_search.json", run(schemas.PropertiesSearchSchema, api.properties_search, location='Tel Aviv'))

    # a car by its yad2 id or link: make, model, trim, year, km, owners, engine, equipment,
    # photos and the dealer's phone
    save("vehicles_details.json", run(schemas.VehicleDetailsSchema, api.vehicles_details, vehicle='duja8adz'))

    # second-hand iPhones on yad2's market, 20 a page: price, condition, photos, city and seller
    save("products_search.json", run(schemas.ProductsSearchSchema, api.products_search, query='iphone'))
