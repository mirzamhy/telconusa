-- File 6 dari 6 (OPSIONAL, untuk demo). Karyawan dan payroll contoh,
-- termasuk Rina (EMP-0042) dari contoh perhitungan di blueprint.
-- Jangan dijalankan di database produksi.
set search_path to hrm, public;

insert into hrm.karyawan (karyawan_id, nama_lengkap, jabatan_id, area_id, atasan_id,
                          email_kantor, tgl_masuk, status_kerja, gaji_pokok, status_ptkp,
                          nama_bank, nomor_rekening)
select v.id, v.nama, j.jabatan_id, a.area_id, v.atasan, v.email, v.masuk::date, 'AKTIF',
       v.gaji, v.ptkp, 'BANK CONTOH', v.rek
  from (values
    ('EMP-0001', 'Hendra Wijaya',   'Direktur Utama',         'AREA-JKT-HQ',  null,       'hendra@telkonusa.test', '2020-01-02', 30000000, 'K/2',  '0000000001'),
    ('EMP-0002', 'Sari Lestari',    'Manajer HR',             'AREA-JKT-HQ',  'EMP-0001', 'sari@telkonusa.test',   '2021-03-01', 15000000, 'K/1',  '0000000002'),
    ('EMP-0003', 'Dimas Pratama',   'Staf Payroll',           'AREA-JKT-HQ',  'EMP-0002', 'dimas@telkonusa.test',  '2022-07-01',  7000000, 'TK/0', '0000000003'),
    ('EMP-0004', 'Maya Anggraini',  'Manajer Keuangan',       'AREA-JKT-HQ',  'EMP-0001', 'maya@telkonusa.test',   '2021-02-01', 15000000, 'K/0',  '0000000004'),
    ('EMP-0005', 'Fajar Nugroho',   'Staf AP',                'AREA-JKT-HQ',  'EMP-0004', 'fajar@telkonusa.test',  '2023-01-09',  6500000, 'TK/0', '0000000005'),
    ('EMP-0006', 'Agus Setiawan',   'Manajer SCM',            'GDG-BDG',      'EMP-0001', 'agus@telkonusa.test',   '2021-05-03', 14000000, 'K/1',  '0000000006'),
    ('EMP-0007', 'Teguh Saputra',   'Supervisor Operasional', 'AREA-JKT-SEL', 'EMP-0001', 'teguh@telkonusa.test',  '2022-01-03',  9000000, 'K/0',  '0000000007'),
    ('EMP-0008', 'Dewi Kartika',    'Staf Pengadaan',         'GDG-BDG',      'EMP-0006', 'dewi@telkonusa.test',   '2023-04-03',  6000000, 'TK/0', '0000000008'),
    ('EMP-0042', 'Rina Marlina',   'Teknisi Lapangan',       'AREA-JKT-SEL', 'EMP-0007', 'rina@telkonusa.test',   '2024-08-01',  5000000, 'TK/0', '0000000042')
  ) as v(id, nama, jabatan, area, atasan, email, masuk, gaji, ptkp, rek)
  join hrm.jabatan j on j.nama_jabatan = v.jabatan
  join hrm.area_kerja a on a.kode = v.area;

insert into hrm.sertifikat (karyawan_id, jenis_sertifikat, nama_sertifikat, nomor_sertifikat, tgl_terbit, tgl_kedaluwarsa)
values ('EMP-0042', 'K3_KETINGGIAN', 'K3 Bekerja di Ketinggian', 'K3H-2025-0042', '2025-01-15', '2028-01-15'),
       ('EMP-0042', 'FIBER_OPTIK',   'Teknisi Fiber Optik',      'FO-2025-0042',  '2025-02-10', '2027-02-10');

insert into hrm.jadwal_shift (karyawan_id, shift_id, tanggal, lokasi_tugas)
select 'EMP-0042', s.shift_id, date '2026-11-24', 'WO-000123'
  from hrm.shift s where s.kode = 'SFT-PAGI';

-- Payroll PAY-2026-11 untuk Rina, angka persis contoh blueprint.
insert into hrm.periode_payroll (kode_periode, periode_mulai, periode_akhir, tgl_bayar_rencana, dibuat_oleh_id)
values ('PAY-2026-11', '2026-10-21', '2026-11-20', '2026-11-28', 'EMP-0003');

insert into hrm.payroll_karyawan (periode_payroll_id, karyawan_id, departemen_id, gaji_pokok_snapshot,
                                  status_ptkp_snapshot, hari_kerja, hari_hadir,
                                  total_pendapatan, total_potongan, total_beban_perusahaan, gaji_bersih,
                                  status_perhitungan)
select p.periode_payroll_id, k.karyawan_id, j.departemen_id, k.gaji_pokok, k.status_ptkp, 22, 20,
       6760115, 327906, 614400, 6432209, 'CALCULATED'
  from hrm.periode_payroll p, hrm.karyawan k join hrm.jabatan j using (jabatan_id)
 where p.kode_periode = 'PAY-2026-11' and k.karyawan_id = 'EMP-0042';

