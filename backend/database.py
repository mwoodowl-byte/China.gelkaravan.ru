# database.py — SQLite база данных
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict, Any

DB_PATH = Path(__file__).parent.parent / "china_tracker.db"


def get_connection():
    """Получить соединение с БД"""
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Инициализация таблиц"""
    conn = get_connection()
    cursor = conn.cursor()
    
    # Миграция: добавляем недостающие колонки в таблицу orders
    try:
        cursor.execute("PRAGMA table_info(orders)")
        existing_columns = [row[1] for row in cursor.fetchall()]
        
        # Список колонок, которые должны быть
        required_columns = [
            ('carrier_tracking', 'TEXT'),
            ('carrier_received_date', 'TEXT'),
            ('yuan_rate', 'REAL'),
            ('agent_commission', 'REAL DEFAULT 3.0'),
            ('weight_kg', 'REAL'),
            ('delivery_usd_per_kg', 'REAL'),
            ('delivery_loading_rub', 'REAL DEFAULT 0'),
            ('boxes_count', 'INTEGER'),
            ('cargo_places', 'INTEGER'),
            ('delivery_tc_rub', 'REAL DEFAULT 0'),
            ('usd_rate', 'REAL'),
            ('total_delivery_rub', 'REAL'),
            ('delivery_pct', 'REAL'),
            ('extra_expenses_rub', 'REAL DEFAULT 0')
        ]
        
        for column_name, column_type in required_columns:
            if column_name not in existing_columns:
                print(f"Добавляем колонку {column_name} в таблицу orders")
                cursor.execute(f"ALTER TABLE orders ADD COLUMN {column_name} {column_type}")
    except Exception as e:
        print(f"Ошибка при миграции таблицы orders: {e}")
    
    # Поставщики
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS suppliers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            wechat_id TEXT,
            agent TEXT DEFAULT 'Учжоу',
            commission_pct REAL DEFAULT 3.0,
            notes TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    
    # Заказы
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            supplier_id INTEGER NOT NULL,
            status TEXT DEFAULT 'created',
            total_cny REAL,
            deposit_pct REAL,
            carrier TEXT,
            tracking_number TEXT,
            notes TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            deposit_paid_at TIMESTAMP,
            full_paid_at TIMESTAMP,
            shipped_at TIMESTAMP,
            received_at TIMESTAMP,
            carrier_tracking TEXT,
            carrier_received_date TEXT,
            yuan_rate REAL,
            agent_commission REAL DEFAULT 3.0,
            weight_kg REAL,
            delivery_usd_per_kg REAL,
            delivery_loading_rub REAL DEFAULT 0,
            boxes_count INTEGER,
            cargo_places INTEGER,
            delivery_tc_rub REAL DEFAULT 0,
            usd_rate REAL,
            total_delivery_rub REAL,
            delivery_pct REAL,
            extra_expenses_rub REAL DEFAULT 0,
            FOREIGN KEY (supplier_id) REFERENCES suppliers(id)
        )
    """)
    
    # Позиции заказа
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS order_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL,
            name_cn TEXT,
            name_ru TEXT NOT NULL,
            article TEXT,
            price_cny REAL NOT NULL,
            quantity INTEGER NOT NULL,
            box_qty INTEGER,
            barcode_ean13 TEXT,
            cost_price_rub REAL,
            sell_price_rub REAL,
            FOREIGN KEY (order_id) REFERENCES orders(id) ON DELETE CASCADE
        )
    """)
    
    # Баланс Учжоу
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS wuzhou_balance (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            operation TEXT NOT NULL,
            amount_cny REAL NOT NULL,
            commission_cny REAL,
            order_id INTEGER,
            description TEXT,
            balance_after REAL NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (order_id) REFERENCES orders(id)
        )
    """)
    
    # Покупка юаней
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS cny_purchases (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            amount_cny REAL NOT NULL,
            rate_rub REAL NOT NULL,
            total_rub REAL NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    
    # Доставка
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS deliveries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL,
            carrier TEXT NOT NULL,
            weight_kg REAL NOT NULL,
            usd_per_kg REAL NOT NULL,
            usd_rate REAL NOT NULL,
            loading_rub REAL DEFAULT 0,
            tk_rub REAL DEFAULT 0,
            total_rub REAL NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (order_id) REFERENCES orders(id)
        )
    """)
    
    # Курсы валют (история)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS currency_rates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            currency_code TEXT NOT NULL DEFAULT 'USD',
            rate REAL NOT NULL,
            source TEXT NOT NULL,
            bank_details TEXT,
            date DATE NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(currency_code, date)
        )
    """)
    
    # Настройки пользователя
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS user_settings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER DEFAULT 1,  -- Для будущей поддержки многопользовательской системы
            setting_key TEXT NOT NULL,
            setting_value TEXT,
            setting_type TEXT DEFAULT 'string',  -- string, number, boolean, json
            category TEXT DEFAULT 'cost_calculation',
            description TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, setting_key)
        )
    """)
    
    # Добавляем настройки по умолчанию
    default_settings = [
        ('cost_usd_rate', '90.0', 'number', 'Курс доллара (USD/RUB)'),
        ('cost_overhead_pct', '10.0', 'number', 'Процент накладных расходов (%)'),
        ('cost_profit_pct', '50.0', 'number', 'Процент прибыли (%)'),
        ('cost_extra_fixed', '0', 'number', 'Дополнительные расходы (фиксированная сумма, ₽)')
    ]
    
    for key, value, type_, desc in default_settings:
        cursor.execute("""
            INSERT OR IGNORE INTO user_settings (user_id, setting_key, setting_value, setting_type, category, description)
            VALUES (1, ?, ?, ?, 'cost_calculation', ?)
        """, (key, value, type_, desc))
    
    # Агенты
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS agents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            wechat_id TEXT,
            wechat_group TEXT,
            commission_pct REAL DEFAULT 3.0,
            balance_cny REAL DEFAULT 0,
            notes TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Маппинги колонок поставщиков (для ручного импорта Excel)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS supplier_mappings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            supplier_name TEXT NOT NULL UNIQUE,
            mapping_json TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    conn.commit()
    conn.close()


# === CRUD Настройки пользователя ===

def get_user_settings(user_id: int = 1, category: str = None) -> dict:
    """Получить все настройки пользователя"""
    conn = get_connection()
    cursor = conn.cursor()
    
    if category:
        cursor.execute("""
            SELECT setting_key, setting_value, setting_type, description 
            FROM user_settings 
            WHERE user_id = ? AND category = ?
        """, (user_id, category))
    else:
        cursor.execute("""
            SELECT setting_key, setting_value, setting_type, description 
            FROM user_settings 
            WHERE user_id = ?
        """, (user_id,))
    
    rows = cursor.fetchall()
    conn.close()
    
    settings = {}
    for row in rows:
        key = row['setting_key']
        value = row['setting_value']
        type_ = row['setting_type']
        
        # Преобразуем значение в правильный тип
        if type_ == 'number':
            try:
                value = float(value) if '.' in value else int(value)
            except:
                value = 0
        elif type_ == 'boolean':
            value = value.lower() in ('true', '1', 'yes')
        elif type_ == 'json':
            try:
                import json
                value = json.loads(value)
            except:
                value = {}
        
        settings[key] = {
            'value': value,
            'type': type_,
            'description': row['description']
        }
    
    return settings

def save_user_setting(setting_key: str, setting_value, user_id: int = 1,
                     setting_type: str = 'string', category: str = 'cost_calculation',
                     description: str = None) -> bool:
    """Сохранить настройку пользователя"""
    conn = get_connection()
    cursor = conn.cursor()
    
    # Преобразуем значение в строку
    if setting_type == 'json':
        import json
        str_value = json.dumps(setting_value)
    else:
        str_value = str(setting_value)
    
    cursor.execute("""
        INSERT OR REPLACE INTO user_settings 
        (user_id, setting_key, setting_value, setting_type, category, description, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
    """, (user_id, setting_key, str_value, setting_type, category, description))
    
    conn.commit()
    conn.close()
    return True

def save_user_settings_batch(user_id: int = 1, settings: dict = None) -> bool:
    """Сохранить несколько настроек пользователя"""
    if not settings:
        return False
    
    conn = get_connection()
    cursor = conn.cursor()
    
    for key, value in settings.items():
        # Определяем тип значения
        if isinstance(value, (int, float)):
            setting_type = 'number'
            str_value = str(value)
        elif isinstance(value, bool):
            setting_type = 'boolean'
            str_value = str(value).lower()
        elif isinstance(value, (dict, list)):
            import json
            setting_type = 'json'
            str_value = json.dumps(value)
        else:
            setting_type = 'string'
            str_value = str(value)
        
        cursor.execute("""
            INSERT OR REPLACE INTO user_settings 
            (user_id, setting_key, setting_value, setting_type, category, updated_at)
            VALUES (?, ?, ?, ?, 'cost_calculation', CURRENT_TIMESTAMP)
        """, (user_id, key, str_value, setting_type))
    
    conn.commit()
    conn.close()
    return True

def reset_user_settings(user_id: int = 1, category: str = 'cost_calculation') -> bool:
    """Сбросить настройки пользователя к заводским значениям"""
    conn = get_connection()
    cursor = conn.cursor()
    
    # Удаляем настройки категории
    cursor.execute("""
        DELETE FROM user_settings 
        WHERE user_id = ? AND category = ?
    """, (user_id, category))
    
    conn.commit()
    conn.close()
    
    # После удаления, при следующем запросе будут возвращены значения по умолчанию
    # (они вставляются при инициализации БД)
    return True

# === CRUD Поставщики ===

def create_supplier(name: str, wechat_id: str = None, wechat_group: str = None, agent: str = "Учжоу", 
                   commission_pct: float = 3.0, notes: str = None) -> int:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO suppliers (name, wechat_id, wechat_group, agent, commission_pct, notes)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (name, wechat_id, wechat_group, agent, commission_pct, notes))
    supplier_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return supplier_id


def get_supplier(supplier_id: int) -> Optional[Dict]:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM suppliers WHERE id = ?", (supplier_id,))
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None


def get_all_suppliers() -> List[Dict]:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM suppliers ORDER BY name")
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]


def update_supplier(supplier_id: int, **kwargs) -> bool:
    if not kwargs:
        return False
    conn = get_connection()
    cursor = conn.cursor()
    fields = ", ".join(f"{k} = ?" for k in kwargs.keys())
    values = list(kwargs.values()) + [supplier_id]
    cursor.execute(f"UPDATE suppliers SET {fields} WHERE id = ?", values)
    conn.commit()
    affected = cursor.rowcount
    conn.close()
    return affected > 0


def delete_supplier(supplier_id: int) -> bool:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM suppliers WHERE id = ?", (supplier_id,))
    conn.commit()
    affected = cursor.rowcount
    conn.close()
    return affected > 0


# === CRUD Заказы ===

def create_order(supplier_id: int, status: str = "created", total_cny: float = None, order_date: str = None,
                deposit_pct: float = None, yuan_rate: float = None,
                agent_commission: float = 3.0, notes: str = None,
                boxes_count: int = None, cargo_places: int = None) -> int:
    conn = get_connection()
    cursor = conn.cursor()
    now = datetime.now().isoformat()
    cursor.execute("""
        INSERT INTO orders (supplier_id, status, total_cny, deposit_pct, yuan_rate, agent_commission, notes, boxes_count, cargo_places, order_date, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (supplier_id, status, total_cny, deposit_pct, yuan_rate, agent_commission, notes, boxes_count, cargo_places, order_date or now, now, now))
    conn.commit()
    order_id = cursor.lastrowid
    conn.close()
    return order_id


def get_order(order_id: int) -> Optional[Dict]:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT o.*, s.name as supplier_name, (SELECT COUNT(*) FROM order_items oi WHERE oi.order_id = o.id) as items_count 
        FROM orders o 
        JOIN suppliers s ON o.supplier_id = s.id 
        WHERE o.id = ?
    """, (order_id,))
    row = cursor.fetchone()
    if not row:
        conn.close()
        return None
    
    order = dict(row)
    
    # Получаем позиции
    cursor.execute("SELECT * FROM order_items WHERE order_id = ?", (order_id,))
    items = [dict(r) for r in cursor.fetchall()]
    order['items'] = items

    # Пересчитываем total_cny из позиций если не задано вручную (0 или None)
    if not order.get('total_cny') and items:
        calc = sum((i.get('price_cny') or 0) * (i.get('quantity') or 0) for i in items)
        if calc > 0:
            order['total_cny'] = calc

    conn.close()
    return order


def get_orders(status: str = None, supplier_id: int = None, limit: int = 50) -> List[Dict]:
    conn = get_connection()
    cursor = conn.cursor()
    
    query = """
        SELECT o.*, s.name as supplier_name,
            (SELECT COUNT(*) FROM order_items oi WHERE oi.order_id = o.id) as items_count,
            (SELECT SUM(oi.price_cny * oi.quantity) FROM order_items oi WHERE oi.order_id = o.id) as calc_total_cny
        FROM orders o 
        JOIN suppliers s ON o.supplier_id = s.id 
        WHERE 1=1
    """
    params = []
    
    if status:
        query += " AND o.status = ?"
        params.append(status)
    if supplier_id:
        query += " AND o.supplier_id = ?"
        params.append(supplier_id)
    
    query += " ORDER BY o.created_at DESC LIMIT ?"
    params.append(limit)
    
    cursor.execute(query, params)
    rows = cursor.fetchall()
    conn.close()
    result = []
    for row in rows:
        d = dict(row)
        if not d.get('total_cny') and d.get('calc_total_cny'):
            d['total_cny'] = d['calc_total_cny']
        result.append(d)
    return result


def get_active_orders() -> List[Dict]:
    """Получить активные заказы (не полученные)"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT o.*, s.name as supplier_name,
            (SELECT COUNT(*) FROM order_items oi WHERE oi.order_id = o.id) as items_count,
            (SELECT SUM(oi.price_cny * oi.quantity) FROM order_items oi WHERE oi.order_id = o.id) as calc_total_cny
        FROM orders o 
        JOIN suppliers s ON o.supplier_id = s.id 
        WHERE o.status != 'received'
        ORDER BY o.created_at DESC
    """)
    rows = cursor.fetchall()
    conn.close()
    result = []
    for row in rows:
        d = dict(row)
        if not d.get('total_cny') and d.get('calc_total_cny'):
            d['total_cny'] = d['calc_total_cny']
        result.append(d)
    return result


def get_all_orders() -> List[Dict]:
    """Получить все заказы включая полученные"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT o.*, s.name as supplier_name,
            (SELECT COUNT(*) FROM order_items oi WHERE oi.order_id = o.id) as items_count,
            (SELECT SUM(oi.price_cny * oi.quantity) FROM order_items oi WHERE oi.order_id = o.id) as calc_total_cny
        FROM orders o 
        LEFT JOIN suppliers s ON o.supplier_id = s.id 
        ORDER BY o.created_at DESC
    """)
    rows = cursor.fetchall()
    conn.close()
    result = []
    for row in rows:
        d = dict(row)
        if not d.get('total_cny') and d.get('calc_total_cny'):
            d['total_cny'] = d['calc_total_cny']
        result.append(d)
    return result


def update_order(order_id: int, **kwargs) -> bool:
    if not kwargs:
        return False
    
    # Автоматически ставим даты при смене статуса
    if 'status' in kwargs:
        status = kwargs['status']
        now = datetime.now().isoformat()
        if status == 'deposit_paid':
            kwargs['deposit_paid_at'] = now
        elif status in ('shipped', 'shipped_cn', 'shipped_ru'):
            kwargs['shipped_at'] = now
        elif status == 'received':
            kwargs['received_at'] = now
    
    conn = get_connection()
    cursor = conn.cursor()
    fields = ", ".join(f"{k} = ?" for k in kwargs.keys())
    values = list(kwargs.values()) + [order_id]
    cursor.execute(f"UPDATE orders SET {fields} WHERE id = ?", values)
    conn.commit()
    affected = cursor.rowcount
    conn.close()
    return affected > 0


def delete_order(order_id: int) -> bool:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM order_items WHERE order_id = ?", (order_id,))
    cursor.execute("DELETE FROM wuzhou_balance WHERE order_id = ?", (order_id,))
    cursor.execute("DELETE FROM payments WHERE order_id = ?", (order_id,))
    cursor.execute("DELETE FROM orders WHERE id = ?", (order_id,))
    conn.commit()
    affected = cursor.rowcount
    conn.close()
    return affected > 0


# === CRUD Позиции заказа ===

def add_order_item(order_id: int, name_ru: str, price_cny: float, quantity: int,
                  name_cn: str = None, article: str = None, box_qty: int = None, ctn: int = None) -> int:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO order_items (order_id, name_cn, name_ru, article, price_cny, quantity, box_qty, ctn)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (order_id, name_cn, name_ru, article, price_cny, quantity, box_qty, ctn))
    conn.commit()
    item_id = cursor.lastrowid
    conn.close()
    return item_id


def get_order_items(order_id: int) -> List[Dict]:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM order_items WHERE order_id = ?", (order_id,))
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]


def update_order_item(item_id: int, **kwargs) -> bool:
    if not kwargs:
        return False
    conn = get_connection()
    cursor = conn.cursor()
    fields = ", ".join(f"{k} = ?" for k in kwargs.keys())
    values = list(kwargs.values()) + [item_id]
    cursor.execute(f"UPDATE order_items SET {fields} WHERE id = ?", values)
    conn.commit()
    affected = cursor.rowcount
    conn.close()
    return affected > 0


# === Баланс Учжоу ===

def get_wuzhou_balance() -> float:
    """Получить текущий баланс"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT balance_after FROM wuzhou_balance ORDER BY id DESC LIMIT 1")
    row = cursor.fetchone()
    conn.close()
    return row['balance_after'] if row else 0.0


