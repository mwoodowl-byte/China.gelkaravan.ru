// Китай-трекер — Frontend JS
const API = '';  // Относительный путь

// Статусы
const STATUSES = {
    created: { label: '📝 Создан', emoji: '📝' },
    awaiting_deposit: { label: '💳 Ожидает депозит', emoji: '💳' },
    deposit_paid: { label: '💰 Депозит оплачен', emoji: '💰' },
    in_production: { label: '🏭 В производстве', emoji: '🏭' },
    ready: { label: '📦 Готов к отправке', emoji: '📦' },
    shipped_cn: { label: '🚛 Отправлен из Китая', emoji: '🚛' },
    in_moscow: { label: '🏙 Прибыл в Москву', emoji: '🏙' },
    shipped_ru: { label: '🚂 В пути до Новороссийска', emoji: '🚂' },
    received: { label: '✅ Получен', emoji: '✅' }
};

// Текущий фильтр
let currentFilter = 'active';
let suppliers = [];
let orders = [];

// Инициализация
document.addEventListener('DOMContentLoaded', () => {
    loadDashboard();
    loadSuppliers();
    loadOrders();
    
    // Фильтры
    document.querySelectorAll('.filter-btn').forEach(btn => {
        btn.addEventListener('click', () => {
            document.querySelectorAll('.filter-btn').forEach(b => b.classList.remove('active'));
            btn.classList.add('active');
            currentFilter = btn.dataset.filter;
            renderOrders();
        });
    });
    
    // Форма нового заказа
    document.getElementById('new-order-form').addEventListener('submit', createOrder);
});

// === API ===

async function api(endpoint, options = {}) {
    const response = await fetch(API + endpoint, {
        ...options,
        headers: {
            'Content-Type': 'application/json',
            ...options.headers
        }
    });
    if (!response.ok) {
        const error = await response.json();
        throw new Error(error.detail || 'Ошибка API');
    }
    return response.json();
}

// === Загрузка данных ===

async function loadDashboard() {
    try {
        const data = await api('/api/dashboard');
        
        // Баланс
        document.getElementById('balance').textContent = formatNumber(data.balance_cny);
        document.getElementById('balance-big-value').textContent = formatNumber(data.balance_cny);
        
        // Статистика
        document.getElementById('stat-active').textContent = data.active_count;
        document.getElementById('stat-suppliers').textContent = data.suppliers_count;
        
        const depositCount = (data.status_counts.created || 0) + (data.status_counts.awaiting_deposit || 0);
        document.getElementById('stat-deposit').textContent = depositCount;
        
        const shippingCount = (data.status_counts.shipped_cn || 0) + (data.status_counts.in_moscow || 0) + (data.status_counts.shipped_ru || 0);
        document.getElementById('stat-shipping').textContent = shippingCount;
        
        // Напоминания
        if (data.reminders && data.reminders.length > 0) {
            document.getElementById('reminders-block').style.display = 'block';
            document.getElementById('reminders-list').innerHTML = data.reminders.map(r => `
                <div class="reminder-item">
                    <div>
                        <strong>${r.supplier_name}</strong>
                        <div>${r.notes || 'Заказ #' + r.id}</div>
                    </div>
                    <div class="reminder-days">${r.days_since_deposit} дней</div>
                </div>
            `).join('');
        } else {
            document.getElementById('reminders-block').style.display = 'none';
        }
        
    } catch (e) {
        console.error('Dashboard error:', e);
    }
}

async function loadSuppliers() {
    try {
        suppliers = await api('/api/suppliers');
        renderSuppliers();
        updateSupplierSelect();
    } catch (e) {
        console.error('Suppliers error:', e);
    }
}

async function loadOrders() {
    try {
        orders = await api('/api/orders?limit=100');
        renderOrders();
    } catch (e) {
        console.error('Orders error:', e);
    }
}

// === Рендеринг ===

