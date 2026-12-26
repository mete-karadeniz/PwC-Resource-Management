# Resource Planner — Haftalık booking ve ekip müsaitliği

## Yerel demo

1. Python 3.11+ ile sanal ortam oluştur ve etkinleştir (`python -m venv .venv`).
2. `python -m pip install -r requirements.txt`
3. `python app.py` ile başlat; tarayıcıda `http://127.0.0.1:5000` adresini aç.
4. Yeni veritabanında yerel demo hesabı `admin` / `admin`. Bu başlangıç yalnızca yerel, sentetik verili demo içindir.
5. İsteğe bağlı örnek veri (1008 kişi, 103 engagement, yaklaşık 47 bin booking; tamamı hayalî): uygulama kapalıyken `sample/resource_planner.db` dosyasını `instance/` klasörüne kopyala, giriş `admin` / `admin`. `instance/` içindeki mevcut veritabanının üzerine yazar, önce onu yedekle. PowerShell:

   ```powershell
   New-Item -ItemType Directory -Force instance; Copy-Item sample\resource_planner.db instance\resource_planner.db
   ```

ZIP, eski SQLite verisini ve Windows sanal ortamını içermez. Mevcut veriyi korumak için uygulamayı durdur, eski `instance/resource_planner.db` dosyasını yedekle ve yeni uygulamanın `instance` dizinine kopyala. `python app.py` ilk açılışta yalnızca yeni günlük dağılım tablosunu ekler; haftalık kayıtlar korunur. Tarayıcıda daha önce saklanan günlük dağılımlar içe aktarılmaz; Müsaitlik ekranından tekrar girilmelidir. Eski haftalık saatler kendiliğinden günlere yayılmaz.

## Kullanım

- Ana Sayfa veya ünite ekranı → engagement satırındaki **Kişi ekle**. Listede sistemdeki aktif kişiler bulunur; yeni profil hâlâ **Kişiler** ekranından açılır. Satıra eklemek saat atamaz.
- Haftalık hücreye tıkla veya aynı satırda birden fazla haftayı seç. Düzenleme penceresi diğer engagement’ları ve yeni saat yazıldığında kalacak kapasiteyi gösterir. Renkler kişinin toplam haftalık yüküne göre otomatik: <%85 yeşil, %85–100 sarı, >%100 kırmızı. Aşım uyarıdır. 0 saat kapasitede pozitif booking kırmızı olur.
- **Müsaitlik** → tüm planlama haftalarını aynı tabloda gör → ilgili booking hücresinden detayı aç ve haftalık saatleri Pzt–Cum günlerine paylaştır. Kalan saatler haftalık toplamda görünür. Hafta başlığından Pzt–Cum sütunlarını açabilir veya **Tüm günleri göster** seçeneğini kullanabilirsin. Günlük dağılım haftalık toplamı aşamaz; haftalık toplamı düşürmek için önce gerekirse günlük dağılımı azalt.
- **Ayarlar → Mevsimsel haftalık kapasite**: varsayılan Ocak–Nisan 45 saat, Mayıs–Aralık 40 saat. Ay sınırında her iş günü kendi ayının limitinin beşte birini alır. Kişinin saati farklıysa kişi sayfasında **Düzenle → Kişisel haftalık kapasite** bölümüne ay ay yazılır; boş bırakılan aylarda sistemin saati geçerlidir. Her yıl tekrarlanır.
- **Ayarlar → Tatiller, izinler ve özel çalışma saatleri**: Yılın resmi tatilleri (**tatillerini getir** hazır listeyi doldurur) ve tatil/izin kesintilerini açıp kapatan iki anahtar. Tatil, izin ve kişisel saat plandaki ve Hub’daki bütün renkleri, boş saatleri ve uyarıları etkiler. Aylık çalışılabilir saatler tatiller düşülmüş kabul edilir; Utilization’da yalnızca izin ve kişisel saat hesaba girer.
- İzinler ekrandan girilmez, Workday’den gelir. Bağlantı `capacity.py` içindeki `replace_leave()` işlevini çağırabilir ya da dosyayla `flask --app app import-leave izin.csv` çalıştırılabilir. Sütunlar `Person;Start;End;Hours`: kişi Guid veya mail, tarihler `2027-01-31` biçiminde, tam gün için `Hours` boş. Her aktarım kayıtlı bütün izinlerin yerine geçer; izin türü saklanmaz.
- Eski aylık Utilization ayrı rapordur ve eski aylık kapasite ayarlarını kullanır.

## Sınır

Bu paket kurumsal dağıtım paketi değildir. Team Builder, SSO, kurumsal yetkilendirme, tam güvenlik testi ve birden çok manager için sürüm çakışması kontrolü kapsamında değildir. Demo hesabı bulunan ortamı ağda yayımlama. Gerçek veri öncesinde kurum onayları ve güvenlik kontrolleri gerekir.