insert into hrm.detail_payroll (payroll_karyawan_id, komponen_id, nominal, kuantitas, tarif, dasar_perhitungan, keterangan)
select pk.payroll_karyawan_id, kg.komponen_id, v.nominal, v.qty, v.tarif, v.dasar, v.ket
  from (values
    ('GAJI_POKOK',      5000000, null::numeric, null::numeric, null::bigint, null),
    ('TUNJ_JABATAN',    1000000, null, null, null, null),
    ('TRANSPORT_MAKAN',  500000, 20,   25000,  null,    '20 hari hadir tepat waktu'),
    ('LEMBUR',           260115, 4,    34682,  6000000, '1 jam x 1,5 + 3 jam x 2'),
    ('BPJS_KES_KRY',      60000, null, 0.01,   6000000, null),
    ('JHT_KRY',          120000, null, 0.02,   6000000, null),
    ('JP_KRY',            60000, null, 0.01,   6000000, null),
    ('PPH21',             87906, null, 0.0125, 7032515, 'TER bulanan TK/0'),
    ('BPJS_KES_PRSH',    240000, null, 0.04,   6000000, null),
    ('JHT_PRSH',         222000, null, 0.037,  6000000, null),
    ('JP_PRSH',          120000, null, 0.02,   6000000, null),
    ('JKK',               14400, null, 0.0024, 6000000, null),
    ('JKM',               18000, null, 0.003,  6000000, null)
  ) as v(kode, nominal, qty, tarif, dasar, ket)
  join hrm.komponen_gaji kg on kg.kode_komponen = v.kode
  cross join hrm.payroll_karyawan pk
  join hrm.periode_payroll p using (periode_payroll_id)
 where p.kode_periode = 'PAY-2026-11' and pk.karyawan_id = 'EMP-0042';

update hrm.periode_payroll
   set status_periode = 'CALCULATED', dihitung_oleh_id = 'EMP-0003'
 where kode_periode = 'PAY-2026-11';

select hrm.fn_susun_ringkasan_biaya(periode_payroll_id)
  from hrm.periode_payroll where kode_periode = 'PAY-2026-11';

-- Staf HR untuk akun demo dashboard. Aman dijalankan ulang di database yang sudah terisi.
insert into hrm.karyawan (karyawan_id, nama_lengkap, jabatan_id, area_id, atasan_id, email_kantor,
                          tgl_masuk, status_kerja, gaji_pokok, status_ptkp, nama_bank, nomor_rekening)
select 'EMP-0010', 'Lina Rahma', j.jabatan_id, a.area_id, 'EMP-0002', 'lina@telkonusa.test',
       date '2023-06-01', 'AKTIF', 6500000, 'TK/0', 'BANK CONTOH', '0000000010'
  from hrm.jabatan j, hrm.area_kerja a
 where j.nama_jabatan = 'Staf HR' and a.kode = 'AREA-JKT-HQ'
on conflict (karyawan_id) do nothing;

-- =====================================================================================
-- Bagian 2: data untuk beranda dashboard (tanggal demo 24 November 2026, HARI_DEMO di .env).
-- Aman dijalankan ulang. Database yang sudah memuat bagian atas cukup menjalankan bagian ini.
-- Hendra (EMP-0001) sengaja tidak diberi data supaya keadaan kosong tetap bisa dicoba.
-- PAY-2026-11 tidak disentuh supaya angka payroll Rina tetap sama dengan blueprint.
-- =====================================================================================

-- Anggota tim Teguh, staf gudang, dan karyawan baru yang sedang onboarding.
insert into hrm.karyawan (karyawan_id, nama_lengkap, jabatan_id, area_id, atasan_id, email_kantor,
                          tgl_masuk, status_kerja, gaji_pokok, status_ptkp, nama_bank, nomor_rekening)
