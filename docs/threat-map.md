# Tehdit haritası

Kim, nereden, neye zarar verebilir; bugün ne koruyor ve ne açık kalıyor. Yayın öncesi yapılacaklar [Yayın listesi](launch-maplist.md) içindedir.

## Veri nereden geçer

```mermaid
flowchart LR
    A[Tarayıcı] -->|"1. giriş ve istekler"| B[Uygulama]
    X[Excel / CSV] -->|"2. yükleme"| B
    B -->|"3. sorgular"| C[(Veritabanı)]
    C -->|"4. günlük kopya"| D[(Yedekler)]
    E[Sunucuya erişen kişi] -->|"5. dosyalar ve komutlar"| C
```

Uygulamanın dışarıya bağlantısı, yapay zekâ kullanımı ve ödeme işlemi yoktur.

## Korunan değerler

1. Müşteri ve iş adları
2. Kişilerin izinleri ve iş yükü
3. Planın doğruluğu
4. Admin hesapları ve imza anahtarı

## Olası saldırganlar

| Kim | Ne ister |
|---|---|
| Hesabı olmayan biri | İçeri girmek |
| Meraklı çalışan | Görmemesi gereken işleri görmek |
| Yetkisini aşan çalışan | Plan veya rol değiştirmek |
| Başka bir site | Kullanıcı adına gizlice işlem yaptırmak |
| Sunucuya veya yedeğe erişen biri | Bütün veriyi almak |

## Tehditler

Risk, şirket ağında ortak kullanım içindir. Uygulama bugün yalnızca kendi bilgisayarından açılır.

| Yer | Tehdit | Bugünkü koruma | Açık kalan | Risk |
|---|---|---|---|:-:|
| 1 | Ağdan şifre veya çerez okuma | `HTTPS=1` çerezleri korur | HTTPS henüz kurulmadı | **Yüksek** |
| 1 | Başkasının mailiyle kayıt olup kişiyle eşleşme | Admin onayı gerekir | Mail doğrulanmaz, SSO yok | **Yüksek** |
| 5 | Veritabanı veya yedeği kopyalama | Git'e girmez | Dosyalar şifrelenmez | **Yüksek** |
| 1 | Şifre tahmini | 15 dakikada 8 deneme | Çok adresten deneme durmaz, iki adımlı giriş yok | Orta |
| 1 | Çalınan çerez | Çıkışta ve 14 günde biter | O ana kadar kullanılabilir | Orta |
| 1 | Sayfaya kod yerleştirme (XSS) | Bütün yazılar kaçışlanır | CSP satır içi koda izin verir; bir hata olursa ikinci engel zayıf | Orta |
| 1 | Çok sayıda istekle yavaşlatma | Veri boyutu sınırlı | Genel istek sınırı yok | Orta |
| 1 | Yetkili birinin veriyi topluca indirmesi | Yalnızca gördüğünü indirir | İndirme kaydedilir ama engellenmez | Orta |
| 1 | Yapılan işi inkâr | Booking ve görev geçmişi; giriş, rol, ayar ve Excel kaydı | Kişi ve engagement düzenlemeleri kaydedilmez | Düşük |
| 4 | Disk bozulması veya fidye yazılımı | Günlük yedek, 14 kopya | Yedekler aynı bilgisayarda | **Yüksek** |
| 1 | Başka çalışma alanına geçme | Her sorgu alanla sınırlı, otomatik denenir | – | Düşük |
| 1 | Rol yükseltme | Sunucuda denetlenir, otomatik denenir | – | Düşük |
| 1 | Başka siteden işlem yaptırma | Kaynak denetimi ve çerez ayarı | – | Düşük |
| 2 | Zararlı Excel veya CSV | Tür, boyut, satır ve sütun sınırı; yalnızca Admin | – | Düşük |
| 3 | SQL injection | Parametreli sorgular | – | Düşük |
| – | Açıklı hazır paket | Paketler tarandı, Flask yükseltildi | Tarama elle yapılıyor | Orta |

## En önemli dört iş

1. SSO ve HTTPS
2. Şifreli disk ve başka yerde tutulan yedekler
3. Giriş, rol, ayar ve indirme kayıtları
4. CSP'den satır içi kod izninin kaldırılması

## Ne zaman güncellenir

Yeni bir dış bağlantı (Workday, SSO), yeni bir rol, dosya türü veya yapay zekâ özelliği eklendiğinde bu harita yeniden gözden geçirilir.
