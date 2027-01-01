# Güvenlik kuralları

Uygulamanın uyduğu kurallar, 18 maddelik açık kontrolünün sonucu ve yeni kod yazarken dikkat edilecekler.
Son kontrol: 28.12.2026. Kod okuması ve otomatik testlerle yapıldı; bağımsız bir sızma testinin yerini tutmaz.

İlgili belgeler: [Giriş kuralları](login-rules.md) · [Veri kuralları](data-rules.md) · [Tehdit haritası](threat-map.md) · [Yayın listesi](launch-maplist.md)

## Temel kurallar

1. **Yetki sunucuda kontrol edilir.** Bir düğmenin gizli olması koruma sayılmaz.
2. **Her kayıt çalışma alanıyla birlikte aranır.** Adresteki numarayı değiştirmek başka alanın kaydını açmaz.
3. **Görülmeyen kayıt yok gibi davranır.** Yetkisiz iş ve gruplar "bulunamadı" cevabı verir.
4. **Gelen her değer sunucuda denetlenir:** türü, uzunluğu, aralığı ve listede olup olmadığı.
5. **İstekten yalnızca adı bilinen alanlar okunur.** Rol, çalışma alanı ve sahip bilgisi istekten alınmaz.
6. **Dışarıya bağlantı yoktur.** Yazı tipi ve ikonlar dahil her şey projeden gelir.
7. **Yönetim paneli dışarıya kapalıdır.** Ayrı bir uygulamadır, yalnızca `127.0.0.1` adresini dinler; tünele veya proxy'ye eklenmemelidir.
8. **Gizli bilgi Git'e girmez.** Veritabanı, yedekler ve imza anahtarı `instance/` içindedir.

## Kontrol edilen 18 madde

**Temiz**: açık bulunmadı. **Düzeltildi**: eksik bulundu, kapatıldı. **Yok**: uygulamada bu özellik bulunmuyor.

| # | Madde | Sonuç | Durum |
|---|---|---|---|
| 1 | SQL injection | Temiz | Sorgular SQLAlchemy ile parametreli. Elle yazılan az sayıdaki SQL'e kullanıcı verisi metin olarak eklenmez |
| 2 | Cross-site scripting (XSS) | Temiz | Jinja yazıları kaçışlar; elle üretilen hücreler `escape`, JavaScript `textContent` veya `esc()` kullanır. Renk ve ikon için eksik denetim ayrıca kapatıldı. Kalan iş: CSP satır içi kodlara hâlâ izin veriyor |
| 3 | Cross-site request forgery (CSRF) | Düzeltildi | Başka siteden gelen yazma istekleri reddediliyordu; başka sitenin kullanıcıyı çıkışa zorlaması da kapatıldı |
| 4 | Server-side request forgery (SSRF) | Yok | Sunucu hiçbir adrese istek göndermez |
| 5 | Misconfigured CORS | Temiz | CORS izni hiç verilmez; başka site cevapları okuyamaz |
| 6 | Remote code execution | Temiz | `eval`, `exec`, kabuk komutu veya `pickle` yok. Hata ayıklama ekranı kapalı |
| 7 | Prompt injection | Yok | Uygulamada yapay zekâ kullanılmıyor |
| 8 | Session hijacking | Düzeltildi | Çıkış yapılsa bile kopyalanmış çerez çalışmaya devam ediyordu. Artık çıkış oturumu sunucuda bitiriyor ve her oturum 14 günde kapanıyor |
| 9 | Exposed API keys | Temiz | Kodda anahtar yok. Eski sürümün Git geçmişindeki ayarları artık kullanılmaz; anahtar her kurulumda rastgele oluşur |
| 10 | Unauthenticated endpoints | Temiz | Girişsiz yalnızca giriş, kayıt ve tasarım dosyaları açılır. Yeni çalışma alanı açma `NEW_WORKSPACES=0` ile kapatılabilir |
| 11 | Mass assignment | Düzeltildi | Ünite ve unvan eklerken sıra numarası istekten alınıyordu. Rol veya çalışma alanı değiştirmeye izin veren bir yer bulunmadı |
| 12 | Unverified webhooks | Yok | Webhook alınmaz |
| 13 | Public storage buckets | Yok | Bulut deposu yok. Yüklenen dosyalar okunur, saklanmaz |
| 14 | No input validation | Düzeltildi | Eski ayar adresleri bozuk veride çöküyor, sınırsız uzunluk ve yüzlerce yıllık plan aralığı kabul ediyordu. Kullanılmayan iki adres kaldırıldı |
| 15 | No file upload validation | Düzeltildi | Yalnızca `.xlsx` ve `.csv`, en fazla 4 MB ve 10.000 satır; açılınca büyüyen dosya reddedilir. Sütun sınırı eklendi. Workspace ikonu yalnızca PNG, JPG ve WebP; en fazla 1 MB, sunucuda yeniden çizilir, SVG reddedilir |
| 16 | Excessive AI permissions | Yok | Uygulamada yapay zekâ kullanılmıyor |
| 17 | Privilege escalation | Düzeltildi | Silinen hesabın numarası yeni hesaba verilebiliyor, yeni kişi eskisinin taleplerini ve senaryolarını devralabiliyordu |
| 18 | Authentication bypass | Düzeltildi | `admin` hesabı silinir veya adı değişirse program onu `admin` / `admin` ile yeniden açıyordu. Artık örnek veri yalnızca hiç hesap yokken kurulur ve ilk şifre rastgeledir |

**Ek olarak:** Bilinen bir açığı olan Flask 3.0.0, 3.1.3'e yükseltildi. Diğer paketlerde 28.12.2026'da bilinen açık bulunmadı (`pip-audit`).

## Nasıl kontrol edildi

| Deneme | Dosya |
|---|---|
| Bütün adresleri girişsiz ve düz kullanıcıyla deneme | `tests/test_security.py` |
| Başka çalışma alanının kayıtlarını açma ve değiştirme | `tests/test_attacks.py` |
| Yönetim adreslerini User, Planner ve Resourcer ile deneme | `tests/test_attacks.py` |
| Bütün adreslere bozuk ve aşırı büyük veri gönderme | `tests/test_attacks.py` |
| Kopyalanmış çerez, silinen hesap, ilk şifre, taklit kullanıcı adı | `tests/test_attacks.py` |

## Tarayıcıya gönderilen korumalar

| Başlık | Ne sağlar |
|---|---|
| `Content-Security-Policy` | Kod ve dosyalar yalnızca uygulamadan yüklenir, form başka siteye gönderilemez |
| `X-Frame-Options` | Uygulama başka bir sitenin içine gömülemez |
| `X-Content-Type-Options` | Tarayıcı dosya türünü tahmin etmez |
| `Referrer-Policy` | Açılan adres başka siteye bildirilmez |
| `Strict-Transport-Security` | `HTTPS=1` iken tarayıcı şifresiz bağlanmaz |

## Yeni kod yazarken

- Yeni adrese uygun yetki denetimini ekle: `login_required`, `requester_required`, `plan_editor_required` veya `admin_required`.
- Kaydı her zaman `workspace_id` ile ara. İşler için `visible_engagements()` kullan.
- Veri değiştiren adres `GET` olmasın.
- Metni `clean_text` veya `short_text`, saati `checked_hours` ile denetle.
- Şablonda `|safe` kullanma. JavaScript'te kullanıcı verisini `innerHTML` ile yazma.
- Her booking değişikliğini `remember_booking_change()` ile kaydet; geçmiş ve geri alma buna bağlıdır.
- Yeni paket eklemeden önce bilinen açıklarına bak.
