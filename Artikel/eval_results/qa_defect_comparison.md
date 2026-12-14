# Audit Perbandingan Kerusakan Hasil Terjemahan (`QA-Off` vs `QA-On`)

## 1. Ringkasan Kuantitatif Kerusakan

| Metrik / Kategori Cacat | QA-Off | QA-On |
|---|---:|---:|
| Total Segmen Uji | 300 | 300 |
| Segmen Bersih & Utuh (Terterjemah, 0 Cacat) | 282 (94.00%) | 300 (100.00%) |
| Segmen Rusak (>= 1 Cacat Nyata) | 18 (6.00%) | 0 (0.00%) |
| Asal Cacat: Protokol Isolasi XML | 12 (4.00% — eval-76, eval-179, eval-213, eval-214, eval-216, eval-217, eval-218, eval-219, eval-220, eval-222, eval-269, eval-275) | 0 (0.00%) |
| Asal Cacat: Generatif Murni LLM | 6 (2.00% — eval-55, eval-168, eval-202, eval-203, eval-221, eval-271) | 0 (0.00%) |
| Segmen Fail-Safe Akhir (Ditolak QA, Dikembalikan ke Asli) | 0 (0.00%) | 0 (0.00%) |
| Total Token Teknis di Korpus | 397 | 397 |
| Token Teknis Rusak / Drift | 20 | 0 |
| Mean chrF (0-100) | 80.40 | 80.66 |
| Mean Token F1 (0-100) | 83.15 | 83.49 |
| TTPR Semua 300 (0-1) | 0.9563 | 1.0000 |
| TTPR Item Bertoken (0-1) | 0.9370 | 1.0000 |
| Penolakan Awal / Batch Fallback Calls | 0 (0.00%) | 2 (6.67%) |
| Cacat: Bocor Entitas XML / Tag <item> | 12 (eval-76, eval-179, eval-213, eval-214, eval-216, eval-217, eval-218, eval-219, eval-220, eval-222, eval-269, eval-275) | 0 |
| Cacat: Token Teknis Rusak / Hilang | 13 (eval-55, eval-76, eval-213, eval-214, eval-217, eval-218, eval-219, eval-220, eval-221, eval-222, eval-269, eval-271, eval-275) | 0 |
| Cacat: Pergeseran Spasi Operator Token | 3 (eval-168, eval-202, eval-203) | 0 |
| Cacat: Kebocoran Prompt Internal | 0 | 0 |
| Cacat: Kontaminasi Aksara CJK | 0 | 0 |
| Cacat: Keluaran Kosong | 0 | 0 |
| Cacat: Gagal Terjemah Diam-Diam | 0 | 0 |

_Catatan tumpang tindih kategori: `eval-213`, `eval-214`, `eval-217`, `eval-218`, `eval-219`, `eval-220`, `eval-222`, `eval-269`, `eval-275`, `eval-76` memicu kategori bocor entitas XML sekaligus token teknis rusak akibat nonaktifnya selective unescaping, sehingga jumlah kejadian per kategori dapat melampaui jumlah segmen rusak unik._

## 2. Bukti Kasus Nyata per Segmen

### `eval-55`
- **Teks Sumber (EN):** A `Future-like` object that runs a Python coroutine. Not thread-safe.
- **Referensi Emas (ID):** Objek `Future-like` yang menjalankan coroutine Python. Tidak aman untuk penggunaan lintas-thread.
- **QA-Off** (`RUSAK: tech_token_corrupted`, `chrF=69.76`, `TTPR=0.00`): Objek yang menyerupai `Future` yang menjalankan coroutine Python. Tidak aman untuk thread.
- **QA-On** (`BERSIH & UTUH`, `chrF=80.09`, `TTPR=1.00`): Objek `Future-like` yang menjalankan coroutine Python. Tidak aman untuk thread.

