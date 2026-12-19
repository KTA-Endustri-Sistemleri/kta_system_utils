# KTA Zebra Görsel Şablon Editörü — Tasarım Dokümanı

**Tarih:** 2026-12-19
**Uygulama:** `kta_system_utils` (`kta_zebra_utils` modülü)
**Durum:** Onay Bekliyor

---

## 1. Amaç ve Neden

Mevcut yapıda [KTA Zebra Templates](../../kta_system_utils/kta_zebra_utils/doctype/kta_zebra_templates/kta_zebra_templates.json) yalnızca şablon adı (`doctype_name`) ve ham ZPL kodu (`zebra_template`) tutuyor. Yeni bir etiket tasarlamak ya da mevcut bir etikette küçük bir yerleşim/alan değişikliği yapmak için:
- ZPL sözdizimi bilmek gerekiyor,
- Değişikliğin sonucunu görmek için harici araçlara kopyala-yapıştır yapmak veya fiziksel yazıcıya basmak gerekiyor,
- Etikete farklı ERPNext tablolarından (ör. `Work Order` + `BOM` + `Item`) yeni bir alan eklemek için yazılımcının Python tarafında yeni sorgu / API kodu yazıp dağıtması gerekiyor.

**Hedef:** Hiç ZPL bilmeyen bir kullanıcının sürükle-bırak ile Zebra etiket şablonu tasarlayabileceği, gerçek ERPNext kayıt verileriyle sonucu aynı anda canlı görebileceği, API endpoint yazmadan birden fazla ERPNext tablosunu/kaydını birleştirerek veri bağlayabileceği ve harici hiçbir servise bağımlı olmayan bir görsel etiket tasarım editörü oluşturmak.

---

## 2. Hedefler, Kapsam Dışı (Non-Goals) ve Anti-Hedefler

### Hedefler
- Sıfır ZPL bilgisiyle kullanılabilir, tam ekran sürükle-bırak etiket tasarım editörü.
- Tasarım sırasında gerçek bir ERPNext kaydının birleştirilmiş verileriyle **aynı anda (0 ms gecikmesiz) canlı önizleme**, ham ZPL görünümü ve seçili Zebra yazıcıya tek tıkla **Test Bas**.
- Kod / API endpoint yazmadan birden fazla ERPNext DocType'ını ve tablosunu birleştirebilen görsel veri bağlama modeli ve bunu tek noktadan çözen genel backend veri çözücü (`ZebraPrinterManager.resolve_template_data` / `render_template`).
- Tasarımı deterministik olarak Türkçe karakter destekli (`^CI28`) ham ZPL'e derleyip mevcut `zebra_template` alanına kaydetmek.
- Mevcut `KTA Zebra Templates` kayıtları ve `erpnextkta` içindeki `ZebraPrinterManager.format_data()` çağrılarıyla **%100 geriye dönük uyumluluk**.
- **Sıfır harici servis bağımlılığı** (Labelary API, harici CDN vb. kullanılmaz; çalışma zamanında hiçbir veri dış ağa çıkmaz).

### Kapsam Dışı (Non-Goals)
- **Diğer ERPNext DocType formlarına/listelerine otomatik "Zebra Etiket Bas" butonu eklemek:** Bu proje **yalnızca bir etiket tasarım editörüdür**; günlük iş akışındaki baskı tetikleyicileri kapsam dışıdır.
- **Mevcut el yazması ham ZPL şablonlarını otomatik parse edip görsel kutulara dönüştürmek:** Var olan ham ZPL şablonları (`Depo Giriş Etiketi`, `İş Emri Etiketi`) `Raw ZPL` modunda bozulmadan çalışmaya devam eder.
- Mevcut TCP soket / `~HS` durum sorgusu / batch baskı motoru (`ZebraPrinter`) veya `KTA Print Queue` sayfasını değiştirmek.

