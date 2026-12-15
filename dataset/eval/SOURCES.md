# Sumber Resmi Korpus Evaluasi (`dataset/eval/eval.jsonl`, `glossary_stress.jsonl`, & `glossary_negative_guards.jsonl`)

Seluruh teks sumber bahasa Inggris pada korpus utama (**N = 500**: 200 segmen dasar `eval-1`–`eval-200` + 100 segmen variasi kondisi `eval-201`–`eval-300` + 200 segmen uji ketangguhan & adversarial `eval-301`–`eval-500`) disusun dari topik dokumentasi teknis resmi sumber terbuka dan materi kuliah/tutorial teknis resmi, serta terverifikasi **0 duplikasi** (`500` ID unik dan `500` teks sumber unik).

## Konstruksi Referensi Emas & Pemisahan Set Kalibrasi

- **Konstruksi & verifikasi referensi emas (`eval.jsonl`):** Pasangan terjemahan bahasa Indonesia pada `eval.jsonl` disusun dan ditinjau secara manual oleh penulis (*author-authored & manually verified*), bukan dihasilkan oleh LLM, sehingga bebas dari *LLM-reference bias*. Seluruh 500 referensi telah diverifikasi melalui evaluasi luring (`scripts/run_eval.py --offline`) dengan hasil **100,00% lolos gerbang QA** (`500/500` *accepted*, `0` *rejected*, `0` *unchanged*, `0` *skipped*), **0 kebocoran prompt**, **0 regresi token**, `Mean chrF = 99,88`, `Mean Token F1 = 99,91`, `Glossary changed = 4` (hanya pada korpus dasar), `Sanitize changed = 3` (pada `eval-201`–`eval-300`), serta **`Tech preservation (all) = 1,0000`** (`340/340` item bertoken teknis terjaga utuh).
- **Catatan teknis temuan kurasi (`eval-201`–`eval-500`):**
  - *Fenced code blocks* pada `eval-226`–`eval-228` dan `eval-416`–`eval-425` menggunakan baris tanpa indentasi multi-spasi karena `_sanitize_model_output` menormalkan `[ \t]+` menjadi satu spasi.
  - Ekstraktor `_PLACEHOLDER_RE` di `scripts/run_eval.py` mengenali placeholder berbentuk `{nama}` / `{{nama}}` tanpa spasi/filter internal, sehingga ekspresi Jinja2 berspasi seperti `{{ user.name | upper }}` pada `eval-242` tidak dihitung sebagai token oleh metrik TTPR (tercatat `0` token teknis pada item tersebut).
  - Pada `eval-221` (yang membahas entitas literal `&amp;` sekaligus menyebut karakter `&`), proses *selective XML unescaping* mengonversi `&amp;` menjadi `&` selama fase sanitasi.
  - Pada `eval-301`–`eval-500`, seluruh 200 referensi emas terverifikasi menghasilkan **`0` perubahan sanitasi** dan **`0` pergeseran glosarium** terhadap aturan v3.0.
- **Peran historis split `train` dan `val`:** Kedua himpunan kalibrasi historis tersebut (`train` 1.078 item & `val` 120 item) digunakan pada tahap awal untuk *prompt engineering*, kalibrasi aturan regex/QA, dan pengujian pengembangan (*dev testing*) — **bukan** untuk *weight fine-tuning* model — dan kini telah dihapus dari repositori karena sistem beroperasi sepenuhnya tanpa *fine-tuning* bobot.

## Ringkasan Komposisi (`dataset/eval/eval.jsonl`)

- **Total item:** 500 (`eval-1`–`eval-200` korpus dasar; `eval-201`–`eval-300` perluasan variasi kondisi; `eval-301`–`eval-500` perluasan tantangan ketangguhan & adversarial)
- **Item mengandung token teknis:** 340 / 500 (68,0%, total 680 token terekstrak)
- **Item prosa teknis tanpa token khusus:** 160 / 500 (32,0%)
- **Distribusi panjang (kata):** min=3, rata-rata=22,2, maks=77 (pendek ≤10 kata: 54, sedang 11–28 kata: 354, panjang 29–59 kata: 62, sangat panjang ≥60 kata: 30)
- **Distribusi domain:** `programming` (190), `documentation` (133), `devops` (113), `ai` (28), `ui` (19), `subtitle` (17)

