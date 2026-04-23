# main.py — FastAPI приложение Китай-трекер
import os
from fastapi import FastAPI, HTTPException, Request, UploadFile, File
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware
from pathlib import Path
from typing import Optional, List
from datetime import datetime
import openpyxl
import io
import re

import database as db
from models import OrderStatus
from pydantic import BaseModel

# Импорт модуля для генерации штрихкодов 2026
import sys
sys.path.insert(0, str(Path(__file__).parent))
try:
    from barcode_2026 import generate_unique_barcode, create_barcode, get_barcode_info, barcode_exists
except ImportError:
    # Функции-заглушки для случая, если модуль не найден
    def generate_unique_barcode():
        return "2026000000000"
    
    def create_barcode(order_item_id, barcode=None):
        return {"barcode": barcode or generate_unique_barcode(), "order_item_id": order_item_id}
    
    def get_barcode_info(barcode):
        return None
    
    def barcode_exists(barcode):
        return False

try:
    from services.ocr import recognize_invoice as _recognize_invoice
    OCR_AVAILABLE = True
except ImportError:
    OCR_AVAILABLE = False

# Pydantic модели
class SupplierCreate(BaseModel):
    name: str
    wechat_id: Optional[str] = None
    notes: Optional[str] = None
    agent: Optional[str] = "Учжоу"
    commission_pct: Optional[float] = 3.0
    wechat_group: Optional[str] = None

class CarrierCreate(BaseModel):
    name: str
    wechat_id: Optional[str] = None
    wechat_group: Optional[str] = None
    notes: Optional[str] = None


class Supplier(BaseModel):
    id: int
    name: str
    wechat_id: Optional[str] = None
    notes: Optional[str] = None
    created_at: datetime

class OrderCreate(BaseModel):
    supplier_id: int
    total_cny: float = 0
    yuan_rate: Optional[float] = None
    agent_commission: float = 3
    carrier: Optional[str] = None
    weight_kg: Optional[float] = None
    delivery_usd_per_kg: Optional[float] = None
    delivery_loading_rub: Optional[float] = None
    boxes_count: Optional[int] = None      # Количество коробок
    cargo_places: Optional[int] = None     # Количество грузовых мест
    order_date: Optional[str] = None       # Дата заказа (когда заказал у поставщика)
    notes: Optional[str] = None

class OrderUpdate(BaseModel):
    status: Optional[OrderStatus] = None
    total_cny: Optional[float] = None
    yuan_rate: Optional[float] = None
    agent_commission: Optional[float] = None
    carrier: Optional[str] = None
    weight_kg: Optional[float] = None
    delivery_usd_per_kg: Optional[float] = None
    delivery_loading_rub: Optional[float] = None
    delivery_tc_rub: Optional[float] = None      # ТК Москва-Новороссийск
    usd_rate: Optional[float] = None             # Курс $ на дату прихода
    extra_expenses_rub: Optional[float] = None   # Дополнительные расходы
    boxes_count: Optional[int] = None      # Количество коробок
    cargo_places: Optional[int] = None     # Количество грузовых мест
    order_date: Optional[str] = None       # Дата заказа
    carrier_tracking: Optional[str] = None       # Номер накладной
    carrier_received_date: Optional[str] = None  # Дата получения
    notes: Optional[str] = None                   # Заметки

class WuzhouBalanceCreate(BaseModel):
    order_id: int
    amount_cny: float
    payment_date: datetime
    notes: Optional[str] = None

class OrderItemCreate(BaseModel):
    order_id: int
    name_cn: Optional[str] = None
    name_ru: str
    article: Optional[str] = None
    barcode: Optional[str] = None
    price_cny: float
    quantity: int
    box_qty: Optional[int] = None
    cost_price_rub: Optional[float] = None
    sale_price_rub: Optional[float] = None
    markup_pct: Optional[float] = None
    image_path: Optional[str] = None

class OrderItemUpdate(BaseModel):
    name_cn: Optional[str] = None
    name_ru: Optional[str] = None
    article: Optional[str] = None
    barcode: Optional[str] = None
    price_cny: Optional[float] = None
    quantity: Optional[int] = None
    box_qty: Optional[int] = None
    cost_price_rub: Optional[float] = None
    sale_price_rub: Optional[float] = None
    markup_pct: Optional[float] = None
    image_path: Optional[str] = None


# === Модели для штрихкодов ===

class BarcodeGenerateRequest(BaseModel):
    order_item_id: int

class BarcodeResponse(BaseModel):
    barcode: str
    order_item_id: int
    created_at: datetime




app = FastAPI(
    title="Китай-трекер",
    description="Система учёта закупок из Китая",
    version="1.0.0"
)

# CORS для фронтенда
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Статика (фронтенд)
FRONTEND_DIR = Path(__file__).parent.parent / "frontend"
if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")
    UPLOADS_DIR = Path(__file__).parent.parent / "uploads"
    if UPLOADS_DIR.exists():
        app.mount("/uploads", StaticFiles(directory=UPLOADS_DIR), name="uploads")


# === Главная страница ===

@app.get("/", response_class=HTMLResponse)
async def root():
    index_path = FRONTEND_DIR / "index.html"
    if index_path.exists():
        return FileResponse(index_path)
    return HTMLResponse("<h1>🇨🇳 Китай-трекер API</h1><p>Фронтенд в разработке</p>")


# === Страница заказа ===

@app.get("/order.html", response_class=HTMLResponse)
async def order_page():
    order_path = FRONTEND_DIR / "order.html"
    if order_path.exists():
        return FileResponse(order_path)
    return HTMLResponse("<h1>Страница заказа</h1><p>Файл order.html не найден</p>")


# === API Поставщики ===

@app.get("/api/suppliers")
async def list_suppliers():
    """Список всех поставщиков"""
    return db.get_all_suppliers()


@app.post("/api/suppliers")
async def create_supplier(supplier: SupplierCreate):
    """Создать поставщика"""
    supplier_id = db.create_supplier(
        name=supplier.name,
        wechat_id=supplier.wechat_id,
        wechat_group=supplier.wechat_group,
        agent=supplier.agent,
        commission_pct=supplier.commission_pct,
        notes=supplier.notes
    )
    return {"id": supplier_id, "message": "Поставщик создан"}


@app.get("/api/suppliers/{supplier_id}")
async def get_supplier(supplier_id: int):
    """Получить поставщика"""
    supplier = db.get_supplier(supplier_id)
    if not supplier:
        raise HTTPException(status_code=404, detail="Поставщик не найден")
    return supplier


@app.put("/api/suppliers/{supplier_id}")
async def update_supplier(supplier_id: int, supplier: SupplierCreate):
    """Обновить поставщика"""
    success = db.update_supplier(
        supplier_id,
        name=supplier.name,
        wechat_id=supplier.wechat_id,
        wechat_group=supplier.wechat_group,
        agent=supplier.agent,
        commission_pct=supplier.commission_pct,
        notes=supplier.notes
    )
    if not success:
        raise HTTPException(status_code=404, detail="Поставщик не найден")
    return {"message": "Поставщик обновлён"}


@app.delete("/api/suppliers/{supplier_id}")
async def delete_supplier(supplier_id: int):
    """Удалить поставщика"""
    success = db.delete_supplier(supplier_id)
    if not success:
        raise HTTPException(status_code=404, detail="Поставщик не найден")
    return {"message": "Поставщик удалён"}


# === API Заказы ===

@app.get("/api/orders")
async def list_orders(status: Optional[str] = None, supplier_id: Optional[int] = None, 
                     limit: int = 50):
    """Список заказов с фильтрами"""
    return db.get_orders(status=status, supplier_id=supplier_id, limit=limit)


@app.get("/api/orders/active")
async def list_active_orders():
    """Список активных заказов (не полученных)"""
    return db.get_active_orders()


@app.post("/api/orders")
async def create_order(order: OrderCreate):
    """Создать заказ"""
    order_id = db.create_order(
        order_date=getattr(order, "order_date", None),
        supplier_id=order.supplier_id,
        status="created",
        total_cny=getattr(order, 'total_cny', 0) or 0,
        deposit_pct=getattr(order, 'deposit_pct', None),
        yuan_rate=getattr(order, 'yuan_rate', None),
        notes=getattr(order, 'notes', None),
        boxes_count=getattr(order, 'boxes_count', None),
        cargo_places=getattr(order, 'cargo_places', None)
    )
    
    # Добавляем позиции если есть
    if getattr(order, "items", None):
        for item in order.items:
            db.add_order_item(
                order_id=order_id,
                name_ru=item.name_ru,
                name_cn=item.name_cn,
                article=item.article,
                price_cny=item.price_cny,
                quantity=item.quantity,
                box_qty=item.box_qty
            )
    
    return {"id": order_id, "message": "Заказ создан"}


@app.get("/api/orders/{order_id}")
async def get_order(order_id: int):
    """Получить заказ с позициями"""
    order = db.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")
    return order


@app.put("/api/orders/{order_id}")
async def update_order(order_id: int, update: OrderUpdate):
    """Обновить заказ"""
    update_data = {}
    if update.status:
        update_data['status'] = update.status.value
    if update.total_cny is not None:
        update_data['total_cny'] = update.total_cny
    if update.yuan_rate is not None:
        update_data['yuan_rate'] = update.yuan_rate
    if update.carrier is not None:
        update_data['carrier'] = update.carrier
    if update.weight_kg is not None:
        update_data['weight_kg'] = update.weight_kg
    if update.delivery_usd_per_kg is not None:
        update_data['delivery_usd_per_kg'] = update.delivery_usd_per_kg
    if update.delivery_loading_rub is not None:
        update_data['delivery_loading_rub'] = update.delivery_loading_rub
    if update.delivery_tc_rub is not None:
        update_data['delivery_tc_rub'] = update.delivery_tc_rub
    if update.usd_rate is not None:
        update_data['usd_rate'] = update.usd_rate
    if update.boxes_count is not None:
        update_data['boxes_count'] = update.boxes_count
    if update.cargo_places is not None:
        update_data['cargo_places'] = update.cargo_places
    if update.carrier_tracking is not None:
        update_data['carrier_tracking'] = update.carrier_tracking
    if update.carrier_received_date is not None:
        update_data['carrier_received_date'] = update.carrier_received_date
    if update.notes is not None:
        update_data['notes'] = update.notes
    
    success = db.update_order(order_id, **update_data)
    if not success:
        raise HTTPException(status_code=404, detail="Заказ не найден")
    return {"message": "Заказ обновлён"}


