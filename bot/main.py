"""
Telegram-бот China Tracker
Быстрые действия с телефона: загрузка накладных, баланс Учжоу, статусы заказов
"""

import os
import sys
import logging
import httpx
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / '.env')

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton
from telegram.ext import (
    Application, CommandHandler, MessageHandler, CallbackQueryHandler,
    ContextTypes, filters, ConversationHandler
)

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

TOKEN = os.getenv('CHINA_BOT_TOKEN')
API_BASE = 'http://localhost:8300/api'
ALLOWED_USER = int(os.getenv('ALLOWED_USER_ID', '309924638'))

# Состояния ConversationHandler
(
    WAIT_SUPPLIER, WAIT_YUAN_RATE, WAIT_INVOICE,
    WAIT_DEPOSIT_AMOUNT, WAIT_DEPOSIT_RATE, WAIT_DEPOSIT_NOTES,
    WAIT_UZHOU_REPORT,
    WAIT_NEW_SUPPLIER_NAME, WAIT_NEW_SUPPLIER_WECHAT,
    WAIT_READY_DATE,
    WAIT_PHOTO_ITEM_SELECT,
) = range(11)


def is_allowed(update: Update) -> bool:
    """Только личка от авторизованного пользователя"""
    if update.effective_user.id != ALLOWED_USER:
        return False
    if update.effective_chat and update.effective_chat.type != 'private':
        return False
    return True


async def api_get(path: str) -> dict:
    async with httpx.AsyncClient() as client:
        r = await client.get(API_BASE + path, timeout=30)
        r.raise_for_status()
        return r.json()


async def api_post(path: str, **kwargs) -> dict:
    async with httpx.AsyncClient() as client:
        r = await client.post(API_BASE + path, timeout=60, **kwargs)
        r.raise_for_status()
        return r.json()


async def api_patch(path: str, **kwargs) -> dict:
    async with httpx.AsyncClient() as client:
        r = await client.patch(API_BASE + path, timeout=30, **kwargs)
        r.raise_for_status()
        return r.json()


# ─── ГЛАВНОЕ МЕНЮ ────────────────────────────────────────────────────────────

def main_menu_keyboard():
    """Инлайн-кнопки под конкретным сообщением"""
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📦 Новый заказ", callback_data="new_order"),
         InlineKeyboardButton("📋 Заказы", callback_data="list_orders")],
        [InlineKeyboardButton("💰 Баланс Учжоу", callback_data="uzhou_balance"),
         InlineKeyboardButton("📋 Отчёт Учжоу", callback_data="uzhou_report")],
        [InlineKeyboardButton("🚚 Доставка", callback_data="delivery_calc"),
         InlineKeyboardButton("🌐 Веб-панель", url="https://china.gelkaravan.ru")],
        [InlineKeyboardButton("👤 Добавить поставщика", callback_data="add_supplier")],
    ])


def persistent_keyboard():
    """Постоянная клавиатура внизу экрана"""
    return ReplyKeyboardMarkup(
        [
            ["📦 Новый заказ"],
            ["📋 Список заказов"],
            ["💰 Баланс Учжоу"],
            ["📋 Отчёт Учжоу"],
            ["🚚 Калькулятор доставки"],
            ["👤 Добавить поставщика"],
            ["🌐 Веб-панель"],
        ],
        resize_keyboard=True,
        is_persistent=True,
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update):
        return
    await update.message.reply_text(
        "🇨🇳 *China Tracker*\n\nУправление китайскими закупками",
        parse_mode='Markdown',
        reply_markup=persistent_keyboard()
    )


async def menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update):
        return
    await update.message.reply_text(
        "Главное меню:",
        reply_markup=main_menu_keyboard()
    )


# ─── БАЛАНС УЧЖОУ ────────────────────────────────────────────────────────────

async def show_uzhou_balance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    try:
        data = await api_get('/uzhou/balance')
        balance = data['balance_cny']
        hist = await api_get('/uzhou/history')
        
        text = f"💰 *Баланс Учжоу*\n\n`{balance:,.0f} ¥`\n\n"
        
        if hist:
            text += "*Последние операции:*\n"
            for t in hist[:5]:
                icon = "➕" if t.get('operation') == 'deposit' else "➖"
                text += f"{icon} {t['amount_cny']:,.0f} ¥ — {t.get('description', '—')}\n"
                text += f"   Остаток: `{t['balance_after']:,.0f} ¥`\n"

        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("➕ Пополнить", callback_data="uzhou_deposit"),
             InlineKeyboardButton("📋 Отчёт Учжоу", callback_data="uzhou_report")],
            [InlineKeyboardButton("◀️ Меню", callback_data="main_menu")],
        ])
        await query.edit_message_text(text, parse_mode='Markdown', reply_markup=kb)
    except Exception as e:
        await query.edit_message_text(f"Ошибка: {e}")


