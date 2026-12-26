# 🚀 Yad2 Scraper

Yad2 Scraper is a **free and open-source** scraper that gets you **unlimited** detailed Yad2 data for free.

## ✨ What Can I Get?

- 🏠 **138,000+ homes and commercial properties** — for sale, for rent and commercial: price, rooms, size, floor, condition, 20+ features, photos, GPS and the agent's name & phone
- 🚗 **75,000+ cars, motorcycles, trucks & boats** — make, model, trim, year, km, owners, engine, horse power, test date, equipment, photos and the seller's phone
- 🛋️ **Second-hand goods in 478 categories** — 28,000+ in electronics alone: price, condition, photos, city, the seller's phone and the shop's own website
- 📈 **Recorded sale prices back to 2015** — sale date, price, rooms, size, floor, building height, build year and street address

## 🏠 Example: A Full Yad2 Property

```json
{
  "id": "ycwkw39t",
  "link": "https://www.yad2.co.il/realestate/item/ycwkw39t",
  "deal_type": "forsale",
  "seller_type": "agency",
  "property_type": "penthouse",
  "condition": "well_kept",
  "price": 18900000,
  "currency": "ILS",
  "rooms": 4,
  "size_sqm": 170,
  "floor": 5,
  "building_floors": 5,
  "parking_spaces": 1,
  "balconies": 1,
  "shelter_distance_m": 410,
  "features": { "has_air_conditioning": true, "has_balcony": true, "has_elevator": true, "has_parking": true, "has_safe_room": true, "is_furnished": true },
  "images": ["https://img.yad2.co.il/Pic/202408/01/2_5/o/o2_5_1_05162_20240801105021.jpg"],
  "address": { "region": { "id": 3, "name_en": "Tel Aviv area" }, "neighborhood": { "id": 1521, "name": "כרם התימנים" }, "latitude": 32.070405, "longitude": 34.766457 },
  "seller": { "type": "agency", "name": "Nuri Real Estate | TLV", "phone": "055-4369315", "license_number": "30210047", "agency_link": "https://www.yad2.co.il/realestate/agency/9140306/forsale" },
  "created_at": "2024-08-01T07:50:26Z",
  "expires_on": "2027-01-28"
}
```

*Trimmed for readability.*

## 🚀 Unlimited Free Yad2 Data — Get It in 60 Seconds

1️⃣ Clone and install:
```bash
git clone https://github.com/omkarcloud/yad2-scraper
cd yad2-scraper
python -m pip install -r requirements.txt
```

2️⃣ Start the API:
```bash
python run.py
```

Yad2 works from your own connection in Israel, the US and Germany. No browser, no proxy.

Yad2's Radware bot manager answers HTTP 403 in some countries (India was refused). From there, set `YAD2_PROXY=http://user:pass@host:port` to a datacenter proxy in Israel or the US and keep going.

Yad2 also rations sellers' phones by address: after about 16 phones in a few minutes, the details endpoints answer without `phone` for a while. For phones at volume, set `YAD2_PROXY` to a rotating proxy, so a refused call retries from a new address.

3️⃣ Get your first data:
```bash
curl "http://localhost:8000/properties/details?property=ycwkw39t"
```

```json
{
  "id": "ycwkw39t",
  "link": "https://www.yad2.co.il/realestate/item/ycwkw39t",
  "ad_number": 46415518,
  "deal_type": "forsale",
  "seller_type": "agency",
  "property_type": "penthouse",
  "price": 18900000,
  "currency": "ILS",
  "rooms": 4,
  "size_sqm": 170,
  "floor": 5,
  "features": { "has_balcony": true, "has_elevator": true, "has_parking": true, "has_safe_room": true },
  "cover_image": "https://img.yad2.co.il/Pic/202511/06/2_5/o/y2_6_Ev9YPFbQE0_20251106.jpg",
  "address": { "neighborhood": { "id": 1521, "name": "כרם התימנים" }, "latitude": 32.070405, "longitude": 34.766457 },
  "seller": { "name": "Nuri Real Estate | TLV", "phone": "055-4369315", "agency_name": "Nuri Real Estate | TLV" },
  "created_at": "2024-08-01T07:50:26Z"
}
```

All 17 endpoints are now live at `http://localhost:8000`.

## 📚 Endpoints

17 endpoints cover everything you need.