@app.put("/api/orders/{order_id}/status")
async def update_order_status(order_id: int, status: str, carrier: Optional[str] = None,
                              tracking_number: Optional[str] = None):
    """Быстрое обновление статуса"""
    update_data = {'status': status}
    if carrier:
        update_data['carrier'] = carrier
    if tracking_number:
        update_data['tracking_number'] = tracking_number
    
    success = db.update_order(order_id, **update_data)
    if not success:
        raise HTTPException(status_code=404, detail="Заказ не найден")
    return {"message": f"Статус изменён на {status}"}


@app.delete("/api/orders/{order_id}")
async def delete_order(order_id: int):
    """Удалить заказ"""
    success = db.delete_order(order_id)
    if not success:
        raise HTTPException(status_code=404, detail="Заказ не найден")
    return {"message": "Заказ удалён"}


# === API Позиции заказа ===

@app.post("/api/orders/{order_id}/items")
async def add_item(order_id: int, name_ru: str, price_cny: float, quantity: int,
                  name_cn: Optional[str] = None, article: Optional[str] = None,
                  box_qty: Optional[int] = None):
    """Добавить позицию в заказ"""
    item_id = db.add_order_item(
        order_id=order_id,
        name_ru=name_ru,
        name_cn=name_cn,
        article=article,
        price_cny=price_cny,
        quantity=quantity,
        box_qty=box_qty
    )
    return {"id": item_id, "message": "Позиция добавлена"}


@app.get("/api/orders/{order_id}/items")
async def get_items(order_id: int):
    """Получить позиции заказа"""
    return db.get_order_items(order_id)

@app.put("/api/items/{item_id}")
async def update_item(item_id: int, item: OrderItemUpdate):
    """Обновить позицию"""
    success = db.update_order_item(item_id, **item.dict(exclude_unset=True))
    if not success:
        raise HTTPException(status_code=404, detail="Позиция не найдена")
    return {"message": "Позиция обновлена"}

@app.delete("/api/items/{item_id}")
async def delete_item(item_id: int):
    """Удалить позицию"""
    success = db.delete_order_item(item_id)
    if not success:
        raise HTTPException(status_code=404, detail="Позиция не найдена")
    return {"message": "Позиция удалена"}


@app.post("/api/orders/{order_id}/clear-items")
async def clear_order_items(order_id: int):
    """Удалить все позиции из заказа"""
    items = db.get_order_items(order_id)
    count = 0
    for item in items:
        db.delete_order_item(item["id"])
        count += 1
    try:
        db.update_order(order_id, total_cny=0)
    except Exception:
        pass
    return {"deleted": count, "message": f"Удалено {count} позиций"}


@app.post("/api/items/{item_id}/image")
async def upload_item_image(item_id: int, file: UploadFile = File(...)):
    """Загрузить фото для товара"""
    import uuid
    import shutil
    
    # Проверяем товар
    item = db.get_order_item(item_id)
    if not item:
        raise HTTPException(status_code=404, detail="Товар не найден")
    
    # Проверяем файл
    fname = file.filename or "image.jpg"
    ext = os.path.splitext(fname)[1].lower()
    if ext not in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
        raise HTTPException(status_code=400, detail="Только изображения JPG/PNG/WEBP/GIF")
    
    # Создаём директорию для изображений
    images_dir = Path(__file__).parent.parent / "uploads" / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    
    # Генерируем уникальное имя файла
    unique_name = f"item_{item_id}_{uuid.uuid4().hex[:8]}{ext}"
    file_path = images_dir / unique_name
    
    # Сохраняем файл
    with open(file_path, "wb") as buffer:
        content = await file.read()
        buffer.write(content)
    
    # Обновляем путь в БД
    image_path = f"images/{unique_name}"
    success = db.update_order_item(item_id, **{"image_path": image_path})
    
    if not success:
        raise HTTPException(status_code=500, detail="Ошибка обновления товара")
    
    return {"message": "Фото загружено", "image_path": image_path, "url": f"/uploads/{image_path}"}




# === API Штрихкоды ===

from barcode_generator import EAN13Generator

@app.post("/api/items/{item_id}/generate-barcode")
async def generate_barcode(item_id: int):
    """Сгенерировать EAN13 штрихкод для товара"""
    # Получаем товар
    item = db.get_order_item(item_id)
    if not item:
        raise HTTPException(status_code=404, detail="Товар не найден")
    
    # Получаем заказ для supplier_id
    order = db.get_order(item["order_id"])
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")
    
    # Генерируем штрихкод
    if item.get("article"):
        barcode = EAN13Generator.generate_from_article(
            item["article"], 
            order["supplier_id"]
        )
    else:
        barcode = EAN13Generator.generate_random()
    
    # Обновляем товар
    success = db.update_order_item(item_id, barcode=barcode)
    if not success:
        raise HTTPException(status_code=500, detail="Ошибка обновления товара")
    
    return {"barcode": barcode, "message": "Штрихкод сгенерирован"}


# === API Штрихкоды 2026 (новые эндпоинты по ТЗ) ===

