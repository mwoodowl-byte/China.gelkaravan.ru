"""
OCR-сервис для распознавания накладных через GPT-4o Vision.
Обёртка над parsers.invoice_parser с async-интерфейсом.
"""

import asyncio
import base64
import json
import os
from pathlib import Path

from openai import AsyncOpenAI


PROMPT = """Это фото накладной от китайского поставщика. Внимательно изучи таблицу товаров.
Часто в таблице есть колонки: 图片 (фото), 名称 (название), 数量 (количество), 单价 (цена), 总价 (итого), 箱数 (коробки), 箱规 (шт/коробка).

Извлеки ВСЕ товары из таблицы. Даже если текст мелкий или нечёткий — постарайся распознать.

Формат JSON: [{
  "name_cn": "оригинальное название на китайском",
  "name_ru": "краткий перевод на русский (без деталей)",
  "price_cny": число (цена за штуку в юанях),
  "quantity": число (общее количество штук),
  "article": null или строка (артикул),
  "box_qty": null или число (количество штук в одной коробке)
}]

ВАЖНЫЕ ПРАВИЛА:
1. Если видишь колонку "箱数" (коробки) и "箱规" (шт/коробка) — quantity = 箱数 × 箱规
2. Если видишь только "箱数" без "箱规" — quantity = 箱数 (предполагаем что это уже штуки)
3. Если цена не указана — ставь 0, но не пропускай товар
4. Если название содержит лишние символы (★, ☆, ◆, ※) — удали их
5. Для перевода на русский: оставь только суть (например "брелок ракушка", "магнит дельфин")

Верни ТОЛЬКО JSON массив без пояснений."""


async def recognize_invoice(image_path: str, api_key: str) -> list[dict]:
    """
    Отправляет фото накладной в GPT-4o Vision.
    Возвращает список позиций:
    [{"name_cn": "...", "name_ru": "...", "price_cny": 0.0, "quantity": 0, "article": None, "box_qty": None}]
    """
    path = Path(image_path)
    ext = path.suffix.lower()
    mime_map = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
        ".gif": "image/gif",
    }
    mime_type = mime_map.get(ext, "image/jpeg")

    with open(image_path, "rb") as f:
        image_data = base64.b64encode(f.read()).decode("utf-8")

    client = AsyncOpenAI(api_key=api_key)

    response = await client.chat.completions.create(
        model="gpt-4o",
        messages=[
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": PROMPT},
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
        parts = raw.split("```")
        raw = parts[1] if len(parts) > 1 else raw
        if raw.startswith("json"):
            raw = raw[4:]

    items = json.loads(raw.strip())
    return items if isinstance(items, list) else []
