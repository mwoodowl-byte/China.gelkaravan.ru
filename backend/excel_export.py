"""
Генерация Excel для загрузки в 1С 8.3 Управление торговлей 10.3
через кнопку "Загрузить из XLS" в документе Поступление товаров.

Формат файла совместим со стандартным шаблоном выгрузки из 1С.
"""

import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from datetime import datetime
import os


def generate_ean13_for_item(item_id: int) -> str:
    """
    Генерирует EAN-13 штрихкод по id позиции заказа.

    Формат:
      - Первые 3 цифры: 200
      - Следующие 9 цифр: item_id (дополнить нулями до 9 знаков)
      - Последняя цифра: контрольная сумма EAN13

    Пример: item_id=1 → 200000000001? (12 цифр + контрольная)
    """
    # Формируем первые 12 цифр: "200" + item_id дополненный нулями до 9 знаков
    base = f"200{str(item_id).zfill(9)}"
    assert len(base) == 12, f"EAN13 base must be 12 digits, got: {base}"

    digits = [int(c) for c in base]

    # Алгоритм контрольной цифры EAN13:
    # Нечётные позиции (1,3,5... т.е. индексы 0,2,4...) × 1
    # Чётные позиции (2,4,6... т.е. индексы 1,3,5...) × 3
    total = 0
    for i, d in enumerate(digits):
        if i % 2 == 0:
            total += d * 1
        else:
            total += d * 3

    check = (10 - (total % 10)) % 10
    return base + str(check)


def export_to_1c_excel(order_items: list, output_path: str, order_date: datetime = None) -> str:
    """
    Создаёт Excel файл для импорта в 1С УТ 10.3.

    order_items: список dict с полями:
        - item_id: id позиции заказа (для генерации EAN13)
        - name_ru: наименование на русском
        - article: артикул (опционально)
        - barcode: штрихкод EAN-13 (если нет — генерируется по item_id)
        - quantity: количество
        - cost_price_rub: цена закупки (₽)
        - sale_price_rub: цена продажи (₽)
        - price_cny: цена в юанях (для fallback если нет cost_price_rub)

    Колонки: Артикул | Наименование | Количество | Цена закупки (₽) | Цена продажи (₽) | Штрихкод EAN13

    Возвращает путь к созданному файлу.
    """
    DEFAULT_CNY_RATE = 11.65

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Поступление"

    if order_date is None:
        order_date = datetime.now()

    # Стили
    header_fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
    header_font_white = Font(bold=True, size=10, color="FFFFFF")
    center = Alignment(horizontal="center", vertical="center")
    thin = Side(style="thin", color="000000")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    # Заголовок документа
    ws.merge_cells("A1:F1")
    ws["A1"] = f"Поступление товаров от {order_date.strftime('%d.%m.%Y')}"
    ws["A1"].font = Font(bold=True, size=12)
    ws["A1"].alignment = center

    # Заголовки колонок (строка 3)
    # Формат: Артикул | Наименование | Количество | Цена закупки (₽) | Цена продажи (₽) | Штрихкод EAN13
    headers = [
        ("A", 15, "Артикул"),
        ("B", 40, "Наименование"),
        ("C", 10, "Количество"),
        ("D", 18, "Цена закупки (₽)"),
        ("E", 18, "Цена продажи (₽)"),
        ("F", 20, "Штрихкод EAN13"),
    ]

    for col_letter, width, header in headers:
        cell = ws[f"{col_letter}3"]
        cell.value = header
        cell.font = header_font_white
        cell.fill = header_fill
        cell.alignment = center
        cell.border = border
        ws.column_dimensions[col_letter].width = width

    ws.row_dimensions[3].height = 20

    # Данные
    for i, item in enumerate(order_items, start=4):
        item_id = item.get("item_id")

        # EAN13: берём из базы если есть, иначе генерируем по item_id
        barcode = item.get("barcode")
        if not barcode and item_id:
            barcode = generate_ean13_for_item(item_id)

        # Цена закупки: из расчёта, или fallback: price_cny * DEFAULT_CNY_RATE
        cost_price = item.get("cost_price_rub")
        if not cost_price or cost_price == 0:
            price_cny = item.get("price_cny") or 0
            cost_price = round(price_cny * DEFAULT_CNY_RATE, 2)

        # Цена продажи: из базы или fallback: закупка * 2
        sale_price = item.get("sale_price_rub")
        if not sale_price or sale_price == 0:
            sale_price = round(cost_price * 2, 2)

        row_data = [
            item.get("article", ""),           # A: Артикул
            item.get("name_ru", ""),            # B: Наименование
            item.get("quantity", 0),            # C: Количество
            cost_price,                         # D: Цена закупки (₽)
            sale_price,                         # E: Цена продажи (₽)
            barcode or "",                      # F: Штрихкод EAN13
        ]

        for j, value in enumerate(row_data, start=1):
            cell = ws.cell(row=i, column=j, value=value)
            cell.border = border
            cell.alignment = Alignment(vertical="center")
            if j in (3, 4, 5):
                cell.alignment = Alignment(horizontal="center", vertical="center")

        # Чередование строк
        if i % 2 == 0:
            for j in range(1, 7):
                ws.cell(row=i, column=j).fill = PatternFill(
                    start_color="EEF2FF", end_color="EEF2FF", fill_type="solid"
                )

    # Итоговая строка
    last_row = 3 + len(order_items) + 1
    ws.cell(row=last_row, column=1, value="ИТОГО:").font = Font(bold=True)
    total_qty = sum(item.get("quantity", 0) for item in order_items)
    ws.cell(row=last_row, column=3, value=total_qty).font = Font(bold=True)

    # Фиксируем заголовки
    ws.freeze_panes = "A4"

    wb.save(output_path)
    return output_path
