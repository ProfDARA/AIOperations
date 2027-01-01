# 🦎 Restuaji AIOps V0.4 — Incident Intelligence Engine

**Local-first · Synthetic-only · Evidence-backed investigation · No automatic remediation**

> **Untuk pemula:** program ini membuat insiden **palsu**, mengumpulkan **empat jenis bukti**, memberi skor anomali, mengurutkan dugaan penyebab, lalu mengusulkan pemeriksaan manual. Ini bukan robot yang memperbaiki production.
>
> **Portfolio pitch (EN):** A reproducible AIOps lab with multi-source evidence fusion, explainable root-cause ranking, offline runbook retrieval, optional local SLM summaries with citation validation, and stress benchmarking against a frozen legacy baseline.

**Mulai di sini:** [Cara menjalankan](#-menjalankan-dari-nol) · [Flowchart](#-flowchart-sistem) · [Peta kode](#-peta-kode-untuk-noob) · [Pengujian](#-tes--benchmark) · [Arsitektur](docs/ARCHITECTURE.md) · [Panduan pemula](docs/BEGINNER_GUIDE.md) · [Walkthrough kode](docs/CODE_WALKTHROUGH.md) · [Riset](docs/RESEARCH.md) · [Safety](docs/SECURITY.md)

## 🧠 Fitur V0.4

| Layer | Teknologi | Fungsinya |
|---|---|---|
| Synthetic telemetry | Python + FastAPI | Memproduksi metrics, Kubernetes-like events, app logs, deployment records |
| Anomaly detection | scikit-learn Isolation Forest | Menandai metrik yang tidak biasa; **tidak** menebak penyebab |
| Evidence fusion / RCA | Aturan transparan, multi-source | Merangking hipotesis dengan **evidence ID** seperti `metric:memory_pct`, `event:0`, `log:0` |
| Runbook search | TF-IDF + cosine similarity | Mencari dokumen lokal `.md`; setiap hasil punya file citation |
| Optional local SLM | OpenAI-compatible LM Studio endpoint | Merangkum bukti dengan JSON terstruktur; evidence ID diverifikasi, kegagalan fallback |
| Observability | Prometheus, Alloy, Loki, Grafana | Metrik dan log lab dalam dashboard |
| Web GUI | HTML, CSS, JS vanilla | Injeksi insiden, ranked hypotheses, evidence ledger, timeline, runbook |
| Research | Script benchmark deterministik | Compare frozen V0.3 rules vs V0.4 dalam 8 kondisi rusak/noisy |

**Dibanding V0.3:** sekarang RCA membaca 4 jenis data; tidak lagi bergantung hanya pada event reason. Insiden tanpa bukti independen diberi hasil `unresolved`. Tidak ada konektor production, OTLP traces, action executor, maupun autonomous remediation pada V0.4.

## 🗺️ Flowchart sistem

```mermaid
flowchart TD
    USER["Klik simulasi di GUI"] --> API["FastAPI /api/demo"]
    API --> GEN["Synthetic incident generator"]
    GEN --> MET["Metrics"]
    GEN --> EVT["Kubernetes-like events"]
    GEN --> LOG["Application logs"]
    GEN --> DEP["Deployment timeline"]
    MET --> ML["Isolation Forest · anomaly scoring"]
    ML --> FUSION["Evidence fusion · ranked RCA"]
    EVT --> FUSION
    LOG --> FUSION
    DEP --> FUSION
    FUSION --> RB["Offline TF-IDF runbook retrieval"]
    RB --> RESULT["Hypotheses + evidence IDs + citations"]
    RESULT --> GUI["Investigation dashboard"]
    RESULT -.-> SLM["Optional local SLM · read-only JSON"]
    SLM -.-> GUI
    MET --> PROM["/metrics → Prometheus"]
    LOG --> ALLOY["JSONL → Alloy → Loki"]
    EVT --> ALLOY
    PROM --> GRAF["Grafana"]
    ALLOY --> GRAF
    classDef optional stroke-dasharray:5 5
    class SLM optional
```

**Versi ASCII** jika Mermaid tidak muncul:

```text
   [UI tombol skenario]
           ↓
   [Simulator buatan]
       ↙   ↓   ↘
   metrics events app logs ---- deployments
       ↓     ↓      ↓               ↓
  Isolation Forest  ───────→  evidence fusion
                              ↓   (ranked RCA + evidence ID)
                    local runbook retrieval
                              ↓
                        investigation GUI
                              ↘  optional local SLM

   /metrics → Prometheus ─┐
   JSONL → Alloy → Loki ──┴→ Grafana
```

Flowchart lebih mendetail (activity, RCA dan batas kepercayaan) ada di [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## 🚀 Menjalankan dari nol

**Syarat:** Docker Desktop/Engine + Compose v2; sekitar 4 GiB RAM ideal untuk stack. GPU tidak wajib. Tidak butuh akses Kubernetes atau cloud.

```bash
cd restuaji-aiops
cp .env.example .env
# EDIT .env dan ganti GRAFANA_ADMIN_PASSWORD

docker compose config
docker compose up -d --build
docker compose ps
```

Buka **http://127.0.0.1:8000** dan klik `ExternalSecret failure`, `OOMKilled`, `CrashLoopBackOff`, atau `Upstream timeout`. Lihat panel **Ranked hypotheses**, **Evidence ledger**, **Runbook matches**, dan **Incident timeline**. Klik **Summarize with local SLM** untuk melihat ringkasan deterministik jika belum ada model. Panel paling bawah menampilkan benchmark sintetis dari artefak JSON yang dibekukan, bukan menghitung model ulang tiap refresh.

| Alamat | Layanan |
|---|---|
| `http://127.0.0.1:8000` | GUI + API |
| `http://127.0.0.1:8000/docs` | Swagger API |
| `http://127.0.0.1:3000` | Grafana (password dari `.env`) |
| `http://127.0.0.1:9090` | Prometheus |

**Penting:** port dibatasi `127.0.0.1`. Lab tidak punya autentikasi API; **jangan expose ke publik**. Docker Compose end-to-end belum dijalankan di lingkungan pembuatan paket; cek di PC sendiri.

### Contoh request tanpa UI

```bash
curl -fsS -X POST http://127.0.0.1:8000/api/demo/oomkill
curl -fsS http://127.0.0.1:8000/api/incidents
curl -fsS 'http://127.0.0.1:8000/api/runbooks/search?q=memory%20OOMKilled'
curl -fsS http://127.0.0.1:8000/healthz
```

Benchmark frozen di GUI berasal dari `GET /api/benchmark` (file `docs/benchmark-v04.json`). API untuk melihat detail insiden: `GET /api/incidents/{id}`. Ringkasan read-only: `POST /api/incidents/{id}/summarize`. Model SLM tidak boleh memberi perintah execution.

### Menambahkan LM Studio lokal (opsional)

Jalankan model lokal yang menyediakan OpenAI-compatible endpoint pada host (contoh LM Studio). Isi `.env`:

```dotenv
LLM_BASE_URL=http://host.docker.internal:1234/v1
LLM_MODEL=your-loaded-model-id
LLM_ALLOW_REMOTE=0
```

Lalu `docker compose up -d --force-recreate aiops-api`. Nama model harus sama dengan ID pada server lokal. `LLM_BASE_URL` kosong = fallback non-LLM. Host diizinkan default: `localhost`, `127.0.0.1`, `host.docker.internal`, `lmstudio`, `::1`. Koneksi model eksternal **dinonaktifkan secara default**; jangan kirim log rahasia ke endpoint eksternal. Model menghasilkan JSON terstruktur dan evidence ID yang tidak dikenal akan ditolak, tetapi validasi ID **tidak menjamin isi kalimatnya benar**.

## 🗂️ Peta kode untuk noob

| File | Baca ketika ingin memahami… |
|---|---|
| `app/main.py` | Endpoint browser dan API; flow `POST` → engine → `GET` |
| `app/engine.py` | Simulator, 4 jenis sinyal, history, timeline, JSONL |
| `app/detection.py` | Isolation Forest dan threshold flags |
| `app/rca.py` | Mengapa hipotesis menang, bagaimana evidence ID dibuat |
| `app/retrieval.py` | TF-IDF search, ranking runbook dan sitasi dokumen |
| `app/slm.py` | Local SLM, pembatasan endpoint, cek JSON dan citation IDs |
| `app/static/` | Dashboard (tanpa build frontend atau Node dependency) |
| `docs/runbooks/*.md` | Runbook yang bisa dibaca dan diedit manusia |
| `scripts/benchmark_v04.py` | Kasus stress, pembanding lama vs baru, metrik |
| `tests/` | Spesifikasi perilaku dan regresi |
| `compose.yaml` | 5 container serta network/volume lokal |

**Walkthrough line-by-line**: [docs/CODE_WALKTHROUGH.md](docs/CODE_WALKTHROUGH.md).

## 🧪 Tes & benchmark

Dari root repo dengan Python 3.12+:

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m scripts.benchmark_v04 --seed 4242 --repeats 12 --output docs/benchmark-v04.json
```

**Pengukuran lokal di paket ini (sintetis, 384 known + 96 unknown):**

| Pengukuran | Baseline V0.3 | V0.4 |
|---|---:|---:|
| RCA Top-1, 8 kondisi | 50.52% | 86.72% |
| V0.4 Top-3 candidate recall | — | 100% |
| Unknown-case abstention | — | 100% |

**Jangan gunakan angka ini sebagai klaim kemampuan production.** Sintetis, scenario family dan rule sama-sama dibuat penulis, dan Top-3 menghitung kandidat yang belum memenuhi syarat bukti independen. Kondisi sengaja memuat event/log hilang, missing metrics, misleading event, rollout distractor, dan mixed signals. Lihat [docs/BENCHMARK_V04.md](docs/BENCHMARK_V04.md), [hasil JSON](docs/benchmark-v04.json) dan [metodologi riset](docs/RESEARCH.md).

## 🧯 Troubleshooting cepat

| Gejala | Pemeriksaan |
|---|---|
| GUI tidak bisa dibuka | `docker compose ps`, `docker compose logs --tail=100 aiops-api` |
| Port 8000/3000 bentrok | Matikan service lokal yang memakai port tersebut |
| Grafana kosong | Cek Prometheus `http://127.0.0.1:9090/targets`, tunggu beberapa scrape |
| Loki belum menerima log | Klik skenario dulu; `docker compose logs --tail=100 alloy loki` |
| SLM selalu fallback | Pastikan LM Studio aktif, model ID sesuai, endpoint dapat diakses container |
| SLM endpoint blocked | Gunakan local host yang terdaftar; cek `LLM_BASE_URL` |
| README mermaid tidak tampil | Gunakan versi teks, atau buka di viewer Markdown dengan Mermaid |

## 🔐 Safety dan batas ilmiah

- Semua sumber insiden buatan; **tidak membaca atau memperbaiki cluster asli**.
- Tidak ada `kubectl`, Docker socket, cloud credentials, tool calling, atau auto-remediation.
- Evidence ID memastikan penunjukan record, **bukan** pembuktian hubungan sebab-akibat.
- TF-IDF lexical retrieval bukan semantic embedding/RAG tingkat lanjut.
- Untuk production perlu authn/authz, per-service data permissions, PII/secret redaction, correlation windows, traced provenance, dan validasi pada incident nyata.

[Threat model](docs/SECURITY.md) · [Arsitektur](docs/ARCHITECTURE.md) · [Riset](docs/RESEARCH.md) · [MIT License](LICENSE)
