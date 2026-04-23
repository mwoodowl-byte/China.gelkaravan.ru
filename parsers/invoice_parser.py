"""
Парсер накладных через GPT-4 Vision.
Принимает: фото, скрин, PDF — любой формат, включая китайский язык.
Возвращает структурированный список товаров.
"""

import base64
import json
import os
from pathlib import Path
from openai import OpenAI

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

SYSTEM_PROMPT = """Ты — помощник по распознаванию торговых накладных из Китая.
Твоя задача: извлечь из изображения или документа список товаров и перевести на русский язык.

Верни JSON в формате:
{
  "supplier": "название магазина если есть",
  "invoice_number": "номер накладной если есть",
  "total_cny": суммарная стоимость в юанях если указана,
  "items": [
    {
      "name_cn": "оригинальное название на китайском",
      "name_ru": "перевод на русский, короткое понятное название",
      "article": "артикул если есть",
      "price_cny": цена за единицу в юанях,
      "quantity": количество штук,
      "box_qty": количество в коробке если указано,
      "total_cny": итого за позицию
    }
  ]
}

Правила:
- Переводи названия кратко и понятно, например "Деревянный магнит Сочи 10х10"
- Если цены в других валютах — конвертируй в юани или укажи как есть
- Если поле не найдено — ставь null
- Верни ТОЛЬКО JSON, без пояснений
"""


def encode_image(image_path: str) -> str:
    """Кодирует изображение в base64"""
    with open(image_path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")


def parse_invoice_from_image(image_path: str) -> dict:
    """
    Распознаёт накладную из изображения (фото/скрин).
    Возвращает dict с полями supplier, items, total_cny.
    """
    ext = Path(image_path).suffix.lower()
    mime_map = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
        ".gif": "image/gif",
    }
    mime_type = mime_map.get(ext, "image/jpeg")
    image_data = encode_image(image_path)

    response = client.chat.completions.create(
        model="gpt-4o",
        messages=[
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": SYSTEM_PROMPT},
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:{mime_type};base64,{image_data}",
                            "detail": "high"
                        }
                    }
                ]
            }
        ],
        max_tokens=4096,
    )

    raw = response.choices[0].message.content.strip()

    # Убираем markdown-обёртку если есть
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]

    return json.loads(raw)


def parse_invoice_from_text(text: str) -> dict:
    """
    Распознаёт накладную из текста (например, скопированного из Excel или сообщения).
    """
    response = client.chat.completions.create(
        model="gpt-4o",
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"Вот текст накладной:\n\n{text}"}
        ],
        max_tokens=4096,
    )

    raw = response.choices[0].message.content.strip()
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]

    return json.loads(raw)


def parse_uzhou_report(text: str) -> dict:
    """
    Парсит отчёт Учжоу вида:
    'Оплатил магниты стразы 3000 юаней. 3000+3%=3090. 125000-3090=121910. Остаток 121910'
    """
    prompt = """Из текста отчёта агента по оплате извлеки данные.
Верни JSON:
{
  "description": "за что оплата",
  "amount_cny": сумма в юанях без комиссии,
  "commission_pct": процент комиссии (обычно 3),
  "total_cny": сумма с комиссией,
  "balance_after": остаток после оплаты
}
Верни ТОЛЬКО JSON."""

    response = client.chat.completions.create(
        model="gpt-4o",
        messages=[
            {"role": "system", "content": prompt},
            {"role": "user", "content": text}
        ],
        max_tokens=512,
    )

    raw = response.choices[0].message.content.strip()
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]

    return json.loads(raw)
