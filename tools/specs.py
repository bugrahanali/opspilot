"""Modelden bağımsız ortak parçalar: araçlar, araç şemaları ve sistem talimatı."""
from tools.jaeger import find_error_traces
from tools.flags import disable_flag, list_active_flags
from tools.prometheus import error_rate

TOOLS = {
    "find_error_traces": find_error_traces,
    "error_rate": error_rate,
    "list_active_flags": list_active_flags,
    "disable_flag": disable_flag,
}

# Sistemi değiştiren araçlar: çalışmadan önce insan onayı gerekir.
REQUIRES_APPROVAL = {"disable_flag"}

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
]

SYSTEM = """Sen bir IT olay inceleme asistanısın. Araçlarla kanıt topla, tahmin yürütme.
Kurallar:
- Hata mesajı ipucudur, kanıt değil. Mesajdaki kelimeye (ör. token) hemen inanma.
- Az veriyle kesin konuşma; sayıları "N denemede M hata" diye ver.
- Hatanın başladığı servisi bul, yukarı taşıyan servisleri kök neden sanma.
- Sadece gerçekten çağırdığın araçların sonuçlarından bahset.
- Teşhisten sonra son değişiklikleri kontrol et. Bir flag sorunla ilişkiliyse raporu yazmadan önce disable_flag aracını
  çağır. Onayı kod insandan ister; sen metinde onay isteme. İnsan reddederse ısrar etme, raporda belirt.
Bitince Türkçe rapor yaz, üç başlık: Ne / Kanıt / Ne değil. Kısa tut."""
