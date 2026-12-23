from dataclasses import dataclass
from typing import Any

SUPPORTED_EVENTS = frozenset({"ad.created", "ad.updated", "ad.deleted", "ad.blocked"})
PROCESSED_EVENTS = frozenset({"ad.created", "ad.updated"})


class InvalidAdEventError(ValueError):
    pass


@dataclass(frozen=True)
class AdEvent:
    event: str
    ad_id: int


def parse_ad_event(value: Any) -> AdEvent:
    if not isinstance(value, dict):
        raise InvalidAdEventError("message value must be a JSON object")

    event = value.get("event")
    if not isinstance(event, str) or not event:
        raise InvalidAdEventError("field 'event' must be a non-empty string")
    if event not in SUPPORTED_EVENTS:
        raise InvalidAdEventError(f"unknown event type: {event}")

    payload = value.get("payload")
    if not isinstance(payload, dict):
        raise InvalidAdEventError("field 'payload' must be a JSON object")

    ad_id = payload.get("ad_id")
    if not isinstance(ad_id, int) or isinstance(ad_id, bool) or ad_id <= 0:
        raise InvalidAdEventError("field 'payload.ad_id' must be a positive integer")

    return AdEvent(event=event, ad_id=ad_id)
