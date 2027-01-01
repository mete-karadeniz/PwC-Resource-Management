# RP Tool — Kaynak Planlama

Kimin hangi işte, hangi hafta, kaç saat çalışacağını tek yerden planlamak için bir web uygulaması.

## Amacımız

İnsan ve saat sınırlı. Amaç, eldeki ekibi **en verimli ve en dengeli şekilde** kullanmak. Uygulama şu sorulara hızlı cevap verir:

- Bu iş için uygun ve boş kim var?
- Kim kapasitesini aşmış, kim boşta?
- Önümüzdeki aylarda hangi unvanda eksiğimiz, hangisinde fazlamız var?
- Bir değişiklik yaparsam plan nasıl etkilenir?
- İşler budget'ı içinde kalıyor mu?

Dağınık tablolar yerine herkes aynı güncel plana bakar. Her booking değişikliği kayıt altındadır: kim, neyi, ne zaman değiştirdi.

## Neler yapabilir

### Planlama

| Bölüm | Ne için |
|---|---|
| **Dashboard** | Dönemin doluluğu, ünite karşılaştırması ve genel durum |
| **Engagement Planı** | İş bazında: hangi işte kim var, haftada kaç saat |
| **Ekip Planı** | Kişi bazında: kim ne kadar dolu. Hourly, Hourly Detail, Jobly (blok) ve Utilization görünümleri |
| **Arama ve Kişi Bul** | Boş saate, unvana, yetkinliğe ve müşteri geçmişine göre uygun kişi; önerinin nedeni yanında yazar |
| **Talepler** | Planner saat veya kişi ister, resourcer onaylar ya da nedeniyle reddeder |
| **Uyarılar** | Aşırı dolu, boş kalan, uzun süredir yoğun veya çok işe bölünmüş kişiler; fazla saati kimin alabileceği |
| **Senaryolar** | Planın kopyasında deneme; yalnızca seçilen değişiklikler gerçek plana uygulanır |
| **Taslak plan** | Bekleyen talepleri uygun kişilere dağıtan bir senaryo hazırlar |
| **Arz ve Talep** | Unvan ve ay bazında boş ve eksik saat |
| **Geçmiş** | Bütün booking değişiklikleri |

Tablolar Yıllık, Aylık, Haftalık, Günlük ve Free ölçeklerinde açılır, ekrandaki hâline yakın bir Excel dosyasına aktarılır.

### Hub

Ekiplerin kendi gruplarını kurduğu bölüm. Grup kurulurken iki çalışma şeklinden biri seçilir:

- **Görevli:** Görevler; preparer, reviewer, tarih, durum, budget ve actual saatleri. Görevlerim, Ekip Tablosu, görev geçmişi ve budget / actual raporu vardır.
- **Planlamaya benzer:** Planın sayfaları, yalnızca o grubun booking'leriyle.

Hub saatleri ana plandan ayrıdır, birbirinin üzerine yazmaz.

## Kurulum

Python 3.11 veya üstü gerekir. PowerShell'de proje klasöründe:

```powershell
python -m venv .venv
```
```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```
```powershell
.\.venv\Scripts\python.exe app.py
```

Tarayıcıda <http://127.0.0.1:5000> adresini aç. İlk açılışta veritabanı küçük bir örnek veriyle oluşur. Kullanıcı adı `admin`; **şifre ilk açılışta terminalde bir kez gösterilir.** Kaçırdıysan aşağıdaki `reset-password` komutuyla yenisini ver.

**Daha büyük örnek veri:** `sample/resource_planner.db` yaklaşık 1.000 hayalî kişi ve 47.000 booking içerir. Uygulama kapalıyken `instance/resource_planner.db` olarak kopyala. Aynı adlı mevcut veritabanının üzerine yazar, önce onu yedekle. Giriş `admin` / `admin`; bu şifre herkese açık olduğu için hemen değiştir.

### İlk ayarlar

1. **Ayarlar:** Üniteler, unvanlar ve plan aralığı.
2. **Ayarlar → Tatiller, izinler ve kişisel kapasite:** Resmi tatil listesi başta boştur. Doldurulmadan kapasite hesapları tatilleri saymaz.
3. **Kişiler ve Engagement'lar:** Tek tek ya da Excel ile toplu yükle.
4. **Ayarlar → Kullanıcılar:** Her hesabı bir kişi kaydına bağla ve rolünü ver. Kişiye bağlı olmayan hesaplar (Admin dışında) hiçbir iş görmez.

## Roller