function renderSuppliers() {
    const container = document.getElementById('suppliers-list');
    if (suppliers.length === 0) {
        container.innerHTML = '<p style="color:#666;text-align:center;">Нет поставщиков</p>';
        return;
    }
    
    container.innerHTML = suppliers.map(s => `
        <div class="supplier-card">
            <div>
                <div class="supplier-name">${s.name}</div>
                <div class="supplier-meta">Агент: ${s.agent} · Комиссия: ${s.commission_pct}%</div>
            </div>
            <button class="btn-small" onclick="deleteSupplier(${s.id})">🗑</button>
        </div>
    `).join('');
}

function renderOrders() {
    const container = document.getElementById('orders-list');
    
    let filtered = orders;
    if (currentFilter === 'active') {
        filtered = orders.filter(o => o.status !== 'received');
    } else if (currentFilter === 'received') {
        filtered = orders.filter(o => o.status === 'received');
    }
    
    if (filtered.length === 0) {
        container.innerHTML = '<p style="color:#666;text-align:center;">Нет заказов</p>';
        return;
    }
    
    container.innerHTML = filtered.map(o => {
        const status = STATUSES[o.status] || { label: o.status, emoji: '❓' };
        const date = new Date(o.created_at).toLocaleDateString('ru-RU');
        return `
            <div class="order-card" onclick="showOrderDetail(${o.id})">
                <div class="order-header">
                    <span class="order-supplier">${o.supplier_name}</span>
                    <span class="order-status ${o.status}">${status.label}</span>
                </div>
                <div class="order-info">
                    <span class="order-amount">${o.total_cny ? formatNumber(o.total_cny) + ' ¥' : '—'}</span>
                    ${o.deposit_pct ? ` · Депозит ${o.deposit_pct}%` : ''}
                    · ${date}
                </div>
                ${o.notes ? `<div class="order-info" style="margin-top:4px;">${truncate(o.notes, 50)}</div>` : ''}
            </div>
        `;
    }).join('');
}

function updateSupplierSelect() {
    const select = document.getElementById('order-supplier');
    select.innerHTML = '<option value="">Выберите поставщика...</option>' +
        suppliers.map(s => `<option value="${s.id}">${s.name}</option>`).join('');
}

// === Действия ===

function showSection(section) {
    // Скрыть все секции
    document.querySelectorAll('.section').forEach(s => s.style.display = 'none');
    
    // Показать нужную
    const el = document.getElementById('section-' + section);
    if (el) {
        el.style.display = 'block';
    }
    
    // Обновить данные
    if (section === 'orders') loadOrders();
    if (section === 'suppliers') loadSuppliers();
    if (section === 'balance') loadBalanceHistory();
}

async function createOrder(e) {
    e.preventDefault();
    
    const supplierId = document.getElementById('order-supplier').value;
    const totalCny = document.getElementById('order-total').value;
    const depositPct = document.getElementById('order-deposit').value;
    const notes = document.getElementById('order-notes').value;
    
    if (!supplierId) {
        alert('Выберите поставщика');
        return;
    }
    
    try {
        await api('/api/orders', {
            method: 'POST',
            body: JSON.stringify({
                supplier_id: parseInt(supplierId),
                total_cny: totalCny ? parseFloat(totalCny) : null,
                deposit_pct: depositPct ? parseFloat(depositPct) : null,
                notes: notes || null
            })
        });
        
        // Очистить форму
        document.getElementById('new-order-form').reset();
        
        // Перейти к заказам
        showSection('orders');
        loadDashboard();
        
        alert('Заказ создан!');
    } catch (e) {
        alert('Ошибка: ' + e.message);
    }
}