### Anti-Hedefler (Teknik olarak çalışsa bile başarısızlık sayılacaklar)
- Mevcut `erpnextkta` etiket basım akışlarını (`ZebraPrinterManager.format_data(template_name, data)`) bozmak veya mevcut `KTA Zebra Templates` kayıtlarını migration sırasında değiştirmek/silmek.
- Etiket verisinin veya ZPL çıktısının önizleme için herhangi bir 3. parti bulut servisine gönderilmesi.
- Veri birleştirme mekanizmasında serbest `eval()` veya ham SQL çalıştırarak yetki/güvenlik açığı oluşturmak (tüm sorgular Frappe ORM üzerinden, salt-okunur ve `read` izni kontrol edilerek çalışmalıdır).
- `kta_system_utils` içine `erpnextkta`'ya bağımlılık sokmak (`kta_system_utils` yalnızca `frappe` ve `erpnext`'e bağımlı kalır).

---

## 3. Kısıtlar

- **Platform:** Frappe v15 + ERPNext (`required_apps = ["frappe", "erpnext"]`).
- **Mevcut KTA İstemci Deseni:** `erpnextkta`'daki Vue 3 Desk sayfalarıyla aynı desen kullanılır (`frappe.require("zebra-designer.bundle.js")` + `setup_zebra_designer_vue($parent)` + Frappe yerleşik `esbuild` / `bench build --app kta_system_utils`).
- **Yetkilendirme:** Tasarım editörü ve tüm designer API'leri mevcut `KTA Zebra Templates` izinleriyle uyumlu olarak yalnızca `System Manager` rolüne açıktır. Önizleme ve veri çözümleme sorguları ilgili DocType'larda `frappe.has_permission(doctype, "read")` kontrolü yapar.
- **Ölçü ve DPI:** Tüm tuval koordinatları ve öğe boyutları **milimetre (`mm`)** cinsinden saklanır; ZPL derlemesi sırasında seçili DPI'a (`203` veya `300`) göre `round(mm * dpi / 25.4)` formülüyle dot'a çevrilir. Böylece DPI değiştirildiğinde tasarım kaymaz.
- **Türkçe Karakterler:** Üretilen tüm ZPL çıktıları `^CI28` (UTF-8) başlığıyla başlar. Statik metinlerde `{` ve `}` Python `.format()` güvenliği için `{{` / `}}` olarak kaçırılır. Görsel şablonlardan (`render_template()`) üretilen dinamik değerler de ZPL komut enjeksiyonunu ve kırık etiketleri önlemek için temizlenir: metin (`^FD`) alanlarında `^FH\` ile hex kaçış (`\` → `\5C`, `^` → `\5E`, `~` → `\7E`), 1D/2D barkod alanlarında ise `\r`, `\n`, `^`, `~` kontrol karakterlerinin temizlenmesi uygulanır. Eski `Raw ZPL` şablonlarında çalışan `format_data()` akışındaki dinamik değerlere dokunulmaz (byte-for-byte uyumluluk).
- **Commit Standardı:** Conventional Commits (`commitlint.config.js`).

---

## 4. Değerlendirilen Yaklaşımlar ve Seçim

### Yaklaşım 1 — Tam Ekran Vue 3 Görsel Editör + Anlık İstemci Önizleme + Genel Veri Çözücü *(Seçilen)*
- **Özet:** `KTA Zebra Templates` formundan açılan tam ekran `kta_zebra_designer` Vue 3 Desk sayfası; yan yana Tasarım Tuvali + Canlı Önizleme Tuvali; yapısal `layout_json` + `data_sources_json` alanları; kaydederken `zebra_template` alanına deterministik ZPL derleme; tek genel çoklu-tablo veri çözücü.
- **Takaslar:** Frappe'nin yerleşik `esbuild` hattıyla `bench build` gerektirir ve tarayıcı önizlemesi Zebra dahili `^A0` fontunun ~%95 orantılı simülasyonudur (son milimetrik kontrol ekrandaki **Test Bas** ile yapılır). Karşılığında 0 ms gecikmesiz akıcı sürükle-bırak, harici servis olmadan tam offline çalışma ve temiz bakım sağlar.

### Yaklaşım 2 — Build Adımsız Saf Vanilla JS + SVG Editör *(Elendi)*
- **Özet:** `kta_print_queue.js` gibi derleme adımı olmadan jQuery/Vanilla JS + SVG ile editör yazmak.
- **Neden elendi:** Çoklu seçim, tutamaçla boyutlandırma, hizalama çizgileri, geri alma/ileri alma, canlı özellik paneli ve ikili tuval senkronizasyonunu saf DOM ile yönetmek kırılgan ve genişletmesi pahalı olur.

### Yaklaşım 3 — Vue 3 Editör + Sunucuda Lokal ZPL→PNG Render Motoru *(Şimdilik ertelendi)*
- **Özet:** Üretilen ham ZPL'i sunucuda Python + Pillow ile siyah-beyaz PNG'ye çeviren lokal bir ZPL yorumlayıcı yazmak.
- **Neden elendi:** Mevcut ham ZPL şablonlarının offline önizlemesini de sağlasa da, Frappe'de Python 1D barkod kütüphanesi hazır gelmediği için ekstra bağımlılık veya sıfırdan ZPL+barkod yorumlayıcı bakım yükü getirir ve her düzenlemede sunucu gecikmesi yaratır. İhtiyaç doğarsa ileride bu tasarımın üstüne ayrı bir özellik olarak eklenebilir.

**Seçim:** Kullanıcı **Yaklaşım 1**'i seçti.

---

## 5. Mimari ve Detaylı Tasarım

### 5.1 Veri Modeli (`KTA Zebra Templates` Genişletmeleri)

Mevcut `doctype_name` (autoname, unique) alanı **değiştirilmeden** korunur. Mevcut `zebra_template` alanı geriye dönük tam uyumlu olacak şekilde **`Text` → `Long Text`** tipine genişletilir *(tasarımcı kararı: MariaDB'de `Text` ~64 KB sınırına sahiptir; görsel şablonlara gömülen `^GFA` logoların sessizce kesilmemesi veya kayıt hatası vermemesi için kayıpsız genişletme yapılır)*. Aşağıdaki opsiyonel alanlar eklenir (mevcut tüm kayıtlar `editor_mode = "Raw ZPL"` varsayılanıyla sorunsuz kalır):

| Alan Adı | Tip | Varsayılan | Açıklama |
|---|---|---|---|
| `zebra_template` | Long Text *(genişletildi)* | — | Derlenmiş veya ham ZPL kodu (`Text` → `Long Text`). |
| `editor_mode` | Select (`Raw ZPL\nVisual`) | `Raw ZPL` | Şablonun düzenleme modu. Mevcut kayıtlar `Raw ZPL` kalır. |
| `primary_doctype` | Link (`DocType`) | — | Şablonun ana ERPNext DocType'ı (opsiyonel; boşsa manuel değişken modu). |
| `label_width_mm` | Float | `100` | Etiket genişliği (mm). |
| `label_height_mm` | Float | `50` | Etiket yüksekliği (mm). |
| `dpi` | Select (`203\n300`) | `203` | Yazıcı çözünürlüğü. |
| `print_darkness` | Int | — | Opsiyonel baskı koyuluğu (`0–30`, doluysa `^MD` üretir). |
| `print_speed` | Int | — | Opsiyonel baskı hızı (`2–12`, doluysa `^PR` üretir). |
| `layout_json` | Long Text (hidden/collapsible) | — | Görsel tuval öğeleri ve etiket düzeni JSON tanımı. |
| `data_sources_json` | Long Text (hidden/collapsible) | — | Çoklu-tablo birleştirmeleri, alt tablo ve hesaplanmış alanlar JSON tanımı. |

**Davranış Kuralları:**
- `KTAZebraTemplates.validate()`: `editor_mode == "Visual"` ve `layout_json` doluysa, `zpl_compiler.compile_layout_to_zpl(...)` çalıştırılıp `self.zebra_template` güncel ZPL ile senkronize edilir.
- `KTAZebraTemplates.on_update()`: Mevcut `frappe.cache().delete_value(f"kta_zebra_template_{self.name}")` davranışı korunur; ek olarak varsa veri kaynağı cache'i de temizlenir.
- **Form Aksiyonu (`kta_zebra_templates.js`):** Kaydedilmiş bir `KTA Zebra Templates` formunda **"Görsel Editörde Aç"** butonu gösterilir (`/app/kta-zebra-designer?template=<name>`). Kayıt `Raw ZPL` modundaysa ve `zebra_template` doluysa, görsel editöre ilk geçişte mevcut ham ZPL'in görsel kayıtta üzerine yazılacağı uyarısı ve **"Kopya Oluşturup Görsel Aç"** seçeneği sunulur.

---

### 5.2 Kodsuz Çoklu-Tablo Veri Bağlama ve Çözücü (`data_resolver.py`)

`data_sources_json` deklaratif yapısı:

```json
{
  "primary_doctype": "Work Order",
  "joins": [
    {
      "alias": "bom",
      "type": "link",
      "source_alias": "doc",
      "source_field": "bom_no",
      "target_doctype": "BOM"
    },
    {
      "alias": "item",
      "type": "link",
      "source_alias": "doc",
      "source_field": "production_item",
      "target_doctype": "Item"
    },
    {
      "alias": "barcode_row",
      "type": "lookup",
      "target_doctype": "Item Barcode",
      "filters": [
        { "field": "parent", "operator": "=", "value_source": "field", "value": "item.name" }
      ],
      "order_by": "idx asc",
      "limit": 1
    }
  ],
  "child_table": {
    "enabled": false,
    "source_alias": "doc",
    "fieldname": "items",
    "alias": "row"
  },
  "computed_fields": [
    {
      "alias": "full_title",
      "type": "template",
      "expression": "{item.item_code} - {item.item_name}"
    },
    {
      "alias": "qty_tr",
      "type": "format_qty",
      "source_field": "doc.qty"
    }
  ]
}
```

**Desteklenen Veri Kaynağı Türleri:**
1. **`doc` (Ana Kayıt):** `primary_doctype` + `docname` ile çekilen ana ERPNext belgesi.
2. **`link` Birleştirmesi (1-1):** `doc` veya daha önce tanımlanmış herhangi bir `alias` üzerindeki `Link` alanından hedef DocType'ı getirir (zincirleme destekli, ör. `doc → bom → item`). Maksimum 15 join ve döngü (cycle) koruması uygulanır.
3. **`lookup` Birleştirmesi (Koşullu İlişkili Tablo):** Doğrudan Link olmayan herhangi bir DocType'tan (veya alt tablodan) deklaratif filtrelerle (`=`, `!=`, `like`, `in`) sabit değer veya önceki bir `alias.alan` değerine göre eşleşen ilk kaydı (`order_by` + `limit=1`) getirir.
4. **`child_table` (Alt Tablo):** `doc` (veya bir join) üzerindeki alt tablo satırlarını `row` alias'ı ile bağlar. Önizlemede kullanıcı satırlar arasında gezebilir (`◀ 1 / 5 ▶`); toplu render'da her satır için ayrı ZPL üretilir.
5. **`sys` (Hazır Sistem Alanları):** `sys.print_date` (`DD.MM.YYYY`), `sys.print_date_iso` (`YYYY-MM-DD`), `sys.print_time` (`HH:MM`), `sys.current_user`, `sys.current_user_fullname`.
6. **`computed_fields` (Hesaplanmış Alanlar):** Güvenli metin şablonu (`template`, `eval` yok) ve yerleşik biçimleyiciler: `format_qty` (mevcut `ZebraPrinterManager.format_qty` — `tr_TR`), `format_date` (`DD.MM.YYYY`), `uppercase`, `lowercase`, `truncate`.
7. **`manual_variables` (Manuel Değişken Modu — `primary_doctype` boşken):** *(Tasarımcı kararı)* Mevcut `format_data()` akışıyla uyumlu düz değişkenleri (`{data.item_code}`, `{data.sut_barcode}` vb.) ve canlı önizlemede kullanılacak örnek değerleri (`sample`) saklar:
   ```json
   "manual_variables": [
     { "name": "item_code", "label": "Stok Kodu", "sample": "KTA-10420" }
   ]
   ```
   Bu modda alanlar tuvale `{data.<name>}` olarak bağlanır; `data_sources_json.manual_variables` içindeki `sample` değerleriyle 0 ms önizlenir.

**Mevcut `ZebraPrinterManager` ile Entegrasyon ve Geriye Dönük Uyumluluk:**
- [printer_manager.py](../../kta_system_utils/kta_zebra_utils/printer_manager.py) içindeki `CleanDataWrapper.__getattr__` güncellenerek `dict` tipindeki iç değerleri de `CleanDataWrapper` ile sarmalar; eksik anahtarlar `""` döner.
  - Eski çağrılar (`{data.item_code}`, `{data.sut_barcode}`) birebir çalışmaya devam eder.
  - **`format_data()` saf (sıfır DB sorgulu) bir biçimleyici olarak kalır** *(tasarımcı kararı: mevcut sıcak batch baskı hattını yavaşlatmamak için)*. `doc.*` / join / `sys.*` / `calc.*` bağlaması kullanan şablonlar editörde açık bir uyarı bandıyla işaretlenir ve `render_template()` ile kullanılır; düz `{data.<var>}` kullanan manuel mod şablonları ise doğrudan `format_data()` ile çalışır.
  - Yeni çoklu-tablo alanları (`{data.doc.production_item}`, `{data.bom.custom_musteri_indeksi_no}`, `{data.row.qty}`, `{data.sys.print_date}`, `{data.calc.full_title}`) doğrudan Python `template.format(data=CleanDataWrapper(context))` ile çözülür.
- Yeni genel yardımcı metodlar (yeni etiketler için ayrı API endpoint ihtiyacını ortadan kaldırır):
  - `ZebraPrinterManager.resolve_template_data(template_name, docname, extra_data=None, ignore_permissions=False)` → çözümlenmiş bağlam dict'i (veya `child_table.enabled` ise dict listesi). `KTA Zebra Templates` kaydı `format_data()` gibi `ignore_permissions=True` ile okunur; varsayılan olarak (`ignore_permissions=False`) ana kayıtta belge düzeyinde `read`, birleştirilen/lookup DocType'larında ise DocType düzeyinde `read` izni kontrol edilir ve yetkisiz durumda `PermissionError` fırlatılır *(fail-closed)*. Güvenilir sunucu-içi/arka plan baskı çağrıları açıkça `ignore_permissions=True` geçebilir.
  - `ZebraPrinterManager.render_template(template_name, docname, extra_data=None, ignore_permissions=False)` → ZPL string (veya `child_table.enabled` ise ZPL listesi); dinamik alanlar `zpl_compiler.sanitize_zpl_value()` ile temizlenir.

---

### 5.3 Etiket Öğeleri ve ZPL Derleyici (`zpl_compiler.py`)

Derleyici `layout_json` + etiket boyut/DPI ayarlarından deterministik ZPL üretir:
- **Başlık / Bitiş:** `^XA`, `^CI28`, `^PW{width_dots}`, `^LL{height_dots}`, opsiyonel `^MD` / `^PR`, öğeler, `^XZ`.
- **Koordinatlar:** `mm → dot` dönüşümü `round(mm * dpi / 25.4)`.

**Desteklenen 5 Öğe Tipi:**
1. **`text` (Metin):** Statik metin ve/veya veri bağlama (ör. `LOT: {data.doc.batch_no}`), font boyutu, font ailesi (varsayılan `0` — ölçeklenebilir ve Türkçe UTF-8 uyumlu Zebra sans fontu; opsiyonel monospace `D`/`E` seçenekleri "Türkçe karakter desteği yazıcı firmware fontuna bağlıdır" notuyla sunulur), döndürme (`N`=0°, `R`=90°, `I`=180°, `B`=270°), çok satırlı sarma (`^FB`, hizalama `L`/`C`/`R`, maks satır; `^FH\` ile özel karakter hex kaçışı), ters renk (`^FR` — siyah zemin üstüne beyaz yazı).
2. **`barcode_1d` (1D Barkod):** `code128` (`^BC`), `ean13` (`^BE`), `code39` (`^B3`); modül genişliği (`^BY`, 1–5), yükseklik (mm), okunabilir alt yazı aç/kapa (`Y`/`N`), döndürme (`N`/`R`/`I`/`B`), statik veya bağlı veri.
3. **`barcode_2d` (2D Barkod):** `qr` (`^BQ`, büyütme `2–10`, hata düzeltme `L`/`M`/`Q`/`H`) ve `datamatrix` (`^BX`, modül boyutu `2–10`), statik veya bağlı veri.
4. **`line` / `box` (Çizgi & Dikdörtgen/Kutu):** `^GB{w},{h},{thickness},{color},{rounding}`; siyah/beyaz renk, içi dolu seçeneği, köşe yuvarlama (`0–8`), ters renk (`^FR`).
5. **`image` (Logo / Görsel):** Kullanıcı PNG/JPG yüklediğinde backend Pillow ile hedef `mm × DPI` boyutuna ölçekler, siyah-beyaz (eşik değeri `threshold` veya Floyd-Steinberg dithering) dönüşüm yapar ve ZPL ASCII RLE sıkıştırmalı (`G..Z` / `g..z` / `:` / `,`) `^GFA` verisi ile birebir siyah-beyaz önizleme PNG'sini döndürür *(tasarımcı kararı: TCP 9100 gönderimlerini ve şablon boyutunu küçük tutmak için RLE sıkıştırma uygulanır)*. Hem `^GFA` verisi hem önizleme görseli `layout_json` içinde saklanır (ekstra dosya/ağ çağrısı olmadan offline çalışır).

---

### 5.4 Görsel Editör Arayüzü (`kta_zebra_designer` Desk Page)

- **Giriş Noktaları:**
  - `KTA Zebra Templates` formundaki **"Görsel Editörde Aç"** butonu (`/app/kta-zebra-designer?template=<name>`).
  - Doğrudan `/app/kta-zebra-designer` sayfasından şablon seçimi veya yeni görsel şablon oluşturma.
- **Yerleşim (3 Sütun + Üst Çubuk):**
  - **Üst Çubuk:** Şablon seçici/adı, Etiket Boyutu (`mm × mm`) + DPI (`203`/`300`), Önizleme Kayıt Seçici (ana DocType için Frappe Link arama + alt tablo satır gezgini `◀ 1 / N ▶`), Görünüm Modu (`Yan Yana` / `Tasarım` / `Önizleme`), Geri Al / İleri Al, Yazıcı seçici + **Test Bas**, **Kaydet**.
  - **Sol Panel (2 Sekme):**
    - *Öğeler:* Metin, 1D Barkod, QR/DataMatrix, Çizgi, Kutu, Logo/Görsel (tıkla veya tuvale sürükle-bırak).
    - *Veri:* Ana DocType seçici, bağlı tablolar (`+ Tablo Bağla` modalı: Link Takibi veya Koşullu Lookup), Alt Tablo ayarı, Hesaplanmış Alanlar ve Sistem Alanları; `primary_doctype` boşsa `Serbest Değişkenler` (ad + etiket + örnek önizleme değeri) listesi. Her alanın yanındaki tutamaçla doğrudan tuvale sürükleyip bırakarak (metin veya barkod olarak) bağlama. Şablon `doc.*` / join kullanıyorsa üstte `render_template()` gerektirdiğine dair kısa bilgilendirme bandı gösterilir.
  - **Orta Alan (Varsayılan Yan Yana İkili Tuval):**
    - *Sol — Tasarım Tuvali:* mm cetvelleri, açılıp kapanabilen ızgara (snap-to-grid), akıllı hizalama kılavuz çizgileri, 8 tutamaçlı boyutlandırma, klavye ok tuşlarıyla ince kaydırma (1 dot / 0.5 mm), kopyala/yapıştır, katman sıralama (öne/arkaya al), silme, 50 adımlı Undo/Redo.
    - *Sağ — Canlı Önizleme Tuvali:* Seçili kaydın birleştirilmiş gerçek verilerini anlık (0 ms) olarak birebir etiket oranında çizer — 1D barkodlar `JsBarcode` ile, 2D barkodlar lokal bundle içi saf JS çiziciyle, logolar Pillow'un ürettiği birebir tek renkli PNG ile gösterilir.
  - **Sağ Panel (2 Sekme):**
    - *Özellikler:* Seçili öğenin konum/boyut (`mm`), döndürme, font/barkod/çizgi ayarları ve veri bağlama/önek-sonek alanı (hiçbir öğe seçili değilse etiket genel ayarları: boyut, DPI, koyuluk, hız).
    - *Ham ZPL:* Anlık derlenen ZPL kodunu salt-okunur + kopyala butonuyla gösterir.

---

### 5.5 Backend Designer API'leri (`designer_api.py`)

Tüm metodlar `@frappe.whitelist()` ve `System Manager` yetki kontrolüne tabidir:
1. `get_template_design(template_name)` — Şablonun `layout_json`, `data_sources_json`, `zebra_template` ve metadata alanlarını döner.
2. `save_template_design(template_name, payload)` — Veri kaynaklarını ve yerleşimi doğrular, ZPL derler, `KTA Zebra Templates` kaydını günceller (veya yeni oluşturur) ve derlenmiş ZPL'i döner.
3. `get_doctype_schema(doctype)` — Bir DocType'ın veri alanlarını, `Link` alanlarını (hedef DocType ile birlikte) ve `Table` alanlarını (alt DocType ile birlikte) döner.
4. `preview_template_data(data_sources_json, docname, row_index=0)` — Kaydetmeye gerek kalmadan canlı önizleme için gerçek bir kaydın tüm birleştirilmiş alanlarını (ve alt tablo satır sayısını) çözer. Ana kayıtta belge düzeyinde `read`, birleştirilen/lookup DocType'larında DocType düzeyinde `read` izni kontrol edilir (yetkisizde `PermissionError` — fail-closed).
5. `convert_image_to_gfa(image_base64, width_mm, height_mm, dpi, threshold=128, dither=0)` — Pillow ile ZPL `^GFA` hex kodu + siyah-beyaz önizleme PNG base64 üretir.
6. `test_print_zpl(printer_name, zpl_content)` — `ZebraPrinterManager._user_can_print` kontrolüyle seçili `KTA Zebra Printers` yazıcısına test ZPL gönderir ve sonucu döner.

---

## 6. Uygulamacıya (Builder) Bırakılan Detaylar

- Vue 3 bileşenlerinin dosya/klasör bölünmesi ve Frappe Desk açık/koyu tema CSS değişkenlerine uyumu.
- 2D barkod (QR ve DataMatrix) istemci önizlemesi için paket/kod seçimi — **çalışma zamanında sıfır dış ağ çağrısı** şartıyla `kta_system_utils/package.json` üzerinden bundle'a gömülen küçük bir lokal JS kütüphanesi (ör. `bwip-js` veya hafif saf JS QR/DataMatrix üretici) seçilebilir.
- Varsayılan ızgara aralığı (ör. 1 mm / 2 mm), zoom seviyeleri (%50–%300) ve klavye kısayolları (`Ctrl+Z`, `Ctrl+Y`, `Ctrl+C/V`, `Delete`, ok tuşları).
- Logo yüklemede dosya boyutu/çözünürlük üst limiti (ör. 2 MB) ve `layout_json` içinde saklama optimizasyonu.
- Birim testlerinin dosya yapısı (`zpl_compiler`, `data_resolver`, `CleanDataWrapper` iç içe dict erişimi, `designer_api` yetki ve validation testleri).
