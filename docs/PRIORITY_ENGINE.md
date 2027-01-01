# 🦎 Priority Engine V0.5 — P0–P4 untuk pemula

**Tujuan:** memprioritaskan **mana yang perlu diperiksa manusia lebih dulu**, bukan menebak akar masalah. Ini **policy simulator**, tidak dilatih pada insiden nyata, **tidak** men-trigger paging atau auto-remediation.

## 1. Ide dasarnya: root cause berbeda dengan priority

Bayangkan dua gangguan restoran pecel lele:

- **Kulkas server internal restart**: kita tahu penyebabnya, tetapi tidak ada pesanan pelanggan terdampak → prioritas bisa rendah.
- **Semua transaksi gagal**: penyebabnya belum jelas, tetapi 90% pelanggan tidak bisa pesan → prioritas tetap tinggi.

Dengan demikian, `app/rca.py` mengukur **dukungan bukti terhadap hipotesis**, sementara `app/priority.py` menghitung **urgensi penanganan berdasar dampak**. Ketidakpastian RCA **tidak boleh menurunkan** prioritas.

## 2. Flowchart eksekusi V0.5

```mermaid
flowchart TD
    A["Simulator: metrics/events/logs/deployment"] --> B["Isolation Forest: anomaly flag"]
    A --> C["Multi-source RCA: root cause hypotheses"]
    A --> D["Priority Engine: technical impact"]
    B --> D
    E["Operator: environment, tier, affected users, duration, risk"] --> D
    C --> F["Diagnostic uncertainty warning"]
    F --> D
    D --> G["Score 0–100 + reasons + missing inputs"]
    G --> H{"Security/integrity or critical outage gate?"}
    H -->|Yes| I["Escalate calculated priority"]
    H -->|No| J["Score thresholds P0–P4"]
    I --> K{"Manual override exists?"}
    J --> K
    K -->|Yes| L["Apply operator priority; retain auto_level"]
    K -->|No| M["Use calculated auto_level"]
    L --> N["Priority queue + audit + dashboard + Prometheus"]
    M --> N
    N --> O["Human investigates; NO automatic action"]
```

**Versi teks:** `metrics + business context → points → hard gate → auto_level → optional human override → effective level + audit`. RCA *hanya* berkontribusi sebagai penanda `needs_review` bila `unresolved`. Tidak ada pemanggilan SLM untuk menentukan level.

## 3. Cara menghitung skornya

`score = Σ poin sinyal`, dibatasi ke rentang `0..100`. Bobot **buatan untuk demo**, bukan probabilitas atau kalibrasi ITIL/standar apa pun.

| Faktor | Poin maksimum | Catatan |
|---|---:|---|
| Error rate | 18 | 1%/5%/10%/20%/50% punya bobot bertahap |
| Unavailable pods | 14 | Lab mengasumsikan **5 desired pods**; bukan discovery cluster |
| Latency | 8 | Metrik sintetis (bukan p95 yang benar-benar dihitung) |
| Affected users | 24 | **Asumsi operator**: 0–100%; `null` berarti unknown |
| Service tier | 18 | `tier0` paling penting, `tier3` paling rendah |
| Environment | 8 | `production` di UI **hanya label WHAT-IF** |
| Duration | 8 | **Input operator**, tidak dihitung otomatis dari jam dinding |
| ML anomaly flag | 2 | Sinyal pendukung, bukan penentu tunggal |

Klasifikasi default (sebelum override):

| Level | Score | Target respons demo | Makna contoh |
|---|---:|---:|---|
| P0 | 80–100 | 5 menit | Sangat kritis |
| P1 | 60–79.99 | 15 menit | Mendesak |
| P2 | 40–59.99 | 60 menit | Tinggi/menengah |
| P3 | 20–39.99 | 240 menit | Terbatas |
| P4 | 0–19.99 | 1440 menit | Rendah |

**Target respons di sini adalah angka ilustratif untuk lab, bukan SLA, SLO, atau kebijakan perusahaan.** Nilai P0..P4 bukan definisi universal industri.

### Hard gates (pengecualian dari scoring)

- `production` + laporan operator `security_impact` atau `data_integrity_risk` → **P0**.
- `production` + `tier0` + pengguna terdampak ≥50% + error rate ≥20% → **P0**.
- Di non-production, laporan `security_impact` atau `data_integrity_risk` → **minimal P1** (bisa lebih tinggi jika skor sudah P0).

Hard gate memeriksa **input yang tersedia**, bukan memverifikasi otomatis adanya kebocoran/korupsi data. Laporan operator harus dikonfirmasi. Tidak ada pesan yang otomatis dikirim.

## 4. Contoh yang bisa direproduksi

Jalankan:

```bash
python -m scripts.priority_examples --output docs/priority-v05-examples.json
```

| Kasus demo | Skor | Hasil | Penjelasan |
|---|---:|---|---|
| Quiet sandbox, affected users unknown | 7.0 | P4 | Status dampak tetap `unknown`, bukan 0% |
| Minor staging degradation | 11.2 | P4 | Dampak kecil + tier rendah |
| Regional production degradation | 56.8 | P2 | Errors, beberapa pod, tier tinggi, 30% pengguna |
| Critical production outage | 94.4 | P0 | Banyak pengguna terdampak + hard gate |
| Operator reports production security impact | 21.0 | P0 | Hard gate mengungguli skor rendah |

