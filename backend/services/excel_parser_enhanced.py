"""
Улучшенный парсер Excel накладных от китайских поставщиков.
Поддерживает автораспознавание колонок по ключевым словам (CN/EN/RU) и извлечение встроенных изображений.
"""
import os
import shutil
import zipfile
import time
import xml.etree.ElementTree as ET
from typing import Optional, Dict, List, Tuple
from pathlib import Path
import re


def _extract_images_from_xlsx(file_path: str, order_id: int = None, data_row_offset: int = 8) -> dict:
    """
    Извлекает картинки из xlsx-файла и сохраняет их в uploads/images/{order_id}_{article}_{index}.jpg
    Возвращает dict: {item_index: (image_path, tmp_image_path)}
    """
    result = {}
    try:
        with zipfile.ZipFile(file_path, 'r') as zf:
            names = zf.namelist()

            # Проверяем наличие drawing
            drawing_path = None
            for n in names:
                if 'drawings/drawing1.xml' in n and '_rels' not in n:
                    drawing_path = n
                    break
            if not drawing_path:
                return result

            rels_path = drawing_path.replace('drawings/drawing1.xml', 'drawings/_rels/drawing1.xml.rels')
            if rels_path not in names:
                return result

            # Парсим rels: rId → image filename
            with zf.open(rels_path) as f:
                rels_tree = ET.parse(f)
            rels_root = rels_tree.getroot()
            # Namespace-agnostic parsing
            rid_to_file = {}
            for elem in rels_root.iter():
                if elem.tag.endswith('}Relationship') or elem.tag == 'Relationship':
                    rid = elem.get('Id')
                    target = elem.get('Target')
                    if rid and target:
                        # Target может быть ../media/imageN.jpeg → нормализуем
                        # base: xl/drawings/ → ../media/ → xl/media/
                        if target.startswith('../'):
                            target = 'xl/' + target[3:]
                        elif not target.startswith('xl/'):
                            target = 'xl/drawings/' + target
                        rid_to_file[rid] = target

            # Парсим drawing: привязка anchor → row и rId
            with zf.open(drawing_path) as f:
                drawing_tree = ET.parse(f)
            drawing_root = drawing_tree.getroot()

            ns = {
                'xdr': 'http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing',
                'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
                'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships',
            }

            # Создаём временную папку
            tmp_dir = f'/tmp/ct_images_{int(time.time())}'
            os.makedirs(tmp_dir, exist_ok=True)

            for anchor in drawing_root.findall('.//xdr:twoCellAnchor', ns) + drawing_root.findall('.//xdr:oneCellAnchor', ns):
                # Получаем строку from row
                from_row_el = anchor.find('xdr:from/xdr:row', ns)
                if from_row_el is None:
                    continue
                row_0indexed = int(from_row_el.text)  # 0-indexed
                # row=3 → item_index=0
                item_index = row_0indexed - data_row_offset  # Данные с data_row_offset (0-based)
                if item_index < 0:
                    continue

                # Получаем rId из blip
                blip = anchor.find('.//a:blip', ns)
                if blip is None:
                    continue
                r_embed = blip.get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed')
                if not r_embed:
                    continue

                # Находим файл картинки
                img_zip_path = rid_to_file.get(r_embed)
                if not img_zip_path or img_zip_path not in names:
                    continue

                # Извлекаем картинку во временную папку
                ext = os.path.splitext(img_zip_path)[1] or '.jpg'
                tmp_img_path = os.path.join(tmp_dir, f'item_{item_index}{ext}')
                with zf.open(img_zip_path) as src, open(tmp_img_path, 'wb') as dst:
                    dst.write(src.read())

                result[item_index] = tmp_img_path

    except Exception as e:
        import logging
        logging.getLogger(__name__).warning(f'Image extraction failed: {e}')

    return result


def _convert_xls_to_xlsx(xls_path: str) -> str | None:
    """Конвертирует XLS в XLSX через LibreOffice. Возвращает путь к XLSX или None."""
    import subprocess
    import glob
    try:
        tmp_dir = f'/tmp/lo_convert_{int(time.time())}'
        os.makedirs(tmp_dir, exist_ok=True)
        result = subprocess.run(
            ['soffice', '--headless', '--convert-to', 'xlsx', '--outdir', tmp_dir, xls_path],
            capture_output=True, text=True, timeout=30
        )
        # Ищем результирующий файл
        pattern = os.path.join(tmp_dir, '*.xlsx')
        files = glob.glob(pattern)
        if files:
            return files[0]
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning(f'LibreOffice conversion failed: {e}')
    return None