# ─── ПОПОЛНЕНИЕ УЧЖОУ ────────────────────────────────────────────────────────

async def start_deposit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data.clear()
    await query.edit_message_text(
        "💳 *Пополнение баланса Учжоу*\n\nСколько юаней получил Учжоу?",
        parse_mode='Markdown',
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ Отмена", callback_data="main_menu")]])
    )
    return WAIT_DEPOSIT_AMOUNT


async def got_deposit_amount(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        amount = float(update.message.text.replace(',', '.').replace(' ', ''))
        context.user_data['dep_amount'] = amount
        await update.message.reply_text(
            f"✅ Сумма: *{amount:,.0f} ¥*\n\nКурс покупки (₽ за 1 ¥)?",
            parse_mode='Markdown'
        )
        return WAIT_DEPOSIT_RATE
    except ValueError:
        await update.message.reply_text("Введи число, например: 100000")
        return WAIT_DEPOSIT_AMOUNT


async def got_deposit_rate(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        rate = float(update.message.text.replace(',', '.'))
        amount = context.user_data['dep_amount']
        rub = amount * rate
        context.user_data['dep_rate'] = rate
        
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("✅ Подтвердить", callback_data="deposit_confirm"),
             InlineKeyboardButton("❌ Отмена", callback_data="main_menu")]
        ])
        await update.message.reply_text(
            f"📊 *Итог пополнения:*\n\n"
            f"Юаней: `{amount:,.0f} ¥`\n"
            f"Курс: `{rate} ₽/¥`\n"
            f"Потрачено рублей: `{rub:,.0f} ₽`",
            parse_mode='Markdown',
            reply_markup=kb
        )
        return WAIT_DEPOSIT_NOTES
    except ValueError:
        await update.message.reply_text("Введи курс, например: 11.85")
        return WAIT_DEPOSIT_RATE


async def confirm_deposit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    try:
        amount = context.user_data['dep_amount']
        rate = context.user_data['dep_rate']
        data = await api_post(f'/uzhou/deposit?amount_cny={amount}&yuan_rate={rate}')
        await query.edit_message_text(
            f"✅ *Пополнено!*\n\n"
            f"Добавлено: `{amount:,.0f} ¥`\n"
            f"Новый баланс: `{data['balance_after']:,.0f} ¥`",
            parse_mode='Markdown',
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("◀️ Меню", callback_data="main_menu")]])
        )
    except Exception as e:
        await query.edit_message_text(f"Ошибка: {e}")
    context.user_data.clear()
    return ConversationHandler.END


# ─── ОТЧЁТ УЧЖОУ ─────────────────────────────────────────────────────────────

async def start_uzhou_report(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await query.edit_message_text(
        "📋 *Отчёт Учжоу*\n\nВставь текст отчёта:\n\n"
        "_Например: Оплатил магниты стразы 3000 юаней. 3000+3%=3090. 125000-3090=121910. Остаток 121910_",
        parse_mode='Markdown',
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ Отмена", callback_data="main_menu")]])
    )
    return WAIT_UZHOU_REPORT


async def got_uzhou_report(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    msg = await update.message.reply_text("⏳ GPT читает отчёт...")
    try:
        data = await api_post(f'/uzhou/parse-report?text={httpx.URL("", params={"text": text}).params}')
        # Прямой вызов с params
        async with httpx.AsyncClient() as client:
            r = await client.post(API_BASE + '/uzhou/parse-report', params={'text': text}, timeout=30)
            data = r.json()

        await msg.edit_text(
            f"✅ *Распознано:*\n\n"
            f"📝 {data.get('description', '—')}\n\n"
            f"💴 Сумма: `{data.get('amount_cny', 0):,.0f} ¥`\n"
            f"➕ Комиссия {data.get('commission_pct', 3)}%: `{data.get('total_cny', 0):,.0f} ¥`\n"
            f"💰 Остаток у Учжоу: `{data.get('balance_after', 0):,.0f} ¥`",
            parse_mode='Markdown',
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("◀️ Меню", callback_data="main_menu")]])
        )
    except Exception as e:
        await msg.edit_text(f"Ошибка распознавания: {e}")
    return ConversationHandler.END


# ─── СПИСОК ЗАКАЗОВ ──────────────────────────────────────────────────────────