## Haftalık grid: açılır günler ve standart saat

Hafta başlığına tıklayınca Pzt–Cum açılır. Saatleri tek tek yazabilir veya **Standart saat** seçip (varsayılan 8 sa) günlere tıklayabilir/sürükleyebilirsiniz. **Günlük değişiklikleri kaydet** demeden sunucuya yazılmaz. Başlığı açıp kapatmak kayıtları değiştirmez. Dağıtılmış saat artarken önce mevcut dağıtılmamış haftalık saat kullanılır, yetmezse toplam artar; dağıtılmış saat azalırsa kalan dağıtılmamış saat korunarak haftalık toplam azalır. 0 girerek günü temizleyin. Bu değişiklikler Müsaitlik ekranıyla aynı veritabanı tablosunu kullanır.

Hafta açıldığında ilk sürümdeki Pzt–Cum başlıkları, animasyon ve günlük kutucuklar kullanılır. Standart mod kapalıyken bir kutuya tıklayarak saat giriş penceresini açın.

Engagement ekranlarında başlangıç/bitiş tarihi kullanılmaz. Mevcut tarih sütunları eski veritabanlarıyla uyumluluk için korunur; saat girişine kısıt koymaz. Müsaitlik, engagement tablosuyla aynı haftalık açılımı kullanır. Saat kaydederken tüm sayfa yenilenmez.

Günlük kutuya tıklayınca haftalık düzenleyici, hücrenin yanında günlük modda açılır. Diğer engagement’ların o günkü saatleri, kapasite ve yeni saatin etkisi görünür. **Kaydet** saati hemen veritabanına yazar; **Standart** ile sürükleyerek boyanan günler de fare bırakılınca kaydedilir. Yanlış kaydı sağ alttaki **Geri al** düzeltir.

**Kişi ekle:** Açılan seçim kutusu butonun yanındadır. İlk listede engagement ünitesinin aktif ve henüz eklenmemiş üyeleri çıkar. Başka üniteden biri gerekiyorsa **Diğer üniteleri de göster** seçeneğini kullan.

**Müsaitlik → Booking detayı** hücrenin yanında açılır. Her engagement satırındaki **Eşit böl**, o booking’in haftalık saatini Pzt–Cum alanlarına dağıtır. Küsuratı gerektiğinde ilk günlere 0,01 saat ekleyerek haftalık toplamı korur. Bu işlem yalnızca alanları doldurur; **Dağılımı kaydet** ile kalıcı olur.

Eşit bölme, tatil ve izin günlerini boş bırakır. **Sırayla böl**, Pazartesiden başlayarak her günü, kişinin o haftaki diğer işlerinden kalan kapasite kadar doldurur (18 saatlik işten sonra 12 saat dağıtılırsa 0-0-9-3-0). Sığmıyorsa dağıtmaz ve overbooking uyarısı verir. Günlük kapasite ayarlardaki haftalık ay limitinin beşte biridir; iki aya yayılan haftalarda her gün kendi ayını kullanır. Sığmıyorsa Eşit böl ya da elle dağıtma seçilebilir.

## Hesap ve kişi bağlantısı

Ayarlar → Kullanıcılar bölümünde admin her hesabı bir kişi kaydına bağlar; bir kişiye en fazla bir hesap bağlanır. Hesabın maili bir kişiyle aynıysa sistem eşleşmeyi önerir ama kendiliğinden bağlamaz, çünkü kayıt sırasında yazılan mail doğrulanmaz.

## Roller neyi görür

Resourcer, kişi kaydındaki ünitelerin işlerini görür, düzenler ve taleplerini yönetir. Planner; Engagement Planı, ünite ekranları, arama, talep formu ve Excel çıktısında yalnızca Leader veya Manager (1 ya da 2) olduğu işleri görür. User aynı ekranlarda yalnızca adına booking olan işleri, o işlerdeki herkesle birlikte görür. Diğer işler kişilerin doluluğuna sayılır ama adı, müşterisi ve notu yerine “Başka iş” yazar. Sol menüde ve planda yalnızca kişinin kendi üniteleri (Planner ve User’da işlerinin üniteleri de) çıkar. Ekip Planı’nda bütün kişiler ve dolulukları görünmeye devam eder. Hesabı bir kişiye bağlı olmayan Resourcer, Planner ve User hiçbir iş görmez. Yalnızca Admin her şeyi görür.

## Hub (gruplar)

