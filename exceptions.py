"""Пользовательские исключения для бота проверки домашних работ."""


class APIResponseError(Exception):
    """Ошибка при запросе к API Практикум Домашка."""


class UnexpectedHomeworkStatus(Exception):
    """В ответе API обнаружен неизвестный статус домашней работы."""


class TelegramSendMessageError(Exception):
    """Ошибка при отправке сообщения через Telegram API."""
