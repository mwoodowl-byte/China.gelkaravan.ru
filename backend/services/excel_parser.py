"""
Парсер Excel накладных от китайских поставщиков.
Поддерживает форматы .xls и .xlsx.
"""
import os
import shutil
import zipfile
import time
import xml.etree.ElementTree as ET
from typing import Optional


def _extract_images_from_xlsx(file_path: str) -> dict:
    """
    Извлекает картинки из xlsx-файла.
    Возвращает dict: {item_index: tmp_image_path}
    item_index = row - 3 (header на rows 0-2, row=3 → index=0)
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
                item_index = row_0indexed - 3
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


def parse_invoice_excel(file_path: str) -> list[dict]:
    """
    Парсит Excel накладную от китайского поставщика.
    Возвращает список позиций с полями: article, name_cn, price_cny, quantity, total_cny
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
    return _extract_items_from_rows(
        [[str(ws.cell_value(i, j)) for j in range(ws.ncols)] for i in range(ws.nrows)]
    )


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
    Универсальный парсер строк.
    Ищет строку-заголовок с ключевыми словами, затем парсит данные.
    """
    # Ключевые слова заголовков (CN и RU + форматы поставщика)
    NAME_KEYWORDS = ['name', '品名', 'наименование', 'товар', '名称']
    CTN_KEYWORDS = ['ctn', 'carton', '件数', 'коробок', 'ктн', '箱数']
    PCS_KEYWORDS = ['pcs', '装箱量', '每箱数', 'pcs/ctn', 'шт/кор']
    TOTAL_QTY_KEYWORDS = ['qty', 'quantity', '总数量', '总件数', 'кол-во', 'количество', 'шт']
    PRICE_KEYWORDS = ['price', '单价', '价格', 'unit price', 'цена', '¥']
    TOTAL_KEYWORDS = ['tot', 'total', '金额', '总金额', 'сумма', 'итого']
    ARTICLE_KEYWORDS = ['货号', '型号', 'article', 'sku', 'артикул', '工厂货号', '编号']

    header_row_idx = None
    name_col = ctn_col = pcs_col = total_qty_col = price_col = article_col = total_col = None

    for i, row in enumerate(rows):
        row_lower = [c.lower().strip() for c in row]

        found_price = False
        found_qty = False

        for j, cell in enumerate(row_lower):
            if any(kw in cell for kw in NAME_KEYWORDS):
                name_col = j
            # CTN: точное совпадение для китайских иероглифов чтобы 箱数 не захватывал 每箱数
            if any(kw == cell for kw in ['箱数', 'ctn', 'carton', '件数', 'коробок', 'ктн']):
                ctn_col = j
            if any(kw in cell for kw in PCS_KEYWORDS):
                if ctn_col is None or j != ctn_col:
                    pcs_col = j
            if any(kw in cell for kw in TOTAL_QTY_KEYWORDS):
                if ctn_col is None or j != ctn_col:
                    total_qty_col = j
                    found_qty = True
            if any(kw in cell for kw in PRICE_KEYWORDS):
                price_col = j
                found_price = True
            if any(kw in cell for kw in TOTAL_KEYWORDS) and total_col is None:
                total_col = j
            if any(kw in cell for kw in ARTICLE_KEYWORDS):
                article_col = j

        if found_price and (found_qty or ctn_col is not None):
            header_row_idx = i
            break

    if header_row_idx is None:
        # Fallback: пробуем найти строки где есть числа в нескольких колонках
        return _extract_by_heuristic(rows)

    items = []
    for i in range(header_row_idx + 1, len(rows)):
        row = rows[i]
        if not row or all(c == '' for c in row):
            continue

        try:
            price = _to_float(row[price_col]) if price_col is not None and price_col < len(row) else None
        except (ValueError, IndexError):
            price = None

        if not price or price <= 0:
            continue

        # Получаем количество
        ctn = _to_float(row[ctn_col]) if ctn_col is not None and ctn_col < len(row) else None
        pcs = _to_float(row[pcs_col]) if pcs_col is not None and pcs_col < len(row) else None
        total_qty = _to_float(row[total_qty_col]) if total_qty_col is not None and total_qty_col < len(row) else None

        ctn_count = int(ctn) if ctn is not None else None
        box_qty = int(pcs) if pcs is not None else None

        # Приоритет: total_qty (总数量) > ctn*pcs > ctn > pcs
        if total_qty is not None and total_qty > 0:
            quantity = int(total_qty)
        elif ctn is not None and pcs is not None:
            quantity = int(ctn * pcs)
        elif ctn is not None:
            quantity = int(ctn)
        elif pcs is not None:
            quantity = int(pcs)
        else:
            continue

        if quantity <= 0:
            continue

        # Артикул
        article = ''
        if article_col is not None and article_col < len(row):
            article = row[article_col].strip()

        # Название — из name_col или первая нечисловая ячейка
        name_cn = ''
        if name_col is not None and name_col < len(row):
            name_cn = row[name_col].strip()
        if not name_cn:
            for j, cell in enumerate(row):
                cell = cell.strip()
                if cell and not _is_number(cell) and len(cell) > 1 and cell != article and cell.upper() not in ('NO LOGO', 'DELIT'):
                    name_cn = cell
                    break

        # Пропускаем удалённые позиции
        last_cell = row[-1].strip() if row else ''
        if last_cell.upper() in ('DELIT', 'DELETE', 'DELETED'):
            continue

        # Итог
        total_cny = _to_float(row[total_col]) if total_col is not None and total_col < len(row) else None
        if not total_cny or total_cny <= 0:
            total_cny = round(quantity * price, 2)

        # Извлекаем артикул из названия если не нашли (формат SY123)
        import re
        if not article and name_cn:
            m = re.match(r'^(SY\d+\w*)', name_cn.strip(), re.IGNORECASE)
            if m:
                article = m.group(1)

        items.append({
            'article': article,
            'name_cn': name_cn,
            'name_ru': '',
            'price_cny': round(price, 2),
            'quantity': quantity,
            'box_qty': box_qty,
            'ctn': ctn_count,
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
        float(s.replace(',', ''))
        return True
    except ValueError:
        return False
