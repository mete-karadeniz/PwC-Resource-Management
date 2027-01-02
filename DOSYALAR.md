# Dosya rehberi

Projedeki her dosyanın ne işe yaradığını anlatır. Kurulum ve özelliklerin kullanımı [README.md](README.md) içindedir.

Uygulama Python (Flask) ile yazılmış bir web uygulamasıdır. Bir sayfa açıldığında kabaca şu olur:

1. **Python dosyası** (`pages/` veya kök klasör) isteği alır, yetkiyi kontrol eder ve veriyi veritabanından okur.
2. **Şablon** (`templates/`) bu veriden sayfayı oluşturur.
3. **JavaScript ve CSS** (`static/`) sayfayı tarayıcıda çalıştırır ve biçimlendirir.

**İlk kez bakan biri için sıra:** `models.py` (hangi veriler var) → `access.py` (kim neyi görür) → `bookings.py` (saat yazma kuralları) → `pages/` (planın sayfaları).

## Klasörler

| Klasör | İçinde ne var | GitHub'da |
|---|---|---|
| `/` | Ortak Python kodu, Hub, belgeler ve kurulum listeleri | Evet |
| `pages/` | Planın sayfaları, konu konu | Evet |
| `docs/` | Güvenlik, giriş, veri, tehdit ve yayın belgeleri | Evet |
| `templates/` | Sayfaların HTML şablonları | Evet |
| `static/` | JavaScript, CSS, görseller, yazı tipi ve ikonlar | Evet |
| `tests/` | Otomatik testler | Evet |
| `tools/` | Geliştirme sırasında elle çalıştırılan araçlar | Evet |
| `sample/` | Örnek veritabanı | Evet |
| `.idea/` | PyCharm editörünün ayarları | Evet |
| `instance/` | **Gerçek veritabanı**, yedekler ve imza anahtarı | Hayır |
| `.venv/` | Bu bilgisayara kurulan Python paketleri | Hayır |
| `__pycache__/` | Python'un kendiliğinden ürettiği ara dosyalar | Hayır |
| `.git/` | Sürüm geçmişi | Hayır (Git'in kendi klasörü) |

## Kök klasör: belgeler ve kurulum

| Dosya | Ne işe yarar |
|---|---|
| `README.md` | Projenin amacı, kurulumu ve temel kuralları |
| `DOSYALAR.md` | Bu rehber |
| `docs/security-rules.md` | Güvenlik kuralları ve kontrol edilen 18 açık |
| `docs/login-rules.md` | Hesap, şifre, oturum ve rol kuralları |
| `docs/data-rules.md` | Tutulan veriler, kimin gördüğü, silme ve saklama |
| `docs/threat-map.md` | Riskler, bugünkü korumalar ve açık kalanlar |
| `docs/launch-maplist.md` | Şirket kullanımına geçiş listesi |
| `requirements.txt` | Uygulamanın çalışması için gereken Python paketleri |
| `requirements-dev.txt` | Yalnızca testler için gereken ek paketler |
| `pyproject.toml` | Python kodunun yazım biçimi (Ruff) |
| `.prettierrc.json` | JavaScript ve CSS'in yazım biçimi (Prettier) |
| `.prettierignore` | Prettier'ın dokunmayacağı dosyalar |
| `.gitignore` | GitHub'a gönderilmeyecek dosyalar (veritabanı, anahtar, paketler) |
| `sqlite3.dll` | SQLite'ın Windows kütüphanesi. Kodda kullanan bir yer yok |

## Kök klasör: Python kodu

### Temel

| Dosya | Ne işe yarar |
|---|---|
| `app.py` | Başlangıç noktası: bütün parçaları birleştirir ve uygulamayı çalıştırır |
| `core.py` | Uygulamanın kendisi: ayarlar, oturum ve şablonların ortak biçimleri |
| `schema.py` | Tabloları oluşturur, eski veritabanına eksikleri ekler, yenisine küçük örnek veri koyar |
| `commands.py` | Terminal komutları: `backup`, `reset-password`, `import-leave`, `workspaces`, `delete-workspace` |
| `owner_panel.py` | Yalnızca sunucudan açılan yönetim paneli (`templates/panel/`) |
| `testdata.py` | Çok kayıtla deneme yapmak için uydurma kişi, engagement ve booking üretir, geri siler |
| `workspaces.py` | Sunucuyu işleten için bütün workspace'lerin özeti ve birini her şeyiyle silme |
| `database.py` | Veritabanı bağlantısının ortak nesnesi. |
| `models.py` | Veritabanı tabloları: kullanıcı, kişi, engagement, booking, talep, senaryo, geçmiş ve Hub kayıtları |
| `access.py` | Kimin hangi engagement ve üniteyi göreceği, plan haftaları, Türkçe sıralama |
| `security.py` | Oturum anahtarı, çerez ve güvenlik başlıkları, başka sitelerden gelen istekleri reddetme, şifre kuralları ve yanlış deneme sınırı |
| `notice.py` | Test sunucusu uyarısı ve yasal metinler (`templates/legal/`); yalnızca `DEMO_NOTICE=1` iken açılır |
| `activity.py` | Giriş, hesap, rol, ayar ve Excel kaydı; hangi adreste ne yazılacağı `EVENTS` içindedir |
| `backup.py` | Günlük otomatik yedek; en yeni 14 tanesini tutar |
| `assets.py` | JavaScript ve CSS adreslerine sürüm işareti ekler; güncelleme normal yenilemeyle gelir |

### Planlama

| Dosya | Ne işe yarar |
|---|---|
| `bookings.py` | Bütün booking değişikliklerinin ortak kuralları: yetki, kayıt, geri alma, geçmiş ve uygun kişi sıralaması |
| `capacity.py` | Kişinin o hafta kaç saat çalışabileceği: sistem veya kişi kapasitesi, eksi resmi tatil ve izin. İzin dosyasını da okur |
| `plan_render.py` | Büyük plan tablolarının hücrelerini hızlı üretir |
| `excel_export.py` | Excel çıktısının görünümünü ve kayıt listesini hazırlar |
| `features.py` | İsteğe bağlı özellikleri açıp kapatma ve yetkinlik listesi |
| `advice.py` | Uyarılar sayfası ve yük dengeleme önerileri |
| `scenarios.py` | Senaryolar: planın kopyasında deneme, farkları bulma ve plana uygulama |
| `drafts.py` | Taslak plan: bekleyen talepleri bir senaryo içinde kişilere dağıtma |
| `supply.py` | Arz ve Talep: unvan ve ay bazında boş ve eksik saat |

### Hub (gruplar)

| Dosya | Ne işe yarar |
|---|---|
| `hub.py` | Gruplar, üyeler, yöneticiler ve grup kurulumu |
| `hub_tasks.py` | Görev tablosu, görev saatleri, notlar ve "Görevlerim" |
| `hub_team.py` | Ekip Tablosu: üyelerin Hub ve plan saatleri |
| `hub_dashboard.py` | Grubun dashboard'u |
| `hub_history.py` | Görev geçmişi: kim, neyi, ne zaman değiştirdi |
| `hub_report.py` | Budget / actual raporu |
| `space.py` | Planlamaya benzer grupların ve senaryoların verisini gerçek plandan ayrı tutar |
| `space_pages.py` | Planlamaya benzer grupların giriş kontrolü, kurulumu ve Status sütunu |

## `pages/`: planın sayfaları

| Dosya | Ne işe yarar |
|---|---|
| `pages/__init__.py` | Klasörü Python paketi yapar |
| `pages/account.py` | Giriş, çıkış ve yeni hesap |
| `pages/plan.py` | Engagement Planı, ünite planı, Ekip Planı ve Excel çıktısı |
| `pages/bookings_api.py` | Saat yazma: hafta, gün, kopyalama, dağıtma, silme ve geri alma |
| `pages/team_api.py` | İşe kişi ekleme, kişi değiştirme, blok taşıma ve bölme |
| `pages/booking_checks.py` | Yazmadan önce booking isteğini kontrol etme |
| `pages/dashboard.py` | Dashboard ve rakamları |
| `pages/search.py` | Arama, Ctrl+K, Kişi Bul ve sonuçtan atama |
| `pages/requests.py` | Talep açma, onaylama ve reddetme |
| `pages/history.py` | Booking değişiklik geçmişi |
| `pages/records.py` | Kişi ve engagement sayfaları, listeleri ve düzenlemesi |
| `pages/record_import.py` | Excel ile kişi ve engagement yükleme |
| `pages/spreadsheets.py` | Yüklenen dosyaları okuma ve Excel şablonlarını hazırlama |
| `pages/booking_import.py` | Excel'den booking yükleme: şablon, kontrol, plana veya senaryoya yazma |
| `pages/settings.py` | Ayarlar: hesaplar, üniteler, unvanlar, tatiller, çalışma saatleri |
| `pages/activity_page.py` | İşlem kaydının admin sayfası |
| `pages/columns.py` | Plan tablolarına eklenebilen sütunlar ve değerleri; yeni alan buraya eklenir |
| `pages/guide.py` | Yeni workspace'in başlangıç adımları |
| `pages/icons.py` | Workspace'in gündüz ve gece ikonu: yükleme, yeniden çizme, gösterme |
| `pages/layout.py` | Bütün şablonların kullandığı ortak bilgiler |
| `pages/shared.py` | Sayfaların ortak küçük fonksiyonları |

## `templates/`: sayfalar

Adı `_` ile başlayanlar tek başına açılmaz, başka sayfaların içine yerleşen parçalardır.

### Tam sayfalar

| Dosya | Hangi sayfa |
|---|---|
| `base.html` | Bütün sayfaların ortak çerçevesi: yan menü, üst çubuk, mesajlar |
| `login.html` | Giriş |
| `register.html` | Yeni hesap |
| `dashboard.html` | Dashboard |
| `merge.html` | Engagement Planı |
| `category_view.html` | Tek ünitenin planı |
| `availability.html` | Ekip Planı (Hourly, Hourly Detail, Jobly, Utilization) |
| `search.html` | Arama ve Kişi Bul |
| `person_detail.html` | Kişi sayfası |
| `engagement_detail.html` | Engagement sayfası |
| `requests.html` | Talep Oluştur |
| `demands.html` | Gelen Talepler |
| `history.html` | Değişiklik geçmişi |
| `warnings.html` | Uyarılar |
| `supply.html` | Arz ve Talep |
| `scenarios.html` | Senaryo listesi |
| `scenario.html` | Bir senaryonun farkları ve plana uygulama |
| `manage_people.html` | Kişi yönetimi |
| `manage_engagements.html` | Engagement yönetimi |
| `bulk_import_errors.html` | Toplu yükleme hataları |
| `admin_settings.html` | Ayarlar |

### Parçalar

| Dosya | Nerede, ne için |
|---|---|
| `_assign_button.html` | Engagement'a kişi ekleme düğmesi |
| `_booking_import.html` | Ayarlar: Excel'den booking yükleme |
| `_booking_start.html` | "Booking başlat" penceresi |
| `_booking_type_switches.html` | Final, Ghost ve Stok görünürlük anahtarları |
| `_bulk_import.html` | Kişi ve engagement yükleme formu |
| `_capacity_key.html` | Hücre renklerinin açıklaması |
| `_engagement_filters.html` | Engagement tablosu filtreleri |
| `_engagement_plan_settings.html` | Engagement Planı'nın görünüm ayarları |
| `_features.html` | Ayarlar: isteğe bağlı özellikler ve yetkinlikler |
| `_find_people.html` | Kişi Bul formu ve sonuçları |
| `_grid_daily_toolbar.html` | Standart saatle gün doldurma çubuğu |
| `_grid_scale_control.html` | Yıllık, Aylık, Haftalık, Günlük, Free seçimi |
| `_holidays.html` | Ayarlar: resmi tatiller ve kapasite kuralları |
| `_month_tiles.html` | On iki aylık saat kutuları |
| `_monthly_work_hours.html` | Ayarlar: aylık çalışma saatleri |
| `_own_work_note.html` | Görünecek işi olmayan kullanıcıya açıklama |
| `_page_info.html` | Üstteki "i" düğmesi: sayfa bilgisi ve kısayollar |
| `_palette_settings.html` | Tema ve gece modu seçimi |
| `_personal_settings.html` | Kişisel ayarlar ve şifre değiştirme |
| `_profile_edit.html` | Kişi ve engagement düzenleme penceresi |
| `_replace_person.html` | Kişi değiştirme penceresi |
| `_request_state.html` | Talebin durum etiketi |
| `_status_cell.html` | Status sütununun hücresi |
| `_status_tools.html` | Status sütununun menüsü |
| `_team_booking_menu.html` | Ekip Planı'nda booking düzenleme menüsü |

### `templates/hub/`

| Dosya | Ne için |
|---|---|
| `hub/home.html` | Gruplarım |
| `hub/group.html` | Grup kurulumu |
| `hub/table.html` | Görev Tablosu, Görevlerim ve Ekip Tablosu |
| `hub/dashboard.html` | Grup dashboard'u |
| `hub/history.html` | Görev geçmişi |
| `hub/report.html` | Budget / actual raporu |
| `hub/_nav.html` | Yan menünün Hub bölümü |
| `hub/_task_nav.html` | Görevli grubun menüsü |
| `hub/_group_nav.html` | Planlamaya benzer grubun menüsü |
| `hub/_month_hours.html` | Grubun aylık çalışma saatleri |

## `static/`: tarayıcı tarafı

`static/css/style.css` uygulamanın bütün görünümü ve temalarıdır.

### `static/js/`: her sayfada

| Dosya | Ne işe yarar |
|---|---|
| `main.js` | Ortak temel: sunucuyla konuşma, mesajlar, saat yazma, gün açma ve günlük saatlerin kendiliğinden kaydı |
| `ui.js` | Sayfa geçişi, onay penceresi, Ctrl+K araması, şifre formu |
| `planner_actions.js` | Geri alma mesajı ve toplu işlemler |
| `plan_preferences.js` | Açılır pencereler, filtreleri ve kişisel tercihleri hatırlama |
| `multi_filter.js` | Çoklu seçimli filtreler |
| `grid_scale.js` | Yıllık, Aylık, Haftalık, Günlük geçişi |
| `free_scale.js` | Free ölçeği: yıl, ay ve haftaları tek tek açma |
| `grid_copy.js` | Tabloda saat kopyalama ve yapıştırma |
| `page_layout.js` | Tablo yüksekliği ve sütun genişlikleri |
| `page_skeleton.js` | Sayfa yüklenirken görünen gri iskelet |
| `page_info.js` | Sayfa bilgisi penceresi |
| `interface_scale.js` | Arayüz ölçeği |
| `theme_brand.js` | Tema, gece modu ve logo |
| `palette_settings.js` | Tema seçme kartları |
| `plan_export.js` | Excel'e aktarma ve hazırlanma göstergesi (plan sayfaları) |

### `static/js/`: belirli sayfalarda

| Dosya | Ne işe yarar |
|---|---|
| `availability.js` | Ekip Planı: booking detayı, filtreler ve Jobly görünümü |
| `team_bookings.js` | Ekip Planı: Hourly Detail, taşıma, bölme ve birleştirme |
| `engagement_plan.js` | Engagement Planı: filtreler ve kişilerin açılıp kapanması |
| `row_status.js` | Status sütunu |
| `replace_person.js` | Kişi değiştirme ve önizlemesi |
| `requests.js` | Talep formu ve onay paneli |
| `staffing.js` | Kişi Bul sonucundan atama |
| `person_picker.js` | Aranabilir kişi alanı |
| `dashboard.js` | Dashboard sayı ve grafik hareketleri |
| `scenarios.js` | Senaryo oluşturma, silme ve uygulama |
| `warnings.js` | Uyarılar: çözüm önerme ve taşıma |
| `features.js` | Ayarlar: özellikler ve yetkinlikler |
| `booking_import.js` | Ayarlar: Excel'den booking yükleme |
| `holidays.js` | Ayarlar: resmi tatiller |
| `monthly_work.js` | Ayarlar: aylık çalışma saatleri |
| `settings_page.js` | Ayarlar: ay kartları, kaydetme ve sayfanın bulunduğun yerde kalması |
| `sort_list.js` | Listeleri sürükleyerek sıralama |
| `icon_list.js` | Ünite ve subhub ikonları |
| `plan_columns.js` | Plan tablolarında sütun ekleme, kaldırma ve başlığa göre sıralama |
| `workspace_icon.js` | Ayarlar'da workspace ikonunu yükleme ve kaldırma |
| `hub.js` | Hub grubu oluşturma ve kurulumu |
| `hub_table.js` | Hub tabloları: Görev Tablosu, Görevlerim, Ekip Tablosu |

### Görseller ve hazır paketler

| Dosya | Ne işe yarar |
|---|---|
| `static/img/app-icon-light.svg`, `app-icon-dark.svg` | Uygulamanın varsayılan ikonu; workspace kendi ikonunu yükleyebilir |
| `static/img/stock-box.svg` | Stok booking'lerinin kutu simgesi |
| `static/vendor/README.md` | Hazır paketlerin kaynağı ve lisansları |
| `static/vendor/inter/` | Inter yazı tipi: `inter.css`, `inter-latin.woff2`, `inter-latin-ext.woff2` (Türkçe harfler) |
| `static/vendor/fontawesome/` | İkonlar: `fontawesome.min.css`, `solid.min.css`, `fa-solid-900.woff2` |

Bu paketler projeyle birlikte gelir; uygulama internete bağlanmadan çalışır.

## `tests/`: otomatik testler

Testler gerçek veritabanına dokunmaz. Çalıştırma README'de anlatılır.

| Dosya | Neyi dener |
|---|---|
| `test_actions.py` | Toplu işlemler, silme, sıralama ve rollerin ünite sınırları |
| `test_advice.py` | Yetkinlik, kişi önerisi, uyarılar, dengeleme, senaryo, taslak, arz ve talep, rapor |
| `test_attacks.py` | Saldırı denemeleri: bozuk veri, başka çalışma alanı, rol aşma, kopyalanmış çerez |
| `test_booking_import.py` | Excel'den booking yükleme |
| `test_capacity.py` | Tatil, izin ve kişisel kapasite |
| `test_hub.py` | Gruplar, üyelik ve grup kurulumu |
| `test_hub_tasks.py` | Görevler, saatler ve notlar |
| `test_hub_team.py` | Ekip Tablosu ve görev geçmişi |
| `test_records.py` | Kişi ve engagement alanları, Excel ve CSV yükleme, eski veritabanını güncelleme |
| `test_release.py` | Plan sayfaları, ölçekler, kopyalama, taşıma, bölme ve geri alma |
| `test_requests.py` | Talep açma, onay, red ve roller |
| `test_workspace.py` | Yeni workspace açma, sınırları ve menüdeki ad |
| `test_activity.py` | İşlem kaydı: ne yazılır, kim görür |
| `test_owner.py` | Workspace listeleme ve silme komutları, başlangıç adımları |
| `test_icons.py` | Workspace ikonu: yetki, ayrı alanlar ve zararlı dosyalar |
| `test_notice.py` | Test sunucusu uyarısı ve onay kaydı |
| `test_security.py` | Yetkisiz erişim, şifreler, oturum anahtarı, yedek ve sürüm işaretleri |
| `test_space.py` | Planlamaya benzer grupların verisinin ayrı kalması |
| `test_staffing.py` | Uygun kişi sıralaması, aynı anda değişiklik ve booking geçmişi |
| `ui_test.py` | Gerçek tarayıcıda tıklayarak deneme |

## `tools/`, `sample/` ve `.idea/`

| Dosya | Ne işe yarar |
|---|---|
| `tools/seed_load_data.py` | Hız denemesi için 1000 hayalî kişi ekler. **Gerçek veritabanında çalıştırma** |
| `sample/resource_planner.db` | Tamamı hayalî verili örnek veritabanı. Şifresi herkese açık (`admin` / `admin`) |
| `.idea/` | PyCharm ayarları: `.gitignore`, `ResourcePlanner.iml`, `misc.xml`, `modules.xml`, `profiles_settings.xml`. Uygulama kullanmaz |

## Yalnızca bu bilgisayarda olanlar

Bunlar GitHub'a gitmez. **`instance/` içindekileri kimseyle paylaşma:** gerçek plan, hesaplar ve oturum anahtarı oradadır.

| Dosya | Ne işe yarar |
|---|---|
| `instance/resource_planner.db` | Uygulamanın kullandığı gerçek veritabanı |
| `instance/secret_key` | Oturumları imzalayan anahtar. Silinirse herkes yeniden giriş yapar |
| `instance/yedekler/` | Günlük otomatik yedekler |
| `instance/resource_planner.backup-*.db` | Geliştirme sırasında büyük değişikliklerden önce alınmış elle yedekler. Kendiliğinden silinmez |

## Temizlik adayları

Kullanılmıyor görünenler. Silmeden önce testler çalıştırılmalı.

| Dosya | Neden |
|---|---|
| `sqlite3.dll` | Kodda kullanan yok; Python kendi SQLite'ıyla gelir |
| `.idea/` | Kişisel editör ayarı |