select v.id, v.nama, j.jabatan_id, a.area_id, v.atasan, v.email, v.masuk::date, v.status,
       v.gaji, v.ptkp, 'BANK CONTOH', v.rek
  from (values
    ('EMP-0043', 'Bayu Santoso',        'Teknisi Lapangan', 'AREA-JKT-SEL', 'EMP-0007', 'bayu@telkonusa.test',  '2023-11-06', 'AKTIF',      5200000, 'K/1',  '0000000043'),
    ('EMP-0044', 'Putri Ayu Handayani', 'Teknisi Lapangan', 'AREA-JKT-SEL', 'EMP-0007', 'putri@telkonusa.test', '2024-03-04', 'AKTIF',      5000000, 'TK/0', '0000000044'),
    ('EMP-0045', 'Yoga Prasetyo',       'Teknisi Lapangan', 'AREA-JKT-SEL', 'EMP-0007', 'yoga@telkonusa.test',  '2026-09-01', 'PROBATION',  4800000, 'TK/0', '0000000045'),
    ('EMP-0046', 'Nadia Rahmawati',     'Agen Support',     'AREA-JKT-HQ',  'EMP-0007', 'nadia@telkonusa.test', '2025-12-15', 'AKTIF',      4900000, 'TK/0', '0000000046'),
    ('EMP-0047', 'Rizky Ananda',        'Sales Executive',  'AREA-JKT-HQ',  'EMP-0001', 'rizky@telkonusa.test', '2026-11-17', 'ONBOARDING', 5500000, 'TK/0', '0000000047'),
    ('EMP-0048', 'Wulan Sari',          'Staf Gudang',      'GDG-BDG',      'EMP-0006', 'wulan@telkonusa.test', '2024-06-03', 'AKTIF',      4600000, 'K/0',  '0000000048')
  ) as v(id, nama, jabatan, area, atasan, email, masuk, status, gaji, ptkp, rek)
  join hrm.jabatan j on j.nama_jabatan = v.jabatan
  join hrm.area_kerja a on a.kode = v.area
on conflict (karyawan_id) do nothing;

-- Event employee.hired dari trigger: yang lama sudah terkirim, milik Rizky gagal ke SCM
-- sampai jatah coba ulang habis (contoh untuk tombol "Kirim ulang yang gagal").
update hrm.catatan_event e
   set status_proses = 'TERKIRIM',
       dibuat_pada = (k.tgl_masuk + time '08:00') at time zone 'Asia/Jakarta',
       diproses_pada = (k.tgl_masuk + time '08:01') at time zone 'Asia/Jakarta'
  from hrm.karyawan k
 where e.jenis_event = 'employee.hired' and e.referensi_id = k.karyawan_id and e.status_proses = 'MENUNGGU'
   and k.karyawan_id in ('EMP-0043', 'EMP-0044', 'EMP-0045', 'EMP-0046', 'EMP-0048');

update hrm.catatan_event
   set status_proses = 'DEAD_LETTER', jumlah_percobaan = 4, coba_lagi_pada = null,
       dibuat_pada = timestamptz '2026-11-17 08:00+07', pesan_galat = 'SCM: HTTP 502'
 where jenis_event = 'employee.hired' and referensi_id = 'EMP-0047' and status_proses = 'MENUNGGU';

insert into hrm.onboarding (karyawan_id, tgl_mulai)
values ('EMP-0047', '2026-11-17')
on conflict (karyawan_id) do nothing;

-- Kontrak. Yoga (masa percobaan) dan Nadia (PKWT) berakhir dalam 60 hari.
insert into hrm.kontrak_kerja (karyawan_id, jenis_kontrak, tgl_mulai, tgl_akhir, disetujui_oleh_id)
select v.k, v.jenis, v.mulai::date, v.akhir::date, 'EMP-0002'
  from (values
    ('EMP-0042', 'PKWTT',     '2024-11-01', null),
    ('EMP-0043', 'PKWTT',     '2024-02-05', null),
    ('EMP-0045', 'PROBATION', '2026-09-01', '2026-11-30'),
    ('EMP-0046', 'PKWT',      '2025-12-15', '2026-12-14'),
    ('EMP-0047', 'PROBATION', '2026-11-17', '2027-02-16')
  ) as v(k, jenis, mulai, akhir)
 where not exists (select 1 from hrm.kontrak_kerja kk where kk.karyawan_id = v.k and kk.tgl_mulai = v.mulai::date);

-- Sertifikat. K3 Bayu habis 20 Desember (muncul di "Perlu ditindak"). Yoga belum punya K3,
-- jadi tidak ikut daftar teknisi tersedia untuk CRM.
insert into hrm.sertifikat (karyawan_id, jenis_sertifikat, nama_sertifikat, nomor_sertifikat, tgl_terbit, tgl_kedaluwarsa)
select v.* from (values
    ('EMP-0043', 'K3_KETINGGIAN', 'K3 Bekerja di Ketinggian', 'K3H-2024-0043', date '2024-12-20', date '2026-12-20'),
    ('EMP-0043', 'FIBER_OPTIK',   'Teknisi Fiber Optik',      'FO-2024-0043',  date '2024-01-15', date '2027-01-15'),
    ('EMP-0044', 'K3_KETINGGIAN', 'K3 Bekerja di Ketinggian', 'K3H-2025-0044', date '2025-04-10', date '2028-04-10')
  ) as v(k, jenis, nama, nomor, terbit, habis)
 where not exists (select 1 from hrm.sertifikat s where s.nomor_sertifikat = v.nomor);