async function showOrderDetail(orderId) {
    try {
        const order = await api(`/api/orders/${orderId}`);
        const status = STATUSES[order.status] || { label: order.status, emoji: '❓' };
        const date = new Date(order.created_at).toLocaleDateString('ru-RU');
        
        document.getElementById('order-detail').innerHTML = `
            <div class="order-detail-header">
                <div class="order-detail-status">${status.emoji} ${status.label}</div>
                <h3>${order.supplier_name}</h3>
            </div>
            
            <div class="order-detail-info">
                <div class="order-detail-row">
                    <span>Сумма:</span>
                    <strong>${order.total_cny ? formatNumber(order.total_cny) + ' ¥' : '—'}</strong>
                </div>
                <div class="order-detail-row">
                    <span>Депозит:</span>
                    <span>${order.deposit_pct ? order.deposit_pct + '%' : '—'}</span>
                </div>
                <div class="order-detail-row">
                    <span>Создан:</span>
                    <span>${date}</span>
                </div>
                ${order.deposit_paid_at ? `
                <div class="order-detail-row">
                    <span>Депозит оплачен:</span>
                    <span>${new Date(order.deposit_paid_at).toLocaleDateString('ru-RU')}</span>
                </div>
                ` : ''}
                ${order.carrier ? `
                <div class="order-detail-row">
                    <span>Доставка:</span>
                    <span>${order.carrier === 'lesha' ? 'Леша' : 'Женя'}</span>
                </div>
                ` : ''}
                ${order.tracking_number ? `
                <div class="order-detail-row">
                    <span>Трек:</span>
                    <span>${order.tracking_number}</span>
                </div>
                ` : ''}
                ${order.notes ? `
                <div class="order-detail-row">
                    <span>Примечание:</span>
                    <span>${order.notes}</span>
                </div>
                ` : ''}
            </div>
            
            <h4>Сменить статус:</h4>
            <div class="status-buttons">
                ${Object.entries(STATUSES).map(([key, val]) => `
                    <button class="status-btn ${order.status === key ? 'current' : ''}" 
                            onclick="updateOrderStatus(${orderId}, '${key}')">
                        ${val.emoji} ${val.label.replace(val.emoji + ' ', '')}
                    </button>
                `).join('')}
            </div>
            
            <div style="margin-top:20px;display:flex;gap:12px;">
                <button class="btn" style="flex:1;" onclick="closeModal()">Закрыть</button>
                <button class="btn" style="background:#e74c3c;color:white;" onclick="deleteOrder(${orderId})">🗑 Удалить</button>
            </div>
        `;
        
        document.getElementById('order-modal').style.display = 'flex';
        
    } catch (e) {
        alert('Ошибка: ' + e.message);
    }
}

async function updateOrderStatus(orderId, status) {
    try {
        await api(`/api/orders/${orderId}/status?status=${status}`, { method: 'PUT' });
        closeModal();
        loadOrders();
        loadDashboard();
    } catch (e) {
        alert('Ошибка: ' + e.message);
    }
}

async function deleteOrder(orderId) {
    if (!confirm('Удалить заказ?')) return;
    
    try {
        await api(`/api/orders/${orderId}`, { method: 'DELETE' });
        closeModal();
        loadOrders();
        loadDashboard();
    } catch (e) {
        alert('Ошибка: ' + e.message);
    }
}

function closeModal() {
    document.getElementById('order-modal').style.display = 'none';
}

// === Поставщики ===

function showSupplierForm() {
    document.getElementById('supplier-form-container').innerHTML = `
        <form id="supplier-form" class="form" style="margin:16px 0;">
            <div class="form-group">
                <label>Название</label>
                <input type="text" id="supplier-name" required placeholder="Guangzhou Gifts">
            </div>
            <div class="form-group">
                <label>WeChat ID</label>
                <input type="text" id="supplier-wechat" placeholder="wechat123">
            </div>
            <div class="form-group">
                <label>Агент</label>
                <input type="text" id="supplier-agent" value="Учжоу">
            </div>
            <div style="display:flex;gap:12px;">
                <button type="submit" class="btn primary">Сохранить</button>
                <button type="button" class="btn" onclick="hideSupplierForm()">Отмена</button>
            </div>
        </form>
    `;
    
    document.getElementById('supplier-form').addEventListener('submit', createSupplier);
}

function hideSupplierForm() {
    document.getElementById('supplier-form-container').innerHTML = '';
}