| Rol | Ne görür | Ne yapar |
|---|---|---|
| **User** | Saatinin olduğu işler | Yalnızca görüntüler |
| **Planner** | Leader veya Manager olduğu işler | Talep açar |
| **Resourcer** | Kendi ünitelerinin işleri | Planı düzenler, talepleri sonuçlandırır, senaryo hazırlar |
| **Admin** | Her şey | Ayrıca kişi, engagement, kullanıcı ve ayarları yönetir |

Ekip Planı'nda kişilerin doluluğunu herkes görür, ama görme yetkisi olmayan işler "Başka iş" diye yazar. Yetkiler sunucuda kontrol edilir. Hub gruplarının kendi rolleri vardır: Yönetici, Planner, Reviewer ve Preparer.

## Temel kurallar

- **Kapasite:** Sistemin haftalık saati, kişiye ve aya özel saat varsa o; eksi resmi tatil ve izin.
- **Renkler:** Kapasitenin %85'inin altı yeşil, %85–100 arası sarı, üstü kırmızı. Aşım bir uyarıdır, engel değildir.
- **Booking tipi:** Final (kesin), Ghost (olası) ve Stok. Üçü de kapasiteye sayılır.
- **Günler:** Haftalık saat günlere dağıtılabilir. Günlerin toplamı haftalık saati aşarsa, haftayı artırmak isteyip istemediğin sorulur.
- **Geri alma:** Son değişiklik 60 saniye içinde geri alınabilir.
- **Aynı anda çalışma:** Hücre bu arada başkası tarafından değiştirildiyse kayıt yapılmaz ve kimin değiştirdiği söylenir.
- **İsteğe bağlı bölümler:** Yetkinlikler, erken uyarı, taslak plan ve budget / actual raporu Ayarlar → Ek özellikler'den kapatılabilir.

Her sayfanın üstündeki **i** düğmesi o sayfanın kullanımını ve kısayollarını anlatır. **Ctrl+K** kişi, iş ve sayfa arar.

## Veri aktarma

**Kişiler ve engagement'lar (Excel veya CSV):** Yönetim ekranındaki *Toplu yükle* bölümünden Excel şablonunu indir, doldur ve yükle. Unvan, unit ve kişiler şablonda listeden seçilir. CSV kullanacaksan UTF-8 olarak kaydet. En fazla 4 MB ve 10.000 satır. Kayıt varsa güncellenir, yoksa eklenir; boş hücre mevcut bilgiyi silmez. Tek satırda hata varsa dosyanın tamamı reddedilir. Birden çok ünite `FS | TR` biçiminde yazılır. Leader ve Manager'ların bulunabilmesi için önce kişileri yükle.

**Booking'ler (Excel veya CSV):** Ayarlar → *Excel'den booking yükle*. Şablonda kişi ve engagement'lar listeden seçilir; her satır bir kişinin bir işteki dönemidir.

- `Person`: ad, mail veya Guid. `Engagement`: ad veya iPower Code; aynı adda iki iş varsa `Client` de yazılır.
- `Start` ve `End`: Hafta ortasında başlayan veya biten hafta gün oranında yazılır.
- `Weekly Hours` ya da `Total Hours`: İkisinden biri. Toplam saat iş günlerine eşit dağıtılır.
- `Type` (Final, Ghost, Stok) ve `Note` isteğe bağlıdır. Tanınmayan sütunlar atlanır.

Dosya önce yalnızca kontrol edilir: yeni haftalar, zaten dolu olanlar ve kapasite aşımları gösterilir. Sonra yeni bir senaryoya veya doğrudan plana yazılır. Hatalı satır varsa hiçbir şey yazılmaz. Plan aralığı dışındaki haftalar atlanır, dosyada olmayan booking'lere dokunulmaz. Bir dosya en fazla 10.000 satır ve 20.000 hafta olabilir.

**İzinler:** Ekrandan girilmez, dosyayla aktarılır:

```powershell
.\.venv\Scripts\flask.exe --app app import-leave izin.csv
```

Sütunlar `Person;Start;End;Hours`: kişi Guid veya mail, tarihler `2027-01-31` biçiminde, tam gün için `Hours` boş. **Her aktarım kayıtlı bütün izinlerin yerine geçer.** Workday bağlantısı kurulduğunda `capacity.py` içindeki `replace_leave()` kullanılabilir.

## Yönetim