### Cakupan 6 Kelas Token Teknis (N = 500)

| Kelas Token | Jumlah Item |
|---|---:|
| Inline code (`` `...` ``) | 320 |
| Identifikasi `snake_case` | 69 |
| Identifikasi `camelCase` | 68 |
| CLI `--flag` | 43 |
| URL (`http://` / `https://`) | 31 |
| Template `{placeholder}` | 23 |

### Cakupan 100 Segmen Perluasan Variasi Kondisi (`eval-201`–`eval-300`)

| Rentang ID | Domain / Fokus Variasi | Sub-kategori & Jumlah | Contoh Sumber Resmi |
|---|---|---|---|
| `eval-201`–`eval-225` (25) | *Whitespace, multiline* (12) & *HTML/XML/JSX/Generics/Entities* (13) | `whitespace_inline_code` (3), `multiline_list` (4), `indented_multiline` (2), `punctuation_inline_code` (3), `html_jsx_tags` (4), `generics_syntax` (3), `html_xml_entities` (3), `xml_prompt_isolation` (3) | React Docs, TypeScript Docs, Rust Docs, MDN Web Docs, W3C XML Spec, Python Docs |
| `eval-226`–`eval-250` (25) | *Complex code, JSON/SQL/regex, errors, operators* (13) & *Placeholders/templates* (12) | `fenced_code` (3), `json_snippet` (2), `sql_query` (2), `regex` (2), `error_trace` (2), `operators` (2), `brace_placeholder` (2), `double_brace_template` (2), `env_var` (2), `printf_placeholder` (2), `shell_var` (2), `route_param` (2) | FastAPI Docs, PostgreSQL Docs, Jinja2 Docs, Docker Docs, GNU Bash Docs, Express Docs, MDN |
| `eval-251`–`eval-275` (25) | *CLI multi-flag & pipelines* (10), *OS file paths & globs* (8), *URLs/semver/units* (7) | `cli-commands` (10), `file-paths` (8), `urls-semver-units` (7) | Docker Docs, Git Docs, Kubernetes Docs, PowerShell Docs, NGINX Docs, Prometheus Docs, SemVer Docs, curl Docs |
| `eval-276`–`eval-300` (25) | *UI microcopy/shortcuts* (9), *Technical subtitles* (10), *AI/GPU & Chrome MV3* (6) | `ui_microcopy` (9), `technical_subtitles` (10), `ai_gpu_inference` (4), `chrome_mv3` (2) | VS Code Docs, Chrome DevTools/MV3 Docs, Ollama Docs, llama.cpp Docs, vLLM Docs, Hugging Face TGI Docs, PyTorch/CS50/React Tutorials |

### Cakupan 200 Segmen Perluasan Ketangguhan & Adversarial (`eval-301`–`eval-500`)

