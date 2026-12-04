from app.schemas.market import MarketOverviewOut, CommodityPriceOut

# Static reference prices. Hand-entered sample values for illustration; NOT fetched from DAM or
# any market feed and NOT updated automatically.
PRICES_AS_OF = "2026-11-01"

DAM_COMMODITIES = [
    {
        "crop": "rice",
        "nameEn": "Coarse Paddy (BRRI dhan28 / 29)",
        "nameBn": "মোটা ধান (ব্রি ধান২৮ / ২৯)",
        "market": "Bogura / Joypurhat Mokam",
        "unit": "BDT / Maund (40 kg)",
        "wholesalePrice": 1280.0,
        "retailPrice": 1350.0,
        "trend": "stable"
    },
    {
        "crop": "potato",
        "nameEn": "Diamond / Cardinal Potato",
        "nameBn": "ডায়মন্ড / কার্ডিনাল আলু",
        "market": "Munshiganj / Rangpur Cold Storage",
        "unit": "BDT / kg",
        "wholesalePrice": 38.0,
        "retailPrice": 46.0,
        "trend": "up"
    },
    {
        "crop": "maize",
        "nameEn": "Yellow Maize (Feed grade)",
        "nameBn": "হলুদ ভুট্টা (ফিড গ্রেড)",
        "market": "Dinajpur Sadar Market",
        "unit": "BDT / Maund (40 kg)",
        "wholesalePrice": 1150.0,
        "retailPrice": 1220.0,
        "trend": "down"
    },
    {
        "crop": "mustard",
        "nameEn": "Mustard Seed (Tori-7 / BARI Sarisha-14)",
        "nameBn": "সরিষা বীজ (টরি-৭ / বারি সরিষা-১৪)",
        "market": "Tangail / Sirajganj",
        "unit": "BDT / Maund (40 kg)",
        "wholesalePrice": 3400.0,
        "retailPrice": 3650.0,
        "trend": "stable"
    },
    {
        "crop": "tomato",
        "nameEn": "Winter Fresh Tomato",
        "nameBn": "শীতকালীন তাজা টমেটো",
        "market": "Jashore / Karwan Bazar",
        "unit": "BDT / kg",
        "wholesalePrice": 42.0,
        "retailPrice": 55.0,
        "trend": "down"
    }
]

class MarketService:
    def get_prices(self) -> MarketOverviewOut:
        now_str = PRICES_AS_OF
        items = [
            CommodityPriceOut(
                crop=c["crop"],
                nameEn=c["nameEn"],
                nameBn=c["nameBn"],
                market=c["market"],
                unit=c["unit"],
                wholesalePrice=c["wholesalePrice"],
                retailPrice=c["retailPrice"],
                trend=c["trend"],
                updatedAt=now_str
            )
            for c in DAM_COMMODITIES
        ]
        return MarketOverviewOut(
            source="Indicative sample prices (not live, not an official DAM publication)",
            updatedAt=now_str,
            isDemo=True,
            disclaimer="Reference values for illustration only. Check current prices with your local market or DAM before selling.",
            commodities=items,
        )

market_service = MarketService()