Sol menünün üstündeki **Plan | Hub** düğmesiyle iki taraf arasında geçilir; en son açık olan taraf girişte yeniden açılır. Kişisel ayarlardaki **Filtrelerimi hatırla** açıksa plan ve Hub tabloları bırakılan filtrelerle açılır (tarayıcıda saklanır; booking tipi filtresi dahil değildir). Hesabı bir kişiye bağlı olan herkes grup kurabilir ve o grubun yöneticisi olur. Yönetici; çalışma şeklini (Görevli veya Planlamaya benzer), tablo görünümünü, isteğe bağlı subhub’ları, durumları (ad, renk, sıra, Bitti/İptal), üyeleri, diğer yöneticileri, isteğe bağlı alanları (Actual time, Reviewer, Öncelik, Etiketler), etiketleri ve engagement listesini ayarlar; üyelere rol verir (Yönetici, Planner, Reviewer, Preparer; birden fazla olabilir) ve her engagement’a Planner rolündekilerden bir veya daha fazla planner atar. Görevlerin preparer ve reviewer’ı da bu rollerdekilerden seçilir, ikisi aynı kişi olamaz.

Bir grubu yalnızca üyeleri ve sistem adminleri görür. Hub plandaki kişi ve engagement kayıtlarına bağlanır, plandaki booking’leri değiştirmez. **Ekip Tablosu**, üyelerin bu haftadan itibaren dolu saatlerini Hub ve Plan için ayrı ayrı gösterir. **Geçmiş** sayfasında görevlerde kimin neyi ne zaman değiştirdiği görünür; tek bir görevin geçmişi görev penceresindedir. Görevli grupların tablosu üç görünümde açılır (kişi başına satır, bölünmüş hücre, açılır detay). Görevleri ve budget saatlerini planner’lar ile grup yöneticileri yazar, actual saati herkes kendi satırına girer. Kişi seçerken Hub ve plan yoğunluğu görünür. Her görevin tek budget’ı vardır; preparer ve reviewer’a yazılan saatler ondan düşer ve aşılınca hücre kırmızı olur. Tablo, ana planın ızgarasını kullanır (bütün haftalar, günlere açılan haftalar, Yıllık/Aylık/Haftalık/Günlük/Free, genişleyen sütunlar): her subhub ayrı bölüm ve sayfadır, saat kutuları kişinin Hub’daki yüküne göre renklenir. Göreve gruptaki herkes not yazabilir; notu yazan ve grup yöneticileri siler. **Görevlerim** aynı ızgarada yalnızca kişinin görevlerini, rolü başına Budget ve Actual satırıyla gösterir; Geciken ve Bu hafta süzgeçleri vardır. Haftaya yazılan saat günlere bölünmez, dağıtılmamış kısım işaretlenir. **Dashboard** budget kullanımını, geciken görevleri, haftalık yükü ve ekibin doluluğunu özetler (`hub_dashboard.py`). Kod `hub.py`, `hub_tasks.py` ve `templates/hub/` içindedir; görünürlük kuralları planla ortak `access.py` dosyasındadır.

**Planlamaya benzer** gruplar planın kendi sayfalarını grubun içinde açar: Dashboard, Engagement Planı (Engagement’ın yanında Status sütunuyla), Ekip Planı, Kişi Bul, Talep Oluştur, subhub sayfaları (subhub yoksa plandaki üniteler) ve yöneticiler için Gelen Talepler, Geçmiş, Kurulum. Adresleri `/g/<grup>/…` ile başlar. Booking’ler, talepler ve geçmiş gruba aittir; planla birbirini etkilemez ve grup içindeki doluluk yalnızca grubun saatlerini sayar. Grupta hesabın plandaki rolü geçmez: grup yöneticisi düzenler ve onaylar, bir işin planner’ı talep açar, diğer üyeler saatleri olan işleri görür. Çalışma şekli grup kurulurken seçilir ve değiştirilemez. Kurulum’da gruba özel aylık çalışma saatleri de girilebilir (Utilization için); boş ay ana plandaki saati kullanır. Status listesi Kurulum’da grup için bir kez yazılır; her engagement’a bir status verilir ve bunu o işteki kişiler, planner’ları ve yöneticiler seçer. Ayrımı `space.py` sağlar (`space_id`: 0 plan, diğerleri grup); gruba özel sayfalar `space_pages.py` içindedir.

## Booking silme ve günlere dağıtma

Haftalık hücreyi (veya aynı satırda birden fazla haftayı) seçince açılan pencerede **Eşit dağıt**, **Sırayla dağıt** ve **Booking’i sil** bulunur. Jobly’de sağ tık menüsünde aynı işlemler tüm blok veya yalnızca tıklanan hafta için yapılır. Silmek günlük dağılımı ve notu da kaldırır, kişi engagement satırında kalır. Sırayla dağıtmada günlük kapasiteye sığmayan haftalar atlanır ve bildirilir. Her işlem tek adımda geri alınır.

## CSV toplu yükleme (admin)

Kişiler veya Engagement’lar ekranındaki Toplu yükle bölümünden şablonu indirin. Excel’de doldurup CSV UTF-8 olarak kaydedin; `;` ve `,` ayıraçları kabul edilir. En fazla 4 MB ve 10.000 satır. Sütun sırası serbesttir, kullanılmayan sütunlar silinebilir.

