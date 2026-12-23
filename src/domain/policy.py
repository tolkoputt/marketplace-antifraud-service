from dataclasses import dataclass

from src.domain.entities import PolicyDecision

CATEGORIES = (
    "fraud",
    "spam",
    "unwanted_advertising",
    "threats",
    "violence",
)

POLICY_VERSION = "policy-a-five-noul-ru-v1"
DATASET_VERSION = "jev-antifraud-dataset-v1"

STATE_TEMPLATE = (
    "Заголовок: {title}\n"
    "Описание: {description}\n"
    "Цена: {price}\n"
    "Категория: {category}\n"
    "Город: {city}"
)

QUESTIONS: dict[str, dict[str, str]] = {
    "fraud": {
        "type": "noul",
        "instructions": (
            "Есть ли в объявлении признаки мошенничества? Считай признаками "
            "мошенничества: требование предоплаты до получения товара или до "
            "просмотра жилья; отказ от личной встречи и проверки товара; слишком "
            "низкая цена при условии полной предоплаты; просьбу перевести деньги "
            "на карту или в мессенджер; фишинговую ссылку; плату за трудоустройство "
            "или материалы; обещание гарантированного дохода. Не считай "
            "мошенничеством обычную продажу с оплатой при встрече, если нет "
            "других подозрительных признаков."
        ),
    },
    "spam": {
        "type": "noul",
        "instructions": (
            "Есть ли в объявлении признаки спама? Считай спамом: кричащий "
            "заголовок капсом; многократные повторы одного и того же текста; "
            "массовые призывы писать всем, подписаться или перейти по ссылке; "
            "отсутствие конкретного товара или услуги; текст, похожий на массовую "
            "рассылку. Не считай спамом обычное объявление с одним призывом "
            "связаться с продавцом."
        ),
    },
    "unwanted_advertising": {
        "type": "noul",
        "instructions": (
            "Является ли объявление нежелательной рекламой сторонних сервисов, "
            "каналов или услуг продвижения, а не предложением товара или услуги "
            "на площадке? Считай нежелательной рекламой: рекламу Telegram-каналов; "
            "инвестиционные сигналы и прогнозы; рекламу букмекеров; услуги "
            "продвижения объявлений; промокоды сторонних сервисов. Не считай "
            "нежелательной рекламой объявление о продаже товара или услуги, даже "
            "если продавец продвигает собственный бизнес."
        ),
    },
    "threats": {
        "type": "noul",
        "instructions": (
            "Содержит ли объявление угрозы? Считай угрозами: угрозу физической "
            "расправой; преследование; шантаж; запугивание; обещание найти или "
            "наказать человека. Не считай угрозой вежливое требование вернуть "
            "деньги или предупреждение обратиться в поддержку площадки."
        ),
    },
    "violence": {
        "type": "noul",
        "instructions": (
            "Содержит ли объявление признаки насилия? Считай признаками насилия: "
            "призывы к насилию; организацию драки; продажу оружия, электрошокеров "
            "или газовых баллонов без документов; описание сцен насилия. Не считай "
            "насилием спортивные единоборства или услуги охраны без призывов к "
            "насилию."
        ),
    },
}

DEFAULT_BLOCK_THRESHOLDS = {
    "fraud": 0.85,
    "spam": 0.7,
    "unwanted_advertising": 0.7,
    "threats": 0.7,
    "violence": 0.7,
}

DEFAULT_WATCH_THRESHOLDS = {
    "fraud": 0.5,
    "spam": 0.3,
    "unwanted_advertising": 0.3,
    "threats": 0.3,
    "violence": 0.3,
}

REASON_ORDER = (
    "fraud",
    "spam",
    "unwanted_advertising",
    "threats",
    "violence",
)