| Rentang ID | Fokus Tantangan | Sub-kategori & Jumlah | Contoh Sumber Resmi |
|---|---|---|---|
| `eval-301`–`eval-325` (25) | Jebakan parser batch `[n]` & *prompt injection* data | `batch_marker_trap` (10), `prompt_injection_data` (8), `delimiter_markdown_trap` (7) | Python Docs, Kubernetes Docs, OWASP LLM Top 10, OpenAI Guide, W3C XML, GitHub Docs |
| `eval-326`–`eval-360` (35) | Kepadatan token tinggi, operator ketat, & kata kunci kode | `dense_multi_token` (15), `operator_spacing_strict` (10), `keyword_false_friends` (10) | Docker Docs, FastAPI Docs, Kubernetes Docs, MDN, Rust Docs, Go Docs, PostgreSQL Docs |
| `eval-361`–`eval-390` (30) | Paragraf teknis panjang (60–77 kata, multi-kalimat) | `long_paragraph_docs` (15), `long_architecture_notes` (15) | Kubernetes, PostgreSQL, OpenTelemetry, React, Rust, vLLM, Terraform, OWASP, Cloudflare, PyTorch |
| `eval-391`–`eval-415` (25) | Microcopy UI singkat, status HTTP, & angka/unit/SemVer | `short_ui_microcopy` (10), `http_status_errors` (8), `numeric_semver_units` (7) | VS Code Docs, Chrome DevTools Docs, MDN HTTP Status, Python Packaging, SemVer, AWS |
| `eval-416`–`eval-450` (35) | Konfigurasi terstruktur, escape path, kueri SQL/GraphQL, regex/cron, & stack trace | `yaml_dockerfile_snippet` (10), `windows_unix_escapes` (8), `sql_graphql_query` (7), `regex_cron_expression` (5), `stack_trace_diagnostic` (5) | Dockerfile/Compose, TOML, PowerShell, SQLite/PostgreSQL, GraphQL, Python/Rust/Go Diagnostics |
| `eval-451`–`eval-480` (30) | Domain keamanan/observabilitas/terdistribusi & subtitel bersambung | `security_oauth_crypto` (8), `observability_k8s_cloud` (8), `database_distributed` (7), `spoken_subtitle_continuation` (7) | OWASP Cheat Sheets, NIST Zero Trust, Istio, Martin Fowler Bliki, Google SRE, CS50, PyTorch |
| `eval-481`–`eval-500` (20) | Klaster akronim sensitif huruf & stabilitas diakritik/UTF-8 | `acronym_brand_casing` (10), `cjk_diacritic_stability` (10) | gRPC, OpenID Connect, WebAssembly, Next.js, TGI, HTTP/3 RFC 9114, Unicode UAX #15, W3C i18n |

## Daftar URL Dokumentasi Resmi Sumber Pengambilan (`eval-1`–`eval-200`)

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

## Daftar URL Tambahan Korpus Perluasan (`eval-201`–`eval-300`)

