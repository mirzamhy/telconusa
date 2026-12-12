-- Fitur sertifikat dan disiplin dihapus supaya HRM lebih sederhana.
-- Teknisi yang aktif dan tidak cuti langsung bisa ditugaskan CRM tanpa syarat K3.
-- Aman dijalankan ulang, dan untuk database baru tidak mengubah apa-apa.
drop table if exists hrm.sertifikat;
drop table if exists hrm.disiplin;