def add_wuzhou_operation(operation: str, amount_cny: float, commission_cny: float = None,
                        order_id: int = None, description: str = None,
                        commission_pct: float = None, yuan_rate: float = None,
                        payment_date: str = None) -> int:
    current_balance = get_wuzhou_balance()
    
    if operation == 'deposit':
        new_balance = current_balance + amount_cny
    else:  # payment
        total = amount_cny + (commission_cny or 0)
        new_balance = current_balance - total
    
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO wuzhou_balance (operation, amount_cny, commission_cny, order_id, description, balance_after, commission_pct, yuan_rate, payment_date)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (operation, amount_cny, commission_cny, order_id, description, new_balance, commission_pct, yuan_rate, payment_date))
    conn.commit()
    op_id = cursor.lastrowid
    conn.close()
    return op_id


def get_order_payments(order_id: int) -> list:
    """Получить список оплат по заказу из wuzhou_balance"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT * FROM wuzhou_balance 
        WHERE order_id = ? AND operation IN ('deposit', 'final', 'payment')
        ORDER BY created_at ASC
    """, (order_id,))
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]


def delete_wuzhou_operation(payment_id: int) -> bool:
    """Удалить запись из wuzhou_balance по id"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM wuzhou_balance WHERE id = ?", (payment_id,))
    conn.commit()
    deleted = cursor.rowcount > 0
    conn.close()
    return deleted


def get_wuzhou_history(limit: int = 50) -> List[Dict]:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT * FROM wuzhou_balance ORDER BY created_at DESC LIMIT ?
    """, (limit,))
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]


