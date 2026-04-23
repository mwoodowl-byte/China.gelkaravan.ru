"""
Аналитика — агрегированные данные по заказам, расходам, поставщикам
"""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import func, extract
from datetime import datetime, timedelta
from .database import get_db
from .models import Order, OrderItem, UzhouBalance, YuanPurchase, Supplier, OrderStatus

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("/summary")
def get_summary(db: Session = Depends(get_db)):
    """Общая сводка"""
    total_orders = db.query(Order).count()
    active_orders = db.query(Order).filter(
        Order.status.notin_([OrderStatus.RECEIVED, OrderStatus.IN_1C])
    ).count()
    received_orders = db.query(Order).filter(
        Order.status.in_([OrderStatus.RECEIVED, OrderStatus.IN_1C])
    ).count()

    # Баланс Учжоу
    last_balance = db.query(UzhouBalance).order_by(UzhouBalance.id.desc()).first()
    uzhou_balance = last_balance.balance_after if last_balance else 0

    # Всего потрачено на товары (сумма всех заказов в юанях с комиссией)
    total_cny_result = db.query(func.sum(Order.total_cny)).scalar() or 0

    # Всего на доставку
    total_delivery = db.query(func.sum(Order.total_delivery_rub)).scalar() or 0

    # Поставщиков
    supplier_count = db.query(Supplier).count()

    # Средний % доставки по заказам где он рассчитан
    avg_delivery_pct = db.query(func.avg(Order.delivery_pct)).filter(
        Order.delivery_pct.isnot(None)
    ).scalar() or 0

    return {
        "total_orders": total_orders,
        "active_orders": active_orders,
        "received_orders": received_orders,
        "uzhou_balance_cny": round(uzhou_balance),
        "total_ordered_cny": round(total_cny_result),
        "total_delivery_rub": round(total_delivery),
        "supplier_count": supplier_count,
        "avg_delivery_pct": round(avg_delivery_pct, 1),
    }


@router.get("/by-supplier")
def get_by_supplier(db: Session = Depends(get_db)):
    """Статистика по поставщикам"""
    suppliers = db.query(Supplier).all()
    result = []
    for s in suppliers:
        orders = db.query(Order).filter(Order.supplier_id == s.id).all()
        total_cny = sum(o.total_cny or 0 for o in orders)
        result.append({
            "supplier": s.name,
            "orders_count": len(orders),
            "total_cny": round(total_cny),
        })
    return sorted(result, key=lambda x: x["total_cny"], reverse=True)


@router.get("/uzhou-flow")
def get_uzhou_flow(db: Session = Depends(get_db)):
    """Движение денег у Учжоу — последние 30 транзакций"""
    transactions = db.query(UzhouBalance).order_by(
        UzhouBalance.created_at.desc()
    ).limit(30).all()
    return [
        {
            "date": t.created_at.strftime("%d.%m"),
            "type": t.transaction_type,
            "amount": t.amount_cny,
            "balance": t.balance_after,
            "description": t.description,
        }
        for t in reversed(transactions)
    ]


@router.get("/orders-by-status")
def get_orders_by_status(db: Session = Depends(get_db)):
    """Количество заказов по статусам"""
    result = db.query(Order.status, func.count(Order.id)).group_by(Order.status).all()
    return [{"status": str(s), "count": c} for s, c in result]