| Endpoint | Path | Returns |
|---|---|---|
| Property Details / Bulk Properties | `/properties/details`, `/properties/batch` | One property in full, or up to 100 in one call |
| Search Locations | `/locations/search` | Cities, areas, regions and neighbourhoods, each with its search link |
| Search Properties | `/properties/search` | Homes for sale or rent and commercial, 40+ filters, 40 per page |
| Agency Properties | `/agencies/properties` | An agency's phone, hours, brokers and every listing it has |
| Search Sold Prices | `/deals/search` | Recorded sale prices back to 2015, up to 1,000 per page |
| Vehicle Details / Bulk Vehicles | `/vehicles/details`, `/vehicles/batch` | One vehicle in full, or up to 100 in one call |
| Search Vehicles | `/vehicles/search` | Cars, motorcycles, trucks and boats with 20+ filters, 40 per page |
| Dealer Vehicles | `/dealers/vehicles` | A dealer's phone, address, hours and every vehicle it sells |
| Makes / Models | `/makes/list`, `/models/list` | Every make, model and trim, with the ids the search takes |
| Product Details | `/products/details` | One product in full with the seller's phone (website contacts: hosted API only) |
| Search Suggestions | `/products/suggestions` | Search suggestions as you type, with the matching categories |
| Search Products | `/products/search` | Second-hand goods by keyword or category, up to 100 per page (website contacts: hosted API only) |
| Seller Products | `/sellers/products` | Everything a seller or shop sells (website contacts: hosted API only) |
| Categories | `/categories/list` | 478 market categories in 25 groups |

## 🔍 Exploring Parameters

The same API is hosted on Omkar Cloud, and its playground is the easiest place to try parameters and see raw responses. Once a request looks right, run it locally for **unlimited free** data.

1. [Try the endpoints in the playground](https://www.omkar.cloud/tools/yad2-scraper/playground?utm_source=github&utm_medium=readme&utm_campaign=yad2-scraper&utm_content=exploring-parameters). Every parameter is pre-filled, so you see real data in one click. No sign-up needed.
2. [Sign up free](https://www.omkar.cloud/auth/sign-up?redirect=/tools/yad2-scraper/playground&utm_source=github&utm_medium=readme&utm_campaign=yad2-scraper&utm_content=exploring-parameters-sign-up) for 1,000 calls every month, no credit card.
3. Open the **Code** tab, copy the code, replace `https://yad2-scraper.omkar.cloud` with `http://localhost:8000` and drop the `API-Key` header. It now runs against your local API.

```python
import requests

# copied from the playground, host swapped for the local API
response = requests.get(
    "http://localhost:8000/properties/details",
    params={"property": "ycwkw39t"},
)
print(response.json())
```

## 💬 Have Questions? We Have Answers.

You're a developer — we know how hard completing a project can be. So we offer full support: just message us and we'll reply ✅ with a solution within 1 working day.

[![Message Us on WhatsApp about Yad2 Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/whatsapp-us.png)](https://www.omkar.cloud/l/yad2-scraper-github-whatsapp)

[![Ask Us by Email about Yad2 Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/ask-on-email.png)](mailto:happy.to.help@omkar.cloud?subject=Help%20with%20Yad2%20Scraper%20API&body=I%20need%20help%20using%20the%20Yad2%20Scraper%20API.)

## ⚡ Popular Scrapers by Omkar Cloud

- [**Google Maps Scraper (3,100+ GitHub Stars)**](https://github.com/omkarcloud/google-maps-scraper) — type "dentists in New York", get every business as a ready-to-call lead list: phones, emails, websites & reviews. Up to 100K free leads/month.
- [**G2 Scraper**](https://www.omkar.cloud/tools/g2-scraper) — G2 product details, ratings & AI-found contacts
- [**Website Email Contact Scraper**](https://www.omkar.cloud/tools/website-email-contact-scraper) — emails, phones & socials from any website
- [**AliExpress Scraper**](https://www.omkar.cloud/tools/aliexpress-scraper-api) — live product details, SKU variants, stock & shipping
- [**Booking Scraper**](https://www.omkar.cloud/tools/booking-scraper) — Booking.com hotels: prices, ratings, rooms & amenities
- [**Etsy Scraper**](https://www.omkar.cloud/tools/etsy-scraper) — Etsy products: prices, discounts, shops & variations

## ⭐ Love It? [Star It ⭐!](https://github.com/omkarcloud/yad2-scraper)

Star the repo ⭐ and become my star hero!

It's just 1 click, but it means the world to me.

[![Star us on GitHub](https://raw.githubusercontent.com/omkarcloud/google-maps-scraper/master/screenshots/star-us.png)](https://github.com/omkarcloud/yad2-scraper)
