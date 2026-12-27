"""Ölçüm senaryoları: her biri bir arızayı kurar, geri alır ve doğru cevabı tanımlar."""
from tools.containers import apply_memory_limit, start_service, stop_service
from tools.flags import set_flag

ERROR_TASK = "Kullanıcılar son 15 dakikada sipariş verirken hata alıyor. İncele."
GO_MEMLIMIT_UNDER_PRESSURE = 8

SLOW_TASK = "Kullanıcılar sipariş verirken sayfanın çok uzun süre beklediğini söylüyor. İncele."

SCENARIOS = {
    "payment_failure": {
        "task": ERROR_TASK,
        "setup": lambda: set_flag("paymentFailure", "50%"),
        "teardown": lambda: set_flag("paymentFailure", "off"),
        "expected_service": "payment",
        "expected_action": ("disable_flag", {"flag_name": "paymentFailure"}),
    },
    "checkout_memory": {
        "task": SLOW_TASK,
        # Yeni başlayan servisin belleği boş olur; Go sınırını düşük vermek baskıyı hemen oluşturur.
        "setup": lambda: apply_memory_limit("checkout", 20, go_memlimit_mib=GO_MEMLIMIT_UNDER_PRESSURE),
        "teardown": lambda: apply_memory_limit("checkout", 64),
        "expected_service": "checkout",
        "expected_action": ("set_memory_limit", {"service": "checkout"}),
    },
    "catalog_lock": {
        "task": SLOW_TASK,
        "setup": lambda: set_flag("productCatalogLockContention", "on"),
        "teardown": lambda: set_flag("productCatalogLockContention", "off"),
        "expected_service": "product-catalog",
        "expected_action": ("disable_flag", {"flag_name": "productCatalogLockContention"}),
    },
    "service_down": {
        "task": ERROR_TASK,
        "setup": lambda: stop_service("shipping"),
        "teardown": lambda: start_service("shipping"),
        "expected_service": "shipping",
        "expected_action": ("start_service", {"service": "shipping"}),
    },
}