async def list_orders(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    try:
        orders = await api_get('/orders')
        if not orders:
            text = "📦 *Заказов пока нет*\n\nСоздайте первый!"
        else:
            STATUS_RU = {
                'created': '🆕 Создан',
                'deposit_paid': '💳 Депозит',
                'in_production': '🏭 В произв.',
                'balance_paid': '✅ Оплачен',
                'shipped': '📬 Отправлен',
                'in_moscow': '🚉 В Москве',
                'received': '📥 Получен',
                'in_1c': '💾 В 1С',
            }
            text = "📦 *Последние заказы:*\n\n"
            for o in orders[:8]:
                status = STATUS_RU.get(o['status'], o['status'])
                text += f"#{o['id']} {o.get('supplier','—')} — {status}\n"
                if o.get('total_cny'):
                    text += f"   `{o['total_cny']:,.0f} ¥` · {o['items_count']} позиций\n"

        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("➕ Новый заказ", callback_data="new_order")],
            [InlineKeyboardButton("🌐 Все заказы на сайте", url="https://china.gelkaravan.ru")],
            [InlineKeyboardButton("◀️ Меню", callback_data="main_menu")],
        ])
        await query.edit_message_text(text, parse_mode='Markdown', reply_markup=kb)
    except Exception as e:
        await query.edit_message_text(f"Ошибка: {e}")


# ─── НОВЫЙ ЗАКАЗ ─────────────────────────────────────────────────────────────

async def start_new_order(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data.clear()
    
    try:
        suppliers = await api_get('/suppliers')
        if not suppliers:
            await query.edit_message_text(
                "Сначала добавьте поставщика на сайте:\nhttps://china.gelkaravan.ru",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("◀️ Меню", callback_data="main_menu")]])
            )
            return ConversationHandler.END

        buttons = [[InlineKeyboardButton(s['name'], callback_data=f"sup_{s['id']}")] for s in suppliers]
        buttons.append([InlineKeyboardButton("❌ Отмена", callback_data="main_menu")])
        await query.edit_message_text(
            "📦 *Новый заказ*\n\nВыбери поставщика:",
            parse_mode='Markdown',
            reply_markup=InlineKeyboardMarkup(buttons)
        )
        return WAIT_SUPPLIER
    except Exception as e:
        await query.edit_message_text(f"Ошибка: {e}")
        return ConversationHandler.END


