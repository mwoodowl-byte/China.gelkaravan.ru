"""
Экспорт Excel для поставщика с добавленными колонками: Stoke name, Barcode, Image
"""
import os
from pathlib import Path
from typing import List, Dict
import openpyxl
from openpyxl.drawing.image import Image as OpenpyxlImage
from openpyxl.utils import get_column_letter
import tempfile


def export_supplier_excel(order_id: int, items: List[Dict]) -> str:
    """
    Создает Excel файл для поставщика с добавленными колонками.
    Возвращает путь к созданному файлу.
    """
    # Создаем новую книгу
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = f"Order_{order_id}"
    
    # Заголовки колонок
    headers = [
        "Артикул",
        "Название", 
        "Кол-во",
        "Цена (¥)",
        "Stoke name",
        "Barcode",
        "Image"
    ]
    
    # Записываем заголовки
    for col_idx, header in enumerate(headers, 1):
        ws.cell(row=1, column=col_idx, value=header)
    
    # Записываем данные
    for row_idx, item in enumerate(items, 2):
        # Основные данные
        ws.cell(row=row_idx, column=1, value=item.get('article', ''))
        ws.cell(row=row_idx, column=2, value=item.get('name_cn', ''))
        ws.cell(row=row_idx, column=3, value=item.get('quantity', 0))
        ws.cell(row=row_idx, column=4, value=item.get('price_cny', 0))
        
        # Stoke name = артикул товара
        ws.cell(row=row_idx, column=5, value=item.get('article', ''))
        
        # Barcode = сгенерированный штрихкод (если есть)
        barcode = item.get('barcode', '')
        if not barcode and item.get('article'):
            # Генерируем EAN13 на основе артикула
            barcode = _generate_ean13_from_article(item['article'])
        ws.cell(row=row_idx, column=6, value=barcode)
        
        # Image = встроенное изображение (если есть)
        image_path = item.get('image_path')
        if image_path:
            full_path = Path('/opt/china_tracker') / image_path.lstrip('/')
            if full_path.exists() and full_path.is_file():
                try:
                    img = OpenpyxlImage(str(full_path))
                    # Масштабируем изображение
                    img.width = 80
                    img.height = 80
                    # Добавляем изображение в ячейку G
                    ws.add_image(img, f'G{row_idx}')
                    # Устанавливаем высоту строки
                    ws.row_dimensions[row_idx].height = 60
                except Exception as e:
                    print(f"Warning: Could not add image {image_path}: {e}")
    
    # Настраиваем ширину колонок
    column_widths = {
        'A': 15,  # Артикул
        'B': 30,  # Название
        'C': 10,  # Кол-во
        'D': 12,  # Цена
        'E': 15,  # Stoke name
        'F': 20,  # Barcode
        'G': 15,  # Image
    }
    
    for col_letter, width in column_widths.items():
        ws.column_dimensions[col_letter].width = width
    
    # Сохраняем во временный файл
    temp_dir = tempfile.gettempdir()
    output_path = os.path.join(temp_dir, f"supplier_order_{order_id}.xlsx")
    wb.save(output_path)
    
    return output_path


def _generate_ean13_from_article(article: str) -> str:
    """
    Генерирует EAN13 код на основе артикула.
    Использует первые 12 символов артикула + контрольная сумма.
    """
    import hashlib
    
    # Создаем числовое представление артикула
    article_hash = hashlib.md5(article.encode()).hexdigest()
    # Берем первые 12 цифр из хеша
    numeric_str = ''.join(filter(str.isdigit, article_hash))[:12]
    
    # Если цифр недостаточно, дополняем нулями
    if len(numeric_str) < 12:
        numeric_str = numeric_str.ljust(12, '0')
    
    # Вычисляем контрольную сумму для EAN13
    def calculate_ean13_check_digit(code12: str) -> int:
        sum_odd = sum(int(code12[i]) for i in range(0, 12, 2))
        sum_even = sum(int(code12[i]) for i in range(1, 12, 2))
        total = sum_odd * 3 + sum_even
        return (10 - (total % 10)) % 10
    
    check_digit = calculate_ean13_check_digit(numeric_str)
    return numeric_str + str(check_digit)