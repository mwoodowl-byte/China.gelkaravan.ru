"""
Ручной ввод курса доллара для расчёта доставки.

Вместо автоматического парсинга банков — ручной ввод через интерфейс.
Курс сохраняется в базу для истории.
"""

from datetime import datetime, date
from typing import Dict, List, Optional, Tuple
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def get_default_usd_rate() -> float:
    """Возвращает курс по умолчанию (90 руб/$)"""
    return 90.0


def validate_usd_rate(rate: float) -> bool:
    """Проверяет, что курс в разумных пределах"""
    return 50.0 <= rate <= 200.0


def format_bank_rates_for_display() -> List[Dict]:
    """
    Возвращает фиктивные данные о банках для отображения в интерфейсе.
    Пользователь видит, что нужно ввести курс вручную.
    """
    return [
        {
            'bank': 'Ручной ввод',
            'sell_usd': get_default_usd_rate(),
            'updated': datetime.now().isoformat(),
            'note': 'Введите актуальный курс в поле выше'
        }
    ]


# Синхронные функции для совместимости с существующим кодом
def get_usd_rate_sync() -> Tuple[Optional[float], List[Dict]]:
    """
    Синхронная версия для совместимости.
    Возвращает курс по умолчанию и информацию о ручном вводе.
    """
    return get_default_usd_rate(), format_bank_rates_for_display()


async def get_usd_rate() -> Tuple[Optional[float], List[Dict]]:
    """
    Асинхронная версия для совместимости.
    """
    return get_default_usd_rate(), format_bank_rates_for_display()


if __name__ == "__main__":
    # Тест
    avg, details = get_usd_rate_sync()
    print(f"Курс по умолчанию: {avg}")
    for d in details:
        print(f"  {d['bank']}: {d['sell_usd']} ({d['note']})")