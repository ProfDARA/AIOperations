# Restuaji AIOps — Incident Intelligence Engine

**V0.3 · Portfolio lab · Local-first · Synthetic-only · No automatic remediation**

> **One-line pitch (EN):** A reproducible, local AIOps sandbox combining SRE observability, unsupervised anomaly detection, evidence-backed incident investigation, and optional local-LLM summarization.
>
> **Bahasa kadal:** Kita bikin insiden palsu → baca metrik dan event → cari tanda anomali → susun hipotesis penyebab → tampilkan bukti dan langkah pemeriksaan. **Tidak menyentuh server asli.**

**Navigasi pemula:** [Mulai dalam 5 menit](#mulai-dari-nol) · [Flowchart](#flowchart-sistem) · [Coba satu insiden](#simulasi-pertama-tanpa-hafal-command) · [Di mana kodenya?](#peta-kode) · [Troubleshooting](#kalau-error) · [Panduan kode](docs/CODE_WALKTHROUGH.md) · [Arsitektur lengkap](docs/ARCHITECTURE.md) · [Panduan pemula](docs/BEGINNER_GUIDE.md)

## Ini proyek apa?

| Komponen | Tugas | Contoh output |
| --- | --- | --- |
| **Simulator** | Menghasilkan metrik dan event Kubernetes **palsu** | `OOMKilled`, kenaikan memory |
| **Anomaly detector** | Menandai pola metrik yang berbeda dari baseline sehat | `is_anomaly: true` |
| **RCA (root cause analysis)** | Membuat *hipotesis*, bukti, dan daftar pemeriksaan | Dugaan memory limit terlampaui |
| **Observability** | Menyimpan metrik dan log untuk ditelusuri | Prometheus, Loki, Grafana |
| **Local SLM (opsional)** | Mengubah analisis menjadi ringkasan bahasa manusia | Ringkasan investigasi, **bukan eksekusi** |
| **Web GUI** | Menjalankan simulasi dan membaca hasil lewat browser | `http://127.0.0.1:8000` |

**Penting:** Ini demo pembelajaran/portofolio, bukan solusi production. Deteksi memakai **Isolation Forest**, RCA memakai **aturan berbasis bukti**, dan SLM **tidak** menentukan ground truth atau menjalankan perintah. Ada empat jenis insiden + mode sehat. Versi ini **belum** menerima log cluster Kubernetes nyata, belum punya tracing, dan belum punya auto-remediation.

## Flowchart sistem

Diagram ini bisa dirender otomatis oleh GitHub (Mermaid). **Baca dari atas ke bawah.** Garis putus-putus artinya fitur opsional.

```mermaid
flowchart TD
    U["User klik insiden di Web GUI"] --> API["FastAPI /api/demo/{scenario}"]
    API --> GEN["Synthetic Telemetry Engine"]
    GEN --> MET["Metrik CPU / memori / error / latency"]
    GEN --> EVT["Event & log JSONL"]
    MET --> ML["Isolation Forest + aturan threshold"]
    ML --> RCA["RCA: cocokkan event + metrik"]
    EVT --> RCA
    RCA --> OUT["Hipotesis + bukti + runbook"]
    OUT --> UI["Incident Console"]
    OUT -.-> LLM["Local SLM, opsional"]
    LLM -.-> UI
    MET --> PROM["Prometheus scrape /metrics"]
    EVT --> ALLOY["Grafana Alloy tail file"]
    ALLOY --> LOKI["Loki simpan log"]
    PROM --> GRAF["Grafana dashboards"]
    LOKI --> GRAF
    classDef optional stroke-dasharray: 5 5
    class LLM optional
```

**Versi teks**, kalau Markdown viewer tidak mendukung Mermaid:

```text
Klik simulasi → generator metrik + event → deteksi anomali → RCA → console
                      │                                  └─→ SLM lokal (opsional)
                      ├─→ /metrics → Prometheus → Grafana
                      └─→ JSONL → Alloy → Loki → Grafana
```

Alur detail dan diagram keputusan RCA tersedia di [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Mulai dari nol

**Prasyarat:** Docker Engine/Desktop + Docker Compose v2, koneksi internet untuk menarik image saat pertama kali, RAM idealnya **≥4 GiB** untuk stack observability. Tidak memerlukan GPU, CUDA, Kubernetes, maupun akun cloud.

**1. Masuk ke folder proyek** (folder yang berisi `compose.yaml`):

```bash
cd restuaji-aiops
```

**2. Buat konfigurasi pribadi** (jangan unggah `.env` ke GitHub):

```bash
cp .env.example .env
```

Buka `.env` lalu ganti `GRAFANA_ADMIN_PASSWORD` dengan password lokal yang unik. `LLM_BASE_URL` dan `LLM_MODEL` boleh tetap kosong.

**3. Nyalakan stack:**

```bash
docker compose config            # validasi YAML dan environment
docker compose up -d --build     # build API, jalankan 5 service
```

**4. Periksa kontainer:**

```bash
docker compose ps
curl -fsS http://127.0.0.1:8000/healthz
```

Jika sehat, buka alamat berikut:

| Alamat | Apa yang dilihat? |
| --- | --- |
| **http://127.0.0.1:8000** | **GUI utama**: suntik insiden & investigasi |
| http://127.0.0.1:3000 | Grafana: grafik metrik/log (login dari `.env`) |
| http://127.0.0.1:9090 | Prometheus: query metrik mentah |
| http://127.0.0.1:8000/docs | Dokumentasi API interaktif (Swagger) |

> **Kenapa localhost?** Port sengaja di-bind ke `127.0.0.1` untuk lab pribadi. API demo **tidak punya autentikasi** dan **tidak boleh** diekspos ke internet.

## Simulasi pertama tanpa hafal command

1. Buka **http://127.0.0.1:8000**.
2. Klik tombol **ExternalSecret failure**. Ini **bukan** melakukan perubahan ke Kubernetes; hanya menghasilkan data palsu.
3. Amati **error rate**, **jumlah ready pods**, dan indikator **ML DETECTOR**.
4. Klik item baru di **Incident ledger** → baca **hypothesis**, **why**, dan **suggested verification**.
5. Buka Grafana → panel Restuaji AIOps / Explore → lihat metrik dan event `UpdateFailed`.
6. Klik **Return healthy** untuk menghentikan skenario. Skenario juga pulih otomatis setelah sekitar 45 detik.

Contoh RCA yang ingin ditemukan:

```text
EVENT     UpdateFailed: ClusterSecretStore ... is not ready
METRIC    secret_ready = 0; ready_pods = 2; error_rate naik
DETECTOR  anomali pada sampel saat ini
RCA       hipotesis: external secret store not ready
RUNBOOK   cek readiness, controller event, akses provider (tanpa print secret)
```

> **Perhatikan:** Label `scenario_label_for_evaluation_only` ada di penyimpanan insiden agar benchmark dapat mengecek jawaban. Label tersebut **tidak dikirim ke fungsi detector/RCA maupun prompt SLM**. Status anomali juga tidak sama dengan kepastian penyebab.

### Mau lewat terminal?

```bash
# Mulai insiden sintetis
curl -fsS -X POST http://127.0.0.1:8000/api/demo/oomkill

# Daftar insiden terbaru
curl -fsS http://127.0.0.1:8000/api/incidents

# Lihat metrik format Prometheus
curl -fsS http://127.0.0.1:8000/metrics | grep aiops_demo

# Pulihkan skenario
curl -fsS -X POST http://127.0.0.1:8000/api/demo/healthy
```

### Query observability

Prometheus / Grafana (PromQL):

```promql
aiops_demo_memory_pct
aiops_demo_error_rate
aiops_demo_anomaly
aiops_demo_secret_ready
```

Grafana Explore → datasource **Loki** (LogQL):

```logql
{job="aiops-demo"} |= "UpdateFailed"
```

Grafana mungkin memerlukan beberapa interval scrape (5 detik) sebelum data terlihat. **Metrik `/metrics` di-scrape Prometheus secara langsung; Alloy hanya mengirim file log ke Loki** pada V0.3.

## Peta kode

| File/folder | Untuk apa? | Mulai baca dari... |
| --- | --- | --- |
| `app/engine.py` | Mesin simulasi, event JSONL, history, Prometheus gauges | `TelemetryEngine.inject()` → `tick()` |
| `app/detection.py` | Training baseline sehat + Isolation Forest + threshold | `AnomalyDetector.score()` |
| `app/rca.py` | Pemetaan event/metrik ke hipotesis + runbook | `investigate()` |
| `app/main.py` | Endpoint FastAPI, background tick, ringkasan SLM | `create_app()` |
| `app/static/` | HTML, CSS, JavaScript dashboard | `app.js`: `refresh()` |
| `observability/` | Prometheus, Loki, Alloy, Grafana provisioning | `config.alloy` / `prometheus.yml` |
| `scripts/benchmark.py` | Sanity benchmark sintetis | `run_benchmark()` |
| `tests/` | Pengujian API, detector, RCA, konfigurasi | `test_api.py` |
| `docs/` | Penjelasan desain, alur kode, metode riset | [CODE_WALKTHROUGH](docs/CODE_WALKTHROUGH.md) |
| `compose.yaml` | Menghubungkan semua kontainer | service `aiops-api` |

**Cara membaca satu request tanpa bingung:** `app.js` mengirim `POST` → `main.py` memanggil `engine.inject()` → `engine.tick()` menghitung metrik dan skor → `rca.investigate()` membuat hipotesis → API mengirim JSON → `app.js` merender. [Lihat walkthrough per fungsi](docs/CODE_WALKTHROUGH.md).

## Bagaimana bagian "AI" bekerja?

**Deteksi (ML):** `AnomalyDetector` berlatih dari 1.000 sampel sintetis sehat. `StandardScaler + IsolationForest` mencari pola tidak lazim. `score > 0` berarti dianggap anomali oleh model. Ada threshold terpisah seperti `memory_pct >= 90` untuk memberi indikator yang bisa diperiksa manusia; output rule tidak otomatis mengganti keputusan model.

**Investigasi (RCA):** `investigate()` mengecek reason event (`OOMKilled`, `BackOff`, `UpdateFailed`, `UpstreamTimeout`) **bersama metrik**. Bila bukti tidak cukup, RCA mengembalikan `unresolved`, bukan mengarang diagnosis. Nilai `confidence` **heuristik buatan tangan**, **bukan probabilitas terkalibrasi**.

**SLM opsional:** Bisa meminta ringkasan bahasa alami melalui endpoint lokal yang kompatibel dengan OpenAI Chat Completions (misalnya LM Studio). **SLM tidak menjalankan remediasi**. Jika belum tersedia, API mengembalikan ringkasan deterministik.

## Menggunakan LM Studio (opsional)

1. Jalankan server lokal LM Studio dan load model kuantisasi yang muat di perangkatmu.
2. Isi `.env` dengan **ID model yang benar**:

```dotenv
LLM_BASE_URL=http://host.docker.internal:1234/v1
LLM_MODEL=isi-model-id-yang-ada-di-LM-Studio
```

3. `docker compose up -d --force-recreate aiops-api`.
4. Klik insiden lalu klik **Summarize with local SLM**.

> `host.docker.internal` tersedia di Docker Desktop dan dikonfigurasi via `extra_hosts` untuk Docker Engine yang mendukung `host-gateway`; pastikan LM Studio dapat menerima request dari kontainer. Jangan arahkan `LLM_BASE_URL` ke endpoint cloud berbayar bila ingin menjaga demo tetap lokal. Teks log harus diperlakukan sebagai **untrusted input**.

## Tes dan evaluasi

```bash
# Bila memakai Python lokal:
python3 -m venv .venv
source .venv/bin/activate       # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
python -m pytest -q
python -m scripts.benchmark --repeats 25 --output docs/benchmark-results.json
```

**Peringatan metodologis:** Benchmark ini hanya membuktikan pipeline berjalan pada **data sintetis sederhana**. `reason` event sudah memberi petunjuk kuat tentang kelas penyebab, sehingga skor tinggi atau sempurna **tidak boleh dipromosikan** sebagai akurasi root cause di production. Untuk evaluasi ilmiah: [docs/RESEARCH.md](docs/RESEARCH.md).

## Kalau error

| Gejala | Cek ini dulu |
| --- | --- |
| `docker: command not found` | Install Docker; cek `docker --version` dan `docker compose version`. |
| `port is already allocated` | Port `8000`, `3000`, atau `9090` sedang dipakai aplikasi lain; hentikan layanan bentrok. |
| UI menampilkan connection issue | `docker compose ps` dan `docker compose logs --tail=80 aiops-api`. |
| Grafana kosong | Tunggu >10 detik, pilih time range **Last 15 minutes**, cek Prometheus targets dan datasource Grafana. |
| Loki tidak ada event | Klik skenario dulu; cek `docker compose logs alloy loki`; pastikan volume telemetry terpasang. |
| Ringkasan SLM fallback | Normal jika belum dikonfigurasi; cek `LLM_BASE_URL`, `LLM_MODEL`, dan konektivitas host kontainer. |
| Error `ModuleNotFoundError` | Aktifkan venv lalu `pip install -r requirements-dev.txt`. |

Mode tanpa Docker (hanya API + UI, **tanpa** Grafana/Prometheus/Loki):

```bash
AIOPS_LOG_FILE=./var/events.log uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Lihat log kontainer: `docker compose logs -f --tail=80`. Matikan: `docker compose down`. Hapus **seluruh volume data lab**: `docker compose down -v` (**permanen untuk volume demo**).

## Batas keamanan & rencana versi

- Tidak memakai kredensial cluster/cloud, tidak me-mount Docker socket, tidak ada auto-remediation, dan tidak ada operasi yang memodifikasi infrastruktur.
- Semua data/log dibuat secara sintetis; **jangan** mengunggah log pelanggan atau rahasia perusahaan ke portofolio.
- API demo belum diautentikasi. Jangan port-forward ke jaringan publik atau mengeksposnya melalui proxy publik.
- Demo mengandalkan satu proses API; incident ledger berada di memori dan hilang jika restart. File event tetap berada di volume log saat memakai Docker.
- Konfigurasi Docker **belum diuji end-to-end di lingkungan pembuatan artefak**. Jalankan smoke test sendiri sebelum membuat video publik.

**Roadmap:** V0.4 — bukti yang lebih noisy + test leakage + SLM/RAG dengan sitasi. V0.5 — trace/service dependency. V1.0 — controlled action *proposal* (human approval, deny-by-default), **bukan** langsung menjalankan command.

Lisensi: [MIT](LICENSE) · Dokumentasi lengkap: [ARCHITECTURE](docs/ARCHITECTURE.md) · [CODE_WALKTHROUGH](docs/CODE_WALKTHROUGH.md) · [BEGINNER_GUIDE](docs/BEGINNER_GUIDE.md) · [RESEARCH](docs/RESEARCH.md).