- Kişiler: `Name;Mail;Guid;Title;Title Short;Title 2;City;Unit`. `Title` ve `Unit` Ayarlar’da aktif olmalı. Kullanıcı hesabı oluşturulmaz.
- Engagement’lar: `Engagement Name;Client Name;Engagement Leader;Engagement Leader 2;Engagement Manager;Engagement Manager 2;iPower Code;Unit;Status`. Leader ve Manager’lar mail, Guid veya ad ile kişi listesinden bulunur; önce kişileri yükleyin. Boş `Status`, yeni işte Active olur.
- Birden fazla unit `FS | TR` biçiminde yazılır. İş her unit’te tam saatiyle görünür, şirket toplamında bir kez sayılır.
- Kayıt varsa güncellenir, yoksa eklenir. Kişi önce Guid, sonra Mail, yoksa ad + title ile; engagement önce iPower Code, yoksa ad + müşteri ile bulunur. Boş hücre kayıtlı bilgiyi silmez.
- Tek satırda bile hata varsa dosyanın tamamı reddedilir.
- “Ünite” kelimesi Ayarlar → Genel Ayarlar’dan değiştirilebilir.

## Planlama ekranları

- **Engagement Planı** ve ünite ekranlarında **Booking başlat**, mevcut bir işi bulup aynı satıra götürür. Boş işe kişi seçiciyi açar; ikinci iş veya saat oluşturmaz. **Yalnızca kişi atanmış işler** açıksa seçilen boş iş geçici olarak gösterilir. Kişi ekle listesinde birden çok kişiyi işaretleyebilirsiniz; filtre değişse de seçimler korunur.
- Kişi seçici ve engagement booking satırları, Ayarlar’daki aktif unvan sırası ve ardından aynı unvandaki Türkçe ad sırasını kullanır. Ayarlarda bulunmayan unvanlar sona gelir.
- **Ekip Planı**, tüm haftaları korur. İsim, ünite ve unvan tüm satırlara; aşım ve dağıtılmamış saat filtreleri seçili haftaya uygulanır. İki durum filtresi açıksa ikisi de eşleşmelidir. **Bu haftaya git** yalnızca aralıkta mevcutsa kaydırır. Eski Utilization menüden kaldırıldı; URL ve veri korunur.

## Son planlama güncellemesi

- Engagement Planı varsayılan olarak atanmamış işleri gizler. Booking başlat araması bunları bulur. Ekip Planı durum filtreleri seçilen tarihlerle kesişen Pzt–Cum haftalarına bakar; tüm sütunlar görünür. İki durum filtresi açıksa koşullar seçili aralıkta farklı haftalarda karşılanabilir.
- Kişi detayındaki booking'ler salt okunur. Admin, kişi ve engagement bilgilerini detay sayfasındaki Düzenle ile değiştirebilir.
- Haftayı kopyala menüsü yerine: Ctrl (Mac: Cmd) + sol tıkla kaynak hücreyi seç. Aynı kişi ve engagement satırında Ctrl + sağ tıkla veya sağ tuşla sürükleyip bırakarak yapıştır. Haftalık saat ve günlük dağılım taşınır; dolu hedefler atlanır. Esc veya sayfadan ayrılma kaynak vurgusunu temizler.
- Son saat kaydı/kopyalama için geri alma 60 saniye geçerlidir ve etkilenen satırlara yapılan sonraki booking değişikliklerinde iptal olur.
- Mevcut SQLite veritabanını önce yedekleyin. `python app.py` ilk çalıştırmada `booking_undo` tablosunu ekler. WSGI ile çalıştırıyorsanız yayına almadan önce uygulama context'inde `db.create_all()` çalıştırın.

## Temaya göre PwC logosu

Sol menüde RP Tool yanındaki logo ve sekme ikonu, uygulamanın temasını takip eder. Gündüz için `static/img/pwc_logo_light.png`, gece için `static/img/pwc_logo_night.png` kullanılır. PNG dosyaları pakette yoksa bu adlarla proje içindeki `static/img` klasörüne kopyalayın. Görsel bulunmazsa v15’teki geçici işaret gösterilir. PNG özgün görüntüyü korumak için doğrudan kullanılır.

## Plan görünümü güncellemesi

Ekip Planı, Hourly ile açılır; Jobly tek kişi satırı kullanır. Çakışan işler aynı haftalık kutuda metin olarak yan yana görünür. Tek başına devam eden haftalar aynı iş bloğu olarak birleşir; tüm kesintisiz serinin toplamı çakışma olan haftaları da içerir. Fare veya klavyeyle haftalık saat ve blok toplamı okunabilir. Tek hafta açılımı durur; toplu gün açma kaldırılmıştır. Detay sayfasında dönemi ve referans tarihi seçip Uygula’ya basın. Kişi planı ve günlük/haftalık özetler salt okunurdur. Paket v16 rollback tabanlıdır.