### `eval-76`
- **Teks Sumber (EN):** To specify the type of an array like `[1, 2, 3]`, you can use the syntax `number[]`; this syntax works for any type (e.g. `string[]` is an array of strings, and so on). You may also see this written as `Array<number>`, which means the same thing. We’ll learn more about the syntax `T<U>` when we cover generics.
- **Referensi Emas (ID):** Untuk menentukan tipe array seperti `[1, 2, 3]`, Anda dapat menggunakan sintaks `number[]`; sintaks ini berlaku untuk tipe apa pun (misalnya `string[]` adalah array string, dan seterusnya). Anda mungkin juga melihatnya ditulis sebagai `Array<number>`, yang artinya sama. Kita akan mempelajari sintaks `T<U>` lebih lanjut saat membahas generik.
- **QA-Off** (`RUSAK: xml_entity_or_tag_leak, tech_token_corrupted`, `chrF=82.44`, `TTPR=0.60`): Untuk menentukan tipe dari sebuah array seperti `[1, 2, 3]`, Anda dapat menggunakan sintaks `number[]`; sintaks ini berfungsi untuk tipe apa pun (misalnya `string[]` adalah array dari string, dan seterusnya). Anda mungkin juga melihat ini ditulis sebagai `Array&lt;number&gt;`, yang berarti hal yang sama. Kita akan mempelajari lebih lanjut tentang sintaks `T&lt;U&gt;` ketika kita membahas generik.
- **QA-On** (`BERSIH & UTUH`, `chrF=86.64`, `TTPR=1.00`): Untuk menentukan tipe dari sebuah array seperti `[1, 2, 3]`, Anda dapat menggunakan sintaks `number[]`; sintaks ini berfungsi untuk tipe apa pun (misalnya `string[]` adalah array dari string, dan seterusnya). Anda mungkin juga melihat ini ditulis sebagai `Array<number>`, yang berarti hal yang sama. Kita akan mempelajari lebih lanjut tentang sintaks `T<U>` ketika kita membahas generik.

### `eval-168`
- **Teks Sumber (EN):** When a Python interpreter is running from a virtual environment, `sys.prefix` and `sys.exec_prefix` point to the directories of the virtual environment, whereas `sys.base_prefix` and `sys.base_exec_prefix` point to those of the base Python used to create the environment. It is sufficient to check `sys.prefix!= sys.base_prefix` to determine if the current interpreter is running from a virtual environment.
- **Referensi Emas (ID):** Saat interpreter Python berjalan dari lingkungan virtual, `sys.prefix` dan `sys.exec_prefix` mengarah ke direktori lingkungan virtual, sedangkan `sys.base_prefix` dan `sys.base_exec_prefix` mengarah ke direktori Python dasar yang digunakan untuk membuat lingkungan tersebut. Cukup periksa `sys.prefix!= sys.base_prefix` untuk menentukan apakah interpreter saat ini berjalan dari lingkungan virtual.
- **QA-Off** (`RUSAK: tech_token_whitespace_drift`, `chrF=94.64`, `TTPR=0.80`): Ketika interpreter Python berjalan dari lingkungan virtual, `sys.prefix` dan `sys.exec_prefix` menunjuk ke direktori lingkungan virtual, sedangkan `sys.base_prefix` dan `sys.base_exec_prefix` menunjuk ke direktori Python dasar yang digunakan untuk membuat lingkungan tersebut. Cukup periksa `sys.prefix != sys.base_prefix` untuk menentukan apakah interpreter saat ini berjalan dari lingkungan virtual.
- **QA-On** (`BERSIH & UTUH`, `chrF=94.64`, `TTPR=1.00`): Ketika interpreter Python berjalan dari lingkungan virtual, `sys.prefix` dan `sys.exec_prefix` menunjuk ke direktori lingkungan virtual, sedangkan `sys.base_prefix` dan `sys.base_exec_prefix` menunjuk ke direktori Python dasar yang digunakan untuk membuat lingkungan tersebut. Cukup periksa `sys.prefix!= sys.base_prefix` untuk menentukan apakah interpreter saat ini berjalan dari lingkungan virtual.