- **UI & Browser DevTools / MV3:** `https://code.visualstudio.com/docs/configure/settings`, `https://code.visualstudio.com/docs/editing/codebasics`, `https://code.visualstudio.com/docs/editor/debugging`, `https://code.visualstudio.com/docs/editor/intellisense`, `https://code.visualstudio.com/docs/getstarted/userinterface`, `https://code.visualstudio.com/docs/setup/uninstall`, `https://developer.chrome.com/docs/devtools/application/storage`, `https://developer.chrome.com/docs/devtools/console/reference`, `https://developer.chrome.com/docs/devtools/network/reference`, `https://developer.chrome.com/docs/devtools/settings/preferences`, `https://developer.chrome.com/docs/devtools/performance`, `https://developer.chrome.com/docs/extensions/develop/concepts/service-workers/lifecycle`, `https://developer.chrome.com/docs/extensions/how-to/web-platform/websockets`
- **AI / LLM / GPU Inference:** `https://github.com/ollama/ollama/blob/main/docs/faq.md`, `https://github.com/ggml-org/llama.cpp/blob/master/tools/quantize/README.md`, `https://docs.vllm.ai/en/latest/configuration/engine_args.html`, `https://huggingface.co/docs/text-generation-inference/conceptual/streaming`, `https://pytorch.org/tutorials/beginner/basics/quickstart_tutorial.html`
- **Web, Markup, XML & Frontend:** `https://www.w3.org/TR/xml/`, `https://developer.mozilla.org/en-US/docs/Glossary/Entity`, `https://developer.mozilla.org/en-US/docs/Web/API/URLSearchParams`, `https://developer.mozilla.org/en-US/docs/Web/API/WebSockets_API`, `https://developer.mozilla.org/en-US/docs/Web/HTML/Element/div`, `https://developer.mozilla.org/en-US/docs/Web/HTML/Element/input`, `https://developer.mozilla.org/en-US/docs/Web/HTML/Element/script`, `https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/Cache-Control`, `https://developer.mozilla.org/en-US/docs/Web/HTTP/Status/429`, `https://developer.mozilla.org/en-US/docs/Web/JavaScript/Guide/Regular_expressions`, `https://developer.mozilla.org/en-US/docs/Web/JavaScript/Reference/Errors/Cant_access_property`, `https://developer.mozilla.org/en-US/docs/Web/JavaScript/Reference/Functions/Arrow_functions`, `https://developer.mozilla.org/en-US/docs/Web/JavaScript/Reference/Operators/Strict_inequality`, `https://developer.mozilla.org/en-US/docs/Web/XML/XML_introduction`, `https://react.dev/learn/keeping-components-pure`, `https://react.dev/learn/synchronizing-with-effects`, `https://react.dev/reference/react/Component#catching-rendering-errors-with-an-error-boundary`, `https://react.dev/reference/react/Suspense`, `https://reactrouter.com/start/framework/routing`, `https://www.typescriptlang.org/docs/handbook/2/functions.html`, `https://www.typescriptlang.org/docs/handbook/2/generics.html`, `https://www.typescriptlang.org/tsconfig/#include`, `https://expressjs.com/en/guide/routing.html`, `https://cs50.harvard.edu/web/2020/weeks/5/`
- **Backend, Python, Rust & SQL:** `https://fastapi.tiangolo.com/deployment/concepts/`, `https://fastapi.tiangolo.com/tutorial/bigger-applications/`, `https://fastapi.tiangolo.com/tutorial/handling-errors/`, `https://fastapi.tiangolo.com/tutorial/metadata/`, `https://docs.python.org/3/library/exceptions.html`, `https://docs.python.org/3/library/functools.html`, `https://docs.python.org/3/library/logging.html`, `https://docs.python.org/3/library/pathlib.html`, `https://docs.python.org/3/library/re.html`, `https://docs.python.org/3/library/stdtypes.html#printf-style-string-formatting`, `https://docs.python.org/3/library/stdtypes.html#str.format`, `https://docs.python.org/3/library/typing.html`, `https://docs.python.org/3/reference/expressions.html`, `https://packaging.python.org/en/latest/specifications/version-specifiers/`, `https://jinja.palletsprojects.com/en/stable/templates/`, `https://doc.rust-lang.org/std/result/enum.Result.html`, `https://doc.rust-lang.org/std/vec/struct.Vec.html`, `https://www.postgresql.org/docs/current/dml-update.html`, `https://www.postgresql.org/docs/current/queries-table-expressions.html`, `https://www.postgresql.org/docs/current/sql-createindex.html`
- **DevOps, CLI, Shell & Tooling:** `https://docs.docker.com/compose/how-tos/environment-variables/variable-substitution/`, `https://docs.docker.com/get-started/workshop/`, `https://docs.docker.com/reference/cli/docker/buildx/build/`, `https://docs.docker.com/reference/dockerfile/`, `https://git-scm.com/docs/git-cherry-pick`, `https://git-scm.com/docs/git-config`, `https://git-scm.com/docs/git-diff`, `https://git-scm.com/docs/git-log`, `https://git-scm.com/docs/git-status`, `https://kubernetes.io/docs/reference/kubectl/`, `https://nginx.org/en/docs/beginners_guide.html`, `https://prometheus.io/docs/practices/histograms/`, `https://semver.org/`, `https://curl.se/docs/manpage.html`, `https://vite.dev/guide/env-and-mode.html`, `https://vite.dev/guide/features.html#glob-import`, `https://www.gnu.org/software/bash/manual/html_node/Bash-Variables.html`, `https://www.gnu.org/software/bash/manual/html_node/Positional-Parameters.html`, `https://www.gnu.org/software/bash/manual/html_node/Shell-Parameter-Expansion.html`, `https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_environment_variables`, `https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.management/get-childitem`, `https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.management/remove-item`

