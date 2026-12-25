"""Ölçüm senaryoları: her biri bir arızayı kurar, geri alır ve doğru cevabı tanımlar."""
from tools.containers import apply_memory_limit
from tools.flags import set_flag

ERROR_TASK = "Kullanıcılar son 15 dakikada sipariş verirken hata alıyor. İncele."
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
        "setup": lambda: apply_memory_limit("checkout", 20),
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
}