async function createSupplier(e) {
    e.preventDefault();
    
    try {
        await api('/api/suppliers', {
            method: 'POST',
            body: JSON.stringify({
                name: document.getElementById('supplier-name').value,
                wechat_id: document.getElementById('supplier-wechat').value || null,
                agent: document.getElementById('supplier-agent').value || 'Учжоу',
                commission_pct: 3.0
            })
        });
        
        hideSupplierForm();
        loadSuppliers();
        loadDashboard();
        
        alert('Поставщик добавлен!');
    } catch (e) {
        alert('Ошибка: ' + e.message);
    }
}

async function deleteSupplier(supplierId) {
    if (!confirm('Удалить поставщика?')) return;
    
    try {
        await api(`/api/suppliers/${supplierId}`, { method: 'DELETE' });
        loadSuppliers();
        loadDashboard();
    } catch (e) {
        alert('Ошибка: ' + e.message);
    }
}

// === Баланс ===

async function loadBalanceHistory() {
    try {
        const history = await api('/api/balance/history?limit=20');
        const container = document.getElementById('balance-history');
        
        if (history.length === 0) {
            container.innerHTML = '<p style="color:#666;text-align:center;">Нет операций</p>';
            return;
        }
        
        container.innerHTML = history.map(h => {
            const date = new Date(h.created_at).toLocaleDateString('ru-RU');
            const isDeposit = h.operation === 'deposit';
            return `
                <div class="balance-item ${h.operation}">
                    <div>
                        <div>${isDeposit ? '➕ Пополнение' : '💸 Оплата'}</div>
                        <div style="font-size:12px;color:#666;">${h.description || '—'} · ${date}</div>
                    </div>
                    <div>
                        <div style="font-weight:600;">${isDeposit ? '+' : '-'}${formatNumber(h.amount_cny)} ¥</div>
                        ${h.commission_cny ? `<div style="font-size:12px;color:#666;">Комиссия: ${formatNumber(h.commission_cny)} ¥</div>` : ''}
                    </div>
                </div>
            `;
        }).join('');
        
    } catch (e) {
        console.error('Balance history error:', e);
    }
}

function showDepositForm() {
    document.getElementById('balance-form-container').innerHTML = `
        <form id="deposit-form" class="form" style="margin:16px 0;">
            <div class="form-group">
                <label>Сумма (¥)</label>
                <input type="number" id="deposit-amount" required step="0.01" placeholder="100000">
            </div>
            <div class="form-group">
                <label>Описание</label>
                <input type="text" id="deposit-desc" placeholder="Покупка юаней по 11.65">
            </div>
            <div style="display:flex;gap:12px;">
                <button type="submit" class="btn success">Пополнить</button>
                <button type="button" class="btn" onclick="hideBalanceForm()">Отмена</button>
            </div>
        </form>
    `;
    
    document.getElementById('deposit-form').addEventListener('submit', addDeposit);
}

function showPaymentForm() {
    document.getElementById('balance-form-container').innerHTML = `
        <form id="payment-form" class="form" style="margin:16px 0;">
            <div class="form-group">
                <label>Сумма (¥)</label>
                <input type="number" id="payment-amount" required step="0.01" placeholder="3000">
            </div>
            <div class="form-group">
                <label>Описание</label>
                <input type="text" id="payment-desc" placeholder="Оплата магнитов">
            </div>
            <div style="display:flex;gap:12px;">
                <button type="submit" class="btn warning">Оплатить (+3%)</button>
                <button type="button" class="btn" onclick="hideBalanceForm()">Отмена</button>
            </div>
        </form>
    `;
    
    document.getElementById('payment-form').addEventListener('submit', addPayment);
}

function hideBalanceForm() {
    document.getElementById('balance-form-container').innerHTML = '';
}

async function addDeposit(e) {
    e.preventDefault();
    
    try {
        const result = await api('/api/balance/deposit?' + new URLSearchParams({
            amount_cny: document.getElementById('deposit-amount').value,
            description: document.getElementById('deposit-desc').value || ''
        }), { method: 'POST' });
        
        hideBalanceForm();
        loadDashboard();
        loadBalanceHistory();
        
        alert(`Баланс пополнен! Новый баланс: ${formatNumber(result.new_balance)} ¥`);
    } catch (e) {
        alert('Ошибка: ' + e.message);
    }
}