## Korpus Uji Stres Glosarium (`dataset/eval/glossary_stress.jsonl`)

Untuk mengaudit efektivitas seluruh **215** aturan glosarium v3.0 lintas 12 domain pada `server/app/data/glossary.json` secara terukur (1:1), digunakan korpus **`dataset/eval/glossary_stress.jsonl`** (**N = 215**, tepat satu segmen untuk setiap aturan `1..215`).

- **Format berkas:** JSONL `source` / `target` dengan metadata `id` (`glossary-1` s.d. `glossary-215`), `rule_index`, `rule_id`, `category`, `rule_note`, `target_term` (teks `replacement` persis dari `glossary.json`), dan `expected_glossary_target`.
- **Mekanisme pengujian deterministik (`G-Off` vs `G-On`):** Kolom `target` berisi bentuk terjemahan bahasa Indonesia pra-koreksi yang memuat pola salah terjemah pada masing-masing aturan, sedangkan `expected_glossary_target` menyimpan bentuk terminologi kanonik pasca-koreksi (terjamin `target_term in expected_glossary_target` dan `target_term not in target`). Saat dievaluasi dengan `scripts/run_eval.py --offline`:
  - **`G-Off` (`--no-glossary`):** `glossary_changed_count = 0/215`, akurasi istilah target `0/215 (0,00%)`, `mean_chrf = 80,28`, `mean_token_f1 = 82,90`, `mean_technical_preservation = 0,9953` (`token_regression_count = 1`, `qa_pass_rate = 100,00%`).
  - **`G-On` (default):** `glossary_changed_count = 215/215`, akurasi istilah target `215/215 (100,00%)`, `mean_chrf = 100,00`, `mean_token_f1 = 100,00`, `mean_technical_preservation = 1,0000` (`token_regression_count = 0`, `qa_pass_rate = 100,00%`).

## Korpus Penjaga Negatif Glosarium (`dataset/eval/glossary_negative_guards.jsonl`)

Untuk memastikan peningkatan aturan glosarium v3.0 (215 aturan, termasuk 65 aturan ber-`context_any`/`source_any` dan 56 aturan ber-`context_none`) tidak menyebabkan *false positive* atau merusak teks yang sudah benar, disediakan korpus **`dataset/eval/glossary_negative_guards.jsonl`** (**N = 200**, `neg-1` s.d. `neg-200`).

- **Komposisi kategori (200 item):**
  - `everyday_ambiguous` (**67**): istilah sehari-hari non-TI (diplomasi, medis, pertanian, kuliner, arsitektur, transportasi, keuangan, sastra) yang tidak boleh terubah.
  - `context_none_veto` (**50**): kasus adversarial yang sengaja menggabungkan kata pemicu `context_any`/`source_any` dengan kata veto `context_none` (terverifikasi 50/50 memicu veto `context_none`).
  - `valid_indonesian_tech` (**27**): frasa teknis bahasa Indonesia baku yang sudah tepat dan tidak boleh mengalami *over-correction*.
  - `protected_span_*` (**41**): pemicu glosarium di dalam span terproteksi (`protected_span_inline_code`: 7, `protected_span_fenced_code`: 7, `protected_span_url`: 7, `protected_span_placeholder`: 6, `protected_span_html_tag`: 6, `protected_span_cli_flag`: 5, `protected_span_mixed`: 3).
  - `protected_span_idempotency` (**15**): istilah kanonik pasca-koreksi (mis. `Retrieval-Augmented Generation (RAG)`, `Hot Module Replacement (HMR)`, `Cross-Site Scripting (XSS)`) yang harus tetap idempoten.
- **Verifikasi nol positif palsu (`pytest`):** Seluruh **200/200** item terverifikasi tidak berubah (`0` modifikasi) baik saat `GlossaryService.apply(target)` dipanggil tanpa `source_text` maupun dengan `source_text`.