# === Курсы валют ===

def save_currency_rate(currency_code: str, rate: float, source: str, 
                      bank_details: str = None, date: str = None) -> int:
    """Сохранить курс валюты"""
    if date is None:
        date = datetime.now().date().isoformat()
    
    conn = get_connection()
    cursor = conn.cursor()
    
    # Обновляем если уже есть курс на эту дату
    cursor.execute("""
        INSERT OR REPLACE INTO currency_rates 
        (currency_code, rate, source, bank_details, date)
        VALUES (?, ?, ?, ?, ?)
    """, (currency_code, rate, source, bank_details, date))
    
    conn.commit()
    rate_id = cursor.lastrowid
    conn.close()
    return rate_id


def get_currency_rate(currency_code: str = "USD", date: str = None) -> Optional[Dict]:
    """Получить курс валюты на определённую дату"""
    if date is None:
        date = datetime.now().date().isoformat()
    
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT * FROM currency_rates 
        WHERE currency_code = ? AND date = ?
        ORDER BY created_at DESC LIMIT 1
    """, (currency_code, date))
    
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None


def get_currency_history(currency_code: str = "USD", limit: int = 30) -> List[Dict]:
    """Получить историю курсов"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT * FROM currency_rates 
        WHERE currency_code = ?
        ORDER BY date DESC, created_at DESC
        LIMIT ?
    """, (currency_code, limit))
    
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]


def create_order_item(item_data: Dict) -> int:
    """Создать товар в заказе"""
    conn = get_connection()
    cursor = conn.cursor()
    
    columns = []
    placeholders = []
    values = []
    
    for key, value in item_data.items():
        if value is not None:
            columns.append(key)
            placeholders.append("?")
            values.append(value)
    
    query = f"INSERT INTO order_items ({', '.join(columns)}) VALUES ({', '.join(placeholders)})"
    cursor.execute(query, values)
    conn.commit()
    item_id = cursor.lastrowid
    conn.close()
    return item_id

def get_order_item(item_id: int) -> Optional[Dict]:
    """Получить товар по ID"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM order_items WHERE id = ?", (item_id,))
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None