async function addPayment(e) {
    e.preventDefault();
    
    try {
        const result = await api('/api/balance/payment?' + new URLSearchParams({
            amount_cny: document.getElementById('payment-amount').value,
            description: document.getElementById('payment-desc').value || ''
        }), { method: 'POST' });
        
        hideBalanceForm();
        loadDashboard();
        loadBalanceHistory();
        
        alert(`Платёж учтён!\nСумма: ${formatNumber(result.amount)} ¥\nКомиссия: ${formatNumber(result.commission)} ¥\nИтого: ${formatNumber(result.total)} ¥\nОстаток: ${formatNumber(result.new_balance)} ¥`);
    } catch (e) {
        alert('Ошибка: ' + e.message);
    }
}

// === Утилиты ===

function formatNumber(num) {
    return new Intl.NumberFormat('ru-RU').format(num);
}

function truncate(str, len) {
    return str.length > len ? str.slice(0, len) + '...' : str;
}

// Закрыть модал по клику вне
document.addEventListener('click', (e) => {
    if (e.target.classList.contains('modal')) {
        closeModal();
    }
});

// ==================== ФИЛЬТРАЦИЯ И СТАТУСЫ ====================

let currentStatusFilter = '';
let allOrders = [];

// Установка фильтра по статусу
function setStatusFilter(status) {
    currentStatusFilter = status;
    
    // Обновляем активную кнопку
    document.querySelectorAll('.status-filter-btn').forEach(btn => {
        if (btn.dataset.status === status) {
            btn.classList.add('active');
        } else {
            btn.classList.remove('active');
        }
    });
    
    // Скрываем/показываем старый селект
    const oldSelect = document.getElementById('filter-status');
    if (oldSelect) oldSelect.value = status.toLowerCase();
    
    // Фильтруем таблицу
    filterOrdersTable();
}

// Фильтрация таблицы заказов
function filterOrdersTable() {
    const searchInput = document.getElementById('orders-search');
    const searchTerm = searchInput ? searchInput.value.toLowerCase() : '';
    
    const rows = document.querySelectorAll('#orders-table tbody tr');
    let visibleCount = 0;
    
    rows.forEach(row => {
        const statusCell = row.querySelector('.order-status');
        const supplierCell = row.querySelector('td:nth-child(2)');
        const idCell = row.querySelector('td:nth-child(1)');
        
        const status = statusCell ? statusCell.textContent.trim() : '';
        const supplier = supplierCell ? supplierCell.textContent.toLowerCase() : '';
        const id = idCell ? idCell.textContent.toLowerCase() : '';
        
        let show = true;
        
        // Фильтр по статусу
        if (currentStatusFilter && status !== currentStatusFilter) {
            show = false;
        }
        
        // Фильтр по поиску
        if (searchTerm && !supplier.includes(searchTerm) && !id.includes(searchTerm)) {
            show = false;
        }
        
        if (show) {
            row.style.display = '';
            visibleCount++;
        } else {
            row.style.display = 'none';
        }
    });
    
    // Показываем количество найденных
    const counter = document.getElementById('orders-counter');
    if (counter) {
        counter.textContent = `Найдено: ${visibleCount}`;
    }
}