def _detect_columns(header_row: List[str]) -> Dict[str, int]:
    """
    Автораспознавание колонок по ключевым словам.
    Возвращает словарь: {'article': col_index, 'name': col_index, ...}
    """
    column_mapping = {}
    header_lower = [str(cell).lower().strip() for cell in header_row]
    print(f"[DEBUG HEADERS] {header_lower[:15]}", flush=True)
    
    # Ключевые слова для каждой колонки
    keywords = {
        'article': ['工厂货号', '型号', 'item no.', 'item no', 'артикул', 'арт', 'article', 'sku', 'код', 'code'],
        'name': ['产品名称', 'название', 'name', 'product', 'товар', '品名', 'наименование', '名称'],
        'boxes': ['箱数', '总箱数', 'ctns', 'коробки', 'boxes', 'кол-во коробок', '件数', 'ктн', 'carton', 'ctn'],
        'per_box': ['每箱数', 'qty/cyn', 'qty/ctн', 'шт/кор', 'per box', 'в коробке', 'pcs/ctn', '装箱量', 'pcs'],
        'quantity': ['总数量', 'всего шт', 'total quantity', 'quantity', 'кол-во', 'количество', 'шт', 'qty', '总件数'],
        'price': ['单价', 'цена', 'price', '¥', 'cny', '价格', 'unit price'],
        'image': ['图片', 'фото', 'photo', 'image', 'изображение'],
        'total': ['金额', '总金额', 'сумма', 'итого', 'tot', 'total']
    }
    
    for col_idx, cell in enumerate(header_lower):
        for col_type, kw_list in keywords.items():
            if col_type in column_mapping:
                continue  # Уже нашли эту колонку
            for keyword in kw_list:
                if keyword in cell:
                    column_mapping[col_type] = col_idx
                    break
    
    return column_mapping


def parse_invoice_excel(file_path: str, order_id: int = None) -> list[dict]:
    """
    Парсит Excel накладную от китайского поставщика.
    Возвращает список позиций с полями: article, name_cn, price_cny, quantity, boxes, per_box, image_path, image_tmp_path
    """
    ext = os.path.splitext(file_path)[1].lower()
    is_xls = ext in ('.xls',) or _is_xls_format(file_path)

    # Для XLS: конвертируем в XLSX через LibreOffice чтобы извлечь фото
    xlsx_path = None
    if is_xls:
        xlsx_path = _convert_xls_to_xlsx(file_path)

    # Извлекаем картинки из XLSX (оригинал или конвертированный)
    images = {}
    target_for_images = xlsx_path if xlsx_path else file_path
    if xlsx_path or ext in ('.xlsx', '.xlsm'):
        try:
            images = _extract_images_from_xlsx(target_for_images)
        except Exception:
            pass

    if is_xls:
        items = _parse_xls(file_path)
    elif ext in ('.xlsx', '.xlsm'):
        items = _parse_xlsx(file_path)
    else:
        # Попробуем оба формата
        try:
            items = _parse_xls(file_path)
        except Exception:
            items = _parse_xlsx(file_path)

    # Привязываем картинки к позициям
    if images:
        for idx, item in enumerate(items):
            if idx in images:
                item['image_tmp_path'] = images[idx]
                # Сохраняем изображение в uploads/images если указан order_id
                if order_id and item.get('article'):
                    try:
                        uploads_dir = Path('/opt/china_tracker/uploads/images')
                        uploads_dir.mkdir(parents=True, exist_ok=True)
                        
                        # Создаем безопасное имя файла
                        article_clean = re.sub(r'[^\w\-]', '_', item['article'])[:50]
                        image_path = uploads_dir / f"{order_id}_{article_clean}_{idx}.jpg"
                        
                        # Копируем временный файл
                        shutil.copy2(images[idx], str(image_path))
                        item['image_path'] = f"images/{order_id}_{article_clean}_{idx}.jpg"
                    except Exception as e:
                        import logging
                        logging.getLogger(__name__).warning(f'Failed to save image: {e}')

    return items


def _is_xls_format(path: str) -> bool:
    """Проверяет сигнатуру файла — старый формат xls (OLE2)"""
    try:
        with open(path, 'rb') as f:
            return f.read(8) == b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'
    except Exception:
        return False


def _parse_xls(file_path: str) -> list[dict]:
    import xlrd
    wb = xlrd.open_workbook(file_path)
    ws = wb.sheet_by_index(0)
    rows = [[str(ws.cell_value(i, j)) for j in range(ws.ncols)] for i in range(ws.nrows)]
    return _extract_items_from_rows(rows)


def _parse_xlsx(file_path: str) -> list[dict]:
    import openpyxl
    wb = openpyxl.load_workbook(file_path, data_only=True)
    ws = wb.active
    rows = []
    for row in ws.iter_rows(values_only=True):
        rows.append([str(v) if v is not None else '' for v in row])
    return _extract_items_from_rows(rows)


