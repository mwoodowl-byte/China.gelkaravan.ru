from sqlalchemy import Column, Integer, String, Float, DateTime, ForeignKey, Text, Enum
from sqlalchemy.orm import declarative_base, relationship
from datetime import datetime
import enum

Base = declarative_base()


class OrderStatus(str, enum.Enum):
    CREATED = "created"               # Создан
    AWAITING_DEPOSIT = "awaiting_deposit"  # Ожидает депозит
    DEPOSIT_PAID = "deposit_paid"     # Депозит оплачен
    IN_PRODUCTION = "in_production"   # В производстве
    BALANCE_PAID = "balance_paid"     # Остаток оплачен
    READY = "ready"                   # Готов к отправке
    SHIPPED = "shipped"               # Отправлен
    IN_MOSCOW = "in_moscow"           # В Москве
    RECEIVED = "received"             # Получен
    IN_1C = "in_1c"                   # Загружен в 1С


class Supplier(Base):
    """Поставщик (магазин в WeChat)"""
    __tablename__ = "suppliers"

    id = Column(Integer, primary_key=True)
    name = Column(String(200), nullable=False)          # Название магазина
    wechat_id = Column(String(100), nullable=True)      # WeChat ID
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    orders = relationship("Order", back_populates="supplier")


class Order(Base):
    """Заказ у поставщика"""
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True)
    supplier_id = Column(Integer, ForeignKey("suppliers.id"), nullable=False)
    status = Column(Enum(OrderStatus), default=OrderStatus.CREATED)

    # Финансы
    total_cny = Column(Float, default=0)        # Сумма заказа в юанях
    yuan_rate = Column(Float, nullable=True)    # Курс юаня при закупке
    agent_commission = Column(Float, default=3) # Комиссия Учжоу %

    # Доставка
    carrier = Column(String(50), nullable=True)  # "lesha" или "zhenya"
    weight_kg = Column(Float, nullable=True)
    delivery_usd_per_kg = Column(Float, nullable=True)
    delivery_loading_rub = Column(Float, nullable=True)
    boxes_count = Column(Integer, nullable=True)      # Количество коробок
    cargo_places = Column(Integer, nullable=True)     # Количество грузовых мест
    delivery_tc_rub = Column(Float, nullable=True)      # ТК Москва-Новороссийск
    usd_rate = Column(Float, nullable=True)             # Курс $ на дату прихода
    total_delivery_rub = Column(Float, nullable=True)   # Итог доставки

    # Себестоимость
    delivery_pct = Column(Float, nullable=True)         # % доставки от стоимости товара

    # Перевозчик - дополнительные поля
    carrier_tracking = Column(String(200), nullable=True)    # Номер накладной у перевозчика
    carrier_received_date = Column(String(10), nullable=True) # Дата принятия груза перевозчиком

    # Напоминания
    ready_date = Column(String(10), nullable=True)      # Дата готовности YYYY-MM-DD

    # Мета
    notes = Column(Text, nullable=True)
    invoice_file = Column(String(500), nullable=True)   # Путь к файлу накладной
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    supplier = relationship("Supplier", back_populates="orders")
    items = relationship("OrderItem", back_populates="order", cascade="all, delete-orphan")
    payments = relationship("Payment", back_populates="order", cascade="all, delete-orphan")


class OrderItem(Base):
    """Позиция товара в заказе"""
    __tablename__ = "order_items"

    id = Column(Integer, primary_key=True)
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=False)

    name_cn = Column(String(500), nullable=True)        # Оригинальное название (китайский)
    name_ru = Column(String(500), nullable=False)       # Русское название (переведённое/введённое)
    article = Column(String(100), nullable=True)        # Артикул
    barcode = Column(String(20), nullable=True)         # EAN-13

    price_cny = Column(Float, nullable=False)           # Цена за единицу в юанях
    quantity = Column(Integer, nullable=False)
    box_qty = Column(Integer, nullable=True)            # Количество в коробке

    # Фото товара
    image_path = Column(Text, nullable=True)            # Путь к фото (относительно uploads/images/)

    # Рассчитывается автоматически
    cost_price_rub = Column(Float, nullable=True)       # Себестоимость в рублях
    sale_price_rub = Column(Float, nullable=True)       # Цена продажи (оптовая)
    markup_pct = Column(Float, nullable=True)           # Наценка %

    order = relationship("Order", back_populates="items")


class Payment(Base):
    """Платёж по заказу через Учжоу"""
    __tablename__ = "payments"

    id = Column(Integer, primary_key=True)
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=False)

    payment_type = Column(String(50), nullable=False)   # "deposit" или "balance"
    amount_cny = Column(Float, nullable=False)          # Сумма в юанях
    commission_cny = Column(Float, nullable=False)      # Комиссия 3%
    total_cny = Column(Float, nullable=False)           # Итого с комиссией
    balance_after = Column(Float, nullable=True)        # Остаток у Учжоу после оплаты
    paid_at = Column(DateTime, default=datetime.utcnow)
    notes = Column(Text, nullable=True)

    order = relationship("Order", back_populates="payments")


class UzhouBalance(Base):
    """Кошелёк Учжоу — история пополнений и остатки"""
    __tablename__ = "uzhou_balance"

    id = Column(Integer, primary_key=True)
    transaction_type = Column(String(20), nullable=False)  # "deposit" (пополнение) / "payment"
    amount_cny = Column(Float, nullable=False)
    yuan_rate = Column(Float, nullable=True)               # Курс при пополнении
    amount_rub = Column(Float, nullable=True)              # Рублей потрачено
    balance_after = Column(Float, nullable=False)          # Остаток после операции
    description = Column(String(500), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class YuanPurchase(Base):
    """История закупки юаней"""
    __tablename__ = "yuan_purchases"

    id = Column(Integer, primary_key=True)
    amount_cny = Column(Float, nullable=False)       # Сколько юаней купили
    rate = Column(Float, nullable=False)             # Курс рублей за 1 юань
    amount_rub = Column(Float, nullable=False)       # Рублей потрачено
    purchased_at = Column(DateTime, default=datetime.utcnow)
    notes = Column(Text, nullable=True)