-- Jadwal shift minggu ini.
insert into hrm.jadwal_shift (karyawan_id, shift_id, tanggal, lokasi_tugas)
select v.k, s.shift_id, v.tgl::date, v.lokasi
  from (values
    ('EMP-0042', 'SFT-PAGI',   '2026-11-25', 'WO-000131'),
    ('EMP-0042', 'SFT-SIANG',  '2026-11-26', 'WO-000137'),
    ('EMP-0042', 'SFT-PAGI',   '2026-11-27', 'WO-000142'),
    ('EMP-0043', 'SFT-SIANG',  '2026-11-24', 'WO-000125'),
    ('EMP-0043', 'SFT-SIANG',  '2026-11-25', 'WO-000132'),
    ('EMP-0045', 'SFT-PAGI',   '2026-11-24', 'WO-000124'),
    ('EMP-0045', 'SFT-PAGI',   '2026-11-25', 'WO-000133'),
    ('EMP-0046', 'SFT-SUP-1',  '2026-11-24', null),
    ('EMP-0046', 'SFT-SUP-1',  '2026-11-25', null),
    ('EMP-0048', 'SFT-GUDANG', '2026-11-24', null)
  ) as v(k, shift, tgl, lokasi)
  join hrm.shift s on s.kode = v.shift
on conflict (karyawan_id, tanggal) do nothing;

-- Absensi pekan lalu (Rina) dan hari ini. Bayu masuk siang jadi belum absen, Putri sedang cuti.
insert into hrm.absensi (karyawan_id, jadwal_id, tgl_absensi, jam_masuk, jam_pulang, metode_absensi,
                         status_absensi, menit_terlambat)
select v.k, js.jadwal_id, v.tgl::date, v.masuk::timestamptz, v.pulang::timestamptz, v.metode, v.status, v.telat
  from (values
    ('EMP-0042', '2026-11-16', '2026-11-16 06:55+07', '2026-11-16 16:04+07', 'MOBILE_GPS', 'HADIR',     0),
    ('EMP-0042', '2026-11-17', '2026-11-17 06:50+07', '2026-11-17 16:10+07', 'MOBILE_GPS', 'HADIR',     0),
    ('EMP-0042', '2026-11-18', '2026-11-18 07:21+07', '2026-11-18 16:02+07', 'MOBILE_GPS', 'TERLAMBAT', 21),
    ('EMP-0042', '2026-11-19', '2026-11-19 06:58+07', '2026-11-19 16:00+07', 'MOBILE_GPS', 'HADIR',     0),
    ('EMP-0042', '2026-11-20', '2026-11-20 06:53+07', null,                  'MOBILE_GPS', 'HADIR',     0),
    ('EMP-0042', '2026-11-23', '2026-11-23 06:57+07', '2026-11-23 16:06+07', 'MOBILE_GPS', 'HADIR',     0),
    ('EMP-0042', '2026-11-24', '2026-11-24 06:52+07', null,                  'MOBILE_GPS', 'HADIR',     0),
    ('EMP-0045', '2026-11-24', '2026-11-24 07:24+07', null,                  'MOBILE_GPS', 'TERLAMBAT', 24),
    ('EMP-0044', '2026-11-24', null,                  null,                  'WEB',        'CUTI',      0),
    ('EMP-0046', '2026-11-24', '2026-11-24 06:58+07', null,                  'WEB',        'HADIR',     0),
    ('EMP-0048', '2026-11-24', '2026-11-24 07:55+07', null,                  'MOBILE_GPS', 'HADIR',     0),
    ('EMP-0007', '2026-11-24', '2026-11-24 07:51+07', null,                  'WEB',        'HADIR',     0),
    ('EMP-0002', '2026-11-24', '2026-11-24 07:40+07', null,                  'WEB',        'HADIR',     0),
    ('EMP-0003', '2026-11-24', '2026-11-24 07:58+07', null,                  'WEB',        'HADIR',     0),
    ('EMP-0004', '2026-11-24', '2026-11-24 07:35+07', null,                  'WEB',        'HADIR',     0),
    ('EMP-0005', '2026-11-24', '2026-11-24 08:20+07', null,                  'WEB',        'TERLAMBAT', 20),
    ('EMP-0006', '2026-11-24', '2026-11-24 07:45+07', null,                  'MOBILE_GPS', 'HADIR',     0),
    ('EMP-0008', '2026-11-24', '2026-11-24 07:50+07', null,                  'MOBILE_GPS', 'HADIR',     0),
    ('EMP-0010', '2026-11-24', '2026-11-24 07:46+07', null,                  'WEB',        'HADIR',     0),
    ('EMP-0047', '2026-11-24', '2026-11-24 07:50+07', null,                  'WEB',        'HADIR',     0)
  ) as v(k, tgl, masuk, pulang, metode, status, telat)
  left join hrm.jadwal_shift js on js.karyawan_id = v.k and js.tanggal = v.tgl::date
on conflict (karyawan_id, tgl_absensi) do nothing;