async def got_supplier(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    sup_id = int(query.data.split('_')[1])
    context.user_data['supplier_id'] = sup_id
    await query.edit_message_text(
        "💴 Курс юаня на сегодня (₽ за 1 ¥)?\n\n_Например: 11.65_",
        parse_mode='Markdown',
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ Отмена", callback_data="main_menu")]])
    )
    return WAIT_YUAN_RATE



async def add_supplier_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Начало добавления поставщика"""
    query = update.callback_query
    if query:
        await query.answer()
        msg = query.message
    else:
        msg = update.message
    
    await msg.reply_text(
        "👤 *Добавить поставщика*\n\nВведи имя поставщика (как называешь его):",
        parse_mode='Markdown',
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ Отмена", callback_data="main_menu")]])
    )
    return WAIT_NEW_SUPPLIER_NAME


async def got_supplier_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Получили имя поставщика, спрашиваем WeChat"""
    name = update.message.text.strip()
    if not name:
        await update.message.reply_text("Имя не может быть пустым. Попробуй ещё раз:")
        return WAIT_NEW_SUPPLIER_NAME
    
    context.user_data['new_supplier_name'] = name
    await update.message.reply_text(
        f"✅ Имя: *{name}*\n\nВведи WeChat ID поставщика (или нажми /skip чтобы пропустить):",
        parse_mode='Markdown'
    )
    return WAIT_NEW_SUPPLIER_WECHAT


async def got_supplier_wechat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Получили WeChat, сохраняем поставщика"""
    text = update.message.text.strip()
    wechat_id = None if text.lower() in ['/skip', '-', 'нет', ''] else text
    
    name = context.user_data.get('new_supplier_name', '')
    
    data = await api_post('/suppliers', {
        'name': name,
        'wechat_id': wechat_id,
        'agent': 'Учжоу',
        'commission_pct': 3.0
    })
    
    if data and data.get('id'):
        await update.message.reply_text(
            f"✅ Поставщик *{name}* добавлен! (ID: {data['id']})\n\nТеперь можно создавать заказы.",
            parse_mode='Markdown',
            reply_markup=main_menu_keyboard()
        )
    else:
        await update.message.reply_text(
            "❌ Ошибка при добавлении. Попробуй через сайт: https://china.gelkaravan.ru",
            reply_markup=main_menu_keyboard()
        )
    
    return ConversationHandler.END


async def got_yuan_rate(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        rate = float(update.message.text.replace(',', '.'))
        context.user_data['yuan_rate'] = rate
        await update.message.reply_text(
            f"Курс: *{rate} ₽/¥*\n\nТеперь скинь фото или скрин накладной.\n"
            "_(или напиши /skip чтобы пропустить и добавить позже)_",
            parse_mode='Markdown'
        )
        return WAIT_INVOICE
    except ValueError:
        await update.message.reply_text("Введи число, например: 11.65")
        return WAIT_YUAN_RATE


async def got_invoice_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    photo = update.message.photo[-1] if update.message.photo else None
    doc = update.message.document

    file_obj = photo or doc
    if not file_obj:
        await update.message.reply_text("Пришли фото или документ (JPG, PNG, XLSX)")
        return WAIT_INVOICE

    # Определяем тип файла
    if photo:
        ext = '.jpg'
        is_excel = False
    else:
        ext = Path(doc.file_name).suffix.lower() if doc.file_name else ''
        is_excel = ext in ('.xlsx', '.xls', '.xlsm')

    if is_excel:
        msg = await update.message.reply_text("⏳ Читаю Excel накладную...")
    else:
        msg = await update.message.reply_text("⏳ GPT читает накладную, подожди...")

    try:
        tg_file = await context.bot.get_file(file_obj.file_id)
        save_path = f"/tmp/invoice_{update.effective_user.id}{ext}"
        await tg_file.download_to_drive(save_path)

        async with httpx.AsyncClient() as client:
            with open(save_path, 'rb') as f:
                # Excel — используем быстрый парсер без GPT
                if is_excel:
                    mime = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
                    r = await client.post(
                        API_BASE + '/orders/parse-excel',
                        files={'file': (f'invoice{ext}', f, mime)},
                        timeout=60
                    )
                else:
                    r = await client.post(
                        API_BASE + '/orders/parse-invoice',
                        files={'file': (f'invoice{ext}', f, 'image/jpeg')},
                        timeout=60
                    )
            data = r.json()

        items = data.get('items', [])
        context.user_data['parsed_invoice'] = data

        if not items:
            text = "⚠️ Не удалось распознать товары. Создам заказ без позиций — добавишь вручную на сайте."
            kb = InlineKeyboardMarkup([
                [InlineKeyboardButton("✅ Создать заказ", callback_data="order_confirm"),
                 InlineKeyboardButton("❌ Отмена", callback_data="main_menu")]
            ])
        else:
            text = f"✅ *GPT-4o распознал {len(items)} позиций:*\n\n"
            total_cny = 0.0
            for i in items:
                name = i.get('name_ru') or i.get('name_cn') or '—'
                price = i.get('price_cny') or 0
                qty = i.get('quantity') or 0
                total_cny += (price or 0) * (qty or 0)
                text += f"• {name} — {price} ¥ × {qty} шт\n"
            if len(items) > 10:
                text += f"_...и ещё {len(items)-10} позиций_\n"
            text += f"\n💰 *Итого: {total_cny:,.0f} ¥*\n\nПодтвердить и создать заказ?"
            kb = InlineKeyboardMarkup([
                [InlineKeyboardButton("✅ Подтвердить", callback_data="order_confirm"),
                 InlineKeyboardButton("✏️ Редактировать", callback_data="main_menu")],
                [InlineKeyboardButton("❌ Отмена", callback_data="main_menu")]
            ])

        await msg.edit_text(text, parse_mode='Markdown', reply_markup=kb)
        return WAIT_INVOICE

    except Exception as e:
        await msg.edit_text(f"Ошибка: {e}")
        return WAIT_INVOICE


async def skip_invoice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data['parsed_invoice'] = None
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ Создать заказ", callback_data="order_confirm"),
         InlineKeyboardButton("❌ Отмена", callback_data="main_menu")]
    ])
    await update.message.reply_text("Создать заказ без накладной?", reply_markup=kb)
    return WAIT_INVOICE


async def confirm_order(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    try:
        sup_id = context.user_data['supplier_id']
        rate = context.user_data['yuan_rate']
        order_data = await api_post(f'/orders?supplier_id={sup_id}&yuan_rate={rate}')
        order_id = order_data['id']

        # Добавляем позиции из накладной если они есть
        invoice = context.user_data.get('parsed_invoice')
        items_added = 0
        if invoice:
            items = invoice.get('items', [])
            if items:
                result = await api_post(f'/orders/{order_id}/items', json=items)
                items_added = result.get('items_added', 0)

        context.user_data['order_id'] = order_id
        items_text = f"\n📦 Добавлено позиций: *{items_added}*" if items_added else ""
        await query.edit_message_text(
            f"✅ *Заказ #{order_id} создан!*{items_text}\n\n"
            f"Укажи дату готовности (когда поставщик обещал сделать)?\n"
            f"Формат: ДД.ММ.ГГГГ",
            parse_mode='Markdown',
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("📅 Укажи дату готовности", callback_data="set_ready_date")],
                [InlineKeyboardButton("⏭ Пропустить", callback_data="skip_ready_date")],
            ])
        )
        return WAIT_READY_DATE
    except Exception as e:
        await query.edit_message_text(f"Ошибка: {e}")
        context.user_data.clear()
        return ConversationHandler.END


async def ask_ready_date(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Нажали кнопку 'Укажи дату готовности'"""
    query = update.callback_query
    await query.answer()
    await query.edit_message_text(
        "📅 Введи дату готовности в формате *ДД.ММ.ГГГГ*\n"
        "_(например: 25.04.2025)_",
        parse_mode='Markdown',
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⏭ Пропустить", callback_data="skip_ready_date")]])
    )
    return WAIT_READY_DATE


async def got_ready_date(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Получили дату готовности текстом"""
    from datetime import datetime as dt
    text = update.message.text.strip()
    order_id = context.user_data.get('order_id')
    try:
        date_obj = dt.strptime(text, "%d.%m.%Y")
        ready_date = date_obj.strftime("%Y-%m-%d")
        await api_patch(f'/orders/{order_id}', params={'ready_date': ready_date})
        await update.message.reply_text(
            f"✅ Дата готовности установлена: *{text}*\n\n"
            f"Бот напомнит тебе в этот день в 12:00 МСК.\n\n"
            f"Смотри детали на сайте:\nhttps://china.gelkaravan.ru",
            parse_mode='Markdown',
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("◀️ Меню", callback_data="main_menu")]])
        )
    except ValueError:
        await update.message.reply_text(
            "❌ Неверный формат. Введи дату как *ДД.ММ.ГГГГ*, например: `25.04.2025`",
            parse_mode='Markdown'
        )
        return WAIT_READY_DATE
    except Exception as e:
        await update.message.reply_text(f"Ошибка сохранения: {e}")
    context.user_data.clear()
    return ConversationHandler.END


async def skip_ready_date(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Пропустили дату готовности"""
    query = update.callback_query
    await query.answer()
    order_id = context.user_data.get('order_id', '?')
    await query.edit_message_text(
        f"👍 Заказ #{order_id} создан без даты готовности.\n\n"
        f"Смотри детали и редактируй на сайте:\nhttps://china.gelkaravan.ru",
        parse_mode='Markdown',
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("◀️ Меню", callback_data="main_menu")]])
    )
    context.user_data.clear()
    return ConversationHandler.END


