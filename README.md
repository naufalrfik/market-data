# market-data
Harga pasar harian untuk Market Brief (hanya data publik).

## Jadwal
GitHub Actions, Senin-Jumat: 07:05 WIB (utama) dan 07:22 WIB (cadangan, dilewati bila `prices.json` sudah baru, lengkap, dan Asia ter-update). Jadwal ini dipilih setelah ASX (06:00 WIB) dan Nikkei/Kospi (07:00 WIB) buka. Brief harian jalan setelahnya.

## prices.json (schema 2, kompatibel dengan schema 1)
- `fetched_at_utc`, `fetched_at_wib`, `ok`, `failed`, `errors`, `items`: seperti sebelumnya.
- `fresh_asia`: true bila minimal 2 dari 3 (Nikkei, Kospi, ASX) sudah punya sesi hari ini (tanggal WIB). `asia_session_dates` menunjukkan tanggal sesi tiap indeks.
- `flags`: penanda selisih mencurigakan terhadap snapshot sebelumnya (angka tidak diubah). Isi per simbol juga ada di `items[sym].flags`.
- `sectors`: peta ETF sektor SPDR -> top holding. Tiap holding punya `items[sym].sector`.
- `items[sym].session_date` / `prev_date`: tanggal sesi harga terakhir dan tanggal close pembanding (tanggal lokal bursa).
- `items[sym].prev_snap` / `pct_snap`: pembanding dari snapshot sebelumnya, bila ada.
- `snapshot_prev`: tanggal snapshot pembanding.

## history/
Satu file per tanggal WIB (`YYYY-MM-DD.json`): `{simbol: {p: harga, c: is_close, t: asof_utc, d: session_date}}`. Run kedua di hari yang sama menimpa yang pertama. Dipakai untuk validasi `prev` dan untuk tarik data historis sendiri.