-- Rina lupa absen pulang hari Jumat lalu.
insert into hrm.koreksi_absensi (karyawan_id, tanggal, absensi_id, pengaju_id, jenis_koreksi,
                                 jam_pulang_usulan, alasan, tgl_pengajuan)
select 'EMP-0042', date '2026-11-20', a.absensi_id, 'EMP-0042', 'LUPA_PULANG',
       timestamptz '2026-11-20 16:05+07', 'Baterai HP habis setelah pekerjaan di WO-000118',
       timestamptz '2026-11-21 08:12+07'
  from hrm.absensi a
 where a.karyawan_id = 'EMP-0042' and a.tgl_absensi = '2026-11-20'
   and not exists (select 1 from hrm.koreksi_absensi ka
                    where ka.karyawan_id = 'EMP-0042' and ka.tanggal = '2026-11-20');

-- Saldo cuti tahunan 2026.
insert into hrm.saldo_cuti (karyawan_id, jenis_cuti_id, tahun, hak_hari, terpakai_hari)
select v.k, jc.jenis_cuti_id, 2026, 12, v.pakai
  from (values ('EMP-0042', 3), ('EMP-0043', 2), ('EMP-0044', 6), ('EMP-0005', 4), ('EMP-0007', 5), ('EMP-0046', 1))
       as v(k, pakai)
  join hrm.jenis_cuti jc on jc.kode = 'TAHUNAN'
on conflict (karyawan_id, jenis_cuti_id, tahun) do nothing;

-- Pengajuan cuti: dua menunggu Teguh, satu menunggu Manajer HR (tahap 2), sisanya riwayat.
insert into hrm.cuti (karyawan_id, jenis_cuti_id, tgl_mulai, tgl_akhir, durasi_hari, alasan,
                      status_pengajuan, tgl_pengajuan)
select v.k, jc.jenis_cuti_id, v.mulai::date, v.akhir::date, v.durasi, v.alasan, v.status, v.diajukan::timestamptz
  from (values
    ('EMP-0042', 'TAHUNAN', '2026-08-12', '2026-08-14', 3, 'Pulang kampung',                'DISETUJUI',         '2026-07-20 19:30+07'),
    ('EMP-0043', 'SAKIT',   '2026-11-05', '2026-11-05', 1, 'Demam, surat dokter terlampir', 'DISETUJUI',         '2026-11-05 06:40+07'),
    ('EMP-0044', 'TAHUNAN', '2026-11-24', '2026-11-25', 2, 'Acara keluarga',                'DISETUJUI',         '2026-11-10 20:05+07'),
    ('EMP-0005', 'TAHUNAN', '2026-12-14', '2026-12-18', 5, 'Liburan akhir tahun',           'DISETUJUI_TAHAP_1', '2026-11-18 10:22+07'),
    ('EMP-0042', 'TAHUNAN', '2026-12-21', '2026-12-22', 2, 'Menghadiri pernikahan saudara', 'DIAJUKAN',          '2026-11-23 19:12+07'),
    ('EMP-0046', 'IZIN',    '2026-11-27', '2026-11-27', 1, 'Mengurus dokumen di kelurahan', 'DIAJUKAN',          '2026-11-24 07:10+07')
  ) as v(k, jenis, mulai, akhir, durasi, alasan, status, diajukan)
  join hrm.jenis_cuti jc on jc.kode = v.jenis
 where not exists (select 1 from hrm.cuti c where c.karyawan_id = v.k and c.tgl_mulai = v.mulai::date);

insert into hrm.persetujuan_cuti (cuti_id, urutan_tahap, penyetuju_id, keputusan, waktu_keputusan)
select c.cuti_id, v.tahap, v.penyetuju, v.keputusan, v.waktu::timestamptz
  from (values
    ('EMP-0042', '2026-08-12', 1, 'EMP-0007', 'DISETUJUI', '2026-07-21 08:30+07'),
    ('EMP-0043', '2026-11-05', 1, 'EMP-0007', 'DISETUJUI', '2026-11-05 09:02+07'),
    ('EMP-0044', '2026-11-24', 1, 'EMP-0007', 'DISETUJUI', '2026-11-11 08:15+07'),
    ('EMP-0005', '2026-12-14', 1, 'EMP-0004', 'DISETUJUI', '2026-11-19 09:40+07'),
    ('EMP-0005', '2026-12-14', 2, 'EMP-0002', 'MENUNGGU',  null)
  ) as v(k, mulai, tahap, penyetuju, keputusan, waktu)
  join hrm.cuti c on c.karyawan_id = v.k and c.tgl_mulai = v.mulai::date
on conflict (cuti_id, urutan_tahap) do nothing;

-- Lembur. Lembur darurat Rina 13 November adalah 4 jam di rincian PAY-2026-11.
insert into hrm.lembur (karyawan_id, tanggal, jam_mulai, jam_selesai, total_jam, alasan, darurat, tiket_id,
                        status_pengajuan)