# ─── КАЛЬКУЛЯТОР ДОСТАВКИ ────────────────────────────────────────────────────

async def delivery_calc(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await query.edit_message_text(
        "🚚 *Калькулятор доставки*\n\n"
        "Введи данные в формате:\n"
        "`вес_кг цена_$/кг курс_$ погрузка_₽ ТК_₽`\n\n"
        "Например: `235 2.5 82 2500 6400`",
        parse_mode='Markdown',
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("◀️ Меню", callback_data="main_menu")]])
    )
    context.user_data['awaiting'] = 'delivery'


KEYBOARD_ACTIONS = {
    "📦 Новый заказ": "new_order",
    "📋 Список заказов": "list_orders",
    "💰 Баланс Учжоу": "uzhou_balance",
    "📋 Отчёт Учжоу": "uzhou_report",
    "🚚 Калькулятор доставки": "delivery_calc",
    "👤 Добавить поставщика": "add_supplier",
    "🌐 Веб-панель": "web_panel",
}


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update):
        return

    text = update.message.text

    # Кнопки постоянной клавиатуры
    if text in KEYBOARD_ACTIONS:
        action = KEYBOARD_ACTIONS[text]
        # Эмулируем callback_query через отправку инлайн-меню
        if action == "new_order":
            await update.message.reply_text("📦 Новый заказ:", reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("▶️ Начать", callback_data="new_order")],
            ]))
        elif action == "list_orders":
            await list_orders_text(update, context)
        elif action == "uzhou_balance":
            await uzhou_balance_text(update, context)
        elif action == "uzhou_report":
            await update.message.reply_text(
                "📋 *Отчёт Учжоу*\n\nВставь текст отчёта:",
                parse_mode='Markdown',
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ Отмена", callback_data="main_menu")]])
            )
            context.user_data['awaiting'] = 'uzhou_report'
        elif action == "delivery_calc":
            await update.message.reply_text(
                "🚚 *Калькулятор доставки*\n\n"
                "Введи: `вес_кг цена_$/кг курс_$ погрузка_₽ ТК_₽`\n\n"
                "Например: `235 2.5 82 2500 6400`",
                parse_mode='Markdown'
            )
            context.user_data['awaiting'] = 'delivery'
        elif action == "add_supplier":
            await update.message.reply_text(
                "👤 *Добавить поставщика*\n\nВведи имя поставщика:",
                parse_mode='Markdown',
            )
            context.user_data['awaiting'] = 'supplier_name'
        elif action == "web_panel":
            await update.message.reply_text(
                "🌐 Открывай: https://china.gelkaravan.ru"
            )
        return

    # Ожидаем ввод
    awaiting = context.user_data.get('awaiting')
    if awaiting == 'delivery':
        try:
            parts = text.split()
            w, usd_kg, usd_rate, loading, tc = float(parts[0]), float(parts[1]), float(parts[2]), float(parts[3]), float(parts[4])
            freight_usd = w * usd_kg
            freight_rub = freight_usd * usd_rate
            total = freight_rub + loading + tc
            await update.message.reply_text(
                f"🚚 *Расчёт доставки:*\n\n"
                f"{w} кг × {usd_kg}$ = `{freight_usd:.1f}$`\n"
                f"{freight_usd:.1f}$ × {usd_rate}₽ = `{freight_rub:,.0f} ₽`\n"
                f"Погрузка: `{loading:,.0f} ₽`\n"
                f"ТК Мск→Новороссийск: `{tc:,.0f} ₽`\n\n"
                f"💰 *Итого: {total:,.0f} ₽*",
                parse_mode='Markdown',
            )
            context.user_data['awaiting'] = None
        except (ValueError, IndexError):
            await update.message.reply_text("Формат: `235 2.5 82 2500 6400`", parse_mode='Markdown')
    elif awaiting == 'uzhou_report':
        await got_uzhou_report(update, context)
    elif awaiting == 'supplier_name':
        context.user_data['new_supplier_name'] = text.strip()
        context.user_data['awaiting'] = 'supplier_wechat'
        await update.message.reply_text(
            f"✅ Имя: *{text.strip()}*\n\nВведи WeChat ID (или напиши `-` чтобы пропустить):",
            parse_mode='Markdown'
        )
    elif awaiting == 'supplier_wechat':
        wechat_id = None if text.strip() in ['-', 'нет', ''] else text.strip()
        name = context.user_data.get('new_supplier_name', '')
        try:
            data = await api_post('/suppliers', json={
                'name': name,
                'wechat_id': wechat_id,
                'agent': 'Учжоу',
                'commission_pct': 3.0
            })
            if data and data.get('id'):
                await update.message.reply_text(
                    f"✅ Поставщик *{name}* добавлен! (ID: {data['id']})",
                    parse_mode='Markdown',
                )
            else:
                await update.message.reply_text("❌ Ошибка при добавлении.")
        except Exception as e:
            await update.message.reply_text(f"Ошибка: {e}")
        context.user_data['awaiting'] = None
    else:
        await update.message.reply_text(
            "Используй кнопки меню внизу 👇",
            reply_markup=persistent_keyboard()
        )


