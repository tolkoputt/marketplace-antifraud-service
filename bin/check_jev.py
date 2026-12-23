import asyncio
import json

import httpx

from src.infrastructure.jev.client import JevClient
from src.settings import Settings

SAMPLE_AD = {
    "title": "Продам телефон",
    "description": "Отличное состояние, встреча в центре.",
    "price": 25000,
    "category": "Электроника",
    "city": "Москва",
}

QUESTIONS = {
    "fraud": {
        "type": "noul",
        "instructions": "Does this listing show signs of fraud or a scam?",
    },
    "spam": {
        "type": "noul",
        "instructions": "Is this listing spam or a repeated mass posting?",
    },
    "unwanted_advertising": {
        "type": "noul",
        "instructions": (
            "Is this listing unwanted advertising "
            "rather than a genuine marketplace offer?"
        ),
    },
    "threats": {
        "type": "noul",
        "instructions": "Does this listing contain threats?",
    },
    "violence": {
        "type": "noul",
        "instructions": "Does this listing contain signs of violence?",
    },
}


async def main() -> None:
    settings = Settings()
    state = json.dumps(SAMPLE_AD, ensure_ascii=False)
    async with httpx.AsyncClient(timeout=settings.jev_timeout_seconds) as client:
        jev = JevClient(
            client=client,
            api_url=settings.jev_api_url,
            api_key=settings.lms_llm_api_key.get_secret_value(),
        )
        result = await jev.decide(state=state, questions=QUESTIONS)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