select v.k, v.tgl::date, v.mulai::timestamptz, v.selesai::timestamptz, v.jam, v.alasan, v.darurat, v.tiket, v.status
  from (values
    ('EMP-0043', '2026-11-12', '2026-11-12 22:00+07', '2026-11-13 00:00+07', 2, 'Perbaikan kabel putus di Kemang',   false, null,                'DISETUJUI'),
    ('EMP-0042', '2026-11-13', '2026-11-13 17:00+07', '2026-11-13 21:00+07', 4, 'Gangguan P1 pelanggan korporat',    true,  'TKT-20261113-0918', 'DISETUJUI'),
    ('EMP-0045', '2026-11-23', '2026-11-23 16:00+07', '2026-11-23 18:00+07', 2, 'Menyelesaikan instalasi WO-000121', false, null,                'DIAJUKAN')
  ) as v(k, tgl, mulai, selesai, jam, alasan, darurat, tiket, status)
 where not exists (select 1 from hrm.lembur l where l.karyawan_id = v.k and l.tanggal = v.tgl::date);

insert into hrm.persetujuan_lembur (lembur_id, penyetuju_id, keputusan, waktu_keputusan)
select l.lembur_id, 'EMP-0007', 'DISETUJUI', l.jam_selesai + interval '10 hours'
  from hrm.lembur l
 where l.status_pengajuan = 'DISETUJUI' and l.karyawan_id in ('EMP-0042', 'EMP-0043')
on conflict (lembur_id) do nothing;

-- Event masuk dari CRM dan Finance.
insert into hrm.catatan_event (event_id, arah, jenis_event, modul_mitra, correlation_id, referensi_entitas,
                               referensi_id, payload, status_proses, dibuat_pada, diproses_pada)
select v.id, 'MASUK', v.jenis, v.modul, v.id, v.entitas, v.ref,
       jsonb_build_object('event_id', v.id, 'event_type', v.jenis, 'version', 1, 'data', v.data::jsonb),
       'DIPROSES', v.waktu::timestamptz, v.waktu::timestamptz + interval '1 second'
  from (values
    ('evt-crm-20261113-0918', 'ticket.created',          'CRM',     'tiket',     'TKT-20261113-0918',
     '{"ticket_id":"TKT-20261113-0918","priority":"P1","area":"AREA-JKT-SEL"}',                          '2026-11-13 16:40+07'),
    ('evt-fin-20261121-com',  'commission.finalized',    'FINANCE', 'periode',   'PAY-2026-11',
     '{"period":"PAY-2026-11","count":4}',                                                               '2026-11-21 09:05+07'),
    ('evt-crm-20261122-sub',  'subscription.terminated', 'CRM',     'langganan', 'SUB-004512',
     '{"subscription_id":"SUB-004512","terminated_at":"2026-11-22","days_active":61}',                   '2026-11-22 14:18+07'),
    ('evt-crm-20261124-wo',   'workorder.assigned',      'CRM',     'workorder', 'WO-000123',
     '{"workorder_id":"WO-000123","employee_id":"EMP-0042","date":"2026-11-24"}',                        '2026-11-24 06:30+07'),
    ('evt-crm-20261124-wo2',  'workorder.completed',     'CRM',     'workorder', 'WO-000124',
     '{"workorder_id":"WO-000124","employee_id":"EMP-0045","completed_at":"2026-11-24T10:12:00+07:00"}', '2026-11-24 10:12+07')
  ) as v(id, jenis, modul, entitas, ref, data, waktu)
on conflict (event_id) do nothing;

-- Payroll Oktober sudah dibayar, supaya Rina punya slip terakhir. Melewati alur status lengkap:
-- DRAFT -> CALCULATED (Dimas) -> HR_APPROVED (Sari) -> FINANCE_APPROVED (Maya) -> PAID.
do $$
declare
  v_periode integer;
  v_pk integer;