| İş | Nasıl |
|---|---|
| **Yedek** | Uygulama çalışırken her gün `instance/yedekler/` içine alınır, son 14'ü kalır. Hemen almak için: `flask --app app backup` |
| **Yedekten dönme** | Uygulamayı kapat, yedeği `instance/resource_planner.db` üzerine kopyala |
| **Unutulan şifre** | `flask --app app reset-password <kullanıcı adı>` |
| **Workspace'leri görme** | `flask --app app workspaces` |
| **Workspace silme** | `flask --app app delete-workspace <numara>`: adını yazarak onaylanır, önce yedek alınır |
| **Yönetim paneli** | Sunucunun kendisinde <http://127.0.0.1:8003>: bütün workspace'ler, hesapları ve silme. Girebilecek hesabın kullanıcı adı `instance/panel_hesabi.txt` içindedir |
| **Test verisi** | `flask --app app test-data <numara>`: 1000 uydurma kişi ve engagement ekler. `--remove` yalnızca onları siler |
| **Güncelleme** | Yeni dosyaları koyup uygulamayı yeniden başlat. Eksik tablo ve sütunlar kendiliğinden eklenir; önce yedek al |

`flask` komutunu sanal ortamdan çalıştır (`.\.venv\Scripts\flask.exe`).

**Ortam değişkenleri** (hepsi isteğe bağlı):

| Ad | Ne için |
|---|---|
| `DATABASE_URL` | Başka bir veritabanı. Boşsa `instance/resource_planner.db` |
| `SECRET_KEY` | Oturumları imzalayan anahtar. Boşsa `instance/secret_key` dosyası oluşturulur |
| `HTTPS=1` | HTTPS arkasında çalışırken çerezleri yalnızca şifreli bağlantıda gönderir |
| `PROXY=1` | Tek bir proxy arkasında çalışırken ziyaretçinin gerçek adresini kullanır |
| `NEW_WORKSPACES=0` | Kayıt sayfasından yeni çalışma alanı açmayı kapatır |
| `DEMO_NOTICE=1` | Test sunucusu uyarısını ve yasal metinleri açar. Sorumlunun adı ve maili `instance/iletisim.txt` içindedir |

Sunucuda `python production_server.py` ile çalışır: Waitress kullanır ve HTTPS, proxy ve test uyarısı ayarlarını kendisi açar.

**Workspace adı ve ikonu:** Admin, Ayarlar → Workspace bölümünden menüde görünen adı değiştirebilir, gündüz ve gece modu için ayrı ikon yükleyebilir. Boş bırakılırsa uygulamanın kendi adı ve ikonu görünür.

`instance/` klasörü gerçek veriyi ve anahtarı tutar, Git'e girmez ve paylaşılmamalıdır.

## Teknik yapı

- **Sunucu:** Python, Flask, SQLAlchemy ve SQLite.
- **Arayüz:** Jinja şablonları ve sade JavaScript. Derleme adımı yoktur; yazı tipi ve ikonlar projeyle gelir, internet erişimi gerekmez.
- **Kodun düzeni:** `app.py` parçaları birleştirir; planın sayfaları `pages/`, ortak kurallar ve Hub kök klasördedir. Yazım biçimi Python'da Ruff, JavaScript ve CSS'te Prettier ile korunur.
- **Ayrı veri alanları:** Ana plan, her Hub grubu (`/g/<no>/`) ve her senaryo (`/s/<no>/`) aynı sayfaları kendi verisiyle açar. Ayrımı `space.py` sağlar.

Her dosyanın görevi [DOSYALAR.md](DOSYALAR.md) içinde anlatılır.

### Testler

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```
```powershell
$env:DATABASE_URL='sqlite://'; $env:PYTHONPATH='.'; Get-ChildItem tests\test_*.py | ForEach-Object { .\.venv\Scripts\python.exe $_.FullName }; Remove-Item Env:DATABASE_URL, Env:PYTHONPATH
```
```powershell
.\.venv\Scripts\python.exe tests\ui_test.py
```

İlk grup kuralları ve yetkileri dener. `ui_test.py`, kurulu Edge veya Chrome ile sayfaları açıp tıklar. İkisi de gerçek veritabanına dokunmaz.

## Güvenlik ve yayın

Uygulama şu an tek bilgisayarda, Flask'ın geliştirme sunucusuyla çalışır; şirket kullanımından önce tamamlanması gerekenler vardır.

| Belge | İçinde ne var |
|---|---|
| [Yayın listesi](docs/launch-maplist.md) | Şirket kullanımına geçişin adımları ve sunucu ayarları |
| [Güvenlik kuralları](docs/security-rules.md) | Kontrol edilen açıklar ve yeni kod için kurallar |
| [Giriş kuralları](docs/login-rules.md) | Hesap, şifre, oturum ve roller |
| [Veri kuralları](docs/data-rules.md) | Hangi veri tutulur, kim görür, ne zaman silinir |
| [Tehdit haritası](docs/threat-map.md) | Riskler, bugünkü korumalar ve açık kalanlar |
