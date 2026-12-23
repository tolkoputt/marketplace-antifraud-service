class AnalysisUnavailableError(Exception):
    """Jev недоступен или вернул некорректный ответ."""


class AdServiceUnavailableError(Exception):
    pass


class AuthServiceUnavailableError(Exception):
    pass