begin
  if exists (select 1 from hrm.periode_payroll where kode_periode = 'PAY-2026-10') then
    return;
  end if;

  insert into hrm.periode_payroll (kode_periode, periode_mulai, periode_akhir, tgl_bayar_rencana, dibuat_oleh_id)
  values ('PAY-2026-10', '2026-09-21', '2026-10-20', '2026-10-28', 'EMP-0003')
  returning periode_payroll_id into v_periode;

  insert into hrm.payroll_karyawan (periode_payroll_id, karyawan_id, departemen_id, gaji_pokok_snapshot,
                                    status_ptkp_snapshot, hari_kerja, hari_hadir, total_pendapatan,
                                    total_potongan, total_beban_perusahaan, gaji_bersih, status_perhitungan)
  select v_periode, k.karyawan_id, j.departemen_id, k.gaji_pokok, k.status_ptkp, 22, 22,
         6500000, 324655, 614400, 6175345, 'CALCULATED'
    from hrm.karyawan k join hrm.jabatan j using (jabatan_id)
   where k.karyawan_id = 'EMP-0042'
  returning payroll_karyawan_id into v_pk;

  insert into hrm.detail_payroll (payroll_karyawan_id, komponen_id, nominal, kuantitas, tarif, dasar_perhitungan, keterangan)
  select v_pk, kg.komponen_id, v.nominal, v.qty, v.tarif, v.dasar, v.ket
    from (values
      ('GAJI_POKOK',      5000000, null::numeric, null::numeric, null::bigint, null),
      ('TUNJ_JABATAN',    1000000, null, null,   null,    null),
      ('TRANSPORT_MAKAN',  500000, 20,   25000,  null,    '20 hari hadir tepat waktu'),
      ('BPJS_KES_KRY',      60000, null, 0.01,   6000000, null),
      ('JHT_KRY',          120000, null, 0.02,   6000000, null),
      ('JP_KRY',            60000, null, 0.01,   6000000, null),
      ('PPH21',             84655, null, 0.0125, 6772400, 'TER bulanan TK/0'),
      ('BPJS_KES_PRSH',    240000, null, 0.04,   6000000, null),
      ('JHT_PRSH',         222000, null, 0.037,  6000000, null),
      ('JP_PRSH',          120000, null, 0.02,   6000000, null),
      ('JKK',               14400, null, 0.0024, 6000000, null),
      ('JKM',               18000, null, 0.003,  6000000, null)
    ) as v(kode, nominal, qty, tarif, dasar, ket)
    join hrm.komponen_gaji kg on kg.kode_komponen = v.kode;

  update hrm.periode_payroll
     set status_periode = 'CALCULATED', dihitung_oleh_id = 'EMP-0003', tgl_dihitung = '2026-10-22 15:00+07'
   where periode_payroll_id = v_periode;
  perform hrm.fn_susun_ringkasan_biaya(v_periode);

  insert into hrm.persetujuan_payroll (periode_payroll_id, tahap, penyetuju_id, keputusan, waktu_keputusan)
  values (v_periode, 'HR', 'EMP-0002', 'DISETUJUI', '2026-10-25 10:00+07');
  update hrm.catatan_event
     set status_proses = 'TERKIRIM', dibuat_pada = '2026-10-25 10:00+07', diproses_pada = '2026-10-25 10:00:05+07'
   where jenis_event = 'payroll.approved' and referensi_id = 'PAY-2026-10';

  insert into hrm.persetujuan_payroll (periode_payroll_id, tahap, penyetuju_id, keputusan, waktu_keputusan)
  values (v_periode, 'FINANCE', 'EMP-0004', 'DISETUJUI', '2026-10-26 14:30+07');
  update hrm.periode_payroll set ref_jurnal_finance = 'JV-2026-10-0081' where periode_payroll_id = v_periode;

  insert into hrm.catatan_event (event_id, arah, jenis_event, modul_mitra, correlation_id, referensi_entitas,
                                 referensi_id, payload, status_proses, dibuat_pada, diproses_pada)
  values ('evt-fin-20261028-paid', 'MASUK', 'payroll.paid', 'FINANCE', 'PAY-2026-10', 'periode_payroll', 'PAY-2026-10',
          '{"event_id":"evt-fin-20261028-paid","event_type":"payroll.paid","version":1,"data":{"payroll_run_id":"PAY-2026-10","payments":[{"employee_id":"EMP-0042","status":"PAID","payment_ref":"TRF-2026-10-0042"}]}}',
          'DIPROSES', '2026-10-28 09:00+07', '2026-10-28 09:00:01+07')
  on conflict (event_id) do nothing;

  insert into hrm.hasil_transfer_gaji (payroll_karyawan_id, status_transfer, ref_pembayaran_finance, event_id, tgl_transfer)
  values (v_pk, 'BERHASIL', 'TRF-2026-10-0042', 'evt-fin-20261028-paid', '2026-10-28 08:45+07');
  update hrm.periode_payroll set status_periode = 'PAID' where periode_payroll_id = v_periode;

  insert into hrm.slip_gaji (payroll_karyawan_id, nomor_slip, tgl_terbit, status_terbit)
  values (v_pk, 'SLIP-2026-10-0042', '2026-10-28 09:00+07', 'TERBIT');
end $$;

-- =====================================================================================
-- Bagian 3: data untuk modul Rekrutmen dan Kinerja. Aman dijalankan ulang.
-- =====================================================================================

