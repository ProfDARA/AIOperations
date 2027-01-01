# 🧪 V0.4 development stress benchmark

**Peringatan:** ini stress test yang dirancang penulis, **bukan dataset independen**. Ground-truth sengaja dibuat oleh simulator, tetapi tidak diberikan kepada fungsi RCA. Jangan pakai sebagai klaim paper atau production accuracy.

## Reproduksi

```bash
python -m scripts.benchmark_v04 --seed 4242 --repeats 12 --output docs/benchmark-v04.json
```

4 kelas insiden × 8 kondisi × 12 per kondisi = **384 known cases**. Ditambah 1 kelas unknown × 8 × 12 = **96 unknown cases**. Total **480 kasus**. Generator memakai `random.Random(seed)` independen; tidak melatih classifier baru. Label diakses hanya setelah memanggil algoritma untuk evaluasi.

## Kondisi perturbasi

| Kondisi | Tantangan |
|---|---|
| `clean` | Sinyal dasar konsisten |
| `event_missing` | Kubernetes event hilang, app log masih tersedia |
| `log_missing` | App log hilang, event masih ada |
| `metric_missing` | Semua metrik hilang |
| `misleading_event` | Warning kategori lain muncul menggantikan event tepat |
| `distractor_deployment` | Ada rollout berdekatan, tidak berarti sebab |
| `event_and_log_missing` | Hanya metrik (sistem semestinya abstain) |
| `mixed_signals` | Ada log/event pengganggu dari failure lain |

## Hasil seed 4242

| Metrik | V0.3 baseline | V0.4 evidence fusion |
|---|---:|---:|
| Top-1 pada 384 known | 0.5052 | 0.8672 |
| Top-3 kandidat (bukan prediksi final) | — | 1.0000 |
| Unknown abstention (96 cases) | — | 1.0000 |
| MRR kandidat V0.4 | — | 0.9961 |
| Evidence ID integrity | — | 1.0000 |

**Mengapa Top-3 nyaris sempurna?** Dataset cuma berisi 4 kelas known yang gejalanya eksplisit. Top-3 tetap memasukkan kandidat yang belum memenuhi gate >=2 sources; ini menunjukkan ranking *candidate recall*, bukan keberhasilan diagnosis. Dalam kondisi `event_and_log_missing`, Top-1 V0.4 memang **0**, karena menolak memutuskan dari metrik saja. Itu keputusan desain untuk safety, bukan crash.

Lihat [JSON lengkap](benchmark-v04.json) untuk skor per kondisi, seed, dan batasan.

## Supaya layak penelitian sungguhan

1. Freeze hipotesis & evaluasi; cari sumber insiden nyata/anonim yang legal dibagikan.
2. Label independen oleh engineer berbeda; lindungi pemisahan train/val/test per cluster, service, time, dan incident family.
3. Tambahkan novel failure class, clock skew, monitoring gaps, confounders, concurrent incidents, escalation history, false positives.
4. Laporkan calibration, selective risk-coverage, incident-level bootstrap CI, RCA Top-K & evidence attribution, unsafe recommendation rate.
5. Bandingkan time-to-diagnosis manusia vs operator dengan sistem, bukan cuma label matching.

[README](../README.md) · [Metodologi lebih lengkap](RESEARCH.md)
