
## [2026-04-22 20:02 UTC] — Fix SPA routing + SSL for china.gelkaravan.ru

**Задача:** Исправить 404 ошибку на клиентских маршрутах и SSL сертификат
**Что сделано:** 
1. SSL: Обновлён nginx конфиг — сертификат сменён с gelkaravan.ru на china.gelkaravan.ru
2. SPA: Добавлен fallback для клиентских маршрутов — 404 перенаправляется на index.html
3. API маршруты (/api/*) выделены отдельно и продолжают работать напрямую
**Файлы:** /etc/nginx/sites-available/china.gelkaravan.ru
**Ответственный:** Макс
**Статус:** ✅ Работает
**Проверил владелец:** Ждёт проверки

## [2026-04-22 20:15 UTC] — Добавлен хэш-роутинг в China Tracker

**Задача:** При прямом заходе на /orders показывался дашборд вместо страницы заказов
**Что сделано:** 
1. Добавлена функция navigateByHash() — проверяет window.location.hash при загрузке
2. Добавлен обработчик hashchange — переключает страницу при изменении хэша
3. Добавлено обновление хэша в URL при навигации (history.replaceState)
4. Доступные маршруты: #dashboard, #orders, #uzhou, #suppliers, #delivery, #analytics, #products, #agents
**Файлы:** /opt/china_tracker/frontend/index.html
**Бэкап:** index.html.bak-hash-router-20260422
**Ответственный:** Макс
**Статус:** ✅ Работает
**Проверил владелец:** Ждёт проверки
