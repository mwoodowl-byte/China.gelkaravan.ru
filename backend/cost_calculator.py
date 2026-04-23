"""
Расчёт себестоимости по формуле Сергея:

1. % доставки = сумма_доставки / стоимость_товара_в_рублях * 100
2. Себес единицы = цена_юань * (1 + комиссия/100) * курс_юаня * (1 + %_доставки/100)

Стоимость товара в рублях = сумма_юань * (1 + комиссия/100) * курс_юаня
"""

from dataclasses import dataclass
from typing import Optional


@dataclass
class CostResult:
    price_cny: float           # Цена в юанях
    price_with_commission: float  # Цена + комиссия агента
    price_rub_no_delivery: float  # В рублях без доставки
    delivery_pct: float        # % доставки
    cost_price_rub: float      # Себестоимость в рублях
    suggested_prices: dict     # Рекомендуемые цены продажи


def calculate_delivery_pct(
    total_cny: float,
    agent_commission_pct: float,
    yuan_rate: float,
    total_delivery_rub: float
) -> float:
    """
    Считает процент доставки от стоимости товара.
    """
    total_rub = total_cny * (1 + agent_commission_pct / 100) * yuan_rate
    if total_rub == 0:
        return 0
    pct = (total_delivery_rub / total_rub) * 100
    return round(pct)  # Округляем до целых как делает Сергей


def calculate_item_cost(
    price_cny: float,
    agent_commission_pct: float,
    yuan_rate: float,
    delivery_pct: float
) -> CostResult:
    """
    Считает себестоимость одной позиции товара.
    """
    price_with_comm = price_cny * (1 + agent_commission_pct / 100)
    price_rub_no_delivery = price_with_comm * yuan_rate
    cost_price = price_rub_no_delivery * (1 + delivery_pct / 100)
    cost_price_rounded = round(cost_price)

    # Предлагаем цены продажи
    suggested = {
        "+50%": round(cost_price_rounded * 1.50),
        "+70%": round(cost_price_rounded * 1.70),
        "+100%": round(cost_price_rounded * 2.00),
        "+150%": round(cost_price_rounded * 2.50),
    }

    return CostResult(
        price_cny=price_cny,
        price_with_commission=round(price_with_comm, 4),
        price_rub_no_delivery=round(price_rub_no_delivery, 2),
        delivery_pct=delivery_pct,
        cost_price_rub=cost_price_rounded,
        suggested_prices=suggested
    )


def calculate_delivery_total(
    weight_kg: float,
    usd_per_kg: float,
    usd_rate: float,
    loading_rub: float,
    tc_rub: float,
    extra_expenses_rub: float = 0
) -> dict:
    """
    Считает итог доставки (для Лёши).
    Для Жени — отдельная схема (добавим позже).
    
    Формула Сергея:
    Вес × ($/кг) = сумма в $
    Сумма в $ × курс $ = доставка до Мск (руб)
    + Погрузка/ТК Мск→Новоросс (руб)
    + Доп расходы (руб)
    = Итого расходы (руб)
    """
    freight_usd = weight_kg * usd_per_kg
    freight_rub = freight_usd * usd_rate
    total = freight_rub + loading_rub + tc_rub + extra_expenses_rub

    return {
        "weight_kg": weight_kg,
        "freight_usd": round(freight_usd, 2),
        "usd_rate": usd_rate,
        "freight_rub": round(freight_rub, 2),
        "loading_rub": loading_rub,
        "tc_rub": tc_rub,
        "extra_expenses_rub": extra_expenses_rub,
        "total_rub": round(total, 2)
    }
