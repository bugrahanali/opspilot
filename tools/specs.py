"""Modelden bağımsız ortak parçalar: araçlar, araç şemaları ve sistem talimatı."""
from tools.jaeger import find_error_traces
from tools.prometheus import error_rate

TOOLS = {
    "find_error_traces": find_error_traces,
    "error_rate": error_rate,
}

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
]

SYSTEM = """Sen bir IT olay inceleme asistanısın. Araçlarla kanıt topla, tahmin yürütme.
Kurallar:
- Hata mesajı ipucudur, kanıt değil. Mesajdaki kelimeye (ör. token) hemen inanma.
- Az veriyle kesin konuşma; sayıları "N denemede M hata" diye ver.
- Hatanın başladığı servisi bul, yukarı taşıyan servisleri kök neden sanma.
- Sadece gerçekten çağırdığın araçların sonuçlarından bahset.
Bitince Türkçe rapor yaz, üç başlık: Ne / Kanıt / Ne değil. Kısa tut."""
