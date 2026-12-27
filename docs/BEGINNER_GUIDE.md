# Panduan Pemula — dari tombol sampai diagnosis

> Buka dokumen ini kalau belum familier dengan SRE, ML, Docker atau grafana. Tujuannya memahami **apa yang terjadi**, bukan menghafal sintaks.

## 1. Analogi sederhana

Bayangkan sebuah rumah sakit untuk server:

- **Simulator** = pasien latihan (bukan pasien asli).
- **Telemetry/metrics** = suhu, detak jantung, tekanan darah.
- **Log/event** = catatan gejala dan kejadian.
- **Anomaly detector** = alarm: "ada yang berbeda dari biasanya".
- **RCA** = dokter yang menggabungkan alarm + catatan untuk membuat **dugaan**.
- **Runbook** = checklist pemeriksaan sebelum memutuskan tindakan.
- **Grafana** = monitor untuk membaca riwayat pemeriksaan.
- **SLM lokal** = asisten yang menjelaskan catatan dokter dengan bahasa biasa, **bukan dokter yang mengeksekusi operasi**.

## 2. Ikuti satu insiden

```mermaid
sequenceDiagram
    actor User
    participant UI as Browser / app.js
    participant API as FastAPI / main.py
    participant Engine as Simulator / engine.py
    participant ML as Detector / detection.py
    participant RCA as Investigator / rca.py
    User->>UI: Klik OOMKilled
    UI->>API: POST /api/demo/oomkill
    API->>Engine: inject("oomkill")
    Engine->>Engine: generate metrics + OOMKilled event
    Engine->>ML: score(metrics)
    ML-->>Engine: anomaly + threshold flags
    Engine->>RCA: investigate(metrics, events, detection)
    RCA-->>Engine: hypothesis + evidence + runbook
    Engine-->>API: incident snapshot
    API-->>UI: response JSON
    UI->>API: GET /api/incidents/{id}
    API-->>UI: latest incident assessment
    UI-->>User: Tampilkan bukti dan langkah cek
```

Contoh: memory tiba-tiba 98%, event `OOMKilled`, dan pod restart. Model memberi sinyal anomali; RCA mengusulkan **"memory limit exceeded"**. Kata **"mengusulkan"** penting: diagnosis belum dibuktikan sampai diverifikasi operator.

## 3. Apa itu angka yang tampil?

| Istilah | Cara membaca | Bukan berarti... |
| --- | --- | --- |
| `cpu_pct` | Persentase pemakaian CPU palsu | Beban CPU laptopmu |
| `memory_pct` | Persentase penggunaan memori aplikasi simulasi | RAM kontainer yang sebenarnya |
| `error_rate` | Rasio permintaan gagal (0.12 = 12%) | Total kegagalan nyata |
| `latency_ms` | Nilai latensi simulasi dalam milidetik | P95 latency hasil pengukuran sungguhan |
| `ready_pods` | Jumlah pod siap dalam skenario palsu | Jumlah pod Kubernetes asli |
| `secret_ready` | Status sintetis: 1 siap, 0 gagal | Nilai rahasia/secret |
| `is_anomaly` | Penilaian Isolation Forest | Penyebab sudah ditemukan |
| `confidence` | Skor urutan prioritas buatan tangan | Peluang root cause benar |

## 4. Pahami hubungan lima service Docker

```text
+---------------------------- localhost (PC kamu) ------------------------+
|                                                                            |
|  Browser → :8000  aiops-api  → simulasi + API + /metrics                   |
|                        │                           │                       |
|            JSONL /var/aiops/events.log           scrape                   |
|                        │                           ↓                       |
|               shared Docker volume         Prometheus (:9090)             |
|                        ↓                           │                       |
|                Alloy → Loki                       │                       |
|                        └─────────────┐ ┌──────────┘                       |
|                                      ↓ ↓                                  |
|                                  Grafana (:3000)                          |
+----------------------------------------------------------------------------+
```

**Catatan:** Docker network internal berbeda dari port localhost. Alloy **membaca file dari volume**, bukan menonton `docker logs`. Prometheus **mengambil** metrik dari `/metrics`. Grafana **membaca** kedua datasource, tidak mengolah model ML.

## 5. Istilah wajib 1 menit

- **SRE:** praktik engineering agar layanan andal dan mudah dioperasikan.
- **AIOps:** penggunaan analisis data/AI untuk membantu operasi IT.
- **Telemetry:** angka, log, trace, dan event yang menggambarkan keadaan sistem.
- **Metrics:** nilai numerik terukur/tersimulasi dari waktu ke waktu.
- **Logs:** catatan teks terstruktur suatu kejadian.
- **PromQL / LogQL:** bahasa query untuk Prometheus / Loki.
- **Anomaly detection:** menemukan pola tidak biasa tanpa harus tahu penyebabnya.
- **RCA:** menyusun dan menguji hipotesis penyebab masalah.
- **SLM:** small language model; di sini hanya membuat ringkasan bahasa alami.
- **Runbook:** daftar langkah cek yang konsisten dan aman.

## 6. Tugas belajar yang bisa dicoba

1. Jalankan `external_secret`, lalu cari kata `UpdateFailed` di Loki.
2. Jalankan `oomkill`, lalu cari metrik `aiops_demo_memory_pct` di Prometheus.
3. Jalankan `network_timeout`, lalu baca daftar **Suggested verification**.
4. Klik **Return healthy**, cek nilai metrik pulih.
5. Buka [CODE_WALKTHROUGH](CODE_WALKTHROUGH.md) dan ikuti fungsi `inject → tick → score → investigate`.

Jangan lakukan ini ke server kerja/production. Semua percobaan cukup di laptop/PC sendiri.
