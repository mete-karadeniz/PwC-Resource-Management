# Giriş kuralları

Hesap açma, giriş, oturum ve roller. Kodu `security.py` ve `pages/account.py` içindedir.

## Hesap açma

- **Mevcut alana katılma:** 8 karakterlik workspace kodu gerekir. Yeni hesap her zaman **User** rolüyle başlar.
- **Yeni alan açma:** Açan kişi o alanın Admin'i olur, başka alanları görmez. Aynı adresten 15 dakikada 8, herkes için günde 50 alan açılabilir. Sunucuda `NEW_WORKSPACES=0` ile kapatılır.
- Kullanıcı adı en fazla 100 karakterdir ve büyük/küçük harf farkıyla ikinci kez alınamaz.
- **Mail adresi doğrulanmaz.** Bu yüzden hesap bir kişiye yalnızca Admin onayıyla bağlanır. "Mail ile eşle" kullanılırken hesabın gerçekten o kişiye ait olduğu kontrol edilmelidir.
- Bir kişiye en fazla bir hesap bağlanır.

## İlk hesap

Boş veritabanında ilk açılışta `admin` hesabı oluşur. Şifresi rastgeledir ve terminalde **bir kez** gösterilir. Kaçırıldıysa:

```powershell
.\.venv\Scripts\flask.exe --app app reset-password admin
```

`sample/` içindeki örnek veritabanının şifresi herkese açıktır (`admin` / `admin`); gerçek veriyle kullanılmaz.

## Şifreler

| Kural | Değer |
|---|---|
| Uzunluk | 8–200 karakter |
| Reddedilen | Kullanıcı adıyla aynı olan veya 4'ten az farklı karakter içeren |
| Saklama | Geri çevrilemeyen biçimde (`scrypt`); kimse okuyamaz |
| Değiştirme | Kişisel ayarlar'dan, şu anki şifreyle |
| Unutma | Sunucuda `reset-password` komutuyla. Mail ile sıfırlama yok |

Şifresi kullanıcı adıyla aynı olan eski hesaplar uyarılır; `HTTPS=1` iken hiç giremez.

## Yanlış denemeler

- Aynı adresten aynı hesaba 15 dakikada **8** yanlış denemeden sonra beklenir.
- Aynı adresten bütün hesaplara toplam sınır **100**'dür.
- Workspace kodu da aynı sınırla korunur.
- Olmayan ve var olan hesap için aynı mesaj çıkar.
- Sayaç programın belleğindedir: yeniden başlatınca sıfırlanır, birden çok sunucu süreci arasında paylaşılmaz.

## Oturumlar

- Oturum en fazla **14 gün** sürer.
- **Çıkış** o tarayıcının oturumunu sunucuda bitirir; diğer tarayıcılar açık kalır.
- **Şifre değişince** diğer bütün oturumlar kapanır. Hesap silinince de hepsi kapanır.
- Çerezi JavaScript okuyamaz, başka siteden gelen yazma isteğiyle gönderilmez. `HTTPS=1` iken yalnızca şifreli bağlantıda gider.
- İmza anahtarı (`instance/secret_key`) değişirse herkes yeniden giriş yapar.

## Roller

| Yapılabilen | User | Planner | Resourcer | Admin |
|---|:-:|:-:|:-:|:-:|
| Görebildiği planı açma, arama, Excel'e aktarma | ✓ | ✓ | ✓ | ✓ |
| Uygun kişi arama, talep açma | | ✓ | ✓ | ✓ |
| Booking yazma, talepleri sonuçlandırma | | | ✓ | ✓ |
| Senaryo, uyarılar, arz ve talep, geçmiş | | | ✓ | ✓ |
| Talep silme | | | | ✓ |
| Kişi, engagement, kullanıcı, ayarlar, toplu yükleme | | | | ✓ |

Kimin **hangi işleri** gördüğü [Veri kuralları](data-rules.md) içindedir. Hub gruplarında roller grup içinde ayrıca verilir; ana plandaki yetkiyi değiştirmez.

## Şirket hesabıyla giriş (SSO)

Henüz yok. Bağlandığında kayıt sayfası kapatılmalı, şifre ve deneme kuralları kimlik sağlayıcısına bırakılmalı, hesap–kişi eşlemesi doğrulanmış mail ile yapılmalıdır.
