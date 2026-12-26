# Yapılacaklar

Amaç: sınırlı sayıda insanı ve saati en iyi şekilde kullanmak.

## Onaylananlar (önerilen sırayla)

1. **Kişisel kapasite** (plan ve Hub)
   - [x] Resmi tatiller, ayarlardan değiştirilebilir
   - [x] İzinler: onaylı izinler Workday'den gelecek (bağlantı IT'de); uygulamada kimse elle izin girmez, izinleri alacak yer ve gösterim hazır
   - [x] Kişiye özel haftalık kapasite, ay ay: varsayılan sistemin saati, yalnızca farklı olan kişide ve ayda ayarlanır
2. [x] **Görev geçmişi**: Hub görevlerinde kim, neyi, ne zaman değiştirdi
3. [x] **Yetkinlikler** (isteğe bağlı): kişiye etiket, Kişi Bul'da arama
4. [x] **Akıllı kişi önerisi**: boş saat, unvan, yetkinlik ve müşteri geçmişine göre, nedeniyle birlikte
5. **Uyarılar**
   - [x] Erken uyarı (isteğe bağlı): önümüzdeki haftalarda aşırı dolu ve boş kalanlar
   - [x] Sürekli yoğunluk: üst üste haftalarca aşırı dolu olanlar
   - [x] Bölünme: aynı hafta çok fazla işe dağılanlar
6. [x] **Yük dengeleme**: fazla saati kimin alabileceğini önerir, onaylanınca taşır
7. [x] **Senaryo**: planın kopyasında deneme, beğenilirse gerçek plana uygulama
8. [x] **Otomatik taslak plan** (isteğe bağlı): bekleyen talepleri dengeli dağıtır, sonucu senaryoya yazar
9. [x] **Arz ve talep**: unvana göre ileriki aylarda eksik ve fazla saat
10. [x] **Budget / actual raporu** (isteğe bağlı)

## IT'de

- Workday izin bağlantısı
- Yayına hazırlık (SSO, PostgreSQL, sunucu)

## Yapılmayacaklar (27/12/2026 kararı)

- Planlamaya benzer gruplarda ana plandaki saatleri göstermek
- Bildirimler, Hub'dan Excel'e aktarma, reviewer'a teslim, görev içinde kontrol listesi
- "Bu işi alabilir miyiz?", geçen yıldan devral, iş önceliği, boşa çıkan saatler, kaydırılabilir işler, senaryo karşılaştırma
- Şimdilik: reviewer darboğazı, tek kişiye bağlı işler, ekip dengesi
- Şimdilik: pano görünümü, kişinin tek sayfası, işe giriş/çıkış tarihi
- Üzerinde konuşulmadı: tekrarlayan görevler, haftalık teyit, "Bu kişi yarın yok", Outlook takvimi, müsaitim işareti, gelişim isteği
