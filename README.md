# 🦎 RESTUAJI AIOPS V0.7 — Incident Response Copilot Lab

**SRE × Machine Learning × Incident Response × AI Research.**

> **Untuk pemula:** proyek ini seperti **ruang kontrol lalu lintas insiden**. Telemetry menunjukkan sesuatu yang rusak; RCA memberi dugaan penyebab; Priority Engine memberi urutan pekerjaan; **V0.6 mengelompokkan alarm berulang dan menemukan insiden terkait antarlayanan**; **V0.7 menyusun rencana respons berbasis bukti, approval demo dan simulasi yang tidak menyentuh server**. Semua datanya **fiktif**, di laptop sendiri. **Tidak bisa** mengendalikan server kantor.

**Portfolio pitch (EN):** A local-first, reproducible AIOps sandbox combining synthetic observability, an Isolation Forest detector, multi-source evidence-locked root-cause ranking, explainable impact-aware P0–P4 triage, and a V0.6 multi-service signal correlation fabric with alert deduplication, dependency-graph hypotheses, SQLite audit/recovery, operator lifecycle controls, structured feedback export, deterministic evaluation, **and a V0.7 evidence-locked, operator-reviewed response-planning dry-run copilot with Markdown postmortems**.

[**🦆 Tutorial V0.7 untuk pemula**](docs/V07_TUTORIAL.md) · [Arsitektur V0.7 + flowchart](docs/V07_ARCHITECTURE.md) · [API V0.7](docs/V07_API.md) · [Keamanan V0.7](docs/V07_SECURITY.md) · [Tes dan keterbatasan](docs/V07_TESTS.md) · [Verifikasi rilis](docs/RELEASE_V07.md)

[**Panduan V0.6 untuk pemula**](docs/V06_TUTORIAL.md) · [Panduan dasar observability](docs/BEGINNER_GUIDE.md) · [API V0.6](docs/V06_API.md) · [Rule dan kebijakan](docs/V06_POLICY.md) · [Metodologi benchmark](docs/V06_BENCHMARK.md) · [Keamanan](docs/SECURITY.md) · [Peta kode](docs/CODE_WALKTHROUGH.md) · [Arsitektur lengkap](docs/ARCHITECTURE.md) · [Changelog](CHANGELOG.md) · [Verifikasi rilis](docs/RELEASE_V06.md)

## 🔥 V0.7: apa yang benar-benar baru?

| Fitur | Fungsi | Batas tegas |
|---|---|---|
| Evidence-locked plans | SHA-256 checksum dari evidence, priority, status, RCA, dan konteks dampak | Hash bukan bukti kausal atau tanda tangan digital |
| Operator-reviewed plans | ACK dahulu, alasan wajib, P0 butuh risk acknowledgment | Approval **tidak** memverifikasi identitas atau RBAC |
| Safe recommendations | Satu sumber → diagnostik; topology corroborated → boleh ada **review proposal** | P0/risiko keamanan/data → **diagnostik saja**; tidak ada executor |
| Stale-plan safety | Alarm baru, perubahan prioritas atau resolusi menghanguskan plan lama | Harus membuat plan baru |
| Failure injection | Simulasi langkah gagal dan skip langkah berikutnya | Tidak pernah menjalankan command/rollback sebenarnya |
| Postmortem Markdown | Draft dari bukti + timeline + audit + ketidakpastian | Bukan laporan insiden production atau recovery verified |
| Persistence & metrics | Tabel SQLite `copilot_plans`/`copilot_audit`, metric bounded | Bukan tamper-evident audit store |
| Safety battery | 12 kasus deterministic, ditambah regresi pytest | **Bukan** benchmark akurasi RCA production |

### Flowchart singkat V0.7 (mudah dibaca)

```mermaid
flowchart TD
    A["V0.6 synthetic incident group"] --> B["Prepare evidence-locked plan"]
    B --> C{"RCA two-service corroborated?"}
    C -->|No| D["Only diagnostic steps"]
    C -->|Yes| E{"P0 / security / data-integrity risk?"}
    E -->|Yes| D
    E -->|No| F["Diagnostics + non-executable review proposal"]
    D --> G["Draft"]
    F --> G
    G --> H["Operator ACK and demo approval"]
    H --> I{"Evidence / priority unchanged?"}
    I -->|No| J["STALE: replan"]
    I -->|Yes| K["Pure dry-run simulation"]
    K --> L["SQLite audit + Markdown postmortem DRAFT"]
```