## v19 — Plan zaman ölçeği

Ekip Planı, Engagement Planı, üniteler ve iki detay ekranında aynı zaman ölçeği: Haftalık, Aylık, Yıllık, Günlük. Tarih veya Uygula adımı yok; tüm workspace planlama aralığı kullanılır. Haftalık klasik grid’dir; Günlük aynı grid’in tüm haftalarını açık başlatır ve düzenleme yetkilerini korur. Aylık/Yıllık aynı kişi/engagement satırlarında özet sunar: Aylık ve Yıllık, haftaları pazartesi tarihine göre birleştirir; Günlük kayıtlı Pzt–Cum saatlerini gösterir; yetkili kullanıcılar mevcut kutulardan düzenleyebilir. Dağıtılmamış saatler günlere otomatik atanmaz. Ekip Planı’ndaki mevcut durum filtrelerinin tarihleri, zaman ölçeğinden bağımsızdır. Jobly haftalık ölçekte kullanılabilir.

Jobly’de hafta sütunları 116 px sabittir. Devam eden iş şeritlerinde ve boş haftalarda haftalık çizgiler kalır; sıkışan adlar kısaltılır ve haftada üçten fazla iş varsa kalanlar +N üzerinden okunabilir.

## v22

Jobly’de ay ve yıl başlığı eklenir; sabit hafta ölçüsü korunur. Aynı işin bitişik şerit parçaları arasındaki çizgi gizlenir; boş hafta ve diğer işler arasındaki çizgiler kalır. Günlük görünüm bütün haftaları açık düzenler, gerçek saat kutucuklarını kaydırma alanına yaklaştıkça oluşturur. Zaman ölçeği değiştirilirken küçük bir bekleme göstergesi görünür.

## v23

Günlük grid, görünür haftalar ve satırların çevresindeki saat kutularını üretir; ekran dışında kalanları DOM’dan çıkarır. Saat verileri ve taslaklar kutulardan bağımsız tutulur. Plan başlıklarında bu hafta (ay/yıl özetlerinde onu kapsayan dönem) vurgulanır. Jobly ardışık şeritleri sütun sınırındaki boşluğu kapatır.

## Booking tipi ve notu (v24)

Saat penceresinde Final, Ghost, Stok seçilebilir; son elle seçilen tip sekme oturumunda yeni booking’ler için hatırlanır. Var olan booking kendi tipiyle açılır. Not isteğe bağlıdır, en fazla 200 karakterdir ve aynı kişi–engagement–haftadaki günler arasında ortaktır. İşlem geri alındığında tip/not da geri alınır; hafta yapıştırma kaynak tipini ve notunu taşır. Kapasite hesabı bu sürümde değişmez. Eski kayıtlar Final kalır. Mevcut veritabanını yedekleyip `python app.py` çalıştırın; başlangıç eksik booking_type sütununu ekler. WSGI dağıtımında başlangıçtan önce uygulama bağlamında `init_planner_schema()` çalıştırın.

## v25 — Plan ayarları ve hızlı filtreler

Açık/koyu temada PwC’den esinlenen örnek renkler kullanılır; resmî kurum paleti olarak doğrulanmamıştır. Plan Ayarları’nda kişi satırları gizlenerek engagement toplamları görülebilir. Günlük toplamlar yalnızca kaydedilmiş dağılımı içerir; `*` hücrede dağıtılmamış saat olduğunu belirtir. Sayfa başındaki `*` salt okunur modu belirtir. Ekip filtreleri pencereye taşındı; `+` ile en çok üç kontrol sabitlenebilir. Yerleşim saklanır, filtre değerleri saklanmaz.

## v26 — Tema seçenekleri

Ayarlar → Genel Ayarlar → Görünüm teması: sekiz paletin her biri Gündüz ve Gece modunda denenebilir. Momentum varsayılandır ve resmî marka kılavuzu iddiası taşımaz. Seçimler bu tarayıcıda saklanır; workspace geneline uygulanmaz.

## v27

- Ekip Planı → Utilization: aylık planlanan saatler Ghost dahil, pazartesi tarihine göre ve yalnızca görünen plan aralığındaki haftalardan hesaplanır. Ayarlar → Aylık çalışılabilir saatler, kişi başına aylık kapasiteyi yıl bazında tanımlar; boş ve sıfır farklıdır. Günlük dağıtım haftalık saat değişmedikçe yüzdeyi değiştirmez.
- Okyanus / Momentum karma teması ve Ekip Planı → Ayarlar → Jobly çakışma tercihi tarayıcıda saklanır.
- Engagement Planı: kişi yanındaki ⇄ veya kişi adına Ctrl/Cmd+sol tık ile kişi değiştir. Yalnız ilgili engagement’ın tüm haftaları devredilir. Önizleme aşımı gösterir; hedef kişi zaten atanmışsa hiçbir kayıt değişmez.

