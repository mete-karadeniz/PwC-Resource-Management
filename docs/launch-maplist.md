# Yayın listesi

Uygulamayı tek bilgisayardan şirket kullanımına taşımanın yol haritası. Sıra önemlidir: bir aşama bitmeden sonrakine geçilmez.

**Bugünkü durum:** Tek bilgisayarda, Flask'ın geliştirme sunucusu ve SQLite ile çalışıyor. Gerçek müşteri verisiyle ortak kullanıma **hazır değil**.

## 1. Kararlar

- [ ] Uygulamanın sahibi ve teknik sorumlusu belli
- [ ] Kodun duracağı yer: GitHub deposu şu an herkese açık, şirket içi özel depoya taşınmalı
- [ ] Yüklenecek workspace ikonunun (şirket logosunun) kullanım izni
- [ ] Kişisel veri değerlendirmesi: saklama süresi, silme talepleri, aydınlatma
- [ ] Ekip Planı'nda herkesin doluluğunun görünmesi onaylandı

## 2. Sunucu (IT)

- [ ] Üretim için WSGI sunucusu; `python app.py` yalnızca geliştirme içindir
- [ ] Sunucu açılmadan önce uygulama bağlamında `init_planner_schema()` çalıştırılıyor
- [ ] PostgreSQL gibi bir sunucu veritabanı. **Şimdiye kadar yalnızca SQLite ile denendi**; testler burada tekrarlanmalı
- [ ] HTTPS sertifikası
- [ ] Şifreli disk ve `instance/` için dar klasör izinleri
- [ ] Yanlış şifre sayacı ortak bir yere taşındı (birden çok süreç kullanılacaksa)

**Ortam değişkenleri:**

| Ad | Sunucudaki değer | Neden |
|---|---|---|
| `DATABASE_URL` | Sunucu veritabanı | SQLite yerine |
| `SECRET_KEY` | Uzun, rastgele, kasada saklanan değer | Oturumları imzalar |
| `HTTPS` | `1` | Çerezler yalnızca şifreli gider, kolay şifreli hesaplar giremez |
| `PROXY` | `1`, yalnızca tam bir proxy arkasındaysa | Yanlış denemeler gerçek adrese göre sayılır. Proxy yokken açılırsa adres taklit edilebilir |
| `NEW_WORKSPACES` | `0` | Dışarıdan yeni çalışma alanı açılamaz |

## 3. Giriş ve güvenlik (IT)

- [ ] Şirket hesabıyla giriş (SSO), ardından kayıt sayfasının kapatılması
- [ ] Giriş, rol, ayar ve Excel indirme kayıtları
- [ ] Genel istek sınırı (proxy veya güvenlik duvarında)
- [ ] CSP'den `unsafe-inline` kaldırıldı
- [ ] Paket açıkları düzenli taranıyor (`pip-audit`)
- [ ] Kullanılmayan `sqlite3.dll` depodan kaldırıldı
- [ ] Bağımsız güvenlik incelemesi veya sızma testi

## 4. Veri hazırlığı (Admin)

- [ ] Boş veritabanıyla başlandı; örnek veri kullanılmadı
- [ ] `admin` şifresi değiştirildi
- [ ] Üniteler, unvanlar ve plan aralığı girildi
- [ ] **Resmi tatiller dolduruldu**; boşsa kapasite yanlış çıkar
- [ ] Kişiler, sonra engagement'lar, sonra booking'ler yüklendi
- [ ] İzinler aktarıldı, Workday bağlantısı planlandı
- [ ] Hesaplar doğru kişilere bağlandı, roller verildi
- [ ] En az iki Admin var

## 5. Son denemeler

- [ ] Bütün otomatik testler geçti ([nasıl çalıştırılır](../README.md#testler))
- [ ] Dört rolle elle giriş yapılıp yalnızca görmesi gerekeni gördüğü kontrol edildi
- [ ] Beklenen kişi sayısıyla aynı anda kullanım denendi
- [ ] Yedekten geri dönüş **gerçekten denendi**
- [ ] Yedekler başka bir yerde tutuluyor. Günlük yedek yalnızca `python app.py` ve SQLite ile kendiliğinden çalışır

## 6. Açılış

- [ ] Önce tek ekiple 2–4 haftalık deneme
- [ ] Destek kişisi ve hata bildirme yolu duyuruldu
- [ ] Geri dönüş planı: önceki sürüm ve açılıştan hemen önceki yedek hazır
- [ ] Deneme sonuçları değerlendirildi, diğer ekiplere açıldı

## 7. Açılıştan sonra

| Sıklık | İş |
|---|---|
| Her hafta | Yedek alınmış mı, hata var mı |
| Her ay | Paket açıkları, ayrılanların hesapları, Admin listesi |
| Altı ayda bir | Yedekten dönüş denemesi, tehdit haritası |
| Yılda bir | Yeni yılın tatilleri ve plan aralığı |
