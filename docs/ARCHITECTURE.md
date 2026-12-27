# Arsitektur dan Flowchart — Restuaji AIOps V0.3

Dokumentasi teknis lanjutan dari [README](../README.md), tetapi tetap memakai bahasa sederhana. **Semua jalur dalam dokumen ini mengolah data sintetis.**

## 1. Component diagram — siapa bicara ke siapa?

```mermaid
flowchart TB
    subgraph CLIENT["Lapisan UI"]
        Browser["Browser / Dashboard JS"]
    end
    subgraph APP["aiops-api · Python / FastAPI"]
        API["Endpoint REST"]
        Engine["TelemetryEngine · simulasi dan in-memory history"]
        Detector["Isolation Forest · anomaly scoring"]
        RCA["Rule-based RCA · hipotesis + evidence"]
        Gauges["Prometheus exporter /metrics"]
        File["events.log · JSON Lines"]
        Optional["Local SLM · ringkasan opsional"]
    end
    subgraph MONITOR["Observability · Docker"]
        Prom["Prometheus · time series"]
        Alloy["Alloy · baca log file"]
        Loki["Loki · log storage"]
        Grafana["Grafana · dashboard & Explore"]
    end
    Browser -->|HTTP| API
    API -->|inject / inspect| Engine
    Engine --> Detector
    Engine --> RCA
    Engine --> Gauges
    Engine --> File
    API -.->|HTTP hanya bila dikonfigurasi| Optional
    Prom -->|scrape GET /metrics| Gauges
    Alloy -->|tail| File
    Alloy -->|push| Loki
    Grafana -->|query| Prom
    Grafana -->|query| Loki
    classDef optional stroke-dasharray: 5 5
    class Optional optional
```

**Alasan pemisahan:** detector butuh deret angka; RCA butuh bukti event dan angka; Grafana menampilkan observability; model bahasa (jika ada) hanya menyusun ringkasan. Ini memudahkan setiap komponen diuji terpisah.

## 2. Activity diagram — satu kali tick (5 detik)

```mermaid
flowchart TD
    A["Timer / injeksi memanggil tick()"] --> B{"Skenario aktif dan waktunya habis?"}
    B -->|Ya| C["Kembalikan ke healthy"]
    B -->|Tidak| D["Buat sampel metrik"]
    C --> D
    D --> E["Hitung Isolation Forest score + threshold flags"]
    E --> F["Simpan history dan perbarui Prometheus gauges"]
    F --> G{"Ada active_id?"}
    G -->|Ya| H["Tulis event skenario saat interval yang sesuai"]
    H --> I["Kumpulkan event ber-incident ID sama"]
    I --> J["RCA membuat hipotesis dan evidence"]
    J --> K["Simpan assessment dan kurangi ticks_left"]
    G -->|Tidak| L["Opsional: log heartbeat tiap 6 tick"]
    K --> M["Kembalikan snapshot untuk API"]
    L --> M
```

**Detail:** injeksi memanggil satu tick langsung agar UI segera bereaksi; task FastAPI memanggil `tick()` tiap 5 detik setelah itu. Satu skenario berlangsung ~45 detik. File log ditulis sebagai **JSON Lines** (`1 objek JSON / 1 baris`), sehingga Alloy bisa membacanya incremental.

## 3. Decision diagram — logika RCA itu seperti apa?

```mermaid
flowchart TD
    START["Input: metrics + events + detector output"] --> A{"UpdateFailed + ClusterSecretStore tidak ready?"}
    A -->|Ya| ES["Hipotesis: external_secret_store"]
    A -->|Tidak| B{"OOMKilled + memory_pct > 85?"}
    B -->|Ya| OOM["Hipotesis: oomkill"]
    B -->|Tidak| C{"BackOff + restart_delta > 0?"}
    C -->|Ya| CRASH["Hipotesis: crashloop"]
    C -->|Tidak| D{"UpstreamTimeout + latency_ms > 500?"}
    D -->|Ya| NET["Hipotesis: upstream_timeout"]
    D -->|Tidak| E{"Ada anomaly atau threshold flags?"}
    E -->|Ya| UNK["Unresolved: bukti belum cukup"]
    E -->|Tidak| HEALTH["Healthy: tanpa hipotesis"]
    ES --> OUT["Lampirkan evidence + runbook"]
    OOM --> OUT
    CRASH --> OUT
    NET --> OUT
    UNK --> OUT
    HEALTH --> DONE["Return"]
    OUT --> DONE
```