**Mencoba GUI:** `docker compose up -d --build` → `http://localhost:8000` → injeksikan skenario V0.6 → pilih grup → scroll ke **V0.7 · Response Copilot** → **Create response plan** → ACK di panel V0.6 → **Approve dry-run** → pilih failure injection → **Run pure simulation** → unduh postmortem. Tidak ada perintah yang dikirim ke infra mana pun.

**Bukti V0.7:** `python -m pytest -q` dan `python -m scripts.benchmark_v07`. Hasil kebijakan synthetic **12/12** pada authored fixtures; angka itu **bukan** efektivitas insiden di dunia nyata.

## ✨ Apa yang baru di V0.6?

| Kemampuan | Implementasi nyata | Batasannya |
|---|---|---|
| **Multi-service incident queue** | Lima service fiktif, banyak insiden bisa aktif bersamaan | Tidak membaca sistem sungguhan |
| **Correlation** | `correlation_key` + 120-second idle window (maks. episode 15m) + dependensi antar-service | Correlation **bukan** kausalitas |
| **Alert dedup** | Menggabungkan firing `service + kind` dalam 90 detik | Transport retry dengan `event_id` **tidak** dihitung dua kali |
| **Topology-aware hypothesis** | Kandidat upstream hanya jika ada sinyal dari service terdampak dan dependennya; offline runbook TF-IDF | Status selalu *hypothesis* / *unresolved*; runbook match bukan bukti |
| **Safety-first priority** | Menggunakan policy P0–P4 V0.5, mengambil urgency tertinggi dan menahan peak severity sampai resolved | P0 otomatis **tidak boleh** didowngrade atau disnooze |
| **Incident lifecycle** | Acknowledge, snooze 5–60 menit, resolve; alasan wajib + audit | Tidak mengirim paging atau menjalankan perbaikan |
| **Operator feedback** | Label TP/FP/unknown, confirmed root opsional, evaluasi terstruktur | Label sendiri **bukan** ground truth independen |
| **SQLite WAL + recovery** | Snapshot grup, ledger audit, idempotency map; restore saat restart | Hanya 100 grup, ledger terbaru 5.000 event |
| **GUI / Grafana** | Panel interaktif V0.6, queue, bukti, simulasi; 5 metrik Prometheus tambahan | UI lokal tanpa authentication |
| **Reproducible evaluation** | Pairwise grouping F1 vs baseline trace-only, fixed seed | Benchmark yang dirancang penulis sendiri |

> Lapisan **V0.3–V0.5 tetap ada**. V0.6 adalah modul korelasi multi-service baru di atasnya. Jangan menyamakan Isolation Forest (deteksi anomali), RCA V0.4 (dugaan root cause), dan korelasi V0.6 (pengelompokan firing). Itu tiga tugas berbeda.

## 🗺️ Flowchart sistem — dari alarm sampai operator

```mermaid
flowchart TD
    A["Klik skenario V0.6 di browser"] --> B["POST /api/v06/demo/{scenario}"]
    B --> C["Synthetic signal generator"]
    C --> D["Pydantic allowlist validation"]
    D --> E{"event_id sudah ada?"}
    E -->|Ya| F["Idempotent retry: abaikan"]
    E -->|Tidak| G{"Trace + waktu + dependency cocok?"}
    G -->|Ya| H["Gabungkan ke grup yang aktif"]
    G -->|Tidak| I["Buat grup baru"]
    H --> J{"Service + kind berulang?"}
    J -->|Ya, <=90 detik| K["Dedup alert; count++"]
    J -->|Tidak| L["Tambah signal:evidence ID"]
    I --> L
    K --> M["Topology hypothesis — belum pasti"]
    L --> M
    M --> N["V0.5 Priority Engine: P0–P4 (max urgency)"]
    N --> O["Snapshot + audit ke SQLite WAL"]
    O --> P["Queue + observability + GUI"]
    P --> Q{"Human decision"}
    Q --> R["Acknowledge / snooze non-P0 / resolve"]
    Q --> S["Feedback + confirmed root label"]
    R --> O
    S --> T["Read-only feedback dataset / evaluation"]
    classDef guard fill:#203c3a,stroke:#66dbc4,color:#ffffff
    class D,E,F,N guard
```