@app.post("/api/barcodes/generate")
async def generate_barcode_2026(request: BarcodeGenerateRequest):
    """Генерация нового штрихкода с префиксом 2026"""
    try:
        # Проверяем существование товара
        item = db.get_order_item(request.order_item_id)
        if not item:
            raise HTTPException(status_code=404, detail="Товар не найден")
        
        # Генерируем и создаем штрихкод
        barcode_data = create_barcode(request.order_item_id)
        
        return BarcodeResponse(
            barcode=barcode_data["barcode"],
            order_item_id=barcode_data["order_item_id"],
            created_at=barcode_data.get("created_at", datetime.now())
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка генерации: {str(e)}")


@app.get("/api/barcodes/check/{barcode}")
async def check_barcode(barcode: str):
    """Проверка существования штрихкода"""
    if not barcode.isdigit() or len(barcode) != 13:
        raise HTTPException(status_code=400, detail="Штрихкод должен быть 13-значным числом")
    
    exists = barcode_exists(barcode)
    info = get_barcode_info(barcode) if exists else None
    
    return {
        "exists": exists,
        "barcode": barcode,
        "info": info
    }


@app.post("/api/order-items/{item_id}/assign-barcode")
async def assign_barcode_to_item(item_id: int, request: BarcodeGenerateRequest):
    """Привязка штрихкода к товару (альтернативный эндпоинт)"""
    if item_id != request.order_item_id:
        raise HTTPException(status_code=400, detail="ID товара в пути и в теле запроса не совпадают")
    
    try:
        # Проверяем существование товара
        item = db.get_order_item(item_id)
        if not item:
            raise HTTPException(status_code=404, detail="Товар не найден")
        
        # Генерируем и создаем штрихкод
        barcode_data = create_barcode(item_id)
        
        return BarcodeResponse(
            barcode=barcode_data["barcode"],
            order_item_id=barcode_data["order_item_id"],
            created_at=barcode_data.get("created_at", datetime.now())
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка привязки: {str(e)}")


@app.post("/api/orders/{order_id}/generate-barcodes")
async def generate_barcodes_for_order(order_id: int, mode: str = "missing"):
    """Сгенерировать штрихкоды для товаров заказа
    mode=missing: только без штрихкодов
    mode=all: заменить все (старые удаляются)
    """
    order = db.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")
    
    items = db.get_order_items(order_id)
    results = []
    
    for item in items:
        # В режиме missing — пропускаем товары со штрихкодом
        if mode == "missing" and item.get("barcode"):
            results.append({
                "item_id": item["id"],
                "name_ru": item["name_ru"],
                "barcode": item["barcode"],
                "status": "already_exists"
            })
            continue
        
        # Генерируем штрихкод
        if item.get("article"):
            barcode = EAN13Generator.generate_from_article(
                item["article"], 
                order["supplier_id"]
            )
        else:
            barcode = EAN13Generator.generate_random()
        
        # Обновляем товар
        success = db.update_order_item(item["id"], barcode=barcode)
        if success:
            results.append({
                "item_id": item["id"],
                "name_ru": item["name_ru"],
                "barcode": barcode,
                "status": "generated"
            })
        else:
            results.append({
                "item_id": item["id"],
                "name_ru": item["name_ru"],
                "error": "Ошибка обновления",
                "status": "error"
            })
    
    return {
        "order_id": order_id,
        "results": results,
        "generated": len([r for r in results if r["status"] == "generated"]),
        "total": len(results)
    }

@app.get("/api/barcodes/validate/{barcode}")
async def validate_barcode(barcode: str):
    """Проверить валидность EAN13 кода"""
    is_valid = EAN13Generator.validate(barcode)
    return {
        "barcode": barcode,
        "valid": is_valid,
        "format": "EAN13" if len(barcode) == 13 else "unknown"
    }


# === API Статусы заказов ===

@app.get("/api/statuses")
async def get_statuses():
    """Получить все статусы с визуализацией"""
    statuses = [
        {"code": "created", "name": "Создан", "emoji": "📝", "description": "Заказ создан"},
        {"code": "deposit_paid", "name": "Депозит оплачен", "emoji": "💰", "description": "Оплачен депозит поставщику"},
        {"code": "in_production", "name": "В производстве", "emoji": "🏭", "description": "На производстве у поставщика"},
        {"code": "balance_paid", "name": "Остаток оплачен", "emoji": "💵", "description": "Остаток оплачен поставщику"},
        {"code": "shipped", "name": "Отправлен", "emoji": "🚚", "description": "Отправлен из Китая"},
        {"code": "in_moscow", "name": "В Москве", "emoji": "📦", "description": "Прибыл на склад в Москве"},
        {"code": "received", "name": "Получен", "emoji": "✅", "description": "Получен клиентом"},
        {"code": "in_1c", "name": "В 1С", "emoji": "📊", "description": "Загружен в 1С"}
    ]
    return statuses

@app.get("/api/orders/by-status/{status}")
async def get_orders_by_status_api(status: str, limit: int = 100):
    """Получить заказы по статусу"""
    orders = db.get_orders_by_status(status.lower())
    return orders[:limit]

@app.post("/api/orders/{order_id}/status/{new_status}")
async def set_order_status(order_id: int, new_status: str):
    """Обновить статус заказа"""
    # Нормализуем статус к lowercase
    new_status = new_status.lower()
    valid_statuses = ["created", "deposit_paid", "in_production", "balance_paid", "shipped", "in_moscow", "received", "in_1c"]
    if new_status not in valid_statuses:
        raise HTTPException(status_code=400, detail=f"Неверный статус. Допустимые: {', '.join(valid_statuses)}")
    
    # Обновляем статус
    success = db.update_order(order_id, status=new_status)
    if not success:
        raise HTTPException(status_code=404, detail="Заказ не найден")
    
    return {
        "order_id": order_id,
        "new_status": new_status,
        "message": "Статус обновлён"
    }


# === API Оплаты через Учжоу (по заказу) ===

@app.post("/api/orders/{order_id}/payments")
async def add_order_payment(order_id: int, request: Request):
    """Добавить оплату через Учжоу по заказу"""
    body = await request.json()
    payment_type = body.get("payment_type", "deposit")
    amount_cny = float(body.get("amount_cny", 0))
    commission_pct = float(body.get("commission_pct", 4.0))
    yuan_rate_val = body.get("yuan_rate")
    yuan_rate = float(yuan_rate_val) if yuan_rate_val else None
    payment_date = body.get("payment_date") or None
    notes = body.get("notes", "")
    
    if amount_cny <= 0:
        raise HTTPException(status_code=400, detail="Сумма должна быть больше 0")
    
    commission_cny = round(amount_cny * commission_pct / 100, 2)
    total_cny = amount_cny + commission_cny
    
    # Записываем операцию в wuzhou_balance
    op_id = db.add_wuzhou_operation(
        operation=payment_type,
        amount_cny=amount_cny,
        commission_cny=commission_cny,
        order_id=order_id,
        description=notes,
        commission_pct=commission_pct,
        yuan_rate=yuan_rate,
        payment_date=payment_date
    )
    balance = db.get_wuzhou_balance()
    
    return {
        "id": op_id,
        "order_id": order_id,
        "payment_type": payment_type,
        "amount_cny": amount_cny,
        "commission_pct": commission_pct,
        "commission_cny": commission_cny,
        "total_cny": round(total_cny, 2),
        "yuan_rate": yuan_rate,
        "balance_after": balance,
        "message": "Оплата записана"
    }


@app.get("/api/orders/{order_id}/payments")
async def get_order_payments(order_id: int):
    """Список оплат по заказу"""
    payments = db.get_order_payments(order_id)
    return {"payments": payments, "count": len(payments)}


@app.delete("/api/orders/{order_id}/payments/{payment_id}")
async def delete_order_payment(order_id: int, payment_id: int):
    """Удалить оплату"""
    deleted = db.delete_wuzhou_operation(payment_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Оплата не найдена")
    return {"message": "Оплата удалена", "payment_id": payment_id}


# === API Напоминания ===

@app.get("/api/reminders/check")
async def check_reminders():
    """Проверить заказы для напоминаний"""
    reminders = []
    
    # 1. Заказы CREATED более 3 дней
    old_created = db.get_orders_by_status("created", days_old=3)
    for order in old_created:
        reminders.append({
            "type": "OLD_CREATED",
            "order_id": order["id"],
            "supplier": order["supplier_name"],
            "days": (datetime.now() - datetime.fromisoformat(order["created_at"])).days,
            "message": f"Заказ #{order['id']} ({order['supplier_name']}) создан {order['created_at'][:10]} и всё ещё в статусе 'Создан'"
        })
    
    # 2. Заказы READY (готовы к отправке)
    ready_orders = db.get_orders_by_status("balance_paid")
    for order in ready_orders:
        reminders.append({
            "type": "READY",
            "order_id": order["id"],
            "supplier": order["supplier_name"],
            "message": f"Заказ #{order['id']} ({order['supplier_name']}) готов к отправке"
        })
    
    # 3. Заказы IN_TRANSIT более 7 дней
    old_transit = db.get_orders_by_status("shipped", days_old=7)
    for order in old_transit:
        reminders.append({
            "type": "OLD_TRANSIT",
            "order_id": order["id"],
            "supplier": order["supplier_name"],
            "days": (datetime.now() - datetime.fromisoformat(order.get("carrier_received_date") or order["updated_at"])).days,
            "message": f"Заказ #{order['id']} ({order['supplier_name']}) в пути уже {order.get('carrier_received_date', order['updated_at'])[:10]}"
        })
    
    return {"reminders": reminders, "count": len(reminders)}


# === API Баланс Учжоу ===

@app.get("/api/balance")
async def get_balance():
    """Текущий баланс Учжоу"""
    balance = db.get_wuzhou_balance()
    return {"balance_cny": balance}


@app.get("/api/balance/history")
async def get_balance_history(limit: int = 50):
    """История операций"""
    return db.get_wuzhou_history(limit=limit)


@app.post("/api/balance/deposit")
async def add_deposit(amount_cny: float, description: Optional[str] = None,
                     yuan_rate: Optional[float] = None, payment_date: Optional[str] = None):
    """Пополнение баланса"""
    op_id = db.add_wuzhou_operation(
        operation="deposit",
        amount_cny=amount_cny,
        description=description
    )
    balance = db.get_wuzhou_balance()
    return {"id": op_id, "new_balance": balance, "message": "Баланс пополнен"}


@app.post("/api/balance/payment")
async def add_payment(amount_cny: float, order_id: Optional[int] = None,
                     description: Optional[str] = None):
    """Оплата поставщику (с комиссией 3%)"""
    commission = amount_cny * 0.03
    op_id = db.add_wuzhou_operation(
        operation="payment",
        amount_cny=amount_cny,
        yuan_rate=yuan_rate,
        payment_date=payment_date,
        commission_cny=commission,
        order_id=order_id,
        description=description
    )
    balance = db.get_wuzhou_balance()
    return {
        "id": op_id, 
        "amount": amount_cny,
        "commission": round(commission, 2),
        "total": round(amount_cny + commission, 2),
        "new_balance": balance,
        "message": "Платёж учтён"
    }


# === API Дашборд ===

@app.get("/api/dashboard")
async def dashboard():
    """Данные для дашборда"""
    active_orders = db.get_active_orders()
    balance = db.get_wuzhou_balance()
    suppliers = db.get_all_suppliers()
    
    # Добавляем количество товаров для каждого заказа
    for order in active_orders:
        order["items_count"] = len(db.get_order_items(order["id"]))
    
    # Считаем статистику
    status_counts = {}
    for order in active_orders:
        status = order['status']
        status_counts[status] = status_counts.get(status, 0) + 1
    
    # Заказы ожидающие напоминания (депозит оплачен > 21 дня назад)
    reminders = []
    for order in active_orders:
        if order['status'] == 'deposit_paid' and order['deposit_paid_at']:
            paid_date = datetime.fromisoformat(order['deposit_paid_at'])
            days = (datetime.now() - paid_date).days
            if days >= 21:
                order['days_since_deposit'] = days
                reminders.append(order)
    
    # Расширенная статистика по всем заказам
    all_orders = db.get_all_orders()
    total_orders = len(all_orders)
    total_sum_cny = sum((o.get('total_cny') or 0) for o in all_orders)

    # Оплаты по всем заказам
    conn = __import__('sqlite3').connect(str(db.DB_PATH))
    conn.row_factory = __import__('sqlite3').Row
    cur = conn.cursor()
    cur.execute("SELECT COALESCE(SUM(amount_cny + COALESCE(commission_cny,0)),0) FROM wuzhou_balance WHERE operation IN ('deposit','final','payment')")
    total_paid_cny = cur.fetchone()[0] or 0
    conn.close()

    remaining_cny = max(0, total_sum_cny - total_paid_cny)

    deposit_only = sum(1 for o in all_orders if o.get('status') == 'deposit_paid')
    fully_paid_transit = sum(1 for o in all_orders if o.get('status') in ('balance_paid', 'shipped', 'in_moscow'))
    received_orders = [o for o in all_orders if o.get('status') in ('received', 'in_1c')]
    received_count = len(received_orders)
    received_sum_cny = sum((o.get('total_cny') or 0) for o in received_orders)

    return {
        "active_orders": active_orders,
        "active_count": len(active_orders),
        "status_counts": status_counts,
        "balance_cny": balance,
        "suppliers_count": len(suppliers),
        "reminders": reminders,
        # Новая расширенная статистика
        "total_orders": total_orders,
        "total_sum_cny": round(total_sum_cny, 2),
        "total_paid_cny": round(total_paid_cny, 2),
        "remaining_cny": round(remaining_cny, 2),
        "deposit_only_count": deposit_only,
        "fully_paid_transit_count": fully_paid_transit,
        "received_count": received_count,
        "received_sum_cny": round(received_sum_cny, 2),
    }


# === API Расчёт себестоимости ===

from pydantic import BaseModel

class CalcParams(BaseModel):
    cny_rate: float = 11.65
    usd_per_kg: float = 2.5
    usd_rate: float = 90.0
    weight_kg: float = 100.0
    loading_rub: float = 2500.0
    tk_rub: float = 6400.0
    markup_pct: float = 100.0


@app.post("/api/calc/{order_id}")
async def calc_order(order_id: int, params: CalcParams):
    """Расчёт себестоимости по всем позициям заказа"""
    import sys
    sys.path.insert(0, str(Path(__file__).parent))
    from services.calc import calculate_order

    order = db.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")

    items = db.get_order_items(order_id)
    if not items:
        raise HTTPException(status_code=400, detail="В заказе нет позиций")

    # Получаем commission_pct от поставщика (по умолчанию 3)
    supplier = db.get_supplier(order["supplier_id"]) if order.get("supplier_id") else None
    commission_pct = supplier["commission_pct"] if supplier and supplier.get("commission_pct") else 3.0

    total_cny = order.get("total_cny") or sum(
        i["price_cny"] * i["quantity"] for i in items
    )

    result = calculate_order(
        items=items,
        total_cny=total_cny,
        commission_pct=commission_pct,
        cny_rate=params.cny_rate,
        usd_per_kg=params.usd_per_kg,
        usd_rate=params.usd_rate,
        weight_kg=params.weight_kg,
        loading_rub=params.loading_rub,
        tk_rub=params.tk_rub,
        markup_pct=params.markup_pct,
    )

    # Сохраняем результаты расчёта в БД
    try:
        # Добавляем ID товаров в результат для сохранения
        for i, item in enumerate(items):
            if i < len(result['items']):
                result['items'][i]['id'] = item['id']
        
        # Сохраняем расчёт
        db.save_order_calculation(order_id, result)
    except Exception as e:
        print(f"Ошибка сохранения расчёта: {e}")
        # Продолжаем даже если сохранение не удалось

    return {
        "order_id": order_id,
        "order": {
            "id": order["id"],
            "supplier_name": order.get("supplier_name"),
            "total_cny": total_cny,
            "commission_pct": commission_pct,
        },
        **result
    }




# === API Учжоу (алиасы) ===

@app.get("/api/uzhou/balance")
async def uzhou_balance():
    """Баланс Учжоу (алиас)"""
    balance = db.get_wuzhou_balance()
    return {"balance_cny": balance}


@app.get("/api/uzhou/history")
async def uzhou_history(limit: int = 50):
    """История операций Учжоу (алиас)"""
    return db.get_wuzhou_history(limit=limit)


@app.post("/api/uzhou/deposit")
async def uzhou_deposit(amount_cny: float, yuan_rate: float = None, notes: Optional[str] = None, date: Optional[str] = None):
    """Пополнение баланса Учжоу"""
    op_id = db.add_wuzhou_operation(
        operation="deposit",
        amount_cny=amount_cny,
        description=notes,
        payment_date=date if date else None
    )
    balance = db.get_wuzhou_balance()
    return {"id": op_id, "balance_after": balance, "message": "Баланс пополнен"}


@app.delete("/api/uzhou/transactions/{transaction_id}")
async def delete_uzhou_transaction(transaction_id: int):
    """Удалить транзакцию из кошелька Учжоу"""
    deleted = db.delete_wuzhou_operation(transaction_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Транзакция не найдена")
    balance = db.get_wuzhou_balance()
    return {"message": "Транзакция удалена", "balance_after": balance}


# === API Аналитика ===

@app.get("/api/analytics/summary")
async def analytics_summary():
    """Сводная аналитика"""
    orders = db.get_orders(limit=1000)
    active = db.get_active_orders()
    balance = db.get_wuzhou_balance()
    suppliers = db.get_all_suppliers()
    
    total_ordered_cny = sum(o.get("total_cny", 0) or 0 for o in orders)
    total_delivery_rub = sum(o.get("total_delivery_rub", 0) or 0 for o in orders)
    received = [o for o in orders if o.get("status") == "received"]
    
    # Средний процент доставки
    delivery_pcts = [o.get("delivery_pct", 0) or 0 for o in orders if o.get("delivery_pct")]
    avg_delivery_pct = round(sum(delivery_pcts) / len(delivery_pcts), 1) if delivery_pcts else 0
    
    return {
        "total_ordered_cny": total_ordered_cny,
        "total_delivery_rub": total_delivery_rub,
        "avg_delivery_pct": avg_delivery_pct,
        "supplier_count": len(suppliers),
        "active_count": len(active),
        "received_orders": len(received),
        "uzhou_balance_cny": balance,
        "total_orders": len(orders),
    }


@app.get("/api/analytics/by-supplier")
async def analytics_by_supplier():
    """Аналитика по поставщикам"""
    orders = db.get_orders(limit=1000)
    suppliers_map = {}
    for o in orders:
        name = o.get("supplier_name", "Неизвестный")
        if name not in suppliers_map:
            suppliers_map[name] = {"supplier": name, "orders_count": 0, "total_cny": 0}
        suppliers_map[name]["orders_count"] += 1
        suppliers_map[name]["total_cny"] += o.get("total_cny", 0) or 0
    
    result = sorted(suppliers_map.values(), key=lambda x: x["total_cny"], reverse=True)
    return result


@app.get("/api/analytics/uzhou-flow")
async def analytics_uzhou_flow():
    """Поток операций Учжоу для графика"""
    history = db.get_wuzhou_history(limit=100)
    result = []
    for h in reversed(history):
        result.append({
            "date": h.get("created_at", "")[:10],
            "balance": h.get("balance_after", 0) or 0,
            "type": h.get("operation", ""),
            "amount": h.get("amount_cny", 0) or 0,
        })
    return result



@app.get("/api/carriers")
async def list_carriers():
    return db.get_all_carriers()


@app.post("/api/carriers")
async def create_carrier_endpoint(carrier: CarrierCreate):
    carrier_id = db.create_carrier(
        name=carrier.name,
        wechat_id=carrier.wechat_id,
        wechat_group=carrier.wechat_group,
        notes=carrier.notes
    )
    return {"id": carrier_id, "message": "Перевозчик создан"}


@app.put("/api/carriers/{carrier_id}")
async def update_carrier_endpoint(carrier_id: int, carrier: CarrierCreate):
    success = db.update_carrier(
        carrier_id,
        name=carrier.name,
        wechat_id=carrier.wechat_id,
        wechat_group=carrier.wechat_group,
        notes=carrier.notes
    )
    if not success:
        raise HTTPException(status_code=404, detail="Перевозчик не найден")
    return {"message": "Перевозчик обновлён"}


@app.delete("/api/carriers/{carrier_id}")
async def delete_carrier_endpoint(carrier_id: int):
    success = db.delete_carrier(carrier_id)
    if not success:
        raise HTTPException(status_code=404, detail="Перевозчик не найден")
    return {"message": "Перевозчик удалён"}



# === API Агенты ===

class AgentCreate(BaseModel):
    name: str
    wechat_id: Optional[str] = None
    wechat_group: Optional[str] = None
    commission_pct: Optional[float] = 3.0
    balance_cny: Optional[float] = 0
    notes: Optional[str] = None


@app.get("/api/agents")
async def list_agents():
    """Список всех агентов"""
    return db.get_all_agents()


@app.post("/api/agents")
async def create_agent(agent: AgentCreate):
    """Создать агента"""
    agent_id = db.create_agent(
        name=agent.name,
        wechat_id=agent.wechat_id,
        wechat_group=agent.wechat_group,
        commission_pct=agent.commission_pct,
        balance_cny=agent.balance_cny,
        notes=agent.notes
    )
    return {"id": agent_id, "message": "Агент создан"}


@app.put("/api/agents/{agent_id}")
async def update_agent(agent_id: int, agent: AgentCreate):
    """Обновить агента"""
    success = db.update_agent(
        agent_id,
        name=agent.name,
        wechat_id=agent.wechat_id,
        wechat_group=agent.wechat_group,
        commission_pct=agent.commission_pct,
        balance_cny=agent.balance_cny,
        notes=agent.notes
    )
    if not success:
        raise HTTPException(status_code=404, detail="Агент не найден")
    return {"message": "Агент обновлён"}


@app.delete("/api/agents/{agent_id}")
async def delete_agent(agent_id: int):
    """Удалить агента"""
    success = db.delete_agent(agent_id)
    if not success:
        raise HTTPException(status_code=404, detail="Агент не найден")
    return {"message": "Агент удалён"}

# === API Перевозчики ===

@app.get("/api/carriers/stats")
async def carriers_stats():
    """Статистика по перевозчикам"""
    orders = db.get_orders(limit=1000)
    
    stats = {
        "lesha": {"in_transit": 0, "in_transit_usd": 0, "completed": 0, "completed_usd": 0},
        "zhenya": {"in_transit": 0, "in_transit_usd": 0, "completed": 0, "completed_usd": 0},
    }
    
    for o in orders:
        carrier = (o.get("carrier") or "").lower().strip()
        if not carrier:
            continue
        
        # Определяем перевозчика
        key = None
        if "леша" in carrier or "lesha" in carrier or "лёша" in carrier or "алекс" in carrier:
            key = "lesha"
        elif "женя" in carrier or "zhenya" in carrier or "евген" in carrier:
            key = "zhenya"
        
        if not key:
            continue
        
        delivery_usd = (o.get("weight_kg", 0) or 0) * (o.get("delivery_usd_per_kg", 0) or 0)
        
        if o.get("status") in ("shipped", "in_moscow"):
            stats[key]["in_transit"] += 1
            stats[key]["in_transit_usd"] += delivery_usd
        elif o.get("status") in ("received", "in_1c"):
            stats[key]["completed"] += 1
            stats[key]["completed_usd"] += delivery_usd
    
    return stats


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8300)


# === API Импорт Excel-инвойса ===


@app.post("/api/orders/{order_id}/import-excel")
async def import_excel(order_id: int, file: UploadFile = File(...)):
    """Парсинг Excel-инвойса от китайского поставщика (предпросмотр) с поддержкой фото"""
    from services.excel_parser_enhanced import parse_invoice_excel
    import tempfile

    order = db.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")

    fname = file.filename or ""
    if not (fname.lower().endswith(".xlsx") or fname.lower().endswith(".xls")):
        raise HTTPException(status_code=400, detail="Только .xlsx/.xls файлы")

    file_content = await file.read()
    suffix = ".xls" if fname.lower().endswith(".xls") else ".xlsx"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(file_content)
        tmp_path = tmp.name

    try:
        items = parse_invoice_excel(tmp_path, order_id=order_id)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Ошибка парсинга Excel: {e}")
    finally:
        import os
        try:
            os.unlink(tmp_path)
        except Exception:
            pass

    # Добавляем total_cny если нет
    for item in items:
        # Нормализация полей — независимо от того как назвал парсер
        if "ctn" not in item or item["ctn"] is None:
            item["ctn"] = item.get("boxes")
        if "box_qty" not in item or item["box_qty"] is None:
            item["box_qty"] = item.get("per_box")
        if "total_cny" not in item:
            item["total_cny"] = round((item.get("price_cny") or 0) * (item.get("quantity") or 0), 2)

    skipped = 0
    valid = [i for i in items if i.get("price_cny") and i.get("price_cny") > 0]
    skipped = len(items) - len(valid)

    return {"imported": len(valid), "skipped": skipped, "items": valid}

@app.post("/api/orders/{order_id}/import-excel-confirm")
async def import_excel_confirm(order_id: int, request: Request):
    """Подтверждение импорта: добавляет позиции в заказ"""
    order = db.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")

    body = await request.json()
    # body может быть списком (фронт шлёт массив напрямую) или словарём с ключом items
    if isinstance(body, list):
        items = body
    else:
        items = body.get("items", [])
    added = 0

    uploads_img_dir = Path(__file__).parent.parent / "uploads" / "images"
    uploads_img_dir.mkdir(parents=True, exist_ok=True)

    for item in items:
        # Проверяем что item - словарь, а не список
        if isinstance(item, list):
            print(f"WARNING: item is a list: {item}")
            continue

        # Сохраняем фото из временной папки
        image_path = None
        tmp_img = item.get("image_tmp_path")
        print(f"DEBUG confirm item: article={item.get('article')} image_tmp_path={tmp_img}")
        if tmp_img and os.path.exists(tmp_img):
            import shutil, uuid
            ext = os.path.splitext(tmp_img)[1] or '.jpg'
            dest_name = f"import_{uuid.uuid4().hex[:8]}{ext}"
            dest_path = uploads_img_dir / dest_name
            shutil.copy2(tmp_img, dest_path)
            image_path = f"/uploads/images/{dest_name}"

        item_id = db.add_order_item(
            order_id=order_id,
            name_ru=item.get("name_ru", ""),
            name_cn=item.get("name_cn"),
            article=item.get("article"),
            price_cny=item.get("price_cny", 0),
            quantity=item.get("quantity", 0),
            box_qty=item.get("box_qty"),
            ctn=item.get("ctn"),
        )
        if image_path:
            db.update_order_item(item_id, image_path=image_path)
        added += 1

    return {"added": added}



# === API Импорт Excel — ручной режим маппинга ===


@app.post("/api/orders/{order_id}/import-excel-preview")
async def import_excel_preview(order_id: int, file: UploadFile = File(...)):
    """Превью заголовков Excel для ручного маппинга колонок"""
    from services.excel_parser_enhanced import _detect_columns, _parse_xlsx, _parse_xls, _is_xls_format
    import tempfile, json as _json

    order = db.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")

    fname = file.filename or ""
    if not (fname.lower().endswith(".xlsx") or fname.lower().endswith(".xls")):
        raise HTTPException(status_code=400, detail="Только .xlsx/.xls файлы")

    file_content = await file.read()
    suffix = ".xls" if fname.lower().endswith(".xls") else ".xlsx"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(file_content)
        tmp_path = tmp.name

    try:
        is_xls = suffix == ".xls" or _is_xls_format(tmp_path)

        if is_xls:
            import xlrd
            wb = xlrd.open_workbook(tmp_path)
            ws = wb.sheet_by_index(0)
            all_rows = [[str(ws.cell_value(i, j)) for j in range(ws.ncols)] for i in range(ws.nrows)]
        else:
            wb = openpyxl.load_workbook(tmp_path, data_only=True)
            ws = wb.active
            all_rows = []
            for row in ws.iter_rows(values_only=True):
                all_rows.append([str(v) if v is not None else "" for v in row])

        if not all_rows:
            raise HTTPException(status_code=400, detail="Файл пустой")

        # Ищем строку-заголовок (как в excel_parser_enhanced)
        header_row_idx = None
        column_mapping_auto = {}
        for i, row in enumerate(all_rows):
            if len(row) < 3:
                continue
            mapping = _detect_columns(row)
            if len(mapping) >= 2:
                header_row_idx = i
                column_mapping_auto = mapping
                break

        if header_row_idx is None:
            header_row_idx = 0

        # Заголовки: объединяем первые строки до header_row_idx+1
        columns = []
        header_row = all_rows[header_row_idx]
        if header_row_idx > 0:
            prev_row = all_rows[header_row_idx - 1] if header_row_idx >= 1 else []
            for ci in range(len(header_row)):
                parts = []
                if ci < len(prev_row) and prev_row[ci].strip():
                    parts.append(prev_row[ci].strip())
                if header_row[ci].strip():
                    parts.append(header_row[ci].strip())
                columns.append("\n".join(parts) if parts else f"Col {ci+1}")
        else:
            columns = [c.strip() if c.strip() else f"Col {ci+1}" for ci, c in enumerate(header_row)]

        # Preview rows (3 строки после заголовка)
        # Извлекаем изображения (после определения header_row_idx!)
        images = {}
        target_for_images = tmp_path
        xlsx_converted = None
        if is_xls:
            xlsx_converted = _convert_xls_to_xlsx(tmp_path)
            if xlsx_converted:
                target_for_images = xlsx_converted
        if target_for_images.endswith(".xlsx") or target_for_images.endswith(".xlsm"):
            try:
                images = _extract_images_from_xlsx(target_for_images, data_row_offset=header_row_idx + 1)
            except Exception as e:
                import logging
                logging.warning(f"Image extraction failed: {e}")

        data_start = header_row_idx + 1
        preview_rows = []
        for row in all_rows[data_start:data_start + 3]:
            padded = row + [""] * (len(columns) - len(row)) if len(row) < len(columns) else row[:len(columns)]
            preview_rows.append(padded)

        # auto_mapping: конвертируем в формат {field_name: col_index}
        field_remap = {"boxes": "boxes", "per_box": "per_box", "quantity": "qty",
                       "article": "article", "name": "name_cn", "price": "price",
                       "total": "amount", "image": "photo"}
        auto_mapping = {}
        for field in ["article", "photo", "boxes", "per_box", "qty", "price", "amount", "name_cn"]:
            auto_mapping[field] = None
        for parser_field, col_idx in column_mapping_auto.items():
            mapped_field = field_remap.get(parser_field)
            if mapped_field and mapped_field in auto_mapping:
                auto_mapping[mapped_field] = col_idx

        # Проверяем сохранённый маппинг поставщика
        supplier_saved_mapping = None
        try:
            supplier = db.get_supplier(order["supplier_id"]) if order.get("supplier_id") else None
            if supplier:
                conn = db.get_connection()
                cursor = conn.cursor()
                cursor.execute("SELECT mapping_json FROM supplier_mappings WHERE supplier_name = ?",
                               (supplier["name"],))
                row = cursor.fetchone()
                conn.close()
                if row:
                    supplier_saved_mapping = _json.loads(row["mapping_json"])
        except Exception:
            pass

        return {
            "columns": columns,
            "preview_rows": preview_rows,
            "auto_mapping": auto_mapping,
            "supplier_saved_mapping": supplier_saved_mapping,
            "header_row_idx": header_row_idx,
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Ошибка парсинга Excel: {e}")
    finally:
        try:
            os.unlink(tmp_path)
        except Exception:
            pass


@app.post("/api/orders/{order_id}/import-excel-manual")
async def import_excel_manual(order_id: int, request: Request):
    """Импорт Excel с ручным маппингом колонок"""
    from services.excel_parser_enhanced import _is_xls_format, _convert_xls_to_xlsx, _extract_images_from_xlsx
    import tempfile, json as _json, shutil, uuid

    order = db.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")

    form = await request.form()
    file = form.get("file")
    mapping_str = form.get("mapping", "{}")
    supplier_name = form.get("supplier_name", "")

    if not file:
        raise HTTPException(status_code=400, detail="Файл не передан")

    try:
        mapping = _json.loads(mapping_str)
    except Exception:
        raise HTTPException(status_code=400, detail="Некорректный JSON маппинга")

    fname = file.filename or ""
    if not (fname.lower().endswith(".xlsx") or fname.lower().endswith(".xls")):
        raise HTTPException(status_code=400, detail="Только .xlsx/.xls файлы")

    file_content = await file.read()
    suffix = ".xls" if fname.lower().endswith(".xls") else ".xlsx"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(file_content)
        tmp_path = tmp.name

    try:
        is_xls = suffix == ".xls" or _is_xls_format(tmp_path)

        # Читаем все строки
        if is_xls:
            import xlrd
            wb = xlrd.open_workbook(tmp_path)
            ws = wb.sheet_by_index(0)
            all_rows = [[str(ws.cell_value(i, j)) for j in range(ws.ncols)] for i in range(ws.nrows)]
        else:
            wb = openpyxl.load_workbook(tmp_path, data_only=True)
            ws = wb.active
            all_rows = []
            for row in ws.iter_rows(values_only=True):
                all_rows.append([str(v) if v is not None else "" for v in row])

        # Ищем строку-заголовок
        from services.excel_parser_enhanced import _detect_columns
        header_row_idx = 0
        for i, row in enumerate(all_rows):
            if len(row) < 3:
                continue
            m = _detect_columns(row)
            if len(m) >= 2:
                header_row_idx = i
                break

        # Извлекаем изображения
        images = {}
        target_for_images = tmp_path
        xlsx_converted = None
        if is_xls:
            xlsx_converted = _convert_xls_to_xlsx(tmp_path)
            if xlsx_converted:
                target_for_images = xlsx_converted
        if target_for_images.endswith(".xlsx") or target_for_images.endswith(".xlsm"):
            try:
                images = _extract_images_from_xlsx(target_for_images, data_row_offset=header_row_idx + 1)
            except Exception as e:
                import logging
                logging.warning(f"Image extraction failed in manual import: {e}")

        data_start = header_row_idx + 1

        def _safe_float(val):
            try:
                return float(str(val).replace(",", "").strip())
            except (ValueError, AttributeError):
                return None

        def _safe_int(val):
            f = _safe_float(val)
            return int(f) if f is not None else None

        uploads_img_dir = Path(__file__).parent.parent / "uploads" / "images"
        uploads_img_dir.mkdir(parents=True, exist_ok=True)

        imported = 0
        for row_idx in range(data_start, len(all_rows)):
            row = all_rows[row_idx]
            if not row or all(c.strip() == "" for c in row):
                continue

            def get_col(field, _row=row):
                idx = mapping.get(field)
                if idx is None:
                    return ""
                idx = int(idx)
                return _row[idx].strip() if idx < len(_row) else ""

            article = get_col("article")
            name_cn = get_col("name_cn")
            price = _safe_float(get_col("price"))
            boxes = _safe_int(get_col("boxes"))
            per_box = _safe_int(get_col("per_box"))
            qty = _safe_int(get_col("qty"))
            amount = _safe_float(get_col("amount"))
            barcode = get_col("barcode")

            # Рассчитываем количество
            if not qty or qty <= 0:
                if boxes and per_box:
                    qty = boxes * per_box
                elif boxes:
                    qty = boxes
                elif per_box:
                    qty = per_box

            if not price or price <= 0:
                continue
            if not qty or qty <= 0:
                continue

            total_cny = amount if amount and amount > 0 else round(qty * price, 2)

            # Обработка фото из Excel
            image_path = None
            item_image_idx = row_idx - data_start
            tmp_img = images.get(item_image_idx)
            if tmp_img and os.path.exists(tmp_img):
                ext = os.path.splitext(tmp_img)[1] or ".jpg"
                dest_name = f"import_{uuid.uuid4().hex[:8]}{ext}"
                dest_path = uploads_img_dir / dest_name
                shutil.copy2(tmp_img, dest_path)
                image_path = f"/uploads/images/{dest_name}"

            item_id = db.add_order_item(
                order_id=order_id,
                name_ru=name_cn or article or "\u2014",
                name_cn=name_cn,
                article=article,
                price_cny=round(price, 2),
                quantity=int(qty),
                box_qty=per_box,
                ctn=boxes,
            )

            if image_path:
                db.update_order_item(item_id, image_path=image_path)

            if barcode:
                db.update_order_item(item_id, barcode=barcode.strip())

            imported += 1

        # Пересчитываем total_cny заказа
        try:
            items_all = db.get_order_items(order_id)
            new_total = sum(
                (it.get("price_cny", 0) or 0) * (it.get("quantity", 0) or 0)
                for it in items_all
            )
            db.update_order(order_id, total_cny=new_total)
        except Exception:
            pass

        # Сохраняем маппинг поставщика
        if supplier_name and supplier_name.strip():
            try:
                conn = db.get_connection()
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO supplier_mappings (supplier_name, mapping_json, updated_at)
                    VALUES (?, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(supplier_name)
                    DO UPDATE SET mapping_json = excluded.mapping_json, updated_at = CURRENT_TIMESTAMP
                """, (supplier_name.strip(), _json.dumps(mapping)))
                conn.commit()
                conn.close()
            except Exception:
                pass

        return {"imported": imported, "message": f"Импортировано {imported} позиций (ручной маппинг)"}

    except HTTPException:
        raise
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=400, detail=f"Ошибка импорта: {e}")
    finally:
        try:
            os.unlink(tmp_path)
        except Exception:
            pass



# === Курсы валют ===

@app.get("/api/currency/rates")
async def get_currency_rates(currency: str = "USD", date: str = None):
    """Получить курс валюты на определённую дату"""
    rate = db.get_currency_rate(currency_code=currency, date=date)
    if not rate:
        raise HTTPException(status_code=404, detail=f"Курс {currency} на {date or 'сегодня'} не найден")
    return rate


@app.get("/api/currency/rates/history")
async def get_currency_history(currency: str = "USD", limit: int = 30):
    """Получить историю курсов"""
    history = db.get_currency_history(currency_code=currency, limit=limit)
    return {"currency": currency, "history": history}


@app.post("/api/currency/rates/update")
async def update_currency_rate():
    """Обновить текущий курс доллара (парсинг банков)"""
    try:
        from services.currency import get_usd_rate_sync
        avg_rate, bank_details = get_usd_rate_sync()
        
        if avg_rate is None:
            raise HTTPException(status_code=503, detail="Не удалось получить курс ни от одного банка")
        
        # Сохраняем в БД
        rate_id = db.save_currency_rate(
            currency_code="USD",
            rate=avg_rate,
            source="bank_api",
            bank_details=json.dumps(bank_details, ensure_ascii=False)
        )
        
        return {
            "id": rate_id,
            "currency": "USD",
            "rate": avg_rate,
            "date": datetime.now().date().isoformat(),
            "bank_details": bank_details
        }
        
    except ImportError:
        raise HTTPException(status_code=501, detail="Модуль currency не установлен")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка обновления курса: {str(e)}")


@app.get("/api/currency/rates/today")
async def get_today_rate():
    """Получить сегодняшний курс (или обновить если нет)"""
    today = datetime.now().date().isoformat()
    rate = db.get_currency_rate(currency_code="USD", date=today)
    
    if rate:
        return rate


# === API для настроек пользователя ===

@app.get("/api/settings/cost")
async def get_cost_settings():
    """Получить настройки расчёта себестоимости"""
    try:
        settings = db.get_user_settings(category='cost_calculation')
        
        # Преобразуем в удобный формат
        cost_settings = {}
        for key, data in settings.items():
            cost_settings[key] = data['value']
        
        # Если нет сохранённых настроек, возвращаем значения по умолчанию
        default_settings = {
            'cost_usd_rate': 90.0,
            'cost_overhead_pct': 10.0,
            'cost_profit_pct': 50.0,
            'cost_extra_fixed': 0
        }
        
        # Объединяем сохранённые настройки с дефолтными
        result = {**default_settings, **cost_settings}
        
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка получения настроек: {str(e)}")

class CostSettings(BaseModel):
    usd_rate: float = 0
    overhead_pct: float = 0
    profit_pct: float = 0
    extra_fixed: float = 0

@app.post("/api/settings/cost")
async def save_cost_settings(settings: CostSettings):
    """Сохранить настройки расчёта себестоимости"""
    try:
        # Преобразуем в формат для сохранения
        settings_dict = {
            'cost_usd_rate': settings.usd_rate,
            'cost_overhead_pct': settings.overhead_pct,
            'cost_profit_pct': settings.profit_pct,
            'cost_extra_fixed': settings.extra_fixed
        }
        
        success = db.save_user_settings_batch(settings=settings_dict)
        
        if success:
            return {"message": "Настройки сохранены", "settings": settings_dict}
        else:
            raise HTTPException(status_code=500, detail="Ошибка сохранения настроек")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка сохранения настроек: {str(e)}")

@app.delete("/api/settings/cost/reset")
async def reset_cost_settings():
    """Сбросить настройки расчёта себестоимости к заводским"""
    try:
        success = db.reset_user_settings(category='cost_calculation')
        
        if success:
            return {"message": "Настройки сброшены к заводским"}
        else:
            raise HTTPException(status_code=500, detail="Ошибка сброса настроек")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка сброса настроек: {str(e)}")

@app.get("/api/settings/all")
async def get_all_settings():
    """Получить все настройки пользователя"""
    try:
        settings = db.get_user_settings()
        
        # Преобразуем в удобный формат
        result = {}
        for key, data in settings.items():
            result[key] = {
                'value': data['value'],
                'type': data['type'],
                'description': data['description']
            }
        
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка получения настроек: {str(e)}")
    
    # Если нет курса на сегодня — обновляем
    try:
        from services.currency import get_usd_rate_sync
        avg_rate, bank_details = get_usd_rate_sync()
        
        if avg_rate is None:
            # Возвращаем последний доступный курс
            history = db.get_currency_history(currency_code="USD", limit=1)
            if history:
                return history[0]
            raise HTTPException(status_code=503, detail="Нет данных о курсе")
        
        rate_id = db.save_currency_rate(
            currency_code="USD",
            rate=avg_rate,
            source="bank_api",
            bank_details=json.dumps(bank_details, ensure_ascii=False)
        )
        
        return {
            "id": rate_id,
            "currency": "USD",
            "rate": avg_rate,
            "date": today,
            "bank_details": bank_details
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка: {str(e)}")


@app.get("/api/orders/{order_id}/export-supplier")
async def export_order_for_supplier(order_id: int):
    """Экспорт заказа в Excel для поставщика: все исходные данные + Stoke Name + Barcode + фото"""
    import openpyxl
    from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
    from openpyxl.drawing.image import Image as OpenpyxlImage
    from io import BytesIO

    order = db.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")

    items = db.get_order_items(order_id)
    if not items:
        raise HTTPException(status_code=400, detail="В заказе нет товаров")

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = f"Order_{order_id}"

    header_font = Font(bold=True, size=11, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor="1a1a2e")
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    left = Alignment(horizontal="left", vertical="center", wrap_text=True)
    border = Border(
        left=Side(style="thin"), right=Side(style="thin"),
        top=Side(style="thin"), bottom=Side(style="thin")
    )
    stoke_fill = PatternFill("solid", fgColor="1a472a")   # зелёный — Stoke Name
    barcode_fill = PatternFill("solid", fgColor="1b2a4a")  # синий — Barcode

    headers = [
        ("Photo",       12),
        ("Article",     16),
        ("Name CN",     30),
        ("CTN",         10),
        ("PCS/CTN",     10),
        ("QTY",         10),
        ("Price (¥)",   12),
        ("Amount (¥)",  14),
        ("Stoke Name",  18),
        ("Barcode",     20),
    ]

    for col_idx, (title, width) in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col_idx, value=title)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = center
        cell.border = border
        col_letter = openpyxl.utils.get_column_letter(col_idx)
        ws.column_dimensions[col_letter].width = width

    ws.row_dimensions[1].height = 30

    for row_idx, item in enumerate(items, 2):
        ws.row_dimensions[row_idx].height = 65

        # Данные
        article = item.get("article") or ""
        name_cn = item.get("name_cn") or ""
        ctn     = item.get("ctn")
        box_qty = item.get("box_qty")
        qty     = item.get("quantity") or 0
        price   = item.get("price_cny") or 0
        total   = item.get("total_cny") or round(price * qty, 2)
        barcode = item.get("barcode") or ""
        image_path = item.get("image_path") or ""

        # Колонки 2-8
        vals = [None, article, name_cn, ctn, box_qty, qty, price, total]
        for col_idx, val in enumerate(vals, 1):
            if col_idx == 1:
                continue  # фото вставим отдельно
            cell = ws.cell(row=row_idx, column=col_idx, value=val)
            cell.alignment = center if col_idx in (4,5,6,7,8) else left
            cell.border = border

        # Stoke Name = артикул поставщика
        c9 = ws.cell(row=row_idx, column=9, value=article)
        c9.font = Font(bold=True, size=10, color="FFFFFF")
        c9.fill = stoke_fill
        c9.alignment = center
        c9.border = border

        # Barcode
        c10 = ws.cell(row=row_idx, column=10, value=barcode if barcode else "—")
        c10.font = Font(bold=True, size=10, color="FFFFFF")
        c10.fill = barcode_fill
        c10.alignment = center
        c10.border = border

        # Фото в колонку 1
        if image_path:
            full_path = Path("/opt/china_tracker") / image_path.lstrip("/")
            if full_path.exists():
                img = OpenpyxlImage(str(full_path))
                img.width = 75
                img.height = 75
                ws.add_image(img, f"A{row_idx}")

    # Сохраняем в память и отдаём
    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)

    from fastapi.responses import StreamingResponse
    import urllib.parse
    supplier_name = (order.get("supplier_name") or "supplier").replace(" ", "_")
    filename = f"order_{order_id}_{supplier_name}.xlsx"
    filename_encoded = urllib.parse.quote(filename)

    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename_encoded}"}
    )


@app.get("/api/orders/{order_id}/export-1c")
async def export_order_to_1c(order_id: int):
    """Экспорт заказа в Excel для 1С УТ 10.3"""
    import openpyxl
    from openpyxl.styles import Font, Alignment, Border, Side
    from io import BytesIO
    
    # Получаем данные заказа
    order = db.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")
    
    # Получаем позиции заказа
    items = db.get_order_items(order_id)
    if not items:
        raise HTTPException(status_code=400, detail="В заказе нет товаров")
    
    # Создаём новую книгу Excel
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = f"Заказ {order_id}"
    
    # Стили
    header_font = Font(bold=True, size=12)
    cell_font = Font(size=11)
    border = Border(
        left=Side(style='thin'),
        right=Side(style='thin'),
        top=Side(style='thin'),
        bottom=Side(style='thin')
    )
    center_alignment = Alignment(horizontal='center', vertical='center')
    
    # Заголовки для 1С УТ 10.3
    headers = [
        "Код",
        "Наименование",
        "Артикул",
        "Штрихкод",
        "Цена",
        "Количество",
        "Единица",
        "Коробок",
        "Штук в коробке",
        "Вес (кг)",
        "Примечание"
    ]
    
    # Записываем заголовки
    for col_idx, header in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col_idx, value=header)
        cell.font = header_font
        cell.alignment = center_alignment
        cell.border = border
    
    # Записываем данные товаров
    for row_idx, item in enumerate(items, 2):
        # Генерируем штрихкод если его нет
        barcode = item.get('barcode')
        if not barcode:
            # Можно сгенерировать временный или оставить пустым
            barcode = f"TEMP{item['id']:06d}"
        
        # Определяем количество коробок
        box_qty = item.get('box_qty')
        boxes = None
        if box_qty and item.get('quantity'):
            boxes = item['quantity'] // box_qty
        
        # Заполняем строку
        ws.cell(row=row_idx, column=1, value=item.get('id'))  # Код
        ws.cell(row=row_idx, column=2, value=item.get('name_ru', ''))  # Наименование
        ws.cell(row=row_idx, column=3, value=item.get('article', ''))  # Артикул
        ws.cell(row=row_idx, column=4, value=barcode)  # Штрихкод
        ws.cell(row=row_idx, column=5, value=item.get('price_cny', 0))  # Цена
        ws.cell(row=row_idx, column=6, value=item.get('quantity', 0))  # Количество
        ws.cell(row=row_idx, column=7, value="шт")  # Единица
        ws.cell(row=row_idx, column=8, value=boxes)  # Коробок
        ws.cell(row=row_idx, column=9, value=box_qty)  # Штук в коробке
        ws.cell(row=row_idx, column=10, value=None)  # Вес (кг) - можно рассчитать позже
        ws.cell(row=row_idx, column=11, value=order.get('notes', ''))  # Примечание
        
        # Применяем стили
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=row_idx, column=col_idx)
            cell.font = cell_font
            cell.border = border
            if col_idx in [1, 4, 5, 6, 8, 9, 10]:  # Числовые колонки
                cell.alignment = center_alignment
    
    # Настраиваем ширину колонок
    column_widths = [8, 40, 15, 15, 10, 12, 8, 10, 15, 10, 30]
    for i, width in enumerate(column_widths, 1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = width
    
    # Добавляем информацию о заказе
    ws.cell(row=row_idx + 2, column=1, value="Информация о заказе:").font = header_font
    ws.cell(row=row_idx + 3, column=1, value=f"Номер заказа: {order_id}")
    ws.cell(row=row_idx + 4, column=1, value=f"Поставщик: {order.get('supplier_name', '')}")
    ws.cell(row=row_idx + 5, column=1, value=f"Дата создания: {order.get('created_at', '')}")
    ws.cell(row=row_idx + 6, column=1, value=f"Коробок всего: {order.get('boxes_count', '')}")
    ws.cell(row=row_idx + 7, column=1, value=f"Грузовых мест: {order.get('cargo_places', '')}")
    
    # Сохраняем в BytesIO
    excel_buffer = BytesIO()
    wb.save(excel_buffer)
    excel_buffer.seek(0)
    
    # Возвращаем файл
    from fastapi.responses import StreamingResponse
    from urllib.parse import quote
    
    filename = f"Order_{order_id}_1C_{datetime.now().strftime('%Y%m%d')}.xlsx"
    
    return StreamingResponse(
        excel_buffer,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


# === Распознавание фото накладной ===

@app.post("/api/orders/{order_id}/import-photo")
async def import_photo(order_id: int, file: UploadFile = File(...)):
    """Распознавание фото накладной через GPT-4o Vision"""
    import tempfile, os
    order = db.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")

    if not OCR_AVAILABLE:
        raise HTTPException(status_code=500, detail="OCR сервис недоступен")

    fname = file.filename or ""
    ext = os.path.splitext(fname)[1].lower() or ".jpg"
    if ext not in (".jpg", ".jpeg", ".png", ".webp"):
        raise HTTPException(status_code=400, detail="Только JPG/PNG/WEBP файлы")

    file_content = await file.read()
    with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tmp:
        tmp.write(file_content)
        tmp_path = tmp.name

    try:
        api_key = os.environ.get("OPENAI_API_KEY", "")
        items = await _recognize_invoice(tmp_path, api_key)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка распознавания: {str(e)}")
    finally:
        os.unlink(tmp_path)

    return {"imported": len(items), "skipped": 0, "items": items}



# === OCR фото накладной: Preview + Manual Import ===

PHOTO_OCR_PROMPT = """You are analyzing a supplier invoice/packing list image.
Extract the table data and return ONLY valid JSON in this exact format:
{
  "columns": [
    {"original": "型号", "en": "Model", "ru": "Артикул"},
    {"original": "图片", "en": "Photo", "ru": "Фото"}
  ],
  "rows": [
    ["A5007", "", "10", "12", "120", "2.50", "300"]
  ]
}
Rules:
- columns: all columns found in the header row
- original: exact text from image (Chinese/English/Russian)
- en: English translation
- ru: Russian translation
- rows: ALL data rows, values as strings
- If no clear table found, return {"error": "No table found"}
"""

PHOTO_FIELD_KEYWORDS = {
    "article": ["model", "артикул", "型号", "item no", "客人编号", "item", "art", "арт"],
    "photo": ["photo", "фото", "图片", "image", "pic"],
    "boxes": ["ctns", "коробки", "箱数", "cartons", "ctn", "箱", "кор"],
    "per_box": ["qty/ctn", "шт/кор", "每箱数", "pcs/ctn", "шт/коробка", "每箱", "箱规"],
    "qty": ["total qty", "кол-во", "总数量", "t.t. qty", "quantity", "数量", "总数", "pcs", "штук", "шт"],
    "price": ["unit price", "цена", "单价", "price", "u/p"],
    "amount": ["amount", "сумма", "总金额", "total", "金额", "итого"],
    "name_cn": ["description", "название", "品名", "产品名称", "name", "наименование", "товар", "产品"],
}


def _auto_map_photo_columns(columns):
    """Автоматический маппинг колонок по ключевым словам"""
    mapping = {f: None for f in PHOTO_FIELD_KEYWORDS}
    used_indices = set()

    # Сначала more specific matches (per_box before boxes, etc.)
    priority_order = ["per_box", "article", "photo", "amount", "price", "qty", "boxes", "name_cn"]

    for field in priority_order:
        keywords = PHOTO_FIELD_KEYWORDS[field]
        for i, col in enumerate(columns):
            if i in used_indices:
                continue
            col_text = (col.get("original", "") + " " + col.get("en", "") + " " + col.get("ru", "")).lower()
            for kw in keywords:
                if kw.lower() in col_text:
                    mapping[field] = i
                    used_indices.add(i)
                    break
            if mapping[field] is not None:
                break

    return mapping


@app.post("/api/orders/{order_id}/import-photo-preview")
async def import_photo_preview(order_id: int, file: UploadFile = File(...)):
    """OCR фото накладной: превью с автомаппингом для ручной корректировки"""
    import tempfile, os as _os, json as _json, base64 as _b64

    order = db.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")

    fname = file.filename or ""
    ext = _os.path.splitext(fname)[1].lower() or ".jpg"
    allowed_ext = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".pdf")
    if ext not in allowed_ext:
        raise HTTPException(status_code=400, detail=f"Формат {ext} не поддерживается. Только: {', '.join(allowed_ext)}")

    file_content = await file.read()

    # PDF -> image conversion
    if ext == ".pdf":
        try:
            import fitz  # PyMuPDF
            pdf_doc = fitz.open(stream=file_content, filetype="pdf")
            page = pdf_doc[0]
            pix = page.get_pixmap(dpi=200)
            file_content = pix.tobytes("png")
            ext = ".png"
        except ImportError:
            raise HTTPException(status_code=400, detail="PDF не поддерживается (PyMuPDF не установлен). Отправьте JPG/PNG.")
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Ошибка конвертации PDF: {e}")

    with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tmp:
        tmp.write(file_content)
        tmp_path = tmp.name

    try:
        mime_map = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".gif": "image/gif"}
        mime_type = mime_map.get(ext, "image/jpeg")

        image_b64 = _b64.b64encode(file_content).decode("utf-8")

        from openai import AsyncOpenAI
        api_key = os.environ.get("OPENAI_API_KEY", "")
        client = AsyncOpenAI(api_key=api_key)

        response = await client.chat.completions.create(
            model="gpt-4o",
            messages=[{
                "role": "user",
                "content": [
                    {"type": "text", "text": PHOTO_OCR_PROMPT},
                    {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{image_b64}", "detail": "high"}}
                ]
            }],
            max_tokens=4096,
        )

        raw = response.choices[0].message.content.strip()

        # Убираем markdown-обёртку
        if raw.startswith("```"):
            parts = raw.split("```")
            raw = parts[1] if len(parts) > 1 else raw
            if raw.startswith("json"):
                raw = raw[4:]

        data = _json.loads(raw.strip())

        if "error" in data:
            return {"error": data["error"], "columns": [], "preview_rows": [], "auto_mapping": {}}

        columns = data.get("columns", [])
        rows = data.get("rows", [])

        auto_mapping = _auto_map_photo_columns(columns)

        # Проверяем сохранённый маппинг поставщика
        supplier_saved_mapping = None
        try:
            supplier = db.get_supplier(order["supplier_id"]) if order.get("supplier_id") else None
            if supplier:
                conn = db.get_connection()
                cursor = conn.cursor()
                cursor.execute("SELECT mapping_json FROM supplier_mappings WHERE supplier_name = ?", (supplier["name"],))
                row = cursor.fetchone()
                conn.close()
                if row:
                    supplier_saved_mapping = _json.loads(row["mapping_json"])
        except Exception:
            pass

        return {
            "columns": columns,
            "preview_rows": rows[:10],
            "auto_mapping": auto_mapping,
            "supplier_saved_mapping": supplier_saved_mapping,
        }

    except _json.JSONDecodeError as e:
        raise HTTPException(status_code=500, detail=f"GPT вернул некорректный JSON: {e}")
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Ошибка OCR: {e}")
    finally:
        try:
            _os.unlink(tmp_path)
        except Exception:
            pass


@app.post("/api/orders/{order_id}/import-photo-manual")
async def import_photo_manual(order_id: int, request: Request):
    """Импорт товаров из OCR-данных фото с ручным маппингом"""
    import json as _json

    order = db.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")

    form = await request.form()
    mapping_str = form.get("mapping", "{}")
    supplier_name = form.get("supplier_name", "")
    raw_rows_str = form.get("raw_rows", "[]")

    try:
        mapping = _json.loads(mapping_str)
    except Exception:
        raise HTTPException(status_code=400, detail="Некорректный JSON маппинга")

    try:
        raw_rows = _json.loads(raw_rows_str)
    except Exception:
        raise HTTPException(status_code=400, detail="Некорректный JSON строк")

    if not raw_rows:
        raise HTTPException(status_code=400, detail="Нет данных для импорта")

    def _safe_float(val):
        try:
            return float(str(val).replace(",", "").replace(" ", "").strip())
        except (ValueError, AttributeError):
            return None

    def _safe_int(val):
        f = _safe_float(val)
        return int(f) if f is not None else None

    imported = 0
    for row in raw_rows:
        if not row or not isinstance(row, list):
            continue
        if all(str(c).strip() == "" for c in row):
            continue

        def get_col(field, _row=row):
            idx = mapping.get(field)
            if idx is None:
                return ""
            idx = int(idx)
            return str(_row[idx]).strip() if idx < len(_row) else ""

        article = get_col("article")
        name_cn = get_col("name_cn")
        price = _safe_float(get_col("price"))
        boxes = _safe_int(get_col("boxes"))
        per_box = _safe_int(get_col("per_box"))
        qty = _safe_int(get_col("qty"))
        amount = _safe_float(get_col("amount"))

        # Рассчитываем количество
        if not qty or qty <= 0:
            if boxes and per_box:
                qty = boxes * per_box
            elif boxes:
                qty = boxes
            elif per_box:
                qty = per_box

        if not price or price <= 0:
            # Попробуем вычислить цену из суммы и количества
            if amount and amount > 0 and qty and qty > 0:
                price = round(amount / qty, 2)
            else:
                continue
        if not qty or qty <= 0:
            continue

        total_cny = amount if amount and amount > 0 else round(qty * price, 2)

        item_id = db.add_order_item(
            order_id=order_id,
            name_ru=name_cn or article or "\u2014",
            name_cn=name_cn,
            article=article,
            price_cny=round(price, 2),
            quantity=int(qty),
            box_qty=per_box,
            ctn=boxes,
        )

        imported += 1

    # Пересчитываем total_cny заказа
    try:
        items_all = db.get_order_items(order_id)
        new_total = sum(
            (it.get("price_cny", 0) or 0) * (it.get("quantity", 0) or 0)
            for it in items_all
        )
        db.update_order(order_id, total_cny=new_total)
    except Exception:
        pass

    # Сохраняем маппинг поставщика
    if supplier_name and supplier_name.strip():
        try:
            conn = db.get_connection()
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO supplier_mappings (supplier_name, mapping_json, updated_at)
                VALUES (?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(supplier_name)
                DO UPDATE SET mapping_json = excluded.mapping_json, updated_at = CURRENT_TIMESTAMP
            """, (supplier_name.strip(), _json.dumps(mapping)))
            conn.commit()
            conn.close()
        except Exception:
            pass

    return {"imported": imported, "message": f"Импортировано {imported} позиций из фото накладной"}




@app.post("/api/orders/parse-invoice")
async def parse_invoice_photo(file: UploadFile = File(...)):
    """Распознавание фото накладной через GPT-4o Vision (без сохранения в заказ)"""
    import tempfile, os
    if not OCR_AVAILABLE:
        raise HTTPException(status_code=500, detail="OCR сервис недоступен")

    fname = file.filename or ""
    ext = os.path.splitext(fname)[1].lower() or ".jpg"
    if ext not in (".jpg", ".jpeg", ".png", ".webp"):
        raise HTTPException(status_code=400, detail="Только JPG/PNG/WEBP файлы")

    file_content = await file.read()
    with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tmp:
        tmp.write(file_content)
        tmp_path = tmp.name

    try:
        api_key = os.environ.get("OPENAI_API_KEY", "")
        items = await _recognize_invoice(tmp_path, api_key)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка распознавания: {str(e)}")
    finally:
        os.unlink(tmp_path)

    return {"imported": len(items), "skipped": 0, "items": items}



@app.post("/api/orders/parse-excel")
async def parse_excel_file(file: UploadFile = File(...)):
    """Парсинг Excel без сохранения в заказ (для предпросмотра в боте)"""
    import io as _io
    fname = file.filename or ""
    if not (fname.lower().endswith(".xlsx") or fname.lower().endswith(".xls")):
        raise HTTPException(status_code=400, detail="Только .xlsx/.xls файлы")
    file_content = await file.read()
    try:
        wb = openpyxl.load_workbook(_io.BytesIO(file_content), data_only=True)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Ошибка чтения Excel: {e}")
    ws = wb.active
    items = []
    skipped = 0
    for row in ws.iter_rows(min_row=2, values_only=True):
        if not row:
            skipped += 1
            continue
        name_raw = row[1] if len(row) > 1 else None
        ctn_raw  = row[2] if len(row) > 2 else None
        pcs_raw  = row[3] if len(row) > 3 else None
        price_raw = row[4] if len(row) > 4 else None
        if not name_raw:
            skipped += 1
            continue
        try:
            price = float(price_raw) if price_raw is not None else None
        except (ValueError, TypeError):
            price = None
        if price is None or price <= 0:
            skipped += 1
            continue
        try:
            ctn = int(float(ctn_raw)) if ctn_raw is not None else 1
            pcs = int(float(pcs_raw)) if pcs_raw is not None else 1
        except (ValueError, TypeError):
            ctn = 1
            pcs = 1
        name_str = str(name_raw).strip().replace("\n", " ")
        quantity = ctn * pcs
        article = None
        name_cn = name_str
        m = re.match(r"^([A-Z0-9]{3,}\w*)\s+(.*)", name_str)
        if m:
            article = m.group(1)
            name_cn = m.group(2).strip()
        items.append({
            "article": article, "name_cn": name_cn, "name_ru": name_str,
            "quantity": quantity, "price_cny": round(price, 2),
            "box_qty": box_qty, "ctn": ctn, "total_cny": round(price * quantity, 2),
        })
    return {"imported": len(items), "skipped": skipped, "items": items}


@app.get("/api/products")
async def search_products(search: str = "", limit: int = 50, section_id: int = None):
    """Поиск товаров из справочника /opt/order_bot/orders.db"""
    import sqlite3 as _sqlite3
    db_path = "/opt/order_bot/orders.db"
    conn = _sqlite3.connect(db_path)
    conn.row_factory = _sqlite3.Row
    try:
        cur = conn.cursor()
        if search and len(search) >= 2:
            pattern = f"%{search}%"
            cur.execute(
                "SELECT article, name, price, unit, barcode FROM products "
                "WHERE article LIKE ? OR name LIKE ? LIMIT ?",
                (pattern, pattern, limit)
            )
        elif section_id is not None:
            cur.execute(
                "SELECT article, name, price, unit, barcode FROM products "
                "WHERE section_id = ? ORDER BY name LIMIT ?",
                (section_id, limit)
            )
        else:
            cur.execute(
                "SELECT article, name, price, unit, barcode FROM products "
                "ORDER BY name LIMIT ?",
                (limit,)
            )
        rows = cur.fetchall()
        result = []
        for row in rows:
            article = row["article"]
            # Подтягиваем штрихкоды из product_barcodes
            cur2 = conn.cursor()
            cur2.execute("SELECT barcode FROM product_barcodes WHERE article = ?", (article,))
            barcodes = [r["barcode"] for r in cur2.fetchall()]
            result.append({
                "article": article,
                "name": row["name"],
                "price": row["price"],
                "unit": row["unit"],
                "barcode": row["barcode"],
                "barcodes": barcodes,
            })
        return result
    finally:
        conn.close()


@app.get("/api/catalog-sections")
async def get_catalog_sections():
    """Список всех разделов каталога"""
    import sqlite3 as _sqlite3
    db_path = "/opt/order_bot/orders.db"
    conn = _sqlite3.connect(db_path)
    conn.row_factory = _sqlite3.Row
    try:
        cur = conn.cursor()
        cur.execute("SELECT id, name, parent_id FROM catalog_sections ORDER BY sort_order, id")
        rows = cur.fetchall()
        return [{"id": r["id"], "name": r["name"], "parent_id": r["parent_id"]} for r in rows]
    finally:
        conn.close()


# === API Фото товаров ===

@app.get("/api/products/{article}/photos")
async def get_product_photos(article: str):
    """Получить фото товара из product_photos"""
    import sqlite3 as _sqlite3
    db_path = "/opt/order_bot/orders.db"
    conn = _sqlite3.connect(db_path)
    conn.row_factory = _sqlite3.Row
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT local_path, file_id FROM product_photos WHERE article = ? ORDER BY rowid",
            (article,)
        )
        rows = cur.fetchall()
        result = []
        for row in rows:
            local_path = row["local_path"]
            # url = "https://gelkaravan.ru/" + local_path
            # local_path пример: assets/photos/Mag4DGel_1.jpg
            # публичный путь: https://gelkaravan.ru/assets/photos/Mag4DGel_1.jpg
            filename = local_path.split("/")[-1]
            url = "https://gelkaravan.ru/assets/photos/" + filename
            result.append({
                "local_path": local_path,
                "url": url,
                "file_id": row["file_id"]
            })
        return result
    finally:
        conn.close()
