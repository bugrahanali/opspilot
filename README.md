# OpsPilot

Mikroservis sistemlerinde olay incelemesi yapan bir LLM agent'ı. Agent, trace ve metrik verisini araçlar
üzerinden sorgular, hatanın başladığı servisi bulur ve kanıta dayalı bir rapor yazar.

Test ortamı olarak [OpenTelemetry Demo](https://github.com/open-telemetry/opentelemetry-demo) kullanılır:
yaklaşık 25 servisten oluşan bir e-ticaret uygulaması ve feature flag'lerle tetiklenebilen kontrollü arızalar.

> Durum: geliştirme aşamasında. Agent döngüsü, gözlemlenebilirlik araçları, onaylı aksiyon ve kodla doğrulama
> çalışıyor; ölçüm aşaması sırada.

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
| `list_active_flags` | flagd | Son zamanlarda ne değişti? |
| `disable_flag` | flagd | (aksiyon) Sorunlu flag'i kapat. İnsan onayı gerekir. |
| `latency` | Prometheus | İstek ne kadar yavaş (p50, p95)? |
| `time_breakdown` | Jaeger | Sürenin hangi serviste geçiyor (servis başına kendi süresi)? |
| `container_stats` | Docker | Konteynerlerin CPU, bellek ve bellek sınırı ne durumda? |
| `set_memory_limit` | Docker | (aksiyon) Bellek sınırını yükselt; sadece artırma, en fazla 4 kat / 256 MB. İnsan onayı gerekir. |
| `search_logs` | OpenSearch | Servisler hangi uyarı ve hataları yazmış? Benzer mesajları gruplar. |
| `list_stopped_services` | Docker | Ayakta olmayan servis var mı, ne zaman durdu? |
| `start_service` | Docker | (aksiyon) Durmuş bir servisi başlat; çalışan servise dokunmaz. İnsan onayı gerekir. |

## Güvenlik ve doğrulama

- **Allowlist:** Model yalnızca `TOOLS` içindeki fonksiyonları çağırabilir; tüm çağrılar `tools/execute.py` üzerinden geçer.
- **İnsan onayı:** Sistemi değiştiren araçlar (`REQUIRES_APPROVAL`) çalışmadan önce terminalde onay ister.
  Reddedilirse model bunu araç sonucu olarak görür.
- **Olay başına tek aksiyon:** Bir aksiyon onaylandıktan ya da reddedildikten sonra gelen yeni aksiyon isteğini kod geri çevirir.
- **Aksiyon doğrulaması (`verify.py`):** Aksiyondan sonra hata oranı yalnızca aksiyon sonrası pencerede yeniden ölçülür.
  "Düzeldi" kararını model değil eşik verir: en az 10 çağrı birikene kadar (en fazla 10 dk) beklenir; hata
  senaryosunda hata oranı <= %5, yavaşlık senaryosunda p50 en az yarıya inmiş olmalı.
- **Rapor kontrolü (`verify.py`):** Raporda adı geçen veri kaynakları ve servisler araç kaydıyla karşılaştırılır.
  Hiçbir araç sonucunda yer almayan servis iddiaları ("cart'ta artış yok" gibi) işaretlenir.
  Sınır: sayıların ve zaman iddialarının doğruluğu bu kontrolde yok.
- **Rapor düzeltme:** Kontrolün bulduğu iddialar modele geri gönderilir; model ya ilgili aracı çağırıp doğrular ya da
  iddiayı çıkarır. En fazla iki hak vardır ve bu adımda aksiyon çalıştırılamaz.
- **Kayıt:** Her çalıştırmanın tüm konuşması, araç çağrıları ve doğrulama sonucu `runs/` altına JSON olarak yazılır.

Tasarım notları:
- `find_error_traces` hatayı yukarı taşıyan servisleri değil, alt ağacında başka hata olmayan span'i kaynak sayar.
- Boş sonuçta servis ve span adı doğrulanır; geçerli adlar modele döner. Bu olmadan model ad uyduruyordu.
- `error_rate` zaman çizelgesinde PromQL `increase()` yerine ham sayaç farkı kullanır; az olayda
  `increase()` kenar tahmini yüzünden sayıyı şişiriyordu.

## Ölçüm

`python -m eval.run_eval <senaryo>` arızayı kurar, iki modeli 5'er kez çalıştırır, sonucu puanlar ve arızayı geri alır.
Ölçüm sırasında aksiyonlar otomatik reddedilir; böylece her çalıştırma aynı arızayı görür. Puan, agent'ın
**yalnızca doğru aksiyonu** istemesine verilir; doğru aksiyonun yanına gereksiz bir aksiyon eklemek başarısız sayılır.

v2'de agent talimatına servis haritası, "önce aktif flag'lere bak" ve "tek aksiyon iste" kuralları eklendi,
adım sınırı 10'dan 15'e çıkarıldı.

v3'te log aracı (`search_logs`) ve rapor düzeltme adımı eklendi; kota nedeniyle hücre başına 4 çalıştırma yapıldı.

| Senaryo | Model | v1 | v2 | v3 | Ortalama araç çağrısı (v1 → v2 → v3) |
|---|---|---|---|---|---|
| Ödeme hatası (`payment_failure`) | gpt-oss-120b | 5/5 | 5/5 | 3/4 | 4,4 → 3,8 → 5,2 |
| Ödeme hatası (`payment_failure`) | gpt-oss-20b | 5/5 | 5/5 | 3/4 | 5,4 → 4,4 → 4,5 |
| Katalog kilidi (`catalog_lock`) | gpt-oss-120b | 1/5 | 5/5 | 3/4 | 9,0 → 4,6 → 5,8 |
| Katalog kilidi (`catalog_lock`) | gpt-oss-20b | 0/5 | 4/5 | 4/4 | 8,6 → 5,6 → 6,8 |
| Duran servis (`service_down`) | gpt-oss-120b | - | 5/5 | 4/4 | 4,6 → 5,0 |
| Duran servis (`service_down`) | gpt-oss-20b | - | 5/5 | 4/4 | 4,0 → 5,8 |

v3'te kök neden servisi 24 çalıştırmanın 24'ünde bulundu. Üç başarısızlığın ikisinde model, doğru aksiyonu
reddedilince bellek artırmayı da istedi; birinde aracı çağırmak yerine metinde onay istedi. Düzeltme adımı,
incelenmemiş servis iddiası içeren rapor sayısını 24'te 9'dan 3'e indirdi. Tek aksiyon kuralı bu ölçümden sonra
koda taşındı; engellenen istekler puanlamada yine başarısız sayılır.

Sınırlar:
- Hücre başına 4-5 çalıştırma azdır; sonuçlar kesin oran değil, yön gösterir.
- v2 kuralları `catalog_lock` hataları incelenerek yazıldı ve aynı senaryoda ölçüldü; bu senaryodaki artış iyimser olabilir.
- `service_down` görece kolaydır: trace'teki hata mesajı ulaşılamayan servisin adını içerir.
- `checkout_memory` senaryosu yavaşlığı güvenilir biçimde üretemediği için sonuçlara alınmadı.
- Düzeltme adımından sonra da kalan desteksiz iddialar raporda işaretlenir.

Ham sonuçlar `eval/results/` altındadır.

## Alt agent denemesi

Logları ayrı bir agent'a okutmanın işe yarayıp yaramadığı, kaydedilmiş üç arıza ve bir sorunsuz aralıkta ölçüldü
(`python -m eval.compare_log_agent <model>`). Alt agent logları kendi context'inde okur, ana agent'a yalnız kısa özet döner.
Bu deneyde agent'lar yalnız log araçlarını kullandı; değerler iki modelin ortalamasıdır.

| | Tek agent | Alt agent ile |
|---|---|---|
| Doğru kaynak servis | 14/16 | 11/16 |
| Ana agent'ın en büyük context'i (token) | 1253 | 589 |
| Toplam token | 3166 | 3515 |
| Model isteği | 3,1 | 4,9 |

**Karar:** Alt agent ana akışa eklenmedi. `search_logs` benzer satırları zaten gruplayıp küçülttüğü için korunacak
context az; özet ise bazen kaynağı gösteren ayrıntıyı düşürüyor. Fark 16 çalıştırmada 3'tür, kesin oran değildir.
Tek agent'ın context'i dolmaya başlarsa bu karar yeniden ölçülmelidir.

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
- [x] Onaylı aksiyon (allowlist + insan onayı) ve kodla doğrulama
- [x] Ölçüm altyapısı ve iki flag senaryosu (model başına 5 çalıştırma)
- [x] Flag dışı arıza: duran servisi bulma ve onayla başlatma
- [ ] Kaynak kaynaklı yavaşlık için güvenilir senaryo ve ölçüm
- [x] Log okuyan alt agent ile karşılaştırma
