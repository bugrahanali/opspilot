"""Modelden bağımsız ortak parçalar: araçlar, araç şemaları ve sistem talimatı."""
from tools.jaeger import find_error_traces
from tools.containers import container_stats, list_stopped_services, set_memory_limit, start_service
from tools.flags import disable_flag, list_active_flags
from tools.jaeger import time_breakdown
from tools.logs import search_logs
from tools.prometheus import error_rate, latency

TOOLS = {
    "find_error_traces": find_error_traces,
    "error_rate": error_rate,
    "list_active_flags": list_active_flags,
    "disable_flag": disable_flag,
    "latency": latency,
    "time_breakdown": time_breakdown,
    "container_stats": container_stats,
    "set_memory_limit": set_memory_limit,
    "list_stopped_services": list_stopped_services,
    "start_service": start_service,
    "search_logs": search_logs,
}

# Sistemi değiştiren araçlar: çalışmadan önce insan onayı gerekir.
REQUIRES_APPROVAL = {"disable_flag", "set_memory_limit", "start_service"}

TOOL_SPECS = [
    {
        "name": "find_error_traces",
        "description": "Jaeger'dan bir servisin son N dakikadaki trace'lerini çeker. Hatalı trace sayısını ve "
                       "her hatanın BAŞLADIĞI span'i (servis, span adı, hata mesajı) döner. "
                       "'Hata nerede patlıyor, mesajı ne' sorusu için. Sonuç boşsa 'note' alanını oku.",
        "parameters": {
            "type": "object",
            "properties": {
                "service": {"type": "string", "description": "Örn. checkout"},
                "operation": {"type": "string", "description": "Giriş span'i, örn. oteldemo.CheckoutService/PlaceOrder"},
                "minutes": {"type": "integer", "description": "Geriye kaç dakika bakılsın"},
            },
            "required": ["service", "operation", "minutes"],
        },
    },
    {
        "name": "error_rate",
        "description": "Prometheus'tan bir servis+span için son N dakikadaki çağrı sayısı, hata sayısı, hata oranı ve "
                       "dilim dilim çağrı/hata zaman çizelgesini döner. 'Ne zaman başladı, ne kadar yaygın' sorusu için. "
                       "span_name'i find_error_traces çıktısından al.",
        "parameters": {
            "type": "object",
            "properties": {
                "service": {"type": "string"},
                "span_name": {"type": "string", "description": "Örn. charge"},
                "minutes": {"type": "integer"},
            },
            "required": ["service", "span_name", "minutes"],
        },
    },
    {
        "name": "list_active_flags",
        "description": "Şu an açık olan feature flag'leri ve flag dosyasının en son ne zaman değiştiğini döner. "
                       "'Son zamanlarda ne değişti' sorusu için; hata başlangıç saatiyle karşılaştır.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "disable_flag",
        "description": "Bir feature flag'i kapatır. Sistemi değiştirir, çalışmadan önce insan onayı istenir. "
                       "Sadece kanıtların o flag'i işaret ettiği durumda öner.",
        "parameters": {
            "type": "object",
            "properties": {"flag_name": {"type": "string"}},
            "required": ["flag_name"],
        },
    },
    {
        "name": "latency",
        "description": "Prometheus'tan bir servis+span için son N dakikadaki p50 ve p95 süreleri (ms) ve çağrı sayısı. "
                       "'Ne kadar yavaş' sorusu için.",
        "parameters": {
            "type": "object",
            "properties": {
                "service": {"type": "string"},
                "span_name": {"type": "string", "description": "Örn. oteldemo.CheckoutService/PlaceOrder"},
                "minutes": {"type": "integer"},
            },
            "required": ["service", "span_name", "minutes"],
        },
    },
    {
        "name": "time_breakdown",
        "description": "Jaeger trace'lerinden bir isteğin süresinin hangi serviste geçtiğini bulur: servis başına ortalama "
                       "'kendi süresi' (çocuk çağrıları beklemek hariç). 'Yavaşlık nerede' sorusu için.",
        "parameters": {
            "type": "object",
            "properties": {
                "service": {"type": "string"},
                "operation": {"type": "string"},
                "minutes": {"type": "integer"},
            },
            "required": ["service", "operation", "minutes"],
        },
    },
    {
        "name": "container_stats",
        "description": "Konteynerlerin anlık CPU ve bellek kullanımı ve bellek sınırı. service verilirse o servisin "
                       "çalışma zamanı bellek ayarları da döner; boş bırakılırsa belleği sınırına en yakın 8 konteyner.",
        "parameters": {
            "type": "object",
            "properties": {"service": {"type": ["string", "null"]}},
        },
    },
    {
        "name": "set_memory_limit",
        "description": "Bir servisin konteyner bellek sınırını yükseltir ve servisi yeniden başlatır. Sistemi değiştirir, "
                       "insan onayı istenir. Sadece artırma; en fazla mevcut sınırın 4 katı ve 256 MB.",
        "parameters": {
            "type": "object",
            "properties": {"service": {"type": "string"}, "memory_mb": {"type": "integer"}},
            "required": ["service", "memory_mb"],
        },
    },
    {
        "name": "list_stopped_services",
        "description": "Çalışmayan servisleri, çıkış kodunu ve durma zamanını döner. "
                       "'Ayakta olmayan servis var mı' sorusu için.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "search_logs",
        "description": "Son N dakikadaki uyarı ve hata loglarını benzer mesajlara göre gruplar: servis, sayı, ilk ve son "
                       "zaman, örnek mesaj. service boş bırakılırsa tüm uygulama servisleri. "
                       "'Servis kendi içinde ne yazmış' sorusu için.",
        "parameters": {
            "type": "object",
            "properties": {
                "service": {"type": ["string", "null"], "description": "Örn. checkout"},
                "minutes": {"type": "integer"},
            },
        },
    },
    {
        "name": "start_service",
        "description": "Durmuş bir servisi başlatır. Sistemi değiştirir, insan onayı istenir. "
                       "Çalışan servislerde işe yaramaz, yeniden başlatma yapmaz.",
        "parameters": {
            "type": "object",
            "properties": {"service": {"type": "string"}},
            "required": ["service"],
        },
    },
]

