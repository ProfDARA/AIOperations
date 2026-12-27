# Code walkthrough — baca repo dari yang paling mudah

**Tujuan:** tahu file mana yang dibuka saat ingin memahami, debug, atau menambah fitur. Penjelasan mengacu pada **fungsi**, bukan nomor baris tetap (nomor baris berubah setiap ada commit).

## 0. Peta dependency

```mermaid
flowchart LR
    JS["app/static/app.js"] --> API["app/main.py"]
    API --> ENG["app/engine.py"]
    ENG --> DET["app/detection.py"]
    ENG --> RCA["app/rca.py"]
    ENG --> P["/metrics + JSONL"]
    API -.-> SLM["Local SLM (optional)"]
    P --> O["observability/*"]
    B["scripts/benchmark.py"] --> ENG
    T["tests/*"] --> API
    T --> DET
    T --> RCA
```

## 1. `app/main.py` — pintu masuk HTTP

- `create_app(...)` membuat API FastAPI; dapat menerima engine tersendiri agar mudah dites.
- `lifespan` menghidupkan task internal yang menjalankan `engine.tick()` **setiap 5 detik**.
- `POST /api/demo/{scenario}` memanggil `engine.inject(scenario)`; tidak melakukan kubectl.
- `GET /api/overview` mengirim sampel dan histori untuk grafik.
- `GET /api/incidents/{id}` mengirim hipotesis dan bukti untuk panel investigasi.
- `GET /metrics` diekspor memakai format Prometheus.
- `POST /api/incidents/{id}/summarize` memanggil model bahasa lokal **hanya jika konfigurasi tersedia**, atau mengembalikan fallback deterministik.

Untuk debugging request yang gagal, mulai dari handler endpoint di file ini.

## 2. `app/engine.py` — jantung simulasi

- `SCENARIOS` mencatat jenis skenario yang diizinkan.
- `BASE` dan `_sample()` menghasilkan baseline sehat dan perubahan numerik khusus saat skenario aktif.
- `EVENTS` berisi contoh reason/message; `scenario_label_for_evaluation_only` **bukan** input detector atau RCA.
- `_log()` menyimpan event di deque **dan** menulis JSONL ke file (jika dikonfigurasi). Alloy akan membaca file tersebut.
- `tick()` adalah urutan operasi utama: sampling → detection → update gauges → event → RCA → simpan hasil → hitung mundur skenario.
- `inject()` mengganti skenario, membuat incident ID, dan memanggil `tick()` satu kali agar UI langsung berubah.
- `get_incident()` mengembalikan **salinan JSON**, supaya pembaca API tidak menerima objek yang sedang dimutasi timer.

**Mengapa `RLock`?** Timer (background) dan permintaan HTTP sama-sama mengakses state. Lock menghindari race di data simulasi; `RLock` tetap aman ketika `inject()` memanggil `tick()` yang juga mengunci.

## 3. `app/detection.py` — mesin pendeteksi

- `FEATURES` mendefinisikan **urutan konsisten** fitur model.
- `AnomalyDetector.__init__()` menciptakan 1.000 contoh sehat sintetis menggunakan RNG ber-seed, lalu `fit` scaler + Isolation Forest.
- `score(metrics)` menyiapkan satu baris fitur, menghitung `-decision_function` (**positif = anomali**) dan menambahkan rule yang mudah dibaca seperti `high_memory`.
- `result.is_anomaly` berasal dari **model**, bukan nilai `bool(rules)`.

**Mengapa dua mekanisme?** Model mengevaluasi pola data gabungan, sedangkan threshold memberi sinyal eksplisit untuk investigasi. Keduanya bisa tidak sepakat—itu justru bahan evaluasi.

## 4. `app/rca.py` — dugaan penyebab berbasis bukti

- `RUNBOOKS` berisi checklist manusia, **tidak pernah dijalankan otomatis**.
- `investigate(metrics, events, detection)` mengenali kombinasi event+metrik, memilih hipotesis pertama yang sesuai, menambahkan nilai metrik dan event sebagai bukti.
- Jika model menandai anomali **tanpa** event pendukung, hasil bisa `unresolved`; sistem mengakui keterbatasan bukti.
- `confidence` adalah nilai heuristik yang ditentukan penulis aturan. **Jangan interpretasikan sebagai probabilitas**.

## 5. `app/static/app.js` — UI tanpa framework

- `json()` membungkus `fetch()` dan pemeriksaan status HTTP.
- `plot()` menggambar grafik **SVG** tanpa library chart tambahan.
- `refresh()` memanggil `/api/overview` dan `/api/incidents` lalu memperbarui layar setiap 5 detik.
- `renderIncident(id)` mengambil satu incident dan menampilkan hipotesis, alasan, skor, event, serta runbook.
- Handler `[data-scenario]` mengirim POST untuk injeksi skenario sintetis.
- Handler `#summarize` meminta ringkasan LLM/fallback.

## 6. `observability/` — ke mana datanya?

- `prometheus.yml`: scrape `aiops-api:8000/metrics` setiap 5 detik.
- `config.alloy`: tail file `*.log` dari volume sandbox lalu kirim ke `loki:3100`.
- `loki.yml`: penyimpanan log untuk lab satu node.
- `grafana/provisioning/`: datasource Prometheus+Loki serta dashboard otomatis.
- `compose.yaml`: jaringan service dan mount; semua port host yang diekspos bind ke loopback.

## 7. `scripts/benchmark.py` & `tests/`

- `run_benchmark(repeats)` menyuntik sehat + empat kelas kegagalan; menghasilkan confusion matrix, precision, recall, F1, dan RCA Top-1. **Sanity check tertutup**, bukan validasi production.
- `tests/test_api.py` memastikan alur POST → GET → RCA → log JSONL.
- `tests/test_detection.py` memeriksa kasus anomali jelas.
- `tests/test_rca.py` memeriksa tiap skenario dan perilaku `unresolved`.
- `tests/test_config.py` memeriksa dashboard dan bind alamat.

## 8. Latihan perubahan kode yang aman

**Contoh: tambah aturan indikator metrik**

1. Buka `app/detection.py`, bagian `score()`.
2. Tambah aturan yang **hanya** melampirkan nama flag ke `rules`, bukan memanipulasi status ML.
3. Tambah test untuk batas tepat di threshold, serta satu nilai di bawah threshold.
4. Jalankan `python -m pytest -q`, lalu `python -m scripts.benchmark --repeats 25`.
5. Catat perubahan perilaku di README. **Jangan** mengubah nilai benchmark yang tersimpan tanpa menjalankan benchmark ulang.

**Contoh: tambah jenis skenario baru**

1. Daftarkan di `SCENARIOS` dan `EVENTS` (`app/engine.py`).
2. Definisikan perubahan fitur di `_sample()`.
3. Tambah rule RCA di `app/rca.py` dan daftar pemeriksaan di `RUNBOOKS`.
4. Tambahkan tombol `[data-scenario]` di `app/static/index.html`.
5. Tambahkan test dan mapping ground truth **khusus benchmark** di `scripts/benchmark.py`.
6. Jelaskan keterbatasan simulator. Jangan gunakan skenario-label sebagai fitur inferensi.

## 9. Hal yang sengaja belum dibangun

- Training ML dari log production.
- LLM yang memutuskan sendiri tindakan infrastruktur.
- Koneksi real Kubernetes API, Prometheus server perusahaan, atau secret store.
- Distributed storage/persistence incident ledger, tracing, long-term metrics.
- Validasi ilmiah dengan ground truth independen.

Kembali ke [README](../README.md) atau [Panduan Pemula](BEGINNER_GUIDE.md).
