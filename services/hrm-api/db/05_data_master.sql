-- File 5 dari 6. Data master yang dibutuhkan sebelum sistem dipakai.
-- Kode pusat biaya (CC-xxx) WAJIB disamakan dengan bagan akun Finance.
-- Nilai tunjangan jabatan adalah contoh, sesuaikan dengan kesepakatan.
set search_path to hrm, public;

insert into hrm.departemen (kode, kode_pusat_biaya, nama_departemen) values
  ('DEP-01', 'CC-100', 'Direksi'),
  ('DEP-02', 'CC-200', 'SDM'),
  ('DEP-03', 'CC-300', 'Keuangan'),
  ('DEP-04', 'CC-400', 'Penjualan'),
  ('DEP-05', 'CC-500', 'Layanan'),
  ('DEP-06', 'CC-600', 'Operasional'),
  ('DEP-07', 'CC-700', 'Rantai Pasok');

insert into hrm.jabatan (kode, departemen_id, nama_jabatan, kelompok_kerja, tunjangan_jabatan)
select v.kode, d.departemen_id, v.nama, v.kelompok, v.tunjangan
  from (values
    ('POS-01', 'DEP-01', 'Direktur Utama',         'KANTOR',  5000000),
    ('POS-02', 'DEP-02', 'Manajer HR',             'KANTOR',  2500000),
    ('POS-03', 'DEP-02', 'Staf HR',                'KANTOR',   750000),
    ('POS-04', 'DEP-02', 'Staf Payroll',           'KANTOR',   750000),
    ('POS-05', 'DEP-03', 'Manajer Keuangan',       'KANTOR',  2500000),
    ('POS-06', 'DEP-03', 'Staf AR',                'KANTOR',   750000),
    ('POS-07', 'DEP-03', 'Staf AP',                'KANTOR',   750000),
    ('POS-08', 'DEP-03', 'Akuntan',                'KANTOR',  1000000),
    ('POS-09', 'DEP-04', 'Sales Manager',          'KANTOR',  2000000),
    ('POS-10', 'DEP-04', 'Sales Executive',        'KANTOR',   500000),
    ('POS-11', 'DEP-05', 'Agen Support',           'SUPPORT',  500000),
    ('POS-12', 'DEP-06', 'Supervisor Operasional', 'KANTOR',  1500000),
    ('POS-13', 'DEP-06', 'Teknisi Lapangan',       'TEKNISI', 1000000),
    ('POS-14', 'DEP-07', 'Manajer SCM',            'KANTOR',  2000000),
    ('POS-15', 'DEP-07', 'Staf Pengadaan',         'KANTOR',   750000),
    ('POS-16', 'DEP-07', 'Staf Gudang',            'GUDANG',   500000)
  ) as v(kode, dep, nama, kelompok, tunjangan)
  join hrm.departemen d on d.kode = v.dep;

insert into hrm.area_kerja (kode, nama_area, kota, jenis_lokasi, latitude, longitude, radius_meter) values
  ('AREA-JKT-HQ',  'Kantor Pusat',             'Jakarta', 'KANTOR',       -6.2088, 106.8456, 150),
  ('AREA-JKT-SEL', 'Area Layanan Jakarta Selatan', 'Jakarta', 'AREA_LAYANAN', -6.2615, 106.8106, 8000),
  ('AREA-BDG',     'Area Layanan Bandung',     'Bandung', 'AREA_LAYANAN', -6.9175, 107.6191, 8000),
  ('GDG-BDG',      'Gudang Bandung',           'Bandung', 'GUDANG',       -6.9147, 107.6098, 200);

insert into hrm.shift (kode, nama_shift, jam_mulai, jam_selesai, lintas_hari, toleransi_menit) values
  ('SFT-KANTOR', 'Kantor Senin-Jumat',  '08:00', '17:00', false, 15),
  ('SFT-PAGI',   'Teknisi pagi',        '07:00', '16:00', false, 15),
  ('SFT-SIANG',  'Teknisi siang',       '13:00', '22:00', false, 15),
  ('SFT-SUP-1',  'Support shift 1',     '07:00', '15:00', false, 15),
  ('SFT-SUP-2',  'Support shift 2',     '15:00', '23:00', false, 15),
  ('SFT-SUP-3',  'Support shift 3',     '23:00', '07:00', true,  15),
  ('SFT-GUDANG', 'Gudang Senin-Sabtu',  '08:00', '16:00', false, 15);

