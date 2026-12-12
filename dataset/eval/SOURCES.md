# Sumber Resmi Korpus Evaluasi (`dataset/eval/eval.jsonl` & `glossary_stress.jsonl`)

Seluruh teks sumber bahasa Inggris pada korpus utama (**N = 200**) diambil secara *verbatim* dari halaman dokumentasi teknis resmi sumber terbuka (tanpa teks fiktif) dan terverifikasi **0 duplikasi** serta **0 tumpang tindih** dengan `dataset/clean/train.jsonl` (1.078 item) dan `dataset/clean/val.jsonl` (120 item).

## Konstruksi Referensi Emas & Pemisahan Set Kalibrasi

- **Konstruksi & verifikasi referensi emas (`eval.jsonl`):** Pasangan terjemahan bahasa Indonesia pada `eval.jsonl` disusun dan ditinjau secara manual oleh penulis (*author-authored & manually verified*), bukan dihasilkan oleh LLM, sehingga bebas dari *LLM-reference bias*. Seluruh 200 referensi telah diverifikasi secara otomatis melalui evaluasi luring (`scripts/run_eval.py --offline`) dengan hasil **100,00% lolos gerbang QA** (`200/200`), **0 kebocoran prompt**, serta **`reference_technical_preservation = 1,0000`** (`115/115` item bertoken teknis terjaga utuh).
- **Peran historis `dataset/clean/train.jsonl` dan `dataset/clean/val.jsonl`:** Kedua berkas historis tersebut digunakan khusus untuk *prompt engineering*, kalibrasi aturan regex/QA, dan pengujian pengembangan (*dev testing*) — **bukan** untuk *weight fine-tuning* model. Verifikasi **0/200 tumpang tindih** tetap krusial untuk mencegah kebocoran kalibrasi (*calibration leakage*) dari himpunan pengembangan ke korpus uji akhir.

## Ringkasan Komposisi (`dataset/eval/eval.jsonl`)

- **Total item:** 200
- **Item mengandung token teknis:** 115 / 200 (57.5%)
- **Item prosa teknis tanpa token khusus:** 85 / 200 (42.5%)
- **Distribusi panjang (kata):** min=5, rata-rata=22.4, maks=58 (pendek 5–10 kata: 32, sedang 11–28 kata: 116, panjang 29–60 kata: 52)

### Cakupan 6 Kelas Token Teknis

| Kelas Token | Jumlah Item |
|---|---:|
| Inline code (`` `...` ``) | 107 |
| Identifikasi `snake_case` | 30 |
| Identifikasi `camelCase` | 26 |
| CLI `--flag` | 18 |
| URL (`http://` / `https://`) | 12 |
| Template `{placeholder}` | 4 |

## Daftar URL Dokumentasi Resmi Sumber Pengambilan

| Dokumentasi | Domain | Jumlah Item | URL Resmi |
|---|---|---:|---|
| Chrome Extensions Docs | `documentation` | 11 | https://developer.chrome.com/docs/extensions/develop/concepts/content-scripts |
| Chrome Extensions Docs | `documentation` | 5 | https://developer.chrome.com/docs/extensions/develop/concepts/native-messaging |
| Docker Docs | `devops` | 12 | https://docs.docker.com/build/building/best-practices/ |
| Docker Docs | `devops` | 12 | https://docs.docker.com/reference/cli/docker/container/run/ |
| FastAPI Docs | `documentation` | 4 | https://fastapi.tiangolo.com/advanced/websockets/ |
| FastAPI Docs | `documentation` | 6 | https://fastapi.tiangolo.com/tutorial/cors/ |
| FastAPI Docs | `documentation` | 9 | https://fastapi.tiangolo.com/tutorial/first-steps/ |
| FastAPI Docs | `documentation` | 6 | https://fastapi.tiangolo.com/tutorial/path-params/ |
| FastAPI Docs | `documentation` | 1 | https://fastapi.tiangolo.com/tutorial/query-params/ |
| Git Docs | `devops` | 8 | https://git-scm.com/docs/git-commit |
| Git Docs | `devops` | 12 | https://git-scm.com/docs/git-rebase |
| MDN Web Docs | `documentation` | 7 | https://developer.mozilla.org/en-US/docs/Web/API/Fetch_API/Using_Fetch |
| MDN Web Docs | `documentation` | 10 | https://developer.mozilla.org/en-US/docs/Web/API/Window/postMessage |
| Ollama Docs | `ai` | 7 | https://github.com/ollama/ollama/blob/main/docs/api.md |
| Pytest Docs | `programming` | 12 | https://docs.pytest.org/en/stable/how-to/fixtures.html |
| Pytest Docs | `programming` | 1 | https://docs.pytest.org/en/stable/how-to/usage.html |
| Python Docs | `programming` | 5 | https://docs.python.org/3/library/asyncio-task.html |
| Python Docs | `programming` | 12 | https://docs.python.org/3/library/sqlite3.html |
| Python Docs | `programming` | 5 | https://docs.python.org/3/library/string.html |
| Python Docs | `devops` | 4 | https://docs.python.org/3/library/venv.html |
| React Docs | `programming` | 12 | https://react.dev/reference/react/useEffect |
| React Docs | `programming` | 12 | https://react.dev/reference/react/useState |
| TypeScript Docs | `programming` | 12 | https://www.typescriptlang.org/docs/handbook/2/everyday-types.html |
| TypeScript Docs | `programming` | 12 | https://www.typescriptlang.org/docs/handbook/2/narrowing.html |
| Vite Docs | `devops` | 3 | https://vite.dev/guide/cli.html |

## Korpus Uji Stres Glosarium (`dataset/eval/glossary_stress.jsonl`)

Karena korpus dokumentasi umum 11 situs (`eval.jsonl`) memicu **`0/200`** aturan koreksi domain pada glosarium kompilasi (`server/app/data/glossary.json`), efektivitas 41 aturan glosarium diaudit secara terpisah menggunakan **`dataset/eval/glossary_stress.jsonl`** (**N = 41**, tepat satu segmen untuk setiap aturan `1..41`).

- **Format berkas:** JSONL `source` / `target` dengan metadata `id` (`glossary-1` s.d. `glossary-41`), `rule_index`, `rule_note`, `target_term` (teks `replacement` persis dari `glossary.json`), dan `expected_glossary_target`.
- **Mekanisme pengujian deterministik (`G-Off` vs `G-On`):** Kolom `target` berisi bentuk terjemahan bahasa Indonesia pra-koreksi yang memuat pola salah terjemah pada masing-masing aturan, sedangkan `expected_glossary_target` menyimpan bentuk terminologi kanonik pasca-koreksi (dan dijamin `target_term in expected_glossary_target` serta `target_term not in target`). Saat dievaluasi dengan `--offline`:
  - **`G-Off` (`--no-glossary`):** `glossary_changed_count = 0/41`, akurasi istilah target `0/41 (0,00%)`, `mean_chrf = 80,15`, `mean_token_f1 = 85,29`, `mean_technical_preservation = 0,7439` (`token_regression_count = 11`).
  - **`G-On` (default):** `glossary_changed_count = 41/41`, akurasi istilah target `41/41 (100,00%)`, `mean_chrf = 100,00`, `mean_token_f1 = 100,00`, `mean_technical_preservation = 1,0000` (`token_regression_count = 0`, `qa_pass_rate = 100,00%`).
