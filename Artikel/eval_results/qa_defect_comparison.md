# Audit Perbandingan Kerusakan Hasil Terjemahan (`QA-Off` vs `QA-On`)

## 1. Ringkasan Kuantitatif Kerusakan

| Metrik / Kategori Cacat | QA-Off | QA-On |
|---|---:|---:|
| Total Segmen Uji | 200 | 200 |
| Segmen Bersih & Utuh (Terterjemah, 0 Cacat) | 196 (98.00%) | 200 (100.00%) |
| Segmen Rusak (>= 1 Cacat Nyata) | 4 (2.00%) | 0 (0.00%) |
| Asal Cacat: Protokol Isolasi XML | 2 (1.00% — eval-76, eval-179) | 0 (0.00%) |
| Asal Cacat: Generatif Murni LLM | 2 (1.00% — eval-55, eval-168) | 0 (0.00%) |
| Segmen Fail-Safe Akhir (Ditolak QA, Dikembalikan ke Asli) | 0 (0.00%) | 0 (0.00%) |
| Total Token Teknis di Korpus | 242 | 242 |
| Token Teknis Rusak / Drift | 4 | 0 |
| Mean chrF (0-100) | 79.26 | 79.34 |
| Mean Token F1 (0-100) | 81.98 | 82.12 |
| TTPR Semua 200 (0-1) | 0.9920 | 1.0000 |
| TTPR Item Bertoken (0-1) | 0.9861 | 1.0000 |
| Penolakan Awal / Batch Fallback Calls | 0 (0.00%) | 1 (5.00%) |
| Cacat: Bocor Entitas XML / Tag <item> | 2 (eval-76, eval-179) | 0 |
| Cacat: Token Teknis Rusak / Hilang | 2 (eval-55, eval-76) | 0 |
| Cacat: Pergeseran Spasi Operator Token | 1 (eval-168) | 0 |
| Cacat: Kebocoran Prompt Internal | 0 | 0 |
| Cacat: Kontaminasi Aksara CJK | 0 | 0 |
| Cacat: Keluaran Kosong | 0 | 0 |
| Cacat: Gagal Terjemah Diam-Diam | 0 | 0 |

_Catatan tumpang tindih kategori: `eval-76` memicu kategori bocor entitas XML sekaligus token teknis rusak akibat nonaktifnya selective unescaping, sehingga jumlah kejadian per kategori dapat melampaui jumlah segmen rusak unik._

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

