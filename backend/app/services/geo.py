"""District reference data. Ids mirror the frontend picker in src/lib/geo.ts."""
from typing import Dict, Tuple

# id -> (lat, lng, Bangla name)
DISTRICT_COORDS: Dict[str, Tuple[float, float, str]] = {
    "bogura": (24.85, 89.37, "বগুড়া"),
    "rajshahi": (24.37, 88.60, "রাজশাহী"),
    "dinajpur": (25.63, 88.64, "দিনাজপুর"),
    "rangpur": (25.74, 89.25, "রংপুর"),
    "mymensingh": (24.75, 90.41, "ময়মনসিংহ"),
    "sylhet": (24.90, 91.87, "সিলেট"),
    "munshiganj": (23.54, 90.53, "মুন্সিগঞ্জ"),
    "faridpur": (23.60, 89.84, "ফরিদপুর"),
    "jashore": (23.17, 89.21, "যশোর"),
    "khulna": (22.82, 89.55, "খুলনা"),
    "barishal": (22.70, 90.37, "বরিশাল"),
    "cumilla": (23.46, 91.18, "কুমিল্লা"),
    "chattogram": (22.36, 91.78, "চট্টগ্রাম"),
    "tangail": (24.25, 89.92, "টাঙ্গাইল"),
    "dhaka": (23.81, 90.41, "ঢাকা"),
}

# Older spellings that may exist in stored data.
DISTRICT_ALIASES = {"comilla": "cumilla", "chittagong": "chattogram"}

# Rough bounding box of Bangladesh, used to reject nonsense coordinates.
BD_LAT_RANGE = (20.5, 26.8)
BD_LNG_RANGE = (88.0, 92.8)


def normalize_district(district_id: str) -> str:
    key = (district_id or "").strip().lower()
    return DISTRICT_ALIASES.get(key, key)


def is_known_district(district_id: str) -> bool:
    return normalize_district(district_id) in DISTRICT_COORDS


def district_center(district_id: str) -> Tuple[float, float, str]:
    return DISTRICT_COORDS[normalize_district(district_id)]
