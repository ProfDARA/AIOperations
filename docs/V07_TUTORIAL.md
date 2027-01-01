# 🦆 Tutorial Noob V0.7: Response Copilot

**Paling penting:** ini **sistem latihan**, bukan alat perbaikan server production. Tidak ada SSH, kubectl, Docker socket, cloud token, pager, atau eksekutor. Klik *Simulate* hanya membuat daftar hasil palsu yang dapat diaudit.

## 1. Analoginya

Bayangkan 20 alarm berbunyi di ruang server:

1. **V0.6** menggabungkan alarm yang diyakini satu episode gangguan. Yang lain tetap terpisah.
2. **V0.5** menghitung prioritas P0–P4 berdasarkan dampak, bukan kepastian diagnosis.
3. **V0.7** menulis *rencana pemeriksaan*, menunjuk nomor bukti, dan meminta operator mengakui alarm.
4. Setelah review, operator bisa menjalankan **simulasi**. Tidak ada perubahan server.
5. Kalau data insiden berubah, rencana lama **hangus**. Buat lagi dari bukti baru.
6. Klik **Download Markdown draft** untuk laporan retrospektif yang masih perlu diverifikasi.

## 2. Persiapan

```bash
cd restuaji-aiops
cp .env.example .env
# Isi GRAFANA_ADMIN_PASSWORD dengan password lokal yang aman.
docker compose config
docker compose up -d --build
```

Buka `http://localhost:8000`. Tanpa Docker, API bisa dijalankan dari Python venv setelah menginstal `requirements-dev.txt` dengan `uvicorn app.main:app --host 127.0.0.1 --port 8000`; versi tanpa Docker tidak otomatis membawa Grafana/Loki.

## 3. Demo klik-per-klik

**Skenario A — RCA belum punya bukti cukup:**

1. Di panel V0.6, pilih **20 repeated alerts**; klik grup yang muncul.
2. Gulir ke **V0.7 Response Copilot**. Klik **Create response plan**.
3. Akan muncul langkah pemeriksaan *read_only*; **tidak** ada usulan remediasi ketika kandidat root belum didukung oleh dua service.
4. Klik **Acknowledge** di panel V0.6, isi alasan 10–300 karakter.
5. Klik **Approve dry-run** di V0.7. Ini pengakuan operator demo, bukan persetujuan resmi.
6. Klik **Run pure simulation**. Semua langkah mendapat status `simulated_ok`; tidak ada server yang berubah.

**Skenario B — Hipotesis root dan usulan perubahan:**

1. Pilih **Database dependency cascade** di V0.6, pilih grup database–payments–gateway.
2. Buat plan. Kalau root candidate memiliki bukti dari dua service atau lebih dan bukan P0/risiko keamanan, plan memiliki langkah `proposed_change`.
3. Ingat: *proposed_change* hanyalah teks yang menyarankan review manusia, **bukan tombol rollback/restart**.
4. Pilih **Inject failure at step → step-2**. Setelah ACK dan approval, klik simulasi. Langkah setelah titik gagal tercatat `skipped_after_injected_failure`.
5. Ekspor postmortem. Ia tetap menyebut *hypothesis*, bukan *confirmed cause*.

**Skenario C — Persetujuan kedaluwarsa:**

1. Buat plan V0.7 dan ACK insiden.
2. Sebelum simulasi, injeksikan alarm baru yang masuk grup yang sama, atau perbarui estimasi dampak pada panel V0.6.
3. Plan otomatis berubah menjadi `stale`; approval lama tidak dapat dipakai.
4. Buat plan baru untuk memakai bukti terbaru.

**Skenario D — P0:** pilih **P0 impact scenario**, buat rencana, lalu ACK. Rencana P0 hanya diagnostik. Untuk menyetujui dry-run P0, centang *I acknowledge P0 risk*. Tidak ada jalan pintas untuk menghasilkan langkah perubahan P0.

## 4. Istilah penting

| Istilah | Makna sederhana |
|---|---|
| Evidence ID | Nomor untuk menunjuk sinyal yang benar-benar diamati, misalnya `signal:2` |
| RCA hypothesis | Dugaan penyebab, bukan diagnosis yang sudah dibuktikan |
| Dry-run | Berpura-pura mengeksekusi rencana untuk mengetes alur keputusan |
| Stale plan | Rencana lama tidak cocok lagi dengan kondisi insiden terbaru |
| Audit | Riwayat perubahan status plan dan keputusan demo |
| Postmortem draft | Ringkasan untuk ditinjau manusia; bukan bukti pemulihan |

## 5. Troubleshooting

- **`HTTP 409: Acknowledge ...`** → ACK grup di V0.6 terlebih dahulu.
- **`HTTP 409: Explicit risk acknowledgment required ...`** → Untuk P0, centang risk acknowledgement. Tidak mengubah scope diagnostik.
- **`HTTP 409: ... stale ...`** → Data berubah; klik **Create response plan** lagi.
- **`HTTP 409: ... simulated ...`** → Plan selesai; tidak boleh dijalankan ulang. Buat plan baru untuk eksperimen lain.
- **`HTTP 422`** → Alasan minimal 10 karakter atau field/form tidak valid.
- **Grafana kosong** → Cek `docker compose logs -f --tail=80 aiops-api prometheus alloy`; API tetap dapat diuji terpisah.
- **Rencana hilang setelah restart** → Persistensi hanya aktif bila `AIOPS_V06_DB` mengarah ke SQLite. Docker Compose sudah mengaktifkannya pada named volume.

## 6. Tujuan belajar

Mampu menjelaskan beda *detection, correlation, RCA, priority, action plan, dry-run,* dan *recovery verification*. **Simulated OK ≠ Production OK.**

[Lihat desain teknis](V07_ARCHITECTURE.md) · [Contoh API](V07_API.md) · [Keamanan](V07_SECURITY.md) · [README](../README.md)