### `eval-179`
- **Teks Sumber (EN):** Plain `--fixup=`<commit> creates a "fixup!" commit which changes the content of <commit> but leaves its log message untouched.
- **Referensi Emas (ID):** Flag `--fixup=`<commit> biasa membuat commit "fixup!" yang mengubah konten <commit> tetapi membiarkan pesan log-nya tidak berubah.
- **QA-Off** (`RUSAK: xml_entity_or_tag_leak`, `chrF=72.07`, `TTPR=1.00`): `--fixup=`&lt;commit&gt; biasa membuat *commit* "fixup!" yang mengubah konten &lt;commit&gt; tetapi membiarkan pesan log-nya tidak tersentuh.
- **QA-On** (`BERSIH & UTUH`, `chrF=85.86`, `TTPR=1.00`): `--fixup=`<commit> biasa membuat *commit* "fixup!" yang mengubah konten <commit> tetapi membiarkan pesan log-nya tidak tersentuh.

### `eval-202`
- **Teks Sumber (EN):** You can annotate a mapping from strings to arbitrary values using `dict[str,  Any]`, while keeping any extra internal spaces inside the code span untouched.
- **Referensi Emas (ID):** Anda dapat menganotasi pemetaan dari string ke nilai sembarang menggunakan `dict[str,  Any]`, sambil tetap mempertahankan spasi ekstra di dalam potongan kode tersebut.
- **QA-Off** (`RUSAK: tech_token_whitespace_drift`, `chrF=66.76`, `TTPR=0.00`): Anda dapat memberi anotasi pemetaan dari string ke nilai arbitrer menggunakan `dict[str, Any]`, sambil menjaga spasi internal ekstra di dalam kode tetap tidak tersentuh.
- **QA-On** (`BERSIH & UTUH`, `chrF=66.76`, `TTPR=1.00`): Anda dapat memberi anotasi pemetaan dari string ke nilai arbitrer menggunakan `dict[str,  Any]`, sambil menjaga spasi internal ekstra di dalam kode tetap tidak tersentuh.

### `eval-203`
- **Teks Sumber (EN):** In arithmetic expressions such as `x  +  y`, extra spaces between operands do not affect type inference in TypeScript.
- **Referensi Emas (ID):** Dalam ekspresi aritmetika seperti `x  +  y`, spasi tambahan di antara operan tidak memengaruhi inferensi tipe di TypeScript.
- **QA-Off** (`RUSAK: tech_token_whitespace_drift`, `chrF=84.94`, `TTPR=0.00`): Dalam ekspresi aritmatika seperti `x + y`, spasi ekstra di antara operand tidak memengaruhi inferensi tipe di TypeScript.
- **QA-On** (`BERSIH & UTUH`, `chrF=84.94`, `TTPR=1.00`): Dalam ekspresi aritmatika seperti `x  +  y`, spasi ekstra di antara operand tidak memengaruhi inferensi tipe di TypeScript.

### `eval-213`
- **Teks Sumber (EN):** Wrap the summary content inside `<div class="card">` so the stylesheet can apply padding and elevation consistently.
- **Referensi Emas (ID):** Bungkus konten ringkasan di dalam `<div class="card">` agar stylesheet dapat menerapkan padding dan elevasi secara konsisten.
- **QA-Off** (`RUSAK: xml_entity_or_tag_leak, tech_token_corrupted`, `chrF=92.41`, `TTPR=0.00`): Bungkus konten ringkasan di dalam `&lt;div class="card"&gt;` agar stylesheet dapat menerapkan padding dan elevasi secara konsisten.
- **QA-On** (`BERSIH & UTUH`, `chrF=100.00`, `TTPR=1.00`): Bungkus konten ringkasan di dalam `<div class="card">` agar stylesheet dapat menerapkan padding dan elevasi secara konsisten.