File JSON [contoh terbekukan](priority-v05-examples.json) tidak berisi data production, bukan *benchmark* akurasi.

### Contoh berjalan melalui HTTP

```bash
# 1) Buat insiden sintetis dan baca incident_id dari respons JSON.
curl -sS -X POST http://127.0.0.1:8000/api/demo/oomkill

# 2) Isi ID dari hasil sebelumnya; JANGAN pakai ID fiktif ini persis.
INCIDENT_ID="paste-id-here"

# 3) Atur dampak bisnis imajiner; ini tidak membuka akses production.
curl -sS -X PATCH "http://127.0.0.1:8000/api/incidents/$INCIDENT_ID/triage" \
  -H 'Content-Type: application/json' \
  -d '{"environment":"production","service_tier":"tier0","affected_users_pct":80,"duration_minutes":90}'

# 4) Lihat hasil prioritas + input yang belum diketahui.
curl -sS "http://127.0.0.1:8000/api/incidents/$INCIDENT_ID"
curl -sS 'http://127.0.0.1:8000/api/triage/queue?state=all'
curl -sS 'http://127.0.0.1:8000/api/priority/policy'

# 5) Operator bisa override, harus dengan alasan >= 10 karakter.
curl -sS -X POST "http://127.0.0.1:8000/api/incidents/$INCIDENT_ID/priority/override" \
  -H 'Content-Type: application/json' \
  -d '{"level":"P1","reason":"Demo maintenance window with confirmed mitigations"}'

# 6) Kembalikan ke prioritas otomatis (juga memerlukan alasan).
curl -sS -X POST "http://127.0.0.1:8000/api/incidents/$INCIDENT_ID/priority/clear" \
  -H 'Content-Type: application/json' \
  -d '{"reason":"Demo finished; return to automatic assessment"}'
```

Di GUI, pilih insiden dari queue, lalu ubah input di panel **Operator impact context**. Tombol **Recalculate priority** memperbarui prioritas. **Apply override**/ **Clear override** menambahkan audit `priority_history` (maksimal 40 entri in-memory).

## 5. Data contract

`GET /api/incidents/{id}` mengembalikan tambahan:

```json
{
  "state": "active",
  "triage_context": {
    "environment": "production", "service_tier": "tier0",
    "affected_users_pct": 80, "duration_minutes": 90,
    "security_impact": false, "data_integrity_risk": false
  },
  "priority": {
    "policy_version": "0.5.0",
    "score": 76.8,
    "auto_level": "P1",
    "level": "P1",
    "needs_review": false,
    "missing_inputs": [],
    "response_target_minutes": 15,
    "hard_gate": null,
    "signals": [{"code":"error_rate", "points":12, "reason":"Observed error rate 12.0%", "source":"metric:error_rate"}],
    "override": null
  },
  "priority_history": []
}
```

*Potongan di atas ilustratif:* `signals` asli punya lebih banyak entri dan `priority_history` terisi setelah update. `score` tergantung semua input dan anomaly flag.

`GET /api/triage/queue` mengurutkan **active dulu**, lalu severity efektif (`P0 > P1 > ... > P4`), kemudian waktu terbaru. Insiden resolved tetap terbaca tetapi bukan insiden aktif. `/metrics` menambah `aiops_demo_priority_severity` (P0=5, P4=1, tidak ada insiden aktif=0) dan `aiops_demo_priority_score`.

## 6. Safety dan batasannya

- **Sandbox tidak punya autentikasi:** jangan expose port ke Internet; tidak ada RBAC untuk human override.
- **Semua business context adalah user-supplied what-if**; label `production` tidak berarti ada koneksi cluster sungguhan.
- **Missing inputs ditandai untuk review**, tetapi score tetap merupakan estimasi parsial—*jangan* pakai untuk paging nyata. Nilai null tidak diperlakukan sebagai 0% pengguna terdampak.
- **Policy belum tervalidasi ilmiah:** threshold tanpa incident postmortem, SLO burn-rate, service dependency graph, customer segmentation, dan cost of false alarms.
- **State tersimpan di RAM**, audit hilang ketika container restart; 1 worker untuk lab.
- **Tidak ada notification scheduler atau action executor**: target respons dan label severity hanya ditampilkan.
- Di dunia nyata, hindari membuat hard gate dari sumber yang bisa dipalsukan tanpa otorisasi; butuh identitas operator, tamper-resistant audit log, dan review SRE.

## 7. Baca kodenya dari mana?

1. [`app/priority.py`](../app/priority.py): `assess_priority()` murni dan tabel kebijakan.
2. [`app/engine.py`](../app/engine.py): `_refresh_priority()`, `update_triage()`, `set_override()`, `clear_override()`, `triage_queue()`.
3. [`app/main.py`](../app/main.py): validasi skema HTTP dan endpoint triage.
4. [`app/static/app.js`](../app/static/app.js): visualisasi skor, form perubahan dan override.
5. [`tests/test_priority_v05.py`](../tests/test_priority_v05.py): edge cases dan pemeriksaan API.

[README](../README.md) · [Architecture](ARCHITECTURE.md) · [Beginner guide](BEGINNER_GUIDE.md)