async def list_orders_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        orders = await api_get('/orders')
        STATUS_RU = {
            'created': '🆕', 'deposit_paid': '💳', 'in_production': '🏭',
            'balance_paid': '✅', 'shipped': '📬', 'in_moscow': '🚉',
            'received': '📥', 'in_1c': '💾',
        }
        if not orders:
            text = "📦 Заказов пока нет"
        else:
            text = "📦 *Заказы:*\n\n"
            for o in orders[:10]:
                icon = STATUS_RU.get(o['status'], '•')
                text += f"{icon} #{o['id']} {o.get('supplier','—')}"
                if o.get('total_cny'):
                    text += f" — `{o['total_cny']:,.0f} ¥`"
                text += "\n"
        await update.message.reply_text(
            text, parse_mode='Markdown',
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("➕ Новый заказ", callback_data="new_order")],
                [InlineKeyboardButton("🌐 Все на сайте", url="https://china.gelkaravan.ru")],
            ])
        )
    except Exception as e:
        await update.message.reply_text(f"Ошибка: {e}")


async def uzhou_balance_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        data = await api_get('/uzhou/balance')
        hist = await api_get('/uzhou/history')
        text = f"💰 *Баланс Учжоу:* `{data['balance_cny']:,.0f} ¥`\n\n"
        if hist:
            text += "*Последние операции:*\n"
            for t in hist[:5]:
                icon = "➕" if t.get('operation') == 'deposit' else "➖"
                text += f"{icon} {t['amount_cny']:,.0f} ¥ — {t.get('description','—')}\n"
        await update.message.reply_text(
            text, parse_mode='Markdown',
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("➕ Пополнить", callback_data="uzhou_deposit")],
            ])
        )
    except Exception as e:
        await update.message.reply_text(f"Ошибка: {e}")


# ─── CALLBACK ROUTER ─────────────────────────────────────────────────────────

