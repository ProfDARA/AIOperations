# 🔬 Code walkthrough — V0.5 untuk noob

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
    participant P as Priority Engine
    U->>A: POST /api/demo/oomkill
    A->>E: inject('oomkill')
    E->>E: create log + incident, tick()
    E->>D: score(metrics)
    D-->>E: score, anomaly flags
    E->>R: investigate(metrics, events, logs, deployments)
    R->>B: search(reason + evidence)
    B-->>R: file citations + verification steps
    R-->>E: ranked hypotheses + evidence IDs
    E->>P: assess_priority(metrics, operator context, RCA uncertainty)
    P-->>E: score, P0–P4, missing inputs, reasons
    E-->>A: incident_id + metrics + priority
    U->>A: GET /api/incidents/{id}
    A-->>U: evidence, runbooks, priority + audit
    U->>A: PATCH /api/incidents/{id}/triage (optional)
    A->>E: update_triage and recompute
    E-->>U: revised P0-P4 and rationale
```

### 1. `app/main.py`

- `create_app(engine, start_loop)` membuat server FastAPI. Dependency injection memungkinkan tes tanpa proses 5 detik.
- `POST /api/demo/{scenario}` memanggil `engine.inject()` untuk data sintetis.
- `GET /api/triage/queue` mengurutkan insiden active lalu prioritas efektif. `PATCH /api/incidents/{id}/triage` mengubah konteks bisnis, sedangkan `POST /priority/override` dan `/priority/clear` memerlukan alasan audit.
- `GET /api/incidents/{id}` memberi snapshot lengkap; `GET /api/runbooks/search?q=...` membaca indeks offline; `GET /api/benchmark` membaca JSON eksperimen yang dibekukan.
- `POST /api/incidents/{id}/summarize` memanggil `app/slm.py`. Tidak ada shell/SSH/kubectl call.

### 2. `app/engine.py`

- `inject(scenario)`: buat `incident_id`; log contoh dibuat; deployment marker opsional; langsung `tick()` agar GUI bereaksi.
- `tick()`: `_sample()` → deteksi → update Prometheus gauges → tulis event JSONL → `investigate()` → `_refresh_priority()` → update timeline.
- `_refresh_priority()`: jalankan kebijakan `app/priority.py`; mempertahankan override manual walaupun metrics berubah.
- `update_triage()`, `set_override()` dan `clear_override()` melakukan validasi, recalc, dan bounded audit. `_close_active()` menyelesaikan insiden saat skenario berakhir.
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

### 5. `app/priority.py` · NEW

- `assess_priority(metrics, context, detection, assessment)` adalah **pure function**; tidak membaca skenario tersembunyi atau database.
- `signals` berisi poin, alasan, dan asalnya. `missing_inputs` memperingatkan operator yang belum mengisi estimasi pengguna terdampak.
- Hard gate dapat mengeskalasi production security/integrity menjadi P0. RCA unresolved hanya mengaktifkan flag `needs_review`, **tidak** menurunkan level.
- Policy and worked examples: [Priority Engine V0.5](PRIORITY_ENGINE.md).

### 6. `app/retrieval.py`

- `RunbookIndex.__init__`: scan `docs/runbooks/*.md`, ambil judul dan bullet checklist, bangun representasi TF-IDF.
- `search(query, top_k)`: cosine similarity dan urutkan dokumen. Return `citation` yang menunjuk file repo, bukan tautan palsu.
- Menambah runbook: buat file Markdown baru dengan `# Title`, bagian `## Symptoms` dan bullet `- langkah`. Build Docker ulang; indeks dibuat saat startup.

### 7. `app/slm.py`

- `is_allowed_endpoint` memblokir endpoint di luar localhost/host.docker.internal kecuali `LLM_ALLOW_REMOTE=1` di env.
- `summarize()` mengirim maksimum 12 bukti dan 2 runbook ke model lokal sebagai **data yang tidak dipercaya**.
- `parse_slm_response()` menerima JSON berisi `summary`, `uncertainty`, `verification`, dan `evidence_ids`. Unknown ID ditolak; fallback deterministik.
- SLM tidak terhubung action executor. Meski begitu, sarannya masih harus ditinjau manusia.

### 8. `app/static/app.js`

- `refresh()` membaca overview tiap 5 detik.
- `renderIncident(id)` membangun daftar hipotesis, bukti, priority scoring dan audit, runbook dan timeline dengan `textContent` (aman dari HTML injection di browser).
- Form operator PATCH triage context tanpa mengubah telemetry. Tombol override/clear meminta alasan; input tidak ditimpa polling 5 detik.
- Tombol Summary meminta laporan lokal/fallback via HTTP.

### 9. `scripts/benchmark_v04.py` + `scripts/priority_examples.py`

- `make_case()` membuat gejala + gangguan. **Label jawaban hanya dipakai di luar RCA**.
- `legacy_v03()` adalah baseline if/elif lama yang dibekukan.
- `run_stress()` mengukur Top-1, Top-3, MRR, unknown abstention dan citation integrity pada 8 tipe perturbasi.
- `priority_examples.py` hanya mencetak **policy examples**; bukan evaluasi akurasi severity. Tidak ada label ground truth.

## Cara troubleshooting pendek

Mulai dari `tests/test_api.py` → `app/main.py` → `app/engine.py` → `app/rca.py`. Kalau runbook kosong, cek `docs/runbooks/` tersedia di container (`Dockerfile` sudah menyalinnya).

[README](../README.md) · [Arsitektur](ARCHITECTURE.md) · [Benchmark](BENCHMARK_V04.md)

---

## V0.6 walkthrough: satu firing baru sampai tampil di queue

Buka `app/static/v06.js`. Tombol `data-v06-scenario` menjalankan `post('/api/v06/demo/<scenario>')`. Endpoint di `app/main.py` memanggil `demo_v06.inject_scenario()`, yang membuat alert **palsu** dengan `event_id` unik.

Di `app/correlation.py`, urutan fungsi penting adalah:

1. `SyntheticSignal.model_validate()` — field input dibatasi agar demo tak menerima arbitrary URL, credential field, shell command, atau nama service nyata.
2. `CorrelationEngine.ingest()` — cek `event_id` transport retry; retry yang sama tidak ditambah sebagai firing.
3. `_find_group()` — cari grup aktif dengan `correlation_key` yang sama, umur sinyal terakhir maksimal 120 detik, dan service berkaitan lewat graf dependensi. Jika key kosong, gabungkan hanya fingerprint service/kind yang sama.
4. `previous = next(...)` — jika fingerprint `service:kind` sama dalam 90 detik, tambah count (dedup) tanpa membuat evidence ID baru; jika tidak, tambah `signal:N`.
5. `_infer_topology()` — pilih kandidat upstream hanya jika service upstream itu sendiri memiliki sinyal dan ada observasi di service dependennya. Tidak ada kata 'confirmed'.
6. `_recalculate()` — panggil policy `assess_priority()` V0.5 pada setiap signal, lalu pilih level **tertinggi urgensinya**, simpan **peak auto-priority** hingga resolved. Security/data-integrity hard gate dapat menghasilkan P0. P0 tidak boleh diturunkan atau disnooze.
7. `_audit()` — simpan snapshot grup, tindakan, dan idempotency key ke SQLite WAL (satu transaksi).
8. `v06.js -> refresh()/show()` — fetch JSON, tampilkan queue dan evidence via `textContent`, tidak merender HTML dari input.

Kasus uji rujukan: `test_transport_retry_is_idempotent_not_duplicate`, `test_window_expires_even_if_acked_between_alerts`, `test_p0_cannot_be_snoozed_or_manual_downgraded`, `test_sqlite_recovery_preserves_groups_priority_feedback_idempotency` di `tests/test_v06.py`.

### Trace sederhana

```text
POST /api/v06/demo/database_cascade
  -> 12 synthetic firing inputs
  -> 4 unique signal IDs, 8 repeated firings collapsed
  -> grouped by shared key + dependency graph + time
  -> topology candidate database (hypothesis, NOT causal proof)
  -> V0.5 P0-P4 policy (may remain uncertain)
  -> JSON queue + SQLite audit + Prometheus metrics
```

Step-by-step noob guide: [V06_TUTORIAL.md](V06_TUTORIAL.md).

---

## V0.7 source walkthrough

The core is `app/copilot.py`: `evidence_digest()` hashes risk-relevant V0.6 group state, `_steps()` generates evidence-linked allowlisted descriptions, `CopilotEngine.prepare()` makes a draft, `_refresh()` rejects stale snapshots, `approve()` checks ACK/P0 acknowledgment, `simulate()` produces **only mock results**, and `postmortem()` writes a bounded Markdown DRAFT. `app/main.py` routes `/api/v07/*`; `app/static/v07.js` listens for V0.6 group selection events. The existing V0.3–V0.6 code remains in place. See [V0.7 component map](V07_ARCHITECTURE.md) and [API examples](V07_API.md).