insert into hrm.jenis_cuti (kode, nama_jenis, mengurangi_saldo, perlu_dokumen, hak_hari_default) values
  ('TAHUNAN',    'Cuti tahunan',     true,  false, 12),
  ('SAKIT',      'Sakit',            false, true,  null),
  ('IZIN',       'Izin',             false, false, null),
  ('MENIKAH',    'Cuti menikah',     false, true,  3),
  ('DUKA',       'Cuti duka',        false, false, 2),
  ('MELAHIRKAN', 'Cuti melahirkan',  false, true,  90);

insert into hrm.peran (nama_peran) values
  ('KARYAWAN'), ('ATASAN'), ('STAF_HR'), ('STAF_PAYROLL'), ('MANAJER_HR'), ('ADMIN_SISTEM');

-- Komponen gaji sesuai tabel "Komponen payroll" di blueprint.
-- masuk_dasar_pph21 = ikut dihitung sebagai dasar PPh 21.
insert into hrm.komponen_gaji (kode_komponen, nama_komponen, jenis_komponen, tetap, sumber_komponen, masuk_dasar_pph21, urutan_tampil) values
  ('GAJI_POKOK',      'Gaji pokok',                    'PENDAPATAN',       true,  'KONTRAK',     true,  10),
  ('TUNJ_JABATAN',    'Tunjangan jabatan',             'PENDAPATAN',       true,  'JABATAN',     true,  20),
  ('TRANSPORT_MAKAN', 'Transport dan makan',           'PENDAPATAN',       false, 'ABSENSI',     true,  30),
  ('LEMBUR',          'Lembur',                        'PENDAPATAN',       false, 'LEMBUR',      true,  40),
  ('KOMISI',          'Komisi penjualan',              'PENDAPATAN',       false, 'FINANCE',     true,  50),
  ('BONUS',           'Bonus kinerja',                 'PENDAPATAN',       false, 'KINERJA',     true,  60),
  ('BONUS_REFERRAL',  'Bonus referral',                'PENDAPATAN',       false, 'KINERJA',     true,  65),
  ('INSENTIF_TIKET',  'Insentif tiket selesai',        'PENDAPATAN',       false, 'KINERJA',     true,  66),
  ('THR',             'Tunjangan hari raya',           'PENDAPATAN',       false, 'KALENDER',    true,  70),
  ('BPJS_KES_KRY',    'BPJS Kesehatan (karyawan 1%)',  'POTONGAN',         true,  'PERHITUNGAN', false, 110),
  ('JHT_KRY',         'JHT (karyawan 2%)',             'POTONGAN',         true,  'PERHITUNGAN', false, 120),
  ('JP_KRY',          'Jaminan Pensiun (karyawan 1%)', 'POTONGAN',         true,  'PERHITUNGAN', false, 130),
  ('PPH21',           'PPh 21 (TER)',                  'POTONGAN',         false, 'PERHITUNGAN', false, 140),
  ('POT_ABSENSI',     'Potongan absensi',              'POTONGAN',         false, 'ABSENSI',     false, 150),
  ('POT_PINJAMAN',    'Cicilan pinjaman karyawan',     'POTONGAN',         false, 'FINANCE',     false, 160),
  ('TARIK_KOMISI',    'Penarikan komisi (churn 90 hari)', 'POTONGAN',      false, 'FINANCE',     false, 170),
  ('BPJS_KES_PRSH',   'BPJS Kesehatan (perusahaan 4%)', 'BEBAN_PERUSAHAAN', true, 'PERHITUNGAN', true,  210),
  ('JHT_PRSH',        'JHT (perusahaan 3,7%)',         'BEBAN_PERUSAHAAN', true,  'PERHITUNGAN', false, 220),
  ('JP_PRSH',         'Jaminan Pensiun (perusahaan 2%)', 'BEBAN_PERUSAHAAN', true, 'PERHITUNGAN', false, 230),
  ('JKK',             'JKK (0,24%)',                   'BEBAN_PERUSAHAAN', true,  'PERHITUNGAN', true,  240),
  ('JKM',             'JKM (0,3%)',                    'BEBAN_PERUSAHAAN', true,  'PERHITUNGAN', true,  250);

-- Matriks approval dari blueprint. Rentang: nilai > nilai_min dan <= nilai_max.
insert into hrm.aturan_persetujuan
  (jenis_dokumen, modul_pemilik, satuan_nilai, nilai_min, nilai_max, urutan,
   tipe_penyetuju, jabatan_penyetuju_id, batas_waktu_hari, keterangan)