def get_order_items(order_id: int) -> List[Dict]:
    """Получить все товары заказа"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM order_items WHERE order_id = ? ORDER BY id", (order_id,))
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]



def delete_order_item(item_id: int) -> bool:
    """Удалить товар"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM order_items WHERE id = ?", (item_id,))
    conn.commit()
    success = cursor.rowcount > 0
    conn.close()
    return success


def get_orders_by_status(status: str, days_old: int = None) -> List[Dict]:
    """Получить заказы по статусу с опциональным фильтром по возрасту"""
    conn = get_connection()
    cursor = conn.cursor()
    
    query = """
        SELECT o.*, s.name as supplier_name, (SELECT COUNT(*) FROM order_items oi WHERE oi.order_id = o.id) as items_count 
        FROM orders o
        JOIN suppliers s ON o.supplier_id = s.id
        WHERE o.status = ?
    """
    
    params = [status]
    
    if days_old:
        query += " AND DATE(o.created_at) <= DATE('now', ?)"
        params.append(f"-{days_old} days")
    
    cursor.execute(query, params)
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]


def save_cost_calculation(order_id: int, item_id: int, cost_price_rub: float, sale_price_rub: float = None) -> bool:
    """Сохранить расчёт себестоимости для товара"""
    conn = get_connection()
    cursor = conn.cursor()
    
    if sale_price_rub is not None:
        cursor.execute("""
            UPDATE order_items 
            SET cost_price_rub = ?, sale_price_rub = ?
            WHERE id = ? AND order_id = ?
        """, (cost_price_rub, sale_price_rub, item_id, order_id))
    else:
        cursor.execute("""
            UPDATE order_items 
            SET cost_price_rub = ?
            WHERE id = ? AND order_id = ?
        """, (cost_price_rub, item_id, order_id))
    
    conn.commit()
    affected = cursor.rowcount
    conn.close()
    return affected > 0


