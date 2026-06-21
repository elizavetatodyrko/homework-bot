import logging
import sys
import time
import os

import requests
import telebot
from dotenv import load_dotenv
from http import HTTPStatus

from exceptions import (
    APIResponseError,
    UnexpectedHomeworkStatus,
    TelegramSendMessageError,
)

load_dotenv()

PRACTICUM_TOKEN = os.getenv('PRACTICUM_TOKEN')
TELEGRAM_TOKEN = os.getenv('TELEGRAM_TOKEN')
TELEGRAM_CHAT_ID = os.getenv('TELEGRAM_CHAT_ID')

RETRY_PERIOD = 600
ENDPOINT = 'https://practicum.yandex.ru/api/user_api/homework_statuses/'
HEADERS = {'Authorization': f'OAuth {PRACTICUM_TOKEN}'}

HOMEWORK_VERDICTS = {
    'approved': 'Работа проверена: ревьюеру всё понравилось. Ура!',
    'reviewing': 'Работа взята на проверку ревьюером.',
    'rejected': 'Работа проверена: у ревьюера есть замечания.',
}


def check_tokens() -> bool:
    """Проверяет наличие всех обязательных переменных окружения.

    Returns:
        True, если все переменные присутствуют, иначе False.
    """
    missing = [
        name for name, value in (
            ('PRACTICUM_TOKEN', PRACTICUM_TOKEN),
            ('TELEGRAM_TOKEN', TELEGRAM_TOKEN),
            ('TELEGRAM_CHAT_ID', TELEGRAM_CHAT_ID),
        )
        if not value
    ]
    if missing:
        logging.critical(
            'Отсутствуют обязательные переменные окружения: %s. '
            'Программа принудительно остановлена.',
            ', '.join(missing),
        )
    return not missing


def send_message(bot, message: str) -> None:
    """Отправляет сообщение в Telegram-чат.

    Args:
        bot: экземпляр класса TeleBot.
        message: текст отправляемого сообщения.

    Raises:
        TelegramSendMessageError: если отправка сообщения завершилась
            ошибкой.
    """
    try:
        bot.send_message(TELEGRAM_CHAT_ID, message)
        logging.debug('Бот отправил сообщение: "%s"', message)
    except (telebot.apihelper.ApiException,
            requests.RequestException) as error:
        raise TelegramSendMessageError(
            f'Сбой при отправке сообщения в Telegram: {error}'
        ) from error


def get_api_answer(timestamp: int) -> dict:
    """Делает запрос к API Практикум Домашка.

    Args:
        timestamp: временная метка начала периода для запроса.

    Returns:
        Ответ API, приведённый к типам данных Python (dict).

    Raises:
        ConnectionError: если запрос к эндпоинту не удался.
        APIResponseError: если эндпоинт вернул код, отличный от 200.
    """
    params = {'from_date': timestamp}
    logging.debug(
        'Начат запрос к эндпоинту %s с параметрами %s', ENDPOINT, params
    )
    try:
        response = requests.get(ENDPOINT, headers=HEADERS, params=params)
    except requests.RequestException as error:
        raise ConnectionError(
            f'Ошибка при запросе к эндпоинту {ENDPOINT} '
            f'с параметрами {params}: {error}'
        ) from error

    if response.status_code != HTTPStatus.OK:
        raise APIResponseError(
            f'Эндпоинт {ENDPOINT} вернул неожиданный статус: '
            f'{response.status_code}'
        )

    logging.debug(
        'Запрос к эндпоинту %s с параметрами %s успешно завершён',
        ENDPOINT, params,
    )
    return response.json()


def check_response(response: dict) -> list:
    """Проверяет ответ API на соответствие ожидаемой структуре.

    Args:
        response: ответ API, приведённый к типам данных Python.

    Returns:
        Список домашних работ из ответа API.

    Raises:
        TypeError: если response не является словарём или homeworks
            не список.
        KeyError: если в ответе отсутствует ключ 'homeworks'.
    """
    logging.debug('Начата проверка ответа API')

    if not isinstance(response, dict):
        raise TypeError(
            'Ответ API должен быть словарём, '
            f'получен {type(response).__name__}'
        )

    if 'homeworks' not in response:
        raise KeyError('В ответе API отсутствует ключ "homeworks"')

    homeworks = response['homeworks']
    if not isinstance(homeworks, list):
        raise TypeError(
            'Значение "homeworks" должно быть списком, '
            f'получен {type(homeworks).__name__}'
        )

    logging.debug('Проверка ответа API успешно завершена')
    return homeworks


def parse_status(homework: dict) -> str:
    """Извлекает и формирует строку со статусом домашней работы.

    Args:
        homework: словарь с информацией об одной домашней работе.

    Returns:
        Строка с именем работы и вердиктом для отправки в Telegram.

    Raises:
        KeyError: если в словаре нет ключей 'homework_name' или 'status'.
        UnexpectedHomeworkStatus: если статус работы неизвестен.
    """
    logging.debug('Начата проверка статуса домашней работы')

    if 'homework_name' not in homework:
        raise KeyError('В ответе API отсутствует ключ "homework_name"')

    if 'status' not in homework:
        raise KeyError('В ответе API отсутствует ключ "status"')

    homework_name = homework['homework_name']

    homework_name = homework['homework_name']
    status = homework['status']

    if status not in HOMEWORK_VERDICTS:
        raise UnexpectedHomeworkStatus(
            f'Неожиданный статус домашней работы: "{status}"'
        )

    verdict = HOMEWORK_VERDICTS[status]
    logging.debug('Проверка статуса домашней работы успешно завершена')
    return f'Изменился статус проверки работы "{homework_name}". {verdict}'


def main():
    """Основная логика работы бота."""
    if not check_tokens():
        sys.exit(1)

    bot = telebot.TeleBot(token=TELEGRAM_TOKEN)
    timestamp = int(time.time())
    last_error_message: str | None = None

    while True:
        try:
            response = get_api_answer(timestamp)
            homeworks = check_response(response)

            if not homeworks:
                logging.debug('Нет новых статусов домашних работ.')
            else:
                message = parse_status(homeworks[0])
                send_message(bot, message)
                last_error_message = None

            timestamp = response.get('current_date', int(time.time()))

        except TelegramSendMessageError as error:
            logging.error(error)

        except Exception as error:
            message = f'Сбой в работе программы: {error}'
            logging.error(message)
            if message != last_error_message:
                try:
                    send_message(bot, message)
                    last_error_message = message
                except TelegramSendMessageError as send_err:
                    logging.error(
                        'Не удалось отправить сообщение об ошибке '
                        'в Telegram: %s',
                        send_err,
                    )

        finally:
            time.sleep(RETRY_PERIOD)


if __name__ == '__main__':
    logging.basicConfig(
        level=logging.DEBUG,
        format='%(asctime)s [%(levelname)s] %(message)s',
        handlers=[logging.StreamHandler(sys.stdout)],
    )
    main()
