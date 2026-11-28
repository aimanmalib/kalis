# Skrip narasi — Configure 2026: A Mobility Hackathon

> Templat seragam (D36, D86). Piawai **V2** (`~/hackathon/docs/PENANDA-ARAS-ENTRI.md`): video entri BERSUARA. Lalai = **suara klon
> pemilik** (ElevenLabs, EN) dari baris di bawah, DIISYTIHAR pada kad akhir dan bahagian "Use of AI" — dibenarkan kecuali
> `POLISI-AI.md` keputusan 3 melarang suara sintetik. Bila dilarang: **peserta** membaca baris yang sama (langkah di bawah).
> Pengukuran audio akhir = piawai V3–V6; kaedah filem = V9 (`~/bifrost-meter-video-baru/README.md`).

## Suara klon (lalai)

Baris di bawah = skrip suara (`sari` + `baca`) untuk alat suara klon pemilik; masa mula = masa kapsyen. Selepas render: ukur V3–V5
dengan `python3 ~/hackathon/semak_hantar.py 2026-configure-2026-a-mobility-hackathon` (`hantar.json` `"piawai": 2`, `video[].suara: true`).

## Bila suara sintetik dilarang — peserta membaca

Baca baris di bawah ke perakam suara telefon di bilik senyap, satu ambilan, rentak tenang (tersasul tidak mengapa — ulang baris itu).
Hantar fail audio ke Telegram bot dengan perkataan `narasi 2026-configure-2026-a-mobility-hackathon` (disimpan sebagai fail narasi, bukan arahan), atau ke FILE DROP.
Pembantu kod meletakkannya di bawah video dan memulangkan fail akhir.

Setiap baris bermula pada masa kapsyennya muncul (dari fail `.srt` video semasa). Bila video dirakam semula, kemas jadual ini dari
fail sari kata baharu.

## Baris

| Mula | Baca ini |
|---|---|
| 0:00 | |