def save_order_calculation(order_id: int, calculation_data: Dict) -> bool:
    """Сохранить полный расчёт для заказа"""
    conn = get_connection()
    cursor = conn.cursor()
    
    try:
        # Сохраняем расчёт для каждого товара
        for item in calculation_data.get('items', []):
            cursor.execute("""
                UPDATE order_items 
                SET cost_price_rub = ?, sale_price_rub = ?
                WHERE id = ? AND order_id = ?
            """, (item.get('sebes'), item.get('tsena'), item.get('id'), order_id))
        
        # Обновляем общие данные по заказу
        summary = calculation_data.get('summary', {})
        if summary:
            cursor.execute("""
                UPDATE orders 
                SET total_delivery_rub = ?, delivery_pct = ?
                WHERE id = ?
            """, (
                summary.get('dostavka_gel', 0),
                summary.get('pct_dostavki', 0),
                order_id
            ))
        
        conn.commit()
        return True
    except Exception as e:
        conn.rollback()
        print(f"Ошибка сохранения расчёта: {e}")
        return False
    finally:
        conn.close()


# Инициализация при импорте
init_db()


# === CRUD Перевозчики ===

def create_carrier(name: str, wechat_id: str = None, wechat_group: str = None, notes: str = None) -> int:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO carriers (name, wechat_id, wechat_group, notes)
        VALUES (?, ?, ?, ?)
    """, (name, wechat_id, wechat_group, notes))
    carrier_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return carrier_id


def get_carrier(carrier_id: int):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM carriers WHERE id = ?", (carrier_id,))
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None


def get_all_carriers():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM carriers ORDER BY name")
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]


def update_carrier(carrier_id: int, **kwargs) -> bool:
    if not kwargs:
        return False
    conn = get_connection()
    cursor = conn.cursor()
    fields = ", ".join(f"{k} = ?" for k in kwargs.keys())
    values = list(kwargs.values()) + [carrier_id]
    cursor.execute(f"UPDATE carriers SET {fields} WHERE id = ?", values)
    conn.commit()
    affected = cursor.rowcount
    conn.close()
    return affected > 0


def delete_carrier(carrier_id: int) -> bool:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM carriers WHERE id = ?", (carrier_id,))
    conn.commit()
    affected = cursor.rowcount
    conn.close()
    return affected > 0


# === CRUD Агенты ===

def create_agent(name: str, wechat_id: str = None, wechat_group: str = None,
                 commission_pct: float = 3.0, balance_cny: float = 0, notes: str = None) -> int:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO agents (name, wechat_id, wechat_group, commission_pct, balance_cny, notes)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (name, wechat_id, wechat_group, commission_pct, balance_cny, notes))
    agent_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return agent_id


def get_agent(agent_id: int):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM agents WHERE id = ?", (agent_id,))
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None


def get_all_agents():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM agents ORDER BY name")
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]


def update_agent(agent_id: int, **kwargs) -> bool:
    if not kwargs:
        return False
    conn = get_connection()
    cursor = conn.cursor()
    fields = ", ".join(f"{k} = ?" for k in kwargs.keys())
    values = list(kwargs.values()) + [agent_id]
    cursor.execute(f"UPDATE agents SET {fields} WHERE id = ?", values)
    conn.commit()
    affected = cursor.rowcount
    conn.close()
    return affected > 0


def delete_agent(agent_id: int) -> bool:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM agents WHERE id = ?", (agent_id,))
    conn.commit()
    affected = cursor.rowcount
    conn.close()
    return affected > 0