## v28 — Booking devri önizlemesi

Engagement Planı → Ayarlar → Değiştirme tuşunu göster varsayılan olarak kapalıdır ve bu tarayıcıda hatırlanır. Ctrl/Cmd + kişi adına tıklama, tuş görünmese de çalışır. Önizleme devir yapılacak haftaları iki kişi satırı halinde gösterir. Yeni kişinin hücresi mevcut yük → devir sonrası yüktür; saat detayında diğer engagement’lar görünür.

## v29 — Ekip Planı booking

Hourly Detail: haftalık modda engagement satırından düzenle veya + ile yeni iş seç. Günlük, aylık ve yıllık görünümler özettir. Jobly’de hücreye sağ tıkla (veya odakta Shift+F10): saat düzenle, taşı, genişlet/daralt, böl veya devret. Blok gövdesi yatay taşır, kenarlar aralığı değiştirir. Onaydan önce önizleme yapılır; dikey sürükleme yok. Ghost tercihi yalnızca Jobly’yi etkiler. SQLite dosyasını yedekle; normal uygulama başlangıcı blok sınırı sütununu ekler (WSGI için init_planner_schema).

## v30
Jobly bloklarını haftalar ve kişiler arasında doğrudan sürükle; kenarlardan boyutlandır. Yalnız yeni kapasite aşımı onay ister, dolu hedef reddedilir. Yeni haftalar bitişik kenar haftasının saatini alır; günlük dağılım uydurulmaz. Sağ tık → Böl, en yakın blok içi hafta sınırını kullanır. Hourly Detail aynı Hourly grid stilini kullanır.

## v31

Sola genişletme eski sınırı yeni başlangıca taşır. Jobly’de mevcut hafta ve fareyle işaretlenen hücre hafifçe vurgulanır; gri iş şeritleri yalnızca Ghost için kullanılır. Sağ tık menüsü engagement seçilmeden işlem başlatmaz.

Jobly: Sağ tık menüsünde Böl görünür. Doğrudan çok haftalı bir iş şeridine sağ tıklandığında Böl, açılır listede otomatik seçim yapmadan o şeridi hedefler. Kutunun boş alanına tıklandığında önce iş seçilir. Tek haftalık booking bölünemez.

## v33

Arama düğmesinin solundaki i düğmesi uygulama sayfasının kullanımını ve kısayollarını gösterir. Ayarlar → Genel Ayarlar → Format seçimimi hatırla açılırsa Ekip Planı’nın son formatı bu tarayıcıda saklanır; kapalıyken yeni girişte Hourly açılır. Zaman ölçeği ayrıdır; Jobly yalnız haftalık ölçekte açılır.

## v34

Bilgi ve arama ikonları yan yana ve aynı boyutta. Uygulamanın Ctrl/Cmd+C ve Ctrl/Cmd+V kısayolları kaldırıldı; Ctrl/Cmd + fare ile booking kopyalama ve Esc korundu. Jobly sağ tık menüsünde yalnızca Engagement seç listesi görünür.

## v35
Engagement Planı ve ünitelerde filtre penceresi ve üç hızlı filtre. Excel düğmesi Görünüm ve Booking verisi sayfaları oluşturur; notlar dışarıda kalır. Sol üst halka dağıtılmamış saat, sağ üst dolu nokta nottur.

Excel özelliği için güncel bağımlılıkları `python -m pip install -r requirements.txt` ile kurun. Günlük genişletilmiş görünümde günler Excel hücresinde Pzt–Cum sırasıyla yazılır; ayrı sayfada her gün bağımsız sütundur.

## v37

- Excel Görünüm: Engagement Planı ve ünitede iş ve müşteri ayrı sütunlardadır. Booking verisi iki adı da ayrı verir. İki sayfada da Wrap Text kapalıdır.
- Günlük kutuyu açıp Eşit böl veya Sırayla böl ile kaydedilmiş haftalık booking’i dağıtabilirsin; dağılım hemen kaydedilir. Haftaya sığmayan sıralı dağıtım mevcut saatlere dokunmaz.
- Dashboard genel planlama durumu, aktif ekibin bu haftaki yükü, ilgili Ekip Planı filtrelerine bağlantılar ve dört haftalık ünite karşılaştırmasını içerir.

## v38 — Kullanıcı rolleri

Admin, Ayarlar → Kullanıcılar bölümünde Admin, Resourcer, Planner veya User atayabilir. Roller planlanan kişi kartına değil oturum açan kullanıcı hesabına aittir. Bu sürüm izinleri değiştirmez: Resourcer ve Planner, User ile aynı görüntüleme erişimine sahiptir; booking yazma ve yönetim mevcut Admin kontrollerine bağlıdır. Onay, izin ve farklı yetkiler sonraki tasarım çalışmasına bırakılmıştır. Şema değişikliği yoktur; yeni katılımcılar User olarak başlar.

## v40