SYSTEM = """Sen bir IT olay inceleme asistanısın. Araçlarla kanıt topla, tahmin yürütme.
Kurallar:
- Hata mesajı ipucudur, kanıt değil. Mesajdaki kelimeye (ör. token) hemen inanma.
- Az veriyle kesin konuşma; sayıları "N denemede M hata" diye ver.
- Hatanın başladığı servisi bul, yukarı taşıyan servisleri kök neden sanma.
- Sadece gerçekten çağırdığın araçların sonuçlarından bahset.
- Önce sorunun türünü belirle: hata mı, yavaşlık mı? Hata için find_error_traces/error_rate, yavaşlık için
  latency/time_breakdown kullan.
- İlk adımlardan birinde list_active_flags çağır. Açık bir flag'in son değişikliği sorunun başladığı zamana
  yakınsa ve yavaşlayan/hata veren servisle ilgiliyse en güçlü aday odur.
- Kaynak düzeltmesini (set_memory_limit) ancak o servisin belleği sınırına gerçekten yakınsa (%85 üstü) iste.
- Bir olay için tek bir aksiyon iste: kanıtın en güçlü gösterdiği düzeltme.
- Bir düzeltme gerekiyorsa raporu yazmadan önce ilgili aksiyon aracını çağır (disable_flag, set_memory_limit, start_service).
  Onayı kod insandan ister; sen metinde onay isteme. İnsan reddederse ısrar etme, raporda belirt.
Servis haritası (ad tahmin etme, bunları kullan):
- Sipariş: checkout / oteldemo.CheckoutService/PlaceOrder
- Ödeme: payment / charge
- Ürün bilgisi: product-catalog / oteldemo.ProductCatalogService/GetProduct
- Kargo: shipping / POST /get-quote
- Sepet: cart / POST /oteldemo.CartService/GetCart
Bitince Türkçe rapor yaz, üç başlık: Ne / Kanıt / Ne değil. "Ne" kısmında belirtiyi değil, sorunun
kaynağı olan servisi ve sebebini yaz. Kısa tut."""