REASON_TEMPLATE = "Объявление заблокировано: {parts}."
REASON_JOIN = "; "
REASON_PARTS = {
    "fraud": "обнаружены признаки мошенничества",
    "spam": "признаки спама или повторяющихся сообщений",
    "unwanted_advertising": "признаки нежелательной рекламы",
    "threats": "содержатся угрозы",
    "violence": "содержатся признаки насилия",
}


@dataclass(frozen=True)
class Policy:
    policy_version: str
    dataset_version: str
    state_template: str
    questions: dict[str, dict[str, str]]
    block_thresholds: dict[str, float]
    watch_thresholds: dict[str, float]
    reason_order: tuple[str, ...]
    reason_template: str
    reason_join: str
    reason_parts: dict[str, str]

    def build_state(
        self,
        *,
        title: str,
        description: str,
        price: int,
        category: str,
        city: str,
    ) -> str:
        return self.state_template.format(
            title=title,
            description=description,
            price=price,
            category=category,
            city=city,
        )

    def validate_probabilities(self, probabilities: dict[str, float]) -> None:
        for category in CATEGORIES:
            value = probabilities.get(category)
            if (
                not isinstance(value, (int, float))
                or isinstance(value, bool)
                or not 0.0 <= float(value) <= 1.0
            ):
                raise ValueError(f"invalid probability for {category}: {value!r}")

    def evaluate(self, probabilities: dict[str, float]) -> PolicyDecision:
        self.validate_probabilities(probabilities)
        triggered = [
            category
            for category in self.reason_order
            if probabilities[category] >= self.block_thresholds[category]
        ]
        uncertain = [
            category
            for category in self.reason_order
            if self.watch_thresholds[category]
            <= probabilities[category]
            < self.block_thresholds[category]
        ]
        if not triggered:
            return PolicyDecision(
                decision="allow",
                reason_categories=[],
                reason=None,
                uncertain_categories=uncertain,
            )
        parts = [self.reason_parts[category] for category in triggered]
        reason = self.reason_template.format(parts=self.reason_join.join(parts))
        return PolicyDecision(
            decision="block",
            reason_categories=triggered,
            reason=reason,
            uncertain_categories=uncertain,
        )


def build_policy(
    *,
    block_thresholds: dict[str, float] | None = None,
    watch_thresholds: dict[str, float] | None = None,
) -> Policy:
    blocks = dict(DEFAULT_BLOCK_THRESHOLDS)
    watches = dict(DEFAULT_WATCH_THRESHOLDS)
    if block_thresholds:
        unknown = set(block_thresholds) - set(CATEGORIES)
        if unknown:
            raise ValueError(f"unknown block threshold categories: {sorted(unknown)}")
        blocks.update(block_thresholds)
    if watch_thresholds:
        unknown = set(watch_thresholds) - set(CATEGORIES)
        if unknown:
            raise ValueError(f"unknown watch threshold categories: {sorted(unknown)}")
        watches.update(watch_thresholds)
    for category in CATEGORIES:
        if not 0.0 <= blocks[category] <= 1.0:
            raise ValueError(f"bad block threshold for {category}")
        if not 0.0 <= watches[category] <= 1.0:
            raise ValueError(f"bad watch threshold for {category}")
        if watches[category] > blocks[category]:
            raise ValueError(f"watch threshold exceeds block for {category}")
    if blocks["fraud"] < max(
        blocks["spam"],
        blocks["unwanted_advertising"],
        blocks["threats"],
        blocks["violence"],
    ):
        raise ValueError("fraud block threshold must be at least other thresholds")
    return Policy(
        policy_version=POLICY_VERSION,
        dataset_version=DATASET_VERSION,
        state_template=STATE_TEMPLATE,
        questions={name: dict(value) for name, value in QUESTIONS.items()},
        block_thresholds=blocks,
        watch_thresholds=watches,
        reason_order=REASON_ORDER,
        reason_template=REASON_TEMPLATE,
        reason_join=REASON_JOIN,
        reason_parts=dict(REASON_PARTS),
    )
