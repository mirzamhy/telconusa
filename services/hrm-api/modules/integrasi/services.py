"""Log event integrasi dan status koneksi ke CRM, SCM, Finance."""
from core import db


def event_gagal():
    return db.satu("""select count(*) filter (where status_proses = 'GAGAL') as dicoba,
                             count(*) filter (where status_proses = 'DEAD_LETTER') as berhenti,
                             count(*) as total,
                             (array_agg(pesan_galat order by dibuat_pada desc))[1] as galat
                        from hrm.catatan_event
                       where arah = 'KELUAR' and status_proses in ('GAGAL', 'DEAD_LETTER')""")


def kode_galat(teks):
    """'CRM: HTTP 404; SCM: HTTP 404' -> 'HTTP 404' untuk chip ringkas."""
    if not teks:
        return ""
    bagian = teks.split(";")[0].split(":", 1)
    return bagian[-1].strip()


MODUL = ["CRM", "SCM", "FINANCE"]


def status_integrasi(hari):
    rows = db.semua("""select modul_mitra,
                              count(*) filter (where arah = 'MASUK') as masuk,
                              count(*) filter (where arah = 'KELUAR') as keluar,
                              count(*) filter (where arah = 'KELUAR' and status_proses in ('GAGAL', 'DEAD_LETTER')) as gagal,
                              count(*) filter (where (dibuat_pada at time zone 'Asia/Jakarta')::date = %s) as hari_ini,
                              max(dibuat_pada) as terakhir,
                              (array_agg(jenis_event order by dibuat_pada desc))[1] as jenis_terakhir
                         from hrm.catatan_event group by modul_mitra""", (hari,))
    per = {r["modul_mitra"]: r for r in rows}
    urutan = MODUL + sorted(set(per) - set(MODUL))
    kosong = {"masuk": 0, "keluar": 0, "gagal": 0, "hari_ini": 0, "terakhir": None, "jenis_terakhir": None}
    return [{"modul": m, **{k: per.get(m, kosong)[k] for k in kosong}} for m in urutan]


# ---------- Integrasi modul ----------

# Teks tetap milik kode, bukan masukan pengguna: nilai `f` dari URL dicocokkan ke kuncinya dulu.
SARINGAN = {
    "semua": "true",
    "gagal": "arah = 'KELUAR' and status_proses in ('GAGAL', 'DEAD_LETTER')",
    "masuk": "arah = 'MASUK'",
    "keluar": "arah = 'KELUAR'",
}


def daftar_event(saring, cari):
    return db.semua(f"""
        select event_id, arah, jenis_event, modul_mitra, referensi_id, status_proses, jumlah_percobaan,
               coba_lagi_pada, pesan_galat, dibuat_pada
          from hrm.catatan_event
         where {SARINGAN[saring]} and (jenis_event ilike %(q)s or modul_mitra ilike %(q)s or referensi_id ilike %(q)s)
         order by dibuat_pada desc limit 50""", {"q": f"%{cari}%"})


def jumlah_saringan():
    kolom = ", ".join(f"count(*) filter (where {kondisi}) as {nama}" for nama, kondisi in SARINGAN.items())
    return db.satu(f"select {kolom} from hrm.catatan_event")


def kirim_ulang_gagal():
    rows = db.semua("""update hrm.catatan_event set status_proses = 'MENUNGGU', coba_lagi_pada = null
                        where arah = 'KELUAR' and status_proses in ('GAGAL', 'DEAD_LETTER')
                       returning event_id""")
    return len(rows)