select v.dok, v.modul, v.satuan, v.min_, v.max_, v.urutan, v.tipe, j.jabatan_id, v.batas, v.ket
  from (values
    ('DISKON_PENJUALAN',  'CRM',     'PERSEN', null::numeric, 10::numeric,  1, 'OTOMATIS',        null,               null, 'Diskon sampai 10% langsung disetujui'),
    ('DISKON_PENJUALAN',  'CRM',     'PERSEN', 10,            25,           1, 'JABATAN',         'Sales Manager',    1,    null),
    ('DISKON_PENJUALAN',  'CRM',     'PERSEN', 25,            null,         1, 'JABATAN',         'Sales Manager',    2,    null),
    ('DISKON_PENJUALAN',  'CRM',     'PERSEN', 25,            null,         2, 'JABATAN',         'Manajer Keuangan', 2,    null),
    ('KONTRAK_B2B',       'CRM',     'TANPA',  null,          null,         1, 'JABATAN',         'Sales Manager',    3,    null),
    ('KONTRAK_B2B',       'CRM',     'TANPA',  null,          null,         2, 'JABATAN',         'Manajer Keuangan', 3,    null),
    ('PURCHASE_ORDER',    'SCM',     'RUPIAH', null,          10000000,     1, 'JABATAN',         'Manajer SCM',      1,    null),
    ('PURCHASE_ORDER',    'SCM',     'RUPIAH', 10000000,      100000000,    1, 'JABATAN',         'Manajer SCM',      2,    null),
    ('PURCHASE_ORDER',    'SCM',     'RUPIAH', 10000000,      100000000,    2, 'JABATAN',         'Manajer Keuangan', 2,    null),
    ('PURCHASE_ORDER',    'SCM',     'RUPIAH', 100000000,     null,         1, 'JABATAN',         'Manajer Keuangan', 3,    null),
    ('PURCHASE_ORDER',    'SCM',     'RUPIAH', 100000000,     null,         2, 'JABATAN',         'Direktur Utama',   3,    null),
    ('PEMBAYARAN_VENDOR', 'FINANCE', 'RUPIAH', null,          null,         1, 'JABATAN',         'Manajer Keuangan', 2,    null),
    ('PEMBAYARAN_VENDOR', 'FINANCE', 'RUPIAH', 100000000,     null,         2, 'JABATAN',         'Direktur Utama',   2,    'Hanya jika di atas Rp100 juta'),
    ('CREDIT_NOTE',       'FINANCE', 'RUPIAH', null,          1000000,      1, 'JABATAN',         'Manajer Keuangan', 1,    null),
    ('CREDIT_NOTE',       'FINANCE', 'RUPIAH', 1000000,       null,         1, 'JABATAN',         'Manajer Keuangan', 2,    null),
    ('CREDIT_NOTE',       'FINANCE', 'RUPIAH', 1000000,       null,         2, 'JABATAN',         'Direktur Utama',   2,    null),
    ('CUTI',              'HRM',     'HARI',   null,          3,            1, 'ATASAN_LANGSUNG', null,               1,    null),
    ('CUTI',              'HRM',     'HARI',   3,             null,         1, 'ATASAN_LANGSUNG', null,               2,    null),
    ('CUTI',              'HRM',     'HARI',   3,             null,         2, 'JABATAN',         'Manajer HR',       2,    null),
    ('LEMBUR',            'HRM',     'TANPA',  null,          null,         1, 'ATASAN_LANGSUNG', null,               null, 'Sebelum lembur; tiket P1 boleh sesudahnya dalam 1 hari kerja'),
    ('PAYROLL',           'HRM',     'TANPA',  null,          null,         1, 'JABATAN',         'Manajer HR',       null, 'Paling lambat tanggal 25'),
    ('PAYROLL',           'HRM',     'TANPA',  null,          null,         2, 'JABATAN',         'Manajer Keuangan', null, 'Paling lambat tanggal 25'),
    ('KARYAWAN_BARU',     'HRM',     'TANPA',  null,          null,         1, 'JABATAN',         'Manajer HR',       3,    'Sesuai formasi anggaran'),
    ('KARYAWAN_BARU',     'HRM',     'TANPA',  null,          null,         2, 'JABATAN',         'Manajer Keuangan', 3,    'Sesuai formasi anggaran')
  ) as v(dok, modul, satuan, min_, max_, urutan, tipe, jabatan, batas, ket)
  left join hrm.jabatan j on j.nama_jabatan = v.jabatan;
