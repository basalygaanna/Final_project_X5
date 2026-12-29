class BookingError(Exception):
    """Базовое исключение для ошибок бронирования."""

    def __init__(self, message: str, details: list | None = None):
        super().__init__(message)
        self.details = details or []


class ResourceNotFoundError(BookingError):
    """Переговорка не найдена."""


class InactiveResourceError(BookingError):
    """Переговорка неактивна."""


class InvalidBookingTimeError(BookingError):
    """Некорректное время бронирования."""

    def __init__(self, message: str, field: str = "starts_at"):
        super().__init__(
            message,
            details=[
                {
                    "field": field,
                    "issue": "business_rule",
                    "message": message,
                }
            ],
        )


class NonWorkingDayError(BookingError):
    """Бронирование в нерабочий день запрещено."""


class BookingLimitExceededError(BookingError):
    """Пользователь превысил лимит активных бронирований."""


class BookingConflictError(BookingError):
    """Время бронирования пересекается с другой бронью."""


class IdempotencyKeyConflictError(BookingError):
    """Ключ идемпотентности уже использован с другими данными."""


class BookingNotFoundError(BookingError):
    """Бронирование не найдено."""


class BookingPermissionError(BookingError):
    """Недостаточно прав для управления бронированием."""


class InvalidCredentialsError(BookingError):
    """Неверное имя пользователя или пароль."""


class InvalidBookingQueryError(BookingError):
    """Некорректные параметры запроса списка бронирований."""


class EquipmentNotFoundError(BookingError):
    """Оборудование не найдено"""


class EquipmentConflictError(BookingError):
    """Нельзя удалить оборудование, которое назначено переговорной"""