Günlük görünüm v38 davranışına döndü. Genel Ayarlar’daki %50–150 ölçek kaydırıcısı sadece seçili yüzdeyi gösterir; tik düğmesi değişikliği uygular ve bu tarayıcıya kaydeder. Sıfırla %100’e döner. v39 menü sırası ve rol taslağı korunur.

## v41 — Booking görünüm filtreleri

Engagement Planı, üniteler ve Ekip Planı: görünüm seçicilerinden sonra sağdaki Ayarlar penceresinde Final, Ghost ve Stok saatlerini bağımsız açıp kapatabilirsin. Filtre günlük/haftalık/aylık/yıllık görünümlerin, Jobly ve Utilization hesaplarının ve Excel çıktısının saatlerini belirler. Kapasite değişmez. Gizli booking’lerin yanlışlıkla düzenlenmemesi için filtreli ekran salt okunur; düzenlemek için üç tipi tekrar aç. Zaman ölçeği değişirken filtre URL’de korunur. Genel Ayarlar’da Sıfırla, ölçek uygulama tikinden önce gelir. Günlük kaydırma ve rol yetkileri değişmez.

## Görünüm düzenleme ve Jobly sınırları

Tip filtresiyle görünen kayıtlar düzenlenebilir; gizli kaydın üzerine yazma sunucuda engellenir. Kişi değişimi filtre açıkken de çalışır ve gizli tipler dahil bütün haftaları devreder. Kopyala / yapıştır da filtre açıkken çalışır; hedefte gizli booking varsa o hafta atlanır. Ekip Planı’nda Hourly Detail hücreleri de kopyalanabilir. Jobly’de Ctrl/Cmd+sol tık böler, Ctrl/Cmd+sağ tık bitişik aynı tipteki iş bloklarının sınırını kaldırır. Kişi, engagement ve unvan filtrelerinde çoklu seçim desteklenir.

Jobly → Birleştir (Ctrl/Cmd + sağ tık): seçilen haftadan sola ve sağa uzanan, aynı kişinin aynı engagement ve tipteki tüm bitişik parçalarını tek işlemde birleştirir. Kişinin aynı haftada başka işi olması birleştirmeyi engellemez; boşluklar ve tip değişiklikleri zinciri durdurur. Saat, not, dağılım ve diğer işler değişmez.
#   P w C - R e s o u r c e - M a n a g e m e n t  
 

## Uygun kişi, açık talepler ve geçmiş