// Визуализация цепочки статусов для заказа
function renderStatusChain(order) {
    const statuses = [
        { code: 'CREATED', emoji: '📝', name: 'Создан' },
        { code: 'DEPOSIT_PAID', emoji: '💰', name: 'Депозит' },
        { code: 'IN_PRODUCTION', emoji: '🏭', name: 'Производство' },
        { code: 'READY', emoji: '✅', name: 'Готов' },
        { code: 'IN_TRANSIT', emoji: '🚚', name: 'В пути' },
        { code: 'ARRIVED', emoji: '📦', name: 'Прибыл' },
        { code: 'IN_1C', emoji: '📊', name: 'В 1С' }
    ];
    
    const currentStatusIndex = statuses.findIndex(s => s.code === order.status);
    
    let html = '<div class="status-chain" style="display:flex;gap:4px;align-items:center;flex-wrap:wrap">';
    
    statuses.forEach((status, index) => {
        const isPast = index < currentStatusIndex;
        const isCurrent = index === currentStatusIndex;
        const isFuture = index > currentStatusIndex;
        
        let className = 'status-step';
        let title = status.name;
        
        if (isPast) {
            className += ' status-past';
            title += ' ✓';
        } else if (isCurrent) {
            className += ' status-current';
            title += ' →';
        } else {
            className += ' status-future';
        }
        
        html += `
            <button class="${className}" 
                    onclick="updateOrderStatus(${order.id}, '${status.code}')"
                    title="${title}"
                    style="padding:6px 10px;border-radius:12px;border:none;cursor:pointer;font-size:14px;display:flex;align-items:center;gap:4px">
                <span>${status.emoji}</span>
                <span style="font-size:12px">${status.name}</span>
            </button>
        `;
        
        // Добавляем стрелку между статусами (кроме последнего)
        if (index < statuses.length - 1) {
            html += '<span style="color:var(--muted);font-size:12px">→</span>';
        }
    });
    
    html += '</div>';
    return html;
}

// Обновление статуса заказа
async function updateOrderStatus(orderId, newStatus) {
    if (!confirm(`Изменить статус заказа #${orderId} на "${newStatus}"?`)) {
        return;
    }
    
    try {
        const response = await fetch(`/api/orders/${orderId}/status/${newStatus}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' }
        });
        
        if (response.ok) {
            showToast('Статус обновлён', 'success');
            
            // Обновляем отображение
            const statusCell = document.querySelector(`tr[data-order-id="${orderId}"] .order-status`);
            if (statusCell) {
                statusCell.innerHTML = renderStatusChain({ id: orderId, status: newStatus });
            }
            
            // Перезагружаем статистику
            loadDashboardStats();
        } else {
            const error = await response.json();
            showToast(`Ошибка: ${error.detail}`, 'error');
        }
    } catch (error) {
        showToast('Ошибка сети', 'error');
    }
}

// Стили для цепочки статусов
const statusStyles = `
<style>
.status-step {
    background: var(--card2);
    color: var(--muted);
    border: 1px solid var(--border);
    transition: all 0.2s;
}
.status-step:hover {
    background: var(--border);
    color: var(--text);
}
.status-past {
    background: rgba(34, 197, 94, 0.15);
    color: var(--green);
    border-color: var(--green);
}
.status-current {
    background: var(--accent);
    color: white;
    border-color: var(--accent);
}
.status-future {
    opacity: 0.7;
}
</style>
`;

// Добавляем стили в head
document.head.insertAdjacentHTML('beforeend', statusStyles);

// Инициализация при загрузке страницы заказов
document.addEventListener('DOMContentLoaded', function() {
    // Добавляем счётчик найденных заказов
    const ordersTitle = document.querySelector('#page-orders .page-title');
    if (ordersTitle) {
        ordersTitle.insertAdjacentHTML('afterend', 
            '<div id="orders-counter" style="color:var(--muted);font-size:14px;margin-top:4px">Загрузка...</div>');
    }
});

// Инициализация фильтров при загрузке страницы
if (document.getElementById('status-filters')) {
    // Устанавливаем обработчики для кнопок фильтрации
    console.log('China Tracker: Кнопки фильтрации статусов инициализированы');
    
    // Показываем количество заказов при загрузке
    setTimeout(() => {
        const rows = document.querySelectorAll('#orders-table tbody tr');
        const counter = document.getElementById('orders-counter');
        if (counter && rows.length > 0) {
            counter.textContent = `Найдено: ${rows.length}`;
        }
    }, 1000);
}

// Функция для обновления статистики на главной
async function loadDashboardStats() {
    try {
        const data = await api('/api/dashboard');
        
        // Обновляем счётчики статусов
        const statusCounts = data.status_counts || {};
        document.getElementById('stat-active').textContent = data.active_count || 0;
        
        // Можно добавить больше статистики при необходимости
    } catch (e) {
        console.error('Ошибка загрузки статистики:', e);
    }
}