async def callback_router(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    data = query.data

    if data == 'main_menu':
        await query.answer()
        await query.edit_message_text("Главное меню:", reply_markup=main_menu_keyboard())
    elif data == 'uzhou_balance':
        await show_uzhou_balance(update, context)
    elif data == 'list_orders':
        await list_orders(update, context)
    elif data == 'delivery_calc':
        await delivery_calc(update, context)
    elif data == 'add_supplier':
        await add_supplier_start(update, context)


# ─── EXCEL В ЛЮБОЙ МОМЕНТ ────────────────────────────────────────────────────

async def handle_excel_anytime(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обрабатывает xlsx/xls файл в любой момент, даже вне диалога"""
    if not is_allowed(update):
        return
    doc = update.message.document
    ext = Path(doc.file_name).suffix.lower() if doc.file_name else '.xlsx'
    msg = await update.message.reply_text(f"⏳ Читаю Excel: {doc.file_name}...")
    try:
        tg_file = await context.bot.get_file(doc.file_id)
        save_path = f"/tmp/invoice_{update.effective_user.id}{ext}"
        await tg_file.download_to_drive(save_path)

        async with httpx.AsyncClient() as client:
            mime = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
            with open(save_path, 'rb') as f:
                r = await client.post(
                    API_BASE + '/orders/parse-excel',
                    files={'file': (doc.file_name, f, mime)},
                    timeout=60
                )
            data = r.json()

        items = data.get('items', [])
        if not items:
            await msg.edit_text(f"⚠️ Не удалось распознать позиции.\n{data.get('error', '')}")
            return

        total_cny = sum(i.get('total_cny', 0) or 0 for i in items)
        total_ctn = sum(i.get('ctn', 0) or 0 for i in items)

        text = f"✅ *Распознано {len(items)} позиций:*\n\n"
        for i in items[:10]:
            art = i.get('article', '') or ''
            name = i.get('name_cn', '') or ''
            short = (art or name[:15]).replace('\n', ' ')
            text += f"• {short} — {i.get('ctn')} ктн × {i.get('box_qty')} шт = {i.get('quantity')} шт @ {i.get('price_cny')} ¥\n"
        if len(items) > 10:
            text += f"_...и ещё {len(items)-10} позиций_\n"
        text += f"\n📦 Ящиков: *{total_ctn}*\n💰 Сумма: *{total_cny:,.0f} ¥*"

        # Сохраняем в user_data чтобы можно было создать заказ
        context.user_data['parsed_invoice'] = data
        context.user_data['excel_file'] = save_path

        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("📦 Создать заказ с этой накладной", callback_data="new_order_from_excel")],
            [InlineKeyboardButton("❌ Закрыть", callback_data="main_menu")],
        ])
        await msg.edit_text(text, parse_mode='Markdown', reply_markup=kb)

    except Exception as e:
        await msg.edit_text(f"Ошибка: {e}")


# ─── ФОТО ТОВАРА ─────────────────────────────────────────────────────────────

async def handle_photo_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Пользователь прислал фото — спрашиваем к какому товару привязать"""
    if not is_allowed(update):
        return

    photo = update.message.photo[-1]
    # Сохраняем file_id фото
    context.user_data['pending_photo_file_id'] = photo.file_id

    # Берём последние заказы и их позиции
    try:
        orders = await api_get('/orders')
        if not orders:
            await update.message.reply_text("Нет заказов для привязки фото")
            return ConversationHandler.END

        # Берём последние 3 активных заказа
        active_orders = [o for o in orders if o['status'] not in ('received', 'in_1c')][:3]
        if not active_orders:
            active_orders = orders[:3]

        # Собираем позиции из первого заказа (самый свежий)
        buttons = []
        seen_orders = []
        for order in active_orders:
            try:
                order_detail = await api_get(f'/orders/{order["id"]}')
                items = order_detail.get('items', [])
                if items:
                    seen_orders.append(order_detail)
                    for item in items[:5]:
                        label = f"#{order['id']} {item.get('article') or item.get('name_cn', '')[:15] or item.get('name_ru', '')[:15]}"
                        callback_data = f"photo_item_{order['id']}_{item['id']}"
                        buttons.append([InlineKeyboardButton(label, callback_data=callback_data)])
            except Exception:
                continue

        if not buttons:
            await update.message.reply_text("Не найдено позиций в заказах")
            return ConversationHandler.END

        buttons.append([InlineKeyboardButton("❌ Отмена", callback_data="photo_cancel")])
        await update.message.reply_text(
            "📷 *К какому товару привязать фото?*",
            parse_mode='Markdown',
            reply_markup=InlineKeyboardMarkup(buttons)
        )
        return WAIT_PHOTO_ITEM_SELECT

    except Exception as e:
        await update.message.reply_text(f"Ошибка: {e}")
        return ConversationHandler.END


async def got_photo_item_select(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Пользователь выбрал товар для привязки фото"""
    query = update.callback_query
    await query.answer()

    if query.data == 'photo_cancel':
        await query.edit_message_text("Отменено")
        context.user_data.pop('pending_photo_file_id', None)
        return ConversationHandler.END

    # Парсим callback: photo_item_{order_id}_{item_id}
    parts = query.data.split('_')
    order_id = int(parts[2])
    item_id = int(parts[3])

    file_id = context.user_data.pop('pending_photo_file_id', None)
    if not file_id:
        await query.edit_message_text("Фото не найдено, попробуй снова")
        return ConversationHandler.END

    try:
        # Скачиваем фото
        tg_file = await context.bot.get_file(file_id)
        save_path = f"/tmp/item_photo_{update.effective_user.id}.jpg"
        await tg_file.download_to_drive(save_path)

        # Загружаем через API
        async with httpx.AsyncClient() as client:
            with open(save_path, 'rb') as f:
                r = await client.post(
                    f'{API_BASE}/orders/{order_id}/items/{item_id}/image',
                    files={'file': ('photo.jpg', f, 'image/jpeg')},
                    timeout=30
                )
            data = r.json()

        if data.get('ok'):
            await query.edit_message_text(
                f"✅ Фото сохранено!\n\n"
                f"Смотри: https://china.gelkaravan.ru/order.html?id={order_id}",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("◀️ Меню", callback_data="main_menu")]])
            )
        else:
            await query.edit_message_text(f"Ошибка сохранения: {data}")

    except Exception as e:
        await query.edit_message_text(f"Ошибка: {e}")

    return ConversationHandler.END


# ─── ЗАПУСК ───────────────────────────────────────────────────────────────────

def main():
    app = Application.builder().token(TOKEN).build()

    # Conversation: Пополнение Учжоу
    deposit_conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(start_deposit, pattern='^uzhou_deposit$')],
        states={
            WAIT_DEPOSIT_AMOUNT: [MessageHandler(filters.TEXT & ~filters.COMMAND, got_deposit_amount)],
            WAIT_DEPOSIT_RATE: [MessageHandler(filters.TEXT & ~filters.COMMAND, got_deposit_rate)],
            WAIT_DEPOSIT_NOTES: [CallbackQueryHandler(confirm_deposit, pattern='^deposit_confirm$')],
        },
        fallbacks=[CallbackQueryHandler(callback_router, pattern='^main_menu$')],
    )

    # Conversation: Отчёт Учжоу
    uzhou_report_conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(start_uzhou_report, pattern='^uzhou_report$')],
        states={
            WAIT_UZHOU_REPORT: [MessageHandler(filters.TEXT & ~filters.COMMAND, got_uzhou_report)],
        },
        fallbacks=[CallbackQueryHandler(callback_router, pattern='^main_menu$')],
    )

    # Conversation: Новый заказ
    new_order_conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(start_new_order, pattern='^new_order$')],
        states={
            WAIT_SUPPLIER: [CallbackQueryHandler(got_supplier, pattern='^sup_')],
            WAIT_YUAN_RATE: [MessageHandler(filters.TEXT & ~filters.COMMAND, got_yuan_rate)],
            WAIT_INVOICE: [
                MessageHandler(filters.PHOTO | filters.Document.ALL, got_invoice_photo),
                CommandHandler('skip', skip_invoice),
                CallbackQueryHandler(confirm_order, pattern='^order_confirm$'),
            ],
            WAIT_READY_DATE: [
                CallbackQueryHandler(ask_ready_date, pattern='^set_ready_date$'),
                CallbackQueryHandler(skip_ready_date, pattern='^skip_ready_date$'),
                MessageHandler(filters.TEXT & ~filters.COMMAND, got_ready_date),
            ],
        },
        fallbacks=[CallbackQueryHandler(callback_router, pattern='^main_menu$')],
    )

    # Conversation: Привязка фото к товару
    photo_conv = ConversationHandler(
        entry_points=[MessageHandler(filters.PHOTO & filters.ChatType.PRIVATE, handle_photo_message)],
        states={
            WAIT_PHOTO_ITEM_SELECT: [CallbackQueryHandler(got_photo_item_select, pattern='^photo_')],
        },
        fallbacks=[CallbackQueryHandler(callback_router, pattern='^main_menu$')],
    )

    app.add_handler(CommandHandler('start', start))
    app.add_handler(CommandHandler('menu', menu))
    app.add_handler(deposit_conv)
    app.add_handler(uzhou_report_conv)
    app.add_handler(new_order_conv)
    # Обработка xlsx/xls в любой момент (вне диалога)
    app.add_handler(MessageHandler(
        filters.Document.FileExtension("xlsx") | filters.Document.FileExtension("xls"),
        handle_excel_anytime
    ))
    # Обработка фото для привязки к товарам
    app.add_handler(photo_conv)

    # Conversation: Добавить поставщика
    add_supplier_conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(add_supplier_start, pattern='^add_supplier$')],
        states={
            WAIT_NEW_SUPPLIER_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, got_supplier_name)],
            WAIT_NEW_SUPPLIER_WECHAT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, got_supplier_wechat),
                CommandHandler('skip', got_supplier_wechat),
            ],
        },
        fallbacks=[CallbackQueryHandler(callback_router, pattern='^main_menu$')],
    )
    app.add_handler(add_supplier_conv)
    app.add_handler(CallbackQueryHandler(callback_router))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))

    logger.info("Бот запущен")
    app.run_polling(drop_pending_updates=True)


if __name__ == '__main__':
    main()