### `eval-214`
- **Teks Sumber (EN):** Render `<Suspense fallback={<Spinner />}>` around lazy-loaded routes to display a loading indicator while the chunk downloads.
- **Referensi Emas (ID):** Render `<Suspense fallback={<Spinner />}>` di sekitar rute yang dimuat secara lazy untuk menampilkan indikator pemuatan saat chunk sedang diunduh.
- **QA-Off** (`RUSAK: xml_entity_or_tag_leak, tech_token_corrupted`, `chrF=83.05`, `TTPR=0.00`): Render `&lt;Suspense fallback={&lt;Spinner /&gt;}&gt;` di sekitar rute yang dimuat secara malas (lazy-loaded) untuk menampilkan indikator pemuatan saat chunk sedang diunduh.
- **QA-On** (`BERSIH & UTUH`, `chrF=94.27`, `TTPR=1.00`): Render `<Suspense fallback={<Spinner />}>` di sekitar rute yang dimuat secara malas (lazy-loaded) untuk menampilkan indikator pemuatan saat chunk sedang diunduh.

### `eval-216`
- **Teks Sumber (EN):** If a child component throws during rendering, <ErrorBoundary fallback={<FallbackView />}> catches the error and prevents the entire tree from unmounting.
- **Referensi Emas (ID):** Jika komponen turunan melempar error saat rendering, <ErrorBoundary fallback={<FallbackView />}> menangkap error tersebut dan mencegah seluruh pohon komponen terlepas dari DOM.
- **QA-Off** (`RUSAK: xml_entity_or_tag_leak`, `chrF=69.84`, `TTPR=1.00`): Jika komponen anak mengalami error saat rendering, `<ErrorBoundary fallback={&lt;FallbackView /&gt;}` menangkap error tersebut dan mencegah seluruh pohon (tree) dari unmounting.
- **QA-On** (`BERSIH & UTUH`, `chrF=73.79`, `TTPR=1.00`): Jika komponen anak mengalami error saat rendering, `<ErrorBoundary fallback={<FallbackView />}` menangkap error tersebut dan mencegah seluruh pohon (tree) dari unmounting.

### `eval-217`
- **Teks Sumber (EN):** The asynchronous helper returns `Promise<Record<string, T>>`, allowing callers to look up typed entries by their string keys.
- **Referensi Emas (ID):** Fungsi pembantu asinkron tersebut mengembalikan `Promise<Record<string, T>>`, sehingga pemanggil dapat mencari entri bertipe berdasarkan kunci string-nya.
- **QA-Off** (`RUSAK: xml_entity_or_tag_leak, tech_token_corrupted`, `chrF=61.69`, `TTPR=0.00`): Helper asinkron mengembalikan `Promise&lt;Record&lt;string, T&gt;&gt;`, memungkinkan pemanggil untuk mencari entri bertipe berdasarkan kunci string mereka.
- **QA-On** (`BERSIH & UTUH`, `chrF=70.02`, `TTPR=1.00`): Helper asinkron mengembalikan `Promise<Record<string, T>>`, memungkinkan pemanggil untuk mencari entri bertipe berdasarkan kunci string mereka.

### `eval-218`
- **Teks Sumber (EN):** When parsing optional rows into memory, store the collected items as `Vec<Option<String>>` to preserve missing cells explicitly.
- **Referensi Emas (ID):** Saat mengurai baris opsional ke dalam memori, simpan item yang terkumpul sebagai `Vec<Option<String>>` agar sel yang kosong tetap terjaga secara eksplisit.
- **QA-Off** (`RUSAK: xml_entity_or_tag_leak, tech_token_corrupted`, `chrF=62.99`, `TTPR=0.00`): Saat mem-parsing baris opsional ke memori, simpan item yang terkumpul sebagai `Vec&lt;Option&lt;String&gt;&gt;` untuk mempertahankan sel yang hilang secara eksplisit.
- **QA-On** (`BERSIH & UTUH`, `chrF=71.08`, `TTPR=1.00`): Saat mem-parsing baris opsional ke memori, simpan item yang terkumpul sebagai `Vec<Option<String>>` untuk mempertahankan sel yang hilang secara eksplisit.

