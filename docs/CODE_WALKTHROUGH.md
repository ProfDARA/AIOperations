# 🔬 Code walkthrough — V0.4 untuk noob

> Source code sendiri punya komentar dan docstring. Dokumen ini memberi urutan membaca, sehingga tidak perlu scan repo secara acak.

## Urutan eksekusi (klik insiden → diagnosis)

```mermaid
sequenceDiagram
    participant U as Web GUI
    participant A as FastAPI main.py
    participant E as TelemetryEngine
    participant D as AnomalyDetector
    participant R as RCA investigate
    participant B as RunbookIndex
    U->>A: POST /api/demo/oomkill
    A->>E: inject('oomkill')
    E->>E: create log + incident, tick()
    E->>D: score(metrics)
    D-->>E: score, anomaly flags
    E->>R: investigate(metrics, events, logs, deployments)
    R->>B: search(reason + evidence)
    B-->>R: file citations + verification steps
    R-->>E: ranked hypotheses + evidence IDs
    E-->>A: incident_id + metrics
    U->>A: GET /api/incidents/{id}
    A-->>U: evidence, runbooks, timeline
```

### 1. `app/main.py`

- `create_app(engine, start_loop)` membuat server FastAPI. Dependency injection memungkinkan tes tanpa proses 5 detik.
- `POST /api/demo/{scenario}` memanggil `engine.inject()` untuk data sintetis.
- `GET /api/incidents/{id}` memberi snapshot lengkap; `GET /api/runbooks/search?q=...` membaca indeks offline; `GET /api/benchmark` membaca JSON eksperimen yang dibekukan.
- `POST /api/incidents/{id}/summarize` memanggil `app/slm.py`. Tidak ada shell/SSH/kubectl call.

### 2. `app/engine.py`

- `inject(scenario)`: buat `incident_id`; log contoh dibuat; deployment marker opsional; langsung `tick()` agar GUI bereaksi.
- `tick()`: `_sample()` → deteksi → update Prometheus gauges → tulis event JSONL → kumpulkan logs/events/deployments untuk incident itu → `investigate()` → update timeline.
- `_app_log()` dan `_log()` menyimpan dua tipe catatan secara terpisah di RAM; keduanya menulis JSONL yang dibaca Alloy.
- `get_incident()`: mengembalikan **copy** data untuk mencegah concurrent mutation saat HTTP serialization.

### 3. `app/detection.py`

- `AnomalyDetector.__init__` membuat 1000 sampel sehat sintetis dan melatih Isolation Forest sekali.
- `score(metrics)` mengembalikan anomaly score, boolean dan daftar threshold flags. **Bukan root cause classifier.**

### 4. `app/rca.py`

- `investigate(metrics, events, detection, *, logs, deployments, retriever)` membangun ledger bukti.
- `add(key, evidence_id, source, weight)` memberi bobot heuristik tiap sinyal. *Jangan menafsirkan bobot sebagai probabilitas*.
- Metrik diberi ID seperti `metric:latency_ms`. Event `event:0`. Log `log:0`. Deployment `deploy:0` (konteks temporal saja).
- Kandidat diberi urutan berdasar skor. Known hypothesis hanya dipilih jika **skor >=3.5 dan >=2 sumber berbeda**; sisanya `unresolved`.
- Panggil `RunbookIndex.search()`. Return `primary`, `hypotheses`, `evidence`, `runbook`, `runbook_matches` dengan citation.

### 5. `app/retrieval.py`

- `RunbookIndex.__init__`: scan `docs/runbooks/*.md`, ambil judul dan bullet checklist, bangun representasi TF-IDF.
- `search(query, top_k)`: cosine similarity dan urutkan dokumen. Return `citation` yang menunjuk file repo, bukan tautan palsu.
- Menambah runbook: buat file Markdown baru dengan `# Title`, bagian `## Symptoms` dan bullet `- langkah`. Build Docker ulang; indeks dibuat saat startup.

### 6. `app/slm.py`

- `is_allowed_endpoint` memblokir endpoint di luar localhost/host.docker.internal kecuali `LLM_ALLOW_REMOTE=1` di env.
- `summarize()` mengirim maksimum 12 bukti dan 2 runbook ke model lokal sebagai **data yang tidak dipercaya**.
- `parse_slm_response()` menerima JSON berisi `summary`, `uncertainty`, `verification`, dan `evidence_ids`. Unknown ID ditolak; fallback deterministik.
- SLM tidak terhubung action executor. Meski begitu, sarannya masih harus ditinjau manusia.

### 7. `app/static/app.js`

- `refresh()` membaca overview tiap 5 detik.
- `renderIncident(id)` membangun daftar hipotesis, bukti, runbook dan timeline dengan `textContent` (aman dari HTML injection di browser).
- Tombol Summary meminta laporan lokal/fallback via HTTP.

### 8. `scripts/benchmark_v04.py`

- `make_case()` membuat gejala + gangguan. **Label jawaban hanya dipakai di luar RCA**.
- `legacy_v03()` adalah baseline if/elif lama yang dibekukan.
- `run_stress()` mengukur Top-1, Top-3, MRR, unknown abstention dan citation integrity pada 8 tipe perturbasi.

## Cara troubleshooting pendek

Mulai dari `tests/test_api.py` → `app/main.py` → `app/engine.py` → `app/rca.py`. Kalau runbook kosong, cek `docs/runbooks/` tersedia di container (`Dockerfile` sudah menyalinnya).

[README](../README.md) · [Arsitektur](ARCHITECTURE.md) · [Benchmark](BENCHMARK_V04.md)