**Diagram keseluruhan**, termasuk arsitektur V0.5 yang tidak berubah:

```mermaid
flowchart LR
    subgraph OLD["V0.3–V0.5 · Existing single-workload lab"]
      X["Simulator metrics/events/logs/deployments"] --> Y["Isolation Forest + RCA"]
      Y --> Z["Offline runbooks + optional local SLM"]
      Y --> T0["Priority P0–P4"]
    end
    subgraph NEW["V0.6 · New multi-service lab"]
      A["Synthetic Alert Bundles"] --> B["Correlation + Dedup"]
      B --> C["Topology hypothesis"]
      B --> D["Priority P0–P4 + P0 gate"]
      C --> E["Operator Console"]
      D --> E
      E --> F["SQLite Audit + Feedback Dataset"]
    end
    X --> P["/metrics"]
    B --> P
    P --> G["Prometheus → Grafana"]
    X --> L["Alloy → Loki → Grafana"]
```

**Versi teks untuk semua terminal:**

```text
Browser --skenario--> Fake signals (frontend/gateway/payments/catalog/database)
                              |
                     Input validation (allowlist)
                              |
                     Retry key already seen? ---> YES: ignore
                              |
                             NO
                              v
                Trace + TTL + dependency graph
                     |                      |
                 group exists          new group
                     +----------+-----------+
                                v
                       Dedup 90 seconds
                                |
                Evidence ledger + root hypothesis
                                |
                P0-P4 triage (highest urgency)
                                |
       +------------------------+--------------------+
       |                        |                    |
    Web queue             SQLite WAL audit      Prometheus/Grafana
       |
       +--> human ack / snooze / resolve / feedback
                 (no production automation)
```

## 🚀 1. Quick start — 4 perintah

**Butuh:** Docker Engine atau Docker Desktop, Docker Compose v2, minimal ~4 GB RAM untuk seluruh stack. Tidak perlu GPU, cloud, token AI, atau Kubernetes.

```bash
unzip restuaji-aiops-v0.6.zip
cd restuaji-aiops
cp .env.example .env
# UBAH GRAFANA_ADMIN_PASSWORD di .env sebelum menyalakan lab
docker compose config
docker compose up -d --build
```

Buka **http://127.0.0.1:8000** untuk GUI. Di bagian paling atas ada **V0.6 Signal Correlation Fabric**, di bawahnya tetap ada demo V0.5. Grafana di **http://127.0.0.1:3000**, Prometheus di **http://127.0.0.1:9090**, Swagger API di **http://127.0.0.1:8000/docs**. Semua port bind `127.0.0.1`—**jangan** dipublikasikan ke internet karena tidak ada autentikasi aplikasi.

### 2. Demo untuk portofolio (langsung klik di GUI)

| Tombol | Apa yang terlihat | Poin demonstrasi |
|---|---|---|
| **Database dependency cascade** | 12 firing, 1 grup, 8 dedup, dugaan root `database` | Propagasi dependensi + hypothesis-only RCA |
| **20 repeated alerts** | 20 firing, 1 signal unik, 19 dedup | Noise reduction dari alert storm |
| **Unrelated sibling failures** | Dua grup walau key sama | Tidak asal merge karena trace sama |
| **P0 impact (what-if)** | P0 walau root unresolved | Dampak dan keamanan > kepastian RCA |

Pilih salah satu grup, cek **signal ledger**, **root hypothesis**, **audit history**, lalu coba **Acknowledge** → **Snooze** (selain P0) → **Resolve**, atau buat **feedback label**. Coba ubah perkiraan pengguna terdampak; nilai itu hanya input operator dan bukan observasi pengguna sungguhan.

### 3. Terminal-only / cURL

