"""
Расчёт себестоимости товаров из Китая.

Формула (из PLAN.md):
  1. товар_руб = цена_юань × (1 + commission_pct/100) × cny_rate
  2. партия_руб = total_cny × (1 + commission_pct/100) × cny_rate
  3. доставка_мск = (weight_kg × usd_per_kg × usd_rate) + loading_rub
  4. доставка_гел = доставка_мск + tk_rub
  5. %_доставки = доставка_гел / партия_руб × 100
  6. себес = товар_руб × (1 + %_доставки / 100)
  7. цена = себес × (1 + markup_pct / 100)
"""

from typing import Dict, Any, List, Optional


def calculate_cost(
    price_cny: float,          # Цена товара в юанях за шт
    quantity: int,             # Количество единиц
    total_cny: float,          # Общая сумма партии в юанях
    commission_pct: float,     # Комиссия агента (обычно 3%)
    cny_rate: float,           # Курс юаня к рублю
    usd_per_kg: float,         # Стоимость доставки $/кг (Китай→Москва)
    usd_rate: float,           # Курс доллара к рублю
    weight_kg: float,          # Вес партии в кг
    loading_rub: float,        # Погрузка/разгрузка в Москве, руб
    tk_rub: float,             # ТК Москва→Новороссийск, руб
    markup_pct: float,         # Наценка для цены продажи %
    name: Optional[str] = None # Название товара (для вывода)
) -> Dict[str, Any]:
    """
    Рассчитывает себестоимость и цену продажи для позиции заказа.

    Returns:
        dict со всеми промежуточными значениями расчёта.
    """
    # 1. Стоимость товара в рублях (за шт, с комиссией агента)
    tovar_rub = price_cny * (1 + commission_pct / 100) * cny_rate

    # 2. Общая стоимость партии в рублях (с комиссией агента)
    partia_rub = total_cny * (1 + commission_pct / 100) * cny_rate

    # 3. Доставка до Москвы (рублей на всю партию)
    dostavka_msk = (weight_kg * usd_per_kg * usd_rate) + loading_rub

    # 4. Доставка до Геленджика (рублей на всю партию)
    dostavka_gel = dostavka_msk + tk_rub

    # 5. Процент доставки от стоимости партии
    if partia_rub > 0:
        pct_dostavki = dostavka_gel / partia_rub * 100
    else:
        pct_dostavki = 0.0

    # 6. Себестоимость единицы товара
    sebes = tovar_rub * (1 + pct_dostavki / 100)

    # 7. Цена продажи
    tsena = sebes * (1 + markup_pct / 100)

    return {
        "name": name,
        "quantity": quantity,
        "price_cny": price_cny,
        "commission_pct": commission_pct,
        "cny_rate": cny_rate,
        "usd_per_kg": usd_per_kg,
        "usd_rate": usd_rate,
        "weight_kg": weight_kg,
        "loading_rub": loading_rub,
        "tk_rub": tk_rub,
        "markup_pct": markup_pct,

        # Промежуточные значения
        "tovar_rub": round(tovar_rub, 2),
        "partia_rub": round(partia_rub, 2),
        "dostavka_msk": round(dostavka_msk, 2),
        "dostavka_gel": round(dostavka_gel, 2),
        "pct_dostavki": round(pct_dostavki, 2),
        "sebes": round(sebes, 2),
        "tsena": round(tsena, 2),

        # Итог по позиции (кол-во × цена)
        "total_sebes": round(sebes * quantity, 2),
        "total_tsena": round(tsena * quantity, 2),

        # Варианты цен продажи
        "suggested_prices": {
            "+50%": round(sebes * 1.5),
            "+70%": round(sebes * 1.7),
            "+100%": round(sebes * 2.0),
            "+150%": round(sebes * 2.5),
        }
    }


def calculate_order(
    items: List[Dict[str, Any]],
    total_cny: float,
    commission_pct: float,
    cny_rate: float,
    usd_per_kg: float,
    usd_rate: float,
    weight_kg: float,
    loading_rub: float,
    tk_rub: float,
    markup_pct: float
) -> Dict[str, Any]:
    """
    Рассчитывает себестоимость для всех позиций заказа.

    Args:
        items: список позиций [{"name_ru": str, "price_cny": float, "quantity": int}, ...]
        остальные параметры — общие для всего заказа

    Returns:
        dict с результатами по каждой позиции + итоги.
    """
    results = []
    for item in items:
        calc = calculate_cost(
            price_cny=float(item.get("price_cny", 0)),
            quantity=int(item.get("quantity", 1)),
            total_cny=total_cny,
            commission_pct=commission_pct,
            cny_rate=cny_rate,
            usd_per_kg=usd_per_kg,
            usd_rate=usd_rate,
            weight_kg=weight_kg,
            loading_rub=loading_rub,
            tk_rub=tk_rub,
            markup_pct=markup_pct,
            name=item.get("name_ru") or item.get("name_cn") or f"Позиция #{item.get('id', '?')}"
        )
        results.append(calc)

    # Общие параметры партии (одинаковые для всех позиций, берём из первого расчёта)
    summary = {}
    if results:
        first = results[0]
        summary = {
            "partia_rub": first["partia_rub"],
            "dostavka_msk": first["dostavka_msk"],
            "dostavka_gel": first["dostavka_gel"],
            "pct_dostavki": first["pct_dostavki"],
        }

    return {
        "items": results,
        "summary": summary,
        "params": {
            "total_cny": total_cny,
            "commission_pct": commission_pct,
            "cny_rate": cny_rate,
            "usd_per_kg": usd_per_kg,
            "usd_rate": usd_rate,
            "weight_kg": weight_kg,
            "loading_rub": loading_rub,
            "tk_rub": tk_rub,
            "markup_pct": markup_pct,
        }
    }