def _extract_items_from_rows(rows: list[list[str]]) -> list[dict]:
    """
    Улучшенный парсер строк с автораспознаванием колонок.
    """
    # Ищем строку-заголовок
    header_row_idx = None
    column_mapping = {}
    
    for i, row in enumerate(rows):
        if len(row) < 3:  # Слишком мало колонок для заголовка
            continue
            
        # Пробуем распознать заголовок
        mapping = _detect_columns(row)
        print(f"[MAPPING row {i}] found={list(mapping.keys())} row_preview={row[:5]}", flush=True)
        if len(mapping) >= 2:  # Нашли хотя бы 2 колонки
            header_row_idx = i
            column_mapping = mapping
            print(f"[MAPPING SELECTED row {i}] mapping={mapping}", flush=True)
            break
    
    if header_row_idx is None:
        # Fallback: используем старую логику
        return _extract_by_heuristic(rows)
    
    items = []
    for i in range(header_row_idx + 1, len(rows)):
        row = rows[i]
        if not row or all(c == '' for c in row):
            continue
        
        # Извлекаем данные по найденным колонкам
        article = ''
        if 'article' in column_mapping:
            col_idx = column_mapping['article']
            if col_idx < len(row):
                article = row[col_idx].strip()
        
        name_cn = ''
        if 'name' in column_mapping:
            col_idx = column_mapping['name']
            if col_idx < len(row):
                name_cn = row[col_idx].strip()
        
        # Если не нашли название в колонке name, ищем в других нечисловых ячейках
        if not name_cn:
            import re as _re
            for j, cell in enumerate(row):
                cell = cell.strip()
                # Пропускаем: числа, размеры (14*8.5*11.5), артикул, служебные слова
                if not cell or _is_number(cell) or len(cell) <= 1 or cell == article:
                    continue
                if cell.upper() in ('NO LOGO', 'DELIT'):
                    continue
                # Пропускаем размеры вида "14*8.5*11.5" или "10x10x5"
                if _re.match(r'^[\d\.\*xXхХ\s]+$', cell):
                    continue
                name_cn = cell
                break
        
        # Извлекаем числовые значения
        price = None
        if 'price' in column_mapping:
            col_idx = column_mapping['price']
            if col_idx < len(row):
                price = _to_float(row[col_idx])
        
        boxes = None
        if 'boxes' in column_mapping:
            col_idx = column_mapping['boxes']
            if col_idx < len(row):
                boxes = _to_float(row[col_idx])
        
        per_box = None
        if 'per_box' in column_mapping:
            col_idx = column_mapping['per_box']
            if col_idx < len(row):
                per_box = _to_float(row[col_idx])
        
        quantity = None
        if 'quantity' in column_mapping:
            col_idx = column_mapping['quantity']
            if col_idx < len(row):
                quantity = _to_float(row[col_idx])
        
        total_cny = None
        if 'total' in column_mapping:
            col_idx = column_mapping['total']
            if col_idx < len(row):
                total_cny = _to_float(row[col_idx])
        
        # Проверяем обязательные поля
        if not price or price <= 0:
            continue
        
        # Рассчитываем количество если не нашли
        if not quantity or quantity <= 0:
            if boxes is not None and per_box is not None:
                quantity = int(boxes * per_box)
            elif boxes is not None:
                quantity = int(boxes)
            elif per_box is not None:
                quantity = int(per_box)
            else:
                continue
        
        if quantity <= 0:
            continue
        
        # Рассчитываем итог если не нашли
        if not total_cny or total_cny <= 0:
            total_cny = round(quantity * price, 2)
        
        # Извлекаем артикул из названия если не нашли (формат SY123)
        if not article and name_cn:
            m = re.match(r'^(SY\d+\w*)', name_cn.strip(), re.IGNORECASE)
            if m:
                article = m.group(1)
        
        # Пропускаем удалённые позиции
        last_cell = row[-1].strip() if row else ''
        if last_cell.upper() in ('DELIT', 'DELETE', 'DELETED'):
            continue
        
        items.append({
            'article': article,
            'name_cn': name_cn,
            'name_ru': '',
            'price_cny': round(price, 2),
            'quantity': int(quantity),
            'boxes': int(boxes) if boxes else None,
            'ctn': int(boxes) if boxes else None,
            'per_box': int(per_box) if per_box else None,
            'box_qty': int(per_box) if per_box else None,
            'total_cny': round(total_cny, 2),
        })
    
    return items


def _extract_by_heuristic(rows: list[list[str]]) -> list[dict]:
    """Эвристика если не нашли заголовок"""
    items = []
    for row in rows:
        nums = []
        texts = []
        for cell in row:
            cell = cell.strip()
            if _is_number(cell):
                nums.append(float(cell.replace(',', '')))
            elif cell and len(cell) > 1:
                texts.append(cell)
        
        # Ищем строку с ценой и количеством (2+ числа)
        if len(nums) >= 2:
            price = min(nums)  # обычно цена меньше
            qty = max(v for v in nums if v != price and v == int(v))
            if qty and price:
                items.append({
                    'article': '',
                    'name_cn': texts[0] if texts else '',
                    'name_ru': '',
                    'price_cny': round(price, 2),
                    'quantity': int(qty),
                    'boxes': None,
                    'per_box': None,
                    'ctn': None,
                    'box_qty': None,
                    'total_cny': round(price * qty, 2),
                })
    return items


def _to_float(val: str) -> Optional[float]:
    try:
        return float(str(val).replace(',', '').strip())
    except (ValueError, AttributeError):
        return None


def _is_number(s: str) -> bool:
    try:
        float(s.replace(',', '').strip())
        return True
    except (ValueError, AttributeError):
        return False
