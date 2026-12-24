# OpsPilot

Mikroservis sistemlerinde olay incelemesi yapan bir LLM agent'ı. Agent, trace ve metrik verisini araçlar
üzerinden sorgular, hatanın başladığı servisi bulur ve kanıta dayalı bir rapor yazar.

Test ortamı olarak [OpenTelemetry Demo](https://github.com/open-telemetry/opentelemetry-demo) kullanılır:
yaklaşık 25 servisten oluşan bir e-ticaret uygulaması ve feature flag'lerle tetiklenebilen kontrollü arızalar.

> Durum: geliştirme aşamasında. Agent döngüsü ve iki gözlemlenebilirlik aracı çalışıyor;
> onaylı aksiyon ve ölçüm aşamaları sırada.

## Nasıl çalışır

```
görev ──> LLM ──> araç çağrısı ──> agent döngüsü ──> Jaeger / Prometheus
              ^                          │
              └──────── araç sonucu ─────┘
```

- **Agent döngüsü** framework kullanmadan yazıldı (`agent.py`, `agent_groq.py`). Model bir araç ister,
  döngü aracı çalıştırır, sonucu modele geri verir; model rapor yazana ya da adım sınırına ulaşana kadar devam eder.
- **Araçlar** ham veri yerine kısa, sayısal özet döner; böylece model context'i dolmaz.
- Model yalnızca `TOOLS` sözlüğündeki fonksiyonları çağırabilir.

## Araçlar

| Araç | Kaynak | Cevapladığı soru |
|---|---|---|
| `find_error_traces` | Jaeger | Hata hangi serviste başlıyor, mesajı ne? |
| `error_rate` | Prometheus | Hata ne zaman başladı, ne kadar yaygın? |

Tasarım notları:
- `find_error_traces` hatayı yukarı taşıyan servisleri değil, alt ağacında başka hata olmayan span'i kaynak sayar.
- Boş sonuçta servis ve span adı doğrulanır; geçerli adlar modele döner. Bu olmadan model ad uyduruyordu.
- `error_rate` zaman çizelgesinde PromQL `increase()` yerine ham sayaç farkı kullanır; az olayda
  `increase()` kenar tahmini yüzünden sayıyı şişiriyordu.

## Kurulum

1. OpenTelemetry Demo'yu çalıştır. `demo/compose.opspilot.yaml`, product-catalog servisinin bellek
   sınırını yükselten bir override dosyasıdır (varsayılan sınırda servis aşırı yavaşlıyordu):

   ```
   docker compose --env-file .env --env-file .env.override \
     -f compose.yaml -f compose.observability.yaml -f compose.extras.yaml \
     -f <opspilot>/demo/compose.opspilot.yaml up --detach
   ```

2. Bağımlılıkları kur ve anahtarları ayarla:

   ```
   pip install -r requirements.txt
   cp .env.example .env   # GEMINI_API_KEY veya GROQ_API_KEY doldur
   ```

3. Bir arıza aç (ör. flagd arayüzünden `paymentFailure`) ve agent'ı çalıştır:

   ```
   python agent_groq.py "Kullanıcılar sipariş verirken hata alıyor. İncele."
   ```

## Yol haritası

- [x] Ortam kurulumu ve elle teşhis
- [x] Jaeger ve Prometheus araçları
- [x] Elle yazılmış agent döngüsü (Gemini, Groq)
- [ ] Onaylı aksiyon (allowlist + insan onayı) ve kodla doğrulama
- [ ] Ölçüm: arıza başına 10 çalıştırma, doğru teşhis oranı, adım sayısı
- [ ] Log okuyan alt agent ile karşılaştırma
