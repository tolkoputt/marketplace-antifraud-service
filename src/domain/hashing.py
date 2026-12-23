import hashlib
import json


def compute_content_hash(
    *,
    title: str,
    description: str,
    price: int,
    category: str,
    city: str,
) -> str:
    payload = {
        "title": title,
        "description": description,
        "price": price,
        "category": category,
        "city": city,
    }
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()