**Keterbatasan penting:** aturan di atas memeriksa pola *yang diketahui*; tidak membuktikan hubungan sebab-akibat untuk insiden kompleks. Prioritas kondisi `if/elif` juga berarti satu hipotesis utama saja, sehingga failure majemuk belum ditangani.

## 4. Trust boundaries dan prinsip keamanan

| Komponen | Input | Hak akses yang dibutuhkan | Efek samping |
| --- | --- | --- | --- |
| Synthetic generator | Skenario melalui tombol | Tidak perlu token cloud | Memutasi **state simulasi**; menulis log demo |
| Detection | Nilai numerik sintetis | Read-only internal | Skor + flags |
| RCA | Metrik + event untuk satu insiden | Read-only internal | Hipotesis + checklist |
| Local SLM (opsional) | Ringkasan metrik + max. 3 event terbatas | HTTP ke endpoint yang dikonfigurasi | Ringkasan teks saja |
| Prometheus | `/metrics` | Akses ke jaringan Compose | Menyimpan metrik lab |
| Alloy / Loki | File JSONL lab | Shared read-only log volume bagi Alloy | Mengirim dan menyimpan log |
| Pengguna | HTTP pada `127.0.0.1` | **Tidak ada autentikasi** pada lab | Dapat menyuntik data **sintetis** |

**Tidak ada** Kubernetes client, cloud token, 1Password credential, Docker socket mount, shell execution dari SLM, atau automatic remediation. Tidak boleh menjadikan output SLM sebagai otorisasi. Saat pengembangan konektor nyata, butuh policy engine di luar model, peran read-only, allowlist, audit, human approval, serta hard deny untuk production pada tahap awal.

## 5. Data contract sederhana

- **`GET /api/overview`** → `scenario`, `latest` (metrics + detector), history terakhir 60, delapan event terakhir, jumlah insiden.
- **`POST /api/demo/{scenario}`** → mutasi state simulator, satu incident ID (kecuali `healthy`), sampel terbaru.
- **`GET /api/incidents`** → ringkasan incident terakhir 50.
- **`GET /api/incidents/{id}`** → hypothesis (`assessment.primary`), evidence, runbook, snapshot, event terakhir.
- **`POST /api/incidents/{id}/summarize`** → `mode` (`llm` / fallback) dan `summary`.
- **`GET /metrics`** → Prometheus exposition format.

`scenario_label_for_evaluation_only` ada dalam API detail untuk transparansi lab/benchmark. Label itu **tidak** menjadi masukan model deteksi, RCA, atau SLM. **Hilangkan** label ini jika mengembangkan API eksternal untuk data nyata. Indikator `confidence` pada hipotesis adalah **heuristik tidak terkalibrasi**.

## 6. Kenapa versi ini sengaja sederhana?

- **Simulator satu proses:** state `deque` disimpan di RAM; restart API membuat daftar insiden baru. JSONL dan metric/log volume Docker dapat tetap tersimpan.
- **Model hanya belajar kondisi normal:** stabil untuk demo, tidak mewakili drift traffic nyata.
- **Prometheus scraping langsung:** `aiops-api:8000/metrics` setiap 5 detik. Alloy **hanya** menangani file log di V0.3 (belum OTLP trace).
- **Scoring ≠ RCA:** anomaly detector tidak mengungkap penyebab; RCA tetap butuh bukti.
- **Skor benchmark sempurna bukan prestasi ilmiah:** event category pada generator sangat mudah dipetakan ke rule.
- **Compose belum diuji end-to-end di lingkungan pembuatan proyek.** Jalankan smoke test lokal dan periksa image availability sebelum mendemokan.

## 7. Roadmap V0.4+ (belum diimplementasikan)

1. Tambahkan OTLP traces + Tempo untuk dependency/service graph.
2. Bangun dataset insiden dengan label independen dan double annotation.
3. Uji missing data, misleading events, overlapping failures, clock skew, serta distractor logs.
4. Benchmark rules vs classical ML vs local SLM, **split per incident/service/time**, cegah leakage.
5. Sediakan runbook RAG dengan sumber dan evidence citation.
6. Tambahkan **action proposal** dengan dry-run, policy engine, human approval, rollback dan audit log **sebelum** eksekusi nyata dipertimbangkan.

**Bacaan lanjutan:** [Panduan kode](CODE_WALKTHROUGH.md) · [Metodologi riset](RESEARCH.md) · [README](../README.md).