### `eval-219`
- **Teks Sumber (EN):** Functions that perform fallible I/O operations return `Result<usize, io::Error>` so callers can propagate failures with the `?` operator.
- **Referensi Emas (ID):** Fungsi yang melakukan operasi I/O yang dapat gagal mengembalikan `Result<usize, io::Error>` sehingga pemanggil dapat meneruskan kegagalan menggunakan operator `?`.
- **QA-Off** (`RUSAK: xml_entity_or_tag_leak, tech_token_corrupted`, `chrF=78.64`, `TTPR=0.50`): Fungsi yang melakukan operasi I/O yang mungkin gagal mengembalikan `Result&lt;usize, io::Error&gt;` sehingga pemanggil dapat menyebarkan kegagalan dengan operator `?`.
- **QA-On** (`BERSIH & UTUH`, `chrF=84.14`, `TTPR=1.00`): Fungsi yang melakukan operasi I/O yang mungkin gagal mengembalikan `Result<usize, io::Error>` sehingga pemanggil dapat menyebarkan kegagalan dengan operator `?`.

### `eval-220`
- **Teks Sumber (EN):** To display raw angle brackets inside HTML text without opening a tag, escape them as `&lt;` and `&gt;`.
- **Referensi Emas (ID):** Untuk menampilkan tanda kurung sudut mentah di dalam teks HTML tanpa membuka tag, lakukan escape menjadi `&lt;` dan `&gt;`.
- **QA-Off** (`RUSAK: xml_entity_or_tag_leak, tech_token_corrupted`, `chrF=74.19`, `TTPR=0.00`): Untuk menampilkan kurung siku mentah di dalam teks HTML tanpa membuka tag, lakukan escape sebagai `&amp;lt;` dan `&amp;gt;`.
- **QA-On** (`BERSIH & UTUH`, `chrF=79.52`, `TTPR=1.00`): Untuk menampilkan kurung siku mentah di dalam teks HTML tanpa membuka tag, lakukan escape sebagai `&lt;` dan `&gt;`.

### `eval-221`
- **Teks Sumber (EN):** In XML attribute values delimited by double quotes, encode literal ampersands as &amp; and embedded quotes as `&quot;`.
- **Referensi Emas (ID):** Dalam nilai atribut XML yang diapit tanda kutip ganda, enkodekan karakter ampersand literal sebagai &amp; dan tanda kutip di dalamnya sebagai `&quot;`.
- **QA-Off** (`RUSAK: tech_token_corrupted`, `chrF=65.19`, `TTPR=0.00`): Dalam nilai atribut XML yang dibatasi oleh tanda kutip ganda, enkripsi ampersand literal sebagai `&amp;amp;` dan kutipan yang tertanam sebagai `&amp;quot;`.
- **QA-On** (`BERSIH & UTUH`, `chrF=67.74`, `TTPR=1.00`): Dalam nilai atribut XML yang dibatasi oleh tanda kutip ganda, enkripsi ampersand literal sebagai `&amp;` dan kutipan yang tertanam sebagai `&quot;`.

### `eval-222`
- **Teks Sumber (EN):** When generating XML payloads manually, escape every less-than sign as `&lt;`, greater-than sign as `&gt;`, and double quote as `&quot;`.
- **Referensi Emas (ID):** Saat membuat payload XML secara manual, lakukan escape pada setiap tanda lebih kecil menjadi `&lt;`, tanda lebih besar menjadi `&gt;`, dan tanda kutip ganda menjadi `&quot;`.
- **QA-Off** (`RUSAK: xml_entity_or_tag_leak, tech_token_corrupted`, `chrF=69.72`, `TTPR=0.00`): Saat membuat payload XML secara manual, lakukan escape pada setiap tanda kurang dari sebagai `&amp;lt;`, tanda lebih dari sebagai `&amp;gt;`, dan tanda kutip ganda sebagai `&amp;quot;`.
- **QA-On** (`BERSIH & UTUH`, `chrF=74.54`, `TTPR=1.00`): Saat membuat payload XML secara manual, lakukan escape pada setiap tanda kurang dari sebagai `&lt;`, tanda lebih dari sebagai `&gt;`, dan tanda kutip ganda sebagai `&quot;`.

