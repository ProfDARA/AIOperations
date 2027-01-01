# 🦆 V0.6 untuk pemula: baca dalam 10 menit

## 1. Masalah sebenarnya

Bayangkan API gateway timeout. Dalam 20 detik muncul 30 alert gateway dan 6 alert payments. Kalau semuanya dibuat tiket berbeda, petugas akan dibanjiri notifikasi. V0.6 menjawab: **alarm mana yang kemungkinan bagian dari kejadian yang sama?** Ini **berbeda** dari menjawab *kenapa database rusak?* (itu tugas RCA).

- **Event / alert firing** = satu alarm yang terbit dari suatu layanan.
- **Deduplication** = firing yang berulang dan sangat mirip dihitung, tetapi tidak jadi 20 tiket.
- **Correlation** = alarm dari *beberapa* service dikelompokkan jika key, waktu dan hubungan dependensi masuk akal.
- **Root hypothesis** = dugaan service upstream yang mungkin menyumbang gangguan downstream; masih harus diperiksa manusia.
- **Priority** = urutan penanganan dari dampak, **bukan** kepastian diagnosis.

## 2. Ikuti data: tombol → 5 fungsi → hasil

```mermaid
flowchart TD
 A["Klik: Database dependency cascade"] --> B["demo_v06.inject_scenario()"]
 B --> C["correlation.ingest() 12 kali"]
 C --> D{"Transport event_id pernah ada?"}
 D -->|Ya| E["Tidak dihitung dua kali"]
 D -->|Tidak| F["_find_group(): key+time+dependency"]
 F --> G["_infer_topology(): hypothesis/unresolved"]
 G --> H["_recalculate(): max impact P0–P4"]
 H --> I["_audit() + SQLite snapshot"]
 I --> J["v06.js refresh() → queue + evidence + buttons"]
```

Lihat file berurutan: `app/demo_v06.py` → `app/correlation.py` (`ingest`, `_find_group`, `_infer_topology`, `_recalculate`) → `app/main.py` → `app/static/v06.js`.

## 3. Jalankan, kemudian amati

```bash
cp .env.example .env
# Ubah password Grafana di .env
docker compose up -d --build
```

Di browser `http://127.0.0.1:8000`, pilih **Database dependency cascade**. Angka yang diharapkan dari satu klik:

1. **12** firing: 4 alert awal + 8 alert berulang.
2. **1** correlated group: database → payments → gateway → frontend adalah dependensi bertingkat.
3. **8** deduplicated firings: bukan 8 insiden baru.
4. **4 signal IDs** (`signal:1..4`): bukti untuk dugaan `database` sebagai upstream.
5. Root state **hypothesis**, *bukan* confirmed.

Coba **Unrelated sibling failures**: payments dan catalog sama-sama menggunakan database, tetapi keduanya tidak bergantung satu sama lain secara langsung. Satu correlation key **tidak cukup**: hasilnya dua grup.

Coba **20 repeated alerts**: hanya satu jenis alert yang berulang → **1 unique signal, 19 collapsed firings**.

Coba **P0 impact scenario**: label `production` hanya what-if, tidak menyambungkan production. Keadaan root unresolved, tetapi Priority Engine tetap P0. Jika firing berikutnya tiba dengan nilai lebih ringan, `peak_auto_level` tetap P0 sampai insiden resolved. **Snooze disabled**, termasuk lewat API.

## 4. Bedakan `event_id` dengan `correlation_key`

```text
event_id = identitas SATU pengiriman alert
    event_id sama diulang = retry jaringan; jangan tambah firing.

correlation_key = petunjuk kejadian besar/trace
    key sama + waktu cocok + dependency cocok = boleh dikelompokkan.

fingerprint = service + kind
    fingerprint sama dalam 90 detik = alert firing berulang; count++.
```

Kesalahan umum: memanggil semua itu “duplicate”. Padahal retry transport dan alarm yang berkali-kali benar-benar terbit harus dilaporkan berbeda dalam pengukuran.

## 5. Action manusia

Pilih group → isi reason minimal 10 karakter → klik ACK, Snooze 5m, atau Resolve. Pilihan tercatat di `audit`. Kalian bisa menambahkan *feedback* untuk bahan evaluasi. Label `true_positive` bukan bukti ilmiah jika hanya diisi penulis sendiri; untuk studi serius perlu rater independen, blinding, dan holdout.

## 6. Saat restart Docker

SQLite menyimpan snapshot grup plus audit pada named volume. Jika API restart, grup bisa kembali muncul. **Ingat**: SQLite WAL bukan event store tahan bencana, dan tidak ada autentikasi demo ini; jangan dipakai untuk incident management sungguhan.

## 7. Cara mempelajari kode tanpa pusing

Mulai dari `test_multi_service_cascade_one_group_with_unverified_hypothesis` di `tests/test_v06.py`, lalu ubah satu hal kecil, seperti `dedup_window_seconds` di `app/policy_v06.json`. Jalankan tes lagi dan pahami mana yang gagal. Untuk pemula, mengubah policy lalu membaca test lebih efektif daripada langsung menghafal seluruh fungsi.

**Bacaan lanjut:** [Policy](V06_POLICY.md) · [Endpoint API](V06_API.md) · [Benchmark](V06_BENCHMARK.md) · [Arsitektur](ARCHITECTURE.md).