- **Arama → Uygun kişi bul:** Unvan, ünite, başlangıç, süre (en fazla 26 hafta) ve haftalık saat seç. Önce her haftaya sığanlar, sonra ortalama boş saati çok olanlar listelenir. Ghost dahil bütün booking'ler dolu sayılır. Admin bir iş seçerse kişiyi listeden atayabilir; kapasite aşımı onay ister.
- **Roller:** User görüntüler. Planner talep açar. Resourcer talepleri sonuçlandırır ve booking'leri düzenler. Admin ayrıca kişi, engagement ve ayarları yönetir. Yetkiler sunucuda denetlenir.
- **Yetkinlikler:** Ayarlar → Yetkinlikler'de liste tutulur, kişi sayfasındaki Düzenle'den veya kişi CSV'sinin Skills sütunundan verilir. Kişi Bul, seçilen yetkinliklerin hepsine sahip olanları gösterir.
- **Akıllı kişi önerisi:** Kişi Bul'da bir iş seçilince önce her haftaya sığanlar, eşit sığanlar içinde de işi veya müşteriyi tanıyanlar, aynı ünitede olanlar ve dönemde az işi olanlar öne çıkar; nedenleri satırda yazar.
- **Uyarılar (Resourcer ve Admin):** Önümüzdeki 4, 8 veya 13 haftada aşırı dolu, boş kalan, üst üste haftalarca yoğun ve aynı hafta çok işe bölünen kişiler. Eşikler Ayarlar → Uyarı eşikleri'nde. **Çözüm öner**, fazla saati aynı unvandan yeri olan birine taşımayı önerir; **Taşı** plana yazar, Geri al ile dönülür.
- **Senaryolar (Resourcer ve Admin):** Planın kopyası `/s/<no>/` altında planın kendi sayfalarıyla açılır; içindeki hiçbir değişiklik gerçek planı etkilemez. **Değişiklikler** sayfası senaryoyu planla karşılaştırır ve yalnızca seçilen değişiklikleri plana uygular. Senaryo açıldıktan sonra planda da değişen hücreler çakışma olarak gösterilir ve işaretsiz gelir. Senaryoyu hazırlayan kişi ve adminler görür; kişi başına en fazla 10 senaryo.
- **Taslak plan:** Kişi bekleyen talepleri, en az adayı olandan başlayarak her haftaya sığan kişilere dağıtır ve sonucu bir senaryoya yazar. Bulunamayan yerleri nedeniyle gösterir. Uygulanınca talepler dolmuş sayılır.
- **Arz ve Talep:** Unvana ve aya göre boş saatten kapasite üstü saatler ve bekleyen talepler çıkınca kalan; eksi değer açık demektir.
- **Budget / Actual (Hub, grup yöneticileri):** Budget'ını aşan görevler, hep uzayan işler, engagement ve kişi toplamları.
- **Güncelleme:** Sayfa dosyalarının adresi içeriklerine göre değişir; yeni sürüm normal yenilemeyle gelir. Açık kalan sayfa, güncelleme olduğunu bir mesajla söyler.
- **Oturum:** İmza anahtarı ilk açılışta `instance/secret_key` dosyasına yazılır (veya `SECRET_KEY` ortam değişkeninden okunur), yeniden başlatmak kimseyi çıkarmaz. Bu dosyayı paylaşma; silersen herkes yeniden giriş yapar. Giriş 14 gün hatırlanır.
- **Yedek:** `python app.py` çalışırken her gün `instance/yedekler/gunluk-YYYY-AA-GG.db` alınır, en yeni 14 tanesi kalır; elle aldığın yedeklere dokunulmaz. Hemen almak için `flask --app app backup`. Geri dönmek için uygulamayı kapat ve yedeği `instance/resource_planner.db` üzerine kopyala. WSGI sunucusunda komutu günlük bir görev çalıştırmalıdır.
- **Güvenlik:** Başka sitelerden gelen yazma istekleri reddedilir. Aynı adresten bir hesaba 8 yanlış denemeden sonra 15 dakika beklenir (sayaç çalışan programın belleğindedir). Yeni şifreler en az 8 karakterdir; şifre Kişisel ayarlar'dan değişir ve hesabın diğer oturumları kapanır. Unutulan şifre: `flask --app app reset-password <kullanıcı adı>`. HTTPS arkasında `HTTPS=1` ver.
- **Testler:** `pip install -r requirements-dev.txt`. `tests/test_*.py` dosyaları `DATABASE_URL=sqlite://` ile çalışır. `python tests/ui_test.py`, kurulu Edge veya Chrome ile kendi küçük veritabanında ekrana tıklayarak dener.
- **Ek özellikler:** Yetkinlikler, erken uyarı, otomatik taslak plan ve budget / actual raporu Ayarlar → Ek özellikler'den kapatılabilir.
- **Talep Oluştur (Planner ve üstü):** Yeni kişi/saat, saat veya süre değişikliği, kişi değişikliği ve bırakma talebi. Talep planı değiştirmez, kapasiteye sayılmaz.
- **Gelen Talepler (Resourcer ve Admin):** Kişi, hafta ve saatler değiştirilerek onaylanabilir; red için neden gerekir. Onay geri alınırsa talep yeniden bekler. Günlük dağılım yeni haftalık saate sığmıyorsa o haftada temizlenir. Kişisi belli olmayan talep, atanan kişilerin o dönemdeki booking'inden dolar.
- **Geçmiş (Resourcer ve Admin):** Booking değişikliklerini kullanıcı, zaman ve eski/yeni değerle kalıcı olarak saklar. Bu sürümden önceki değişiklikler görünmez.
- **Dashboard:** Dönem ve ünite filtresi üstteki bütün rakam ve grafikleri birlikte değiştirir. Doluluk = planlanan saat / aktif kişilerin kapasitesi; Ghost ve Stok dahildir, Final payı ayrıca yazar. Grafik renkleri tema paletinden bağımsızdır.
- **Free ölçeği:** Yıl, ay ve hafta başlıkları tek tek açılıp kapanır. Haftalar pazartesi gününün ayına yazılır. Açık haftalar Haftalık'taki gibi düzenlenir; açık dönemler bu tarayıcıda hatırlanır.
- **Ctrl+K:** Kişi, engagement ve sayfa arar; Türkçe harf yazmak gerekmez.
- Kişi ekleme, geri alma ve talep kararları sayfayı yenilemeden işlenir. Günlük, Aylık ve Yıllık ölçekte ya da günleri açık haftada sayfa yenilenir.
- Yazı tipi ve ikonlar `static/vendor` içindedir, uygulama internet erişimi istemez.
- Haftalık saat ve günlere dağıtma, ekranda görülen değer bu arada değiştiyse kaydedilmez; kimin değiştirdiği gösterilir.
- Tablolar pencere yüksekliğine uyar. Kişi, Engagement ve Title sütunları başlığın sağ kenarından sürüklenir; genişlik bu tarayıcıda saklanır.
- İlk açılışta `staffing_demands`, `demand_weeks`, `demand_assignments` ve `booking_audit` tabloları eklenir; mevcut kayıtlar değişmez. Testler: `DATABASE_URL=sqlite://` ile `tests/test_release.py`, `tests/test_staffing.py` ve `tests/test_requests.py`.