-- Pelamar di setiap tahap. Rizky (EMP-0047) adalah pelamar yang sudah diterima.
insert into hrm.pelamar (jabatan_id, nama_lengkap, email, no_telepon, tgl_melamar, status_lamaran)
select j.jabatan_id, v.nama, v.email, v.telp, v.tgl::date, v.status
  from (values
    ('Teknisi Lapangan', 'Galih Pratama',   'galih@pelamar.test',  '081200000101', '2026-11-20', 'BARU'),
    ('Teknisi Lapangan', 'Sinta Maharani',  'sinta@pelamar.test',  '081200000102', '2026-11-05', 'SELEKSI'),
    ('Agen Support',     'Fikri Ramadhan',  'fikri@pelamar.test',  '081200000103', '2026-10-28', 'DITAWARI'),
    ('Sales Executive',  'Rizky Ananda',    'rizky@pelamar.test',  '081200000104', '2026-10-01', 'DITERIMA'),
    ('Staf Gudang',      'Doni Saputra',    'doni@pelamar.test',   '081200000105', '2026-10-20', 'DITOLAK')
  ) as v(jabatan, nama, email, telp, tgl, status)
  join hrm.jabatan j on j.nama_jabatan = v.jabatan
 where not exists (select 1 from hrm.pelamar p where p.email = v.email);

insert into hrm.seleksi_pelamar (pelamar_id, tahap_seleksi, tgl_seleksi, hasil_seleksi, catatan)
select p.pelamar_id, v.tahap, v.tgl::date, v.hasil, v.catatan
  from (values
    ('sinta@pelamar.test', 'BERKAS',    '2026-11-12', 'LULUS',       null),
    ('sinta@pelamar.test', 'TES',       '2026-11-18', 'LULUS',       'Tes teknis FO 82/100'),
    ('sinta@pelamar.test', 'WAWANCARA', '2026-11-25', 'MENUNGGU',    'Wawancara dengan Teguh'),
    ('fikri@pelamar.test', 'BERKAS',    '2026-10-30', 'LULUS',       null),
    ('fikri@pelamar.test', 'TES',       '2026-11-04', 'LULUS',       null),
    ('fikri@pelamar.test', 'WAWANCARA', '2026-11-10', 'LULUS',       null),
    ('fikri@pelamar.test', 'PENAWARAN', '2026-11-19', 'LULUS',       'Menerima tawaran, mulai Desember'),
    ('rizky@pelamar.test', 'BERKAS',    '2026-10-03', 'LULUS',       null),
    ('rizky@pelamar.test', 'WAWANCARA', '2026-10-15', 'LULUS',       null),
    ('rizky@pelamar.test', 'PENAWARAN', '2026-10-30', 'LULUS',       null),
    ('doni@pelamar.test',  'BERKAS',    '2026-10-22', 'LULUS',       null),
    ('doni@pelamar.test',  'TES',       '2026-10-29', 'TIDAK_LULUS', 'Tes forklift belum memenuhi')
  ) as v(email, tahap, tgl, hasil, catatan)
  join hrm.pelamar p on p.email = v.email
on conflict (pelamar_id, tahap_seleksi) do nothing;

update hrm.karyawan k set pelamar_id = p.pelamar_id
  from hrm.pelamar p
 where k.karyawan_id = 'EMP-0047' and p.email = 'rizky@pelamar.test' and k.pelamar_id is null;

-- Penilaian kinerja Q3 2026. Teknisi dan sales memakai KPI dari CRM, gudang dari SCM.
insert into hrm.penilaian_kinerja (karyawan_id, penilai_id, tahun, kuartal, nilai_kpi, nilai_perilaku, nilai_kehadiran,
                                   sumber_kpi, referensi_kpi_external)
select v.* from (values
    ('EMP-0042', 'EMP-0007', 2026, 3, 86.0, 82.0, 95.0, 'CRM',      'KPI-2026-Q3-0042'),
    ('EMP-0043', 'EMP-0007', 2026, 3, 78.5, 80.0, 88.0, 'CRM',      'KPI-2026-Q3-0043'),
    ('EMP-0044', 'EMP-0007', 2026, 3, 84.0, 85.0, 92.0, 'CRM',      'KPI-2026-Q3-0044'),
    ('EMP-0046', 'EMP-0007', 2026, 3, 80.0, 88.0, 96.0, 'INTERNAL', null),
    ('EMP-0048', 'EMP-0006', 2026, 3, 74.0, 79.0, 90.0, 'SCM',      'SCM-KPI-2026-Q3-0048'),
    ('EMP-0005', 'EMP-0004', 2026, 3, 81.0, 76.0, 85.0, 'INTERNAL', null)
  ) as v(k, penilai, tahun, kuartal, kpi, perilaku, hadir, sumber, ref)
on conflict (karyawan_id, tahun, kuartal) do nothing;

-- Teguran lisan karena terlambat berulang selama masa percobaan.
insert into hrm.disiplin (karyawan_id, penetap_id, jenis_sanksi, alasan, tgl_mulai, tgl_akhir)
select 'EMP-0045', 'EMP-0007', 'TEGURAN_LISAN', 'Terlambat lebih dari 15 menit tiga kali dalam November', '2026-11-24', null
 where not exists (select 1 from hrm.disiplin where karyawan_id = 'EMP-0045' and jenis_sanksi = 'TEGURAN_LISAN');
