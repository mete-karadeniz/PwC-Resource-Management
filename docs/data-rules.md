# Veri kuralları

Hangi veri tutulur, kim görür, nasıl değişir ve ne zaman silinir.

## Tutulan veriler

| Veri | İçerik | Hassasiyet |
|---|---|---|
| Kişi | Ad, unvan, mail, Guid, şehir, ünite, yetkinlik, kişisel saat | Kişisel |
| İzin | Gün ve saat. **İzin türü tutulmaz** | Kişisel |
| Hesap | Kullanıcı adı, ad, mail, şifre özeti, son giriş, rol | Kişisel |
| Engagement | Ad, müşteri, iPower Code, Leader ve Manager | Ticari gizli |
| Booking | Kişi, iş, hafta, gün, saat, tip, not | Ticari gizli |
| Hub | Gruplar, görevler, budget ve actual saatler, notlar | Ticari gizli |
| Geçmiş | Kim, ne zaman, neyi değiştirdi | Kişisel |
| İşlem kaydı | Giriş, hesap, rol, ayar ve Excel; 180 gün. IP yok | Kişisel |

Not alanlarına sağlık bilgisi, izin nedeni veya şifre gibi bilgiler yazılmamalıdır.

## Kim neyi görür

| Rol | Adıyla gördüğü işler |
|---|---|
| User | Saatinin olduğu işler |
| Planner | Leader veya Manager olduğu işler |
| Resourcer | Kendi ünitelerinin işleri |
| Admin | Çalışma alanındaki bütün işler |

- Bir kişiye bağlı olmayan hesap (Admin dışında) hiçbir işin adını görmez.
- **Ekip Planı'nda herkesin doluluğu görünür.** Görülmeyen işler "Başka iş" yazar, notu gösterilmez. Saatleri ve sistemdeki numarası ise tarayıcıya gider.
- Kişilerin adı, unvanı ve ünitesi giriş yapan herkese açıktır.
- Hub grubunu yalnızca üyeleri ve Admin görür. Senaryoyu hazırlayan ve Admin görür.
- Excel çıktısı ekrandaki yetkilerle aynı kurala uyar.
- Çalışma alanları birbirini hiç görmez.

## Ayrı alanlar

Ana plan, her planlama grubu (`/g/<no>/`) ve her senaryo (`/s/<no>/`) kendi booking ve geçmişini tutar. Hub saatleri ana plana, senaryo da **Uygula** denmeden gerçek plana yazılmaz.

## Yazma kuralları

- Haftalık saat 0–168, günlük saat 0–24 arasıdır. Günlerin toplamı haftayı aşamaz.
- Kapasite aşımı uyarıdır, engel değildir.
- Hücre bu arada değiştiyse üzerine yazılmaz.
- Bir işlem ya tamamen yapılır ya hiç yapılmaz. Dosyada tek hatalı satır varsa hiçbir satır yüklenmez.
- Booking değişikliği geçmişe yazılır ve 60 saniye içinde geri alınabilir.
- Plan aralığı en fazla 5 yıl olabilir.

## Dosya yükleme

- Yalnızca `.xlsx` ve `.csv`; en fazla 4 MB, 10.000 satır ve 200 sütun.
- Dosya okunur, sunucuda saklanmaz. Formüller çalıştırılmaz.
- Excel çıktısında `=` ile başlayan adlar formül değil, yazı olarak kaydedilir.

## Silme ve saklama

| Ne silinir | Ne olur |
|---|---|
| Kişi | Booking'leri, izinleri ve grup üyelikleri silinir. Hesabı kişiden ayrılır |
| Engagement | Booking'leri, talepleri ve Hub görevleri silinir |
| Hesap | Oturumları kapanır. Talepleri, notları ve senaryoları kalır ama kimseye ait olmaz; yeni bir hesap devralamaz |
| Senaryo, Hub grubu | İçindeki booking ve geçmiş de silinir |

- **Geçmiş süresiz saklanır.** Silinen kişi ve işlerin adı geçmişte kalır.
- Yedekler 14 gün tutulur; silinen veri bu süre boyunca yedeklerde bulunur.
- Kişiyi pasif yapmak silmek yerine tercih edilmelidir; plan geçmişi korunur.

**Kararlaştırılmalı:** Geçmişin saklama süresi, kişisel veri silme talebinde geçmişteki adların ne olacağı ve KVKK aydınlatması şirketin ilgili birimiyle belirlenmelidir.

## Dosyaların yeri

- Gerçek veritabanı, yedekler ve imza anahtarı `instance/` içindedir. Git'e girmez, paylaşılmaz.
- Veritabanı ve yedekler **şifrelenmez**; klasöre erişen herkes okuyabilir. Klasör izinleri ve disk şifrelemesi sunucuda sağlanmalıdır.
- `sample/` yalnızca hayalî veri içerir. Gerçek veri oraya veya testlere konmaz.