```bash
# Inject satu paket sintetik
curl -fsS -X POST http://127.0.0.1:8000/api/v06/demo/database_cascade
# Semua grup diurutkan menurut urgency
curl -fsS http://127.0.0.1:8000/api/v06/queue
# Sumber kebijakan dan topologi transparan
curl -fsS http://127.0.0.1:8000/api/v06/policy
curl -fsS http://127.0.0.1:8000/api/v06/topology
# Statistik termasuk dedup dan dataset feedback (read-only)
curl -fsS http://127.0.0.1:8000/api/v06/stats
curl -fsS http://127.0.0.1:8000/api/v06/evaluation
```

Contoh body untuk satu firing manual **hanya sintetis** (tidak bisa mengirim shell command atau cloud credentials sebagai field):

```bash
curl -sS -X POST http://127.0.0.1:8000/api/v06/signals \
  -H 'Content-Type: application/json' \
  -d '{"source":"synthetic","service":"gateway","kind":"upstream_timeout", "correlation_key":"demo-01", "event_id":"demo-event-001","metrics":{"error_rate":0.2,"latency_ms":850}}'
```

`event_id` yang sama dikirim dua kali hanya dihitung sekali. Contoh endpoint human decision, error handling, dan skema JSON: [docs/V06_API.md](docs/V06_API.md).

## 🧪 Test suite dan benchmark

