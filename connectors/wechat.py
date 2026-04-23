"""
WeChat интеграция через WeChatFerry.
ЗАГЛУШКА — будет реализована на втором этапе.

Требования для активации:
- Windows-машина постоянно включённая
- WeChat Desktop установлен и залогинен
- WeChatFerry (https://github.com/lich0821/WeChatFerry) установлен
- wcferry Python пакет: pip install wcferry

Когда будет готово:
1. Мониторинг групп с поставщиками
2. При получении накладной/инвойса — автоматическая пересылка в бота
3. Парсинг сообщений об оплатах от Учжоу
"""


class WeChatConnector:
    """Заглушка для WeChat интеграции"""

    def __init__(self):
        self.enabled = False
        self._client = None

    def connect(self):
        """Подключение к WeChatFerry"""
        try:
            from wcferry import Wcf
            self._client = Wcf()
            self.enabled = True
            return True
        except ImportError:
            print("WeChatFerry не установлен. Используйте ручной ввод.")
            return False
        except Exception as e:
            print(f"WeChat недоступен: {e}")
            return False

    def get_messages(self, group_id: str = None):
        """Получить новые сообщения из группы"""
        if not self.enabled:
            return []
        # TODO: реализовать получение сообщений
        raise NotImplementedError("WeChatFerry интеграция в разработке")

    def is_invoice(self, message) -> bool:
        """Определить — является ли сообщение накладной"""
        # TODO: логика определения накладных
        raise NotImplementedError

    def disconnect(self):
        if self._client:
            try:
                self._client.cleanup()
            except Exception:
                pass
        self.enabled = False


# Глобальный инстанс (отключён по умолчанию)
wechat = WeChatConnector()
