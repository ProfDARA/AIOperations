# 🐣 Pemula: empat macam data dan tiga jenis keputusan

Bayangkan satu restoran pecel lele tiba-tiba kehilangan pesanan:

- **Metrics:** angka antrean, lama menunggu, pemakaian kompor (CPU/memori/error/latency).
- **Events:** catatan mesin kasir: “koneksi ke bahan baku gagal” (Kubernetes warning).
- **App logs:** catatan koki: “stok bahan tidak ter-load” (application logs).
- **Deployments:** catatan bahwa menu baru dirilis pukul 12.00 (konteks, **bukan bukti pasti** penyebab).

**Isolation Forest** mengenali bahwa pola metrics berbeda dari kebiasaan sehat. **Root Cause Analysis (RCA)** memadukan angka dan catatan untuk mengurutkan penyebab yang paling mungkin. **TF-IDF retrieval** mencari petunjuk pemeriksaan dari `docs/runbooks/*.md`. **SLM lokal opsional** menulis ringkasan hasil investigasi, bukan memutuskan kebenaran.

## Contoh OOMKilled

```mermaid
flowchart TD
  A["Memory > 87%"] --> D["RCA multi-source"]
  B["Event OOMKilled"] --> D
  C["App log: Out of memory"] --> D
  D --> E["Hypothesis: memory limit exceeded"]
  E --> F["Evidence IDs: metric:memory_pct, event:0, log:0"]
  F --> G["Runbook: inspect limits and restarts"]
```

**Evidence ID** itu seperti nomor bukti, misalnya `event:0` mengarah ke event yang ditampilkan dalam daftar incident. ID memastikan asal kutipan bisa ditelusuri, bukan membuktikan diagnosis benar. Jika cuma memori tinggi tanpa bukti lain, hasil utama `unresolved`.

## Istilah sederhana

| Kata | Makna |
|---|---|
| Anomaly | Pola tidak biasa; belum tentu insiden |
| Hypothesis | Dugaan yang perlu diverifikasi |
| Top-1 | Dugaan nomor 1 sama dengan label evaluasi |
| Top-3 | Jawaban ada di tiga kandidat teratas (bahkan jika belum cukup bukti) |
| Abstention | Sistem menolak memilih jawaban ketika bukti kurang |
| Runbook | Daftar pemeriksaan untuk operator manusia |
| Prompt injection | Isi log memerintahkan AI melakukan sesuatu, padahal log itu hanya data |
| Heuristic score | Angka peringkat buatan aturan, **bukan probabilitas** |

Baca berikutnya: [Walkthrough kode](CODE_WALKTHROUGH.md) atau [arsitektur](ARCHITECTURE.md).