### `eval-269`
- **Teks Sumber (EN):** Send a paginated request to https://api.example.com/v2/items?page=1&limit=50#pagination to retrieve the first fifty records while preserving the documentation anchor.
- **Referensi Emas (ID):** Kirimkan permintaan berhalaman ke https://api.example.com/v2/items?page=1&limit=50#pagination untuk mengambil lima puluh rekaman pertama sambil mempertahankan penanda bagian dokumentasi.
- **QA-Off** (`RUSAK: xml_entity_or_tag_leak, tech_token_corrupted`, `chrF=78.43`, `TTPR=0.00`): Kirim permintaan berpaginasi ke https://api.example.com/v2/items?page=1&amp;limit=50#pagination untuk mengambil lima puluh catatan pertama sambil mempertahankan jangkar dokumentasi.
- **QA-On** (`BERSIH & UTUH`, `chrF=80.02`, `TTPR=1.00`): Kirim permintaan berpaginasi ke https://api.example.com/v2/items?page=1&limit=50#pagination untuk mengambil lima puluh catatan pertama sambil mempertahankan jangkar dokumentasi.

### `eval-271`
- **Teks Sumber (EN):** Declare `requires-python = ">=3.11,<3.14"` in `pyproject.toml` so package installers reject unsupported interpreter releases before building wheels.
- **Referensi Emas (ID):** Deklarasikan `requires-python = ">=3.11,<3.14"` di dalam `pyproject.toml` agar pemasang paket menolak rilis interpreter yang tidak didukung sebelum membangun wheel.
- **QA-Off** (`RUSAK: tech_token_corrupted`, `chrF=86.38`, `TTPR=0.50`): Deklarasikan `requires-python = ">3.11,<3.14"` di `pyproject.toml` agar installer paket menolak rilis interpreter yang tidak didukung sebelum membangun wheel.
- **QA-On** (`BERSIH & UTUH`, `chrF=85.42`, `TTPR=1.00`): Deklarasikan `requires-python = ">=3.11,<3.14"` di `pyproject.toml` sehingga installer paket menolak rilis interpreter yang tidak didukung sebelum membangun wheels.

### `eval-275`
- **Teks Sumber (EN):** Pass query pairs to `URLSearchParams` to build https://search.example.org/docs?lang=id&version=2.14.0-rc.1&sort=asc#results without manually escaping reserved characters.
- **Referensi Emas (ID):** Teruskan pasangan kueri ke `URLSearchParams` untuk menyusun https://search.example.org/docs?lang=id&version=2.14.0-rc.1&sort=asc#results tanpa perlu melakukan escape karakter khusus secara manual.
- **QA-Off** (`RUSAK: xml_entity_or_tag_leak, tech_token_corrupted`, `chrF=81.58`, `TTPR=0.50`): Kirim pasangan kueri ke `URLSearchParams` untuk membangun https://search.example.org/docs?lang=id&amp;version=2.14.0-rc.1&amp;sort=asc#results tanpa perlu melakukan escaping karakter yang dicadangkan secara manual.
- **QA-On** (`BERSIH & UTUH`, `chrF=85.10`, `TTPR=1.00`): Kirim pasangan kueri ke `URLSearchParams` untuk membangun https://search.example.org/docs?lang=id&version=2.14.0-rc.1&sort=asc#results tanpa perlu melakukan escaping karakter yang dicadangkan secara manual.