Python **3.12+** untuk local test (Docker image memakai Python 3.12):

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m scripts.benchmark_v06 --seed 606 --repeats 12 --output docs/benchmark-v06.json
python -m scripts.benchmark_v04 --seed 4242 --repeats 12 --output docs/benchmark-v04.json
```

**Benchmark V0.6 (204 firing sintetis, 12 ulangan, fixed seed 606):**

| Episode grouping, pairwise F1 | Naive trace-only | V0.6 dependency + time |
|---|---:|---:|
| **F1** | **0.8871** | **0.9910** |
| Precision | 0.8088 | 1.0000 |
| Recall | 0.9821 | 0.9821 |
| False-positive pairs | 156 | 0 |
| False-negative pairs | 12 | 12 |

**Jangan pakai angka ini sebagai klaim produksi.** F1 mengukur pengelompokan dua firing menjadi episode yang sama, **bukan** kualitas ML anomaly detection atau akurasi root cause. Dataset kecil, seluruhnya sintetis, dan menggunakan graf dependensi yang sama dengan sistem. Missing correlation key tetap mengakibatkan 12 false-negative pairs. Hasil lengkap: [docs/benchmark-v06.json](docs/benchmark-v06.json) dan [penjelasan metodologi](docs/V06_BENCHMARK.md).

**Benchmark V0.4 lama tetap disediakan** di `docs/benchmark-v04.json`: itu menguji tugas berbeda (ranking RCA), jangan dibandingkan langsung dengan pairwise grouping F1 V0.6.

## 🗂️ Code map — baca dari sini kalau baru kenal proyek

| File | Pertanyaan yang dijawab |
|---|---|
| `app/main.py` | Endpoint API apa yang dipanggil browser? |
| `app/demo_v06.py` | Bagaimana 4 paket alarm fiktif dibuat? |
| `app/correlation.py` | **Inti V0.6:** validasi, correlation, dedup, topology, P0 gate, lifecycle, SQLite |
| `app/policy_v06.json` | Dependensi service dan window berapa detik? |
| `app/priority.py` | Rumus bisnis P0–P4 yang dipakai bersama V0.5/V0.6 |
| `app/engine.py` | Simulator observability single-workload V0.5 (masih hidup) |
| `app/detection.py` | Isolation Forest dan sinyal threshold |
| `app/rca.py` | Evidence-backed RCA legacy multi-source |
| `app/retrieval.py` | Pencarian runbook offline |
| `app/slm.py` | Ringkasan local SLM, fallback, evidence validation |
| `app/static/v06.js` | **V0.6 UI**: fetch queue, inspect, human decisions |
| `app/static/app.js` | Dashboard observability + RCA V0.5 |
| `scripts/benchmark_v06.py` | Dataset berlabel, baseline naif, pairwise metrics |
| `tests/test_v06.py` | Safety & regression tests paling penting V0.6 |
| `compose.yaml` | Bagaimana service lab terhubung di Docker |

**Bacaan line-by-line:** [docs/CODE_WALKTHROUGH.md](docs/CODE_WALKTHROUGH.md) dan [V0.6 tutorial](docs/V06_TUTORIAL.md).

## 🔐 Security, storage, dan scope

**Peak severity latch:** jika sebuah grup pernah otomatis P0, firing berikutnya yang terlihat lebih sehat tidak serta-merta menurunkan prioritas. Detail grup menampilkan `current_auto_level` dan `peak_auto_level`. Peak baru hilang saat episode diselesaikan dan episode berikutnya dibuat. Ini safety default lab, bukan rekomendasi SLA universal. Runbook yang tampil adalah pencarian TF-IDF lokal dengan file citation, bukan hasil diagnosis kausal.


- Input **hanya** mengizinkan `source="synthetic"`, lima service dan lima jenis sinyal; field ekstra ditolak dengan HTTP 422. Tak ada `kubectl`, shell execution, Docker socket, cloud SDK, credential scanner, dan autonomous remediation.
- `AIOPS_V06_DB=/var/aiops/v06-correlation.sqlite3` di Docker Compose menggunakan named volume `telemetry_logs`. SQLite WAL memulihkan state saat restart; `docker compose down -v` akan **menghapus volume** dan hasil demo.
- Audit tersimpan lokal, tetapi **tanpa authn/authz** dan tidak tamper-proof terhadap pemilik host. Batasi mesin / akses; jangan host untuk pengguna lain tanpa security hardening.
- Engine menyimpan maks. 100 grup dan tidak membuang grup aktif diam-diam; jika kapasitas penuh, ingest akan ditolak. SQLite menyimpan sampai 5.000 audit rows + 1.000 idempotency IDs untuk lab.
- AI tidak boleh mengirim aksi. Root cause V0.6 adalah **hypothesis by topology**, bukan verifikasi kausal; SLM V0.5 hanya menghasilkan ringkasan, bukan executor.
- Feedback evaluation dari operator tidak otomatis dipakai train model. Akurasi tanpa konfirmasi root akan ditampilkan **null**, bukan angka palsu.
- Health check `GET /healthz`; seluruh stack bind localhost-only. Pengujian Docker end-to-end memerlukan Docker di komputer pengguna.

Lihat [docs/SECURITY.md](docs/SECURITY.md) dan [docs/V06_POLICY.md](docs/V06_POLICY.md) untuk detail threat model, dampak blast radius, prioritas, penanganan out-of-order, dan keterbatasan.

## 🧯 Troubleshooting singkat

| Gejala | Periksa |
|---|---|
| Port 8000/3000 sudah dipakai | `docker compose ps`, cek pemakai port lokal, jangan mengganti bind ke `0.0.0.0` |
| GUI tidak memuat V0.6 | `docker compose logs --tail=100 aiops-api`; hard refresh browser; cek `/api/v06/policy` |
| Database error | Pastikan volume `/var/aiops/` writable dan disk tidak penuh |
| Grafana kosong | `/metrics`, Prometheus `/targets`, dan `docker compose logs prometheus` |
| Loki kosong | Klik skenario **V0.5** untuk mengisi JSONL; pipeline lama tetap berjalan |
| Local SLM tidak terhubung | Lihat `.env`, LM Studio URL/model, dan `docs/SECURITY.md`; **opsional** |
| Topology hypothesis `unresolved` | Satu service atau bukti upstream belum ada; normal, bukan kegagalan UI |
| Banyak grup terpisah | Tidak ada correlation key, service sibling tidak berkaitan, atau window >120 detik |
| P0 tidak bisa snooze | **Disengaja**. Safety policy melarangnya. |

```bash
# Berhentikan lab tanpa menghapus database/volume
 docker compose down
# Hapus total seluruh volume demo termasuk SQLite, Grafana dan logs (destruktif!)
# docker compose down -v
```

## Roadmap setelah V0.6

V0.7 yang paling masuk akal: replay real trace yang **disanitasi dan diizinkan**, RCA evaluation buta (holdout), time-window adaptation dengan data shift, RBAC/audit hardening, dan event-driven notification **approval-only**. Tidak ada auto-remediation sampai reliability dan keselamatan terbukti pada lingkungan lab terisolasi.

MIT License. Semua runbook, policies, data, dan metrik dalam proyek ini adalah contoh edukasi, bukan standar SLA atau kebijakan organisasi.
