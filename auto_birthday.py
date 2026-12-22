import calendar
import fcntl
import os
import threading
import time
from config import UPLOAD_DIR
from database import BASE_DIR, get_db_connection
from utils import get_wib_now


def _subtract_months(dt_date, months: int):
    y = dt_date.year
    m = dt_date.month - months
    while m <= 0:
        m += 12
        y -= 1
    last_day = calendar.monthrange(y, m)[1]
    return dt_date.replace(year=y, month=m, day=min(dt_date.day, last_day))


def _safe_remove_upload(rel_path: str, default_subdir: str = None) -> bool:
    if not rel_path or rel_path in ("None", "manual.png", "darurat.png", "izin_approved.png", "manual_update"):
        return False
    clean_rel = rel_path.strip().lstrip("/\\")
    if default_subdir and "/" not in clean_rel and "\\" not in clean_rel:
        clean_rel = os.path.join(default_subdir, clean_rel)

    upload_root = os.path.realpath(UPLOAD_DIR)
    target_path = os.path.realpath(os.path.join(upload_root, clean_rel))

    if not target_path.startswith(upload_root + os.sep):
        return False
    if os.path.isfile(target_path):
        try:
            os.remove(target_path)
            return True
        except Exception:
            return False
    return False


def _run_auto_cleanup_if_due(conn, now):
    """Jalankan pembersihan history otomatis 1x sehari sesuai retention bulan."""
    active_row = conn.execute("SELECT value FROM settings WHERE key='auto_cleanup_active'").fetchone()
    if not active_row or active_row['value'] != '1':
        return

    today_str = now.strftime("%Y-%m-%d")
    last_row = conn.execute("SELECT value FROM settings WHERE key='last_auto_cleanup_date'").fetchone()
    if last_row and last_row['value'] == today_str:
        return

    months_row = conn.execute("SELECT value FROM settings WHERE key='auto_cleanup_months'").fetchone()
    photos_row = conn.execute("SELECT value FROM settings WHERE key='auto_cleanup_photos'").fetchone()
    koreksi_row = conn.execute("SELECT value FROM settings WHERE key='auto_cleanup_koreksi'").fetchone()
    izin_row = conn.execute("SELECT value FROM settings WHERE key='auto_cleanup_izin'").fetchone()

    keep_months = max(1, int(months_row['value'])) if months_row else 3
    del_photos = (photos_row['value'] == '1') if photos_row else True
    del_koreksi = (koreksi_row['value'] == '1') if koreksi_row else False
    del_izin = (izin_row['value'] == '1') if izin_row else False

    cutoff_str = _subtract_months(now.date(), keep_months).strftime("%Y-%m-%d")

    absen_files = []
    if del_photos:
        rows_f = conn.execute(
            "SELECT foto_path FROM absensi WHERE DATE(waktu) < ? AND foto_path LIKE 'absen/%'",
            (cutoff_str,)
        ).fetchall()
        absen_files = [r['foto_path'] for r in rows_f if r['foto_path']]

    koreksi_files = []
    if del_koreksi and del_photos:
        rows_k = conn.execute(
            "SELECT bukti_path FROM koreksi_absen WHERE tanggal < ? AND bukti_path IS NOT NULL",
            (cutoff_str,)
        ).fetchall()
        koreksi_files = [r['bukti_path'] for r in rows_k if r['bukti_path']]

    izin_files = []
    if del_izin and del_photos:
        rows_i = conn.execute(
            "SELECT bukti_path FROM izin WHERE tanggal_selesai < ? AND bukti_path IS NOT NULL",
            (cutoff_str,)
        ).fetchall()
        izin_files = [r['bukti_path'] for r in rows_i if r['bukti_path']]

    del_absen = conn.execute("DELETE FROM absensi WHERE DATE(waktu) < ?", (cutoff_str,)).rowcount

    del_k_cnt = 0
    del_d_cnt = 0
    if del_koreksi:
        del_k_cnt = conn.execute("DELETE FROM koreksi_absen WHERE tanggal < ?", (cutoff_str,)).rowcount
        del_d_cnt = conn.execute("DELETE FROM absen_darurat WHERE DATE(waktu) < ?", (cutoff_str,)).rowcount

    del_i_cnt = 0
    if del_izin:
        del_i_cnt = conn.execute("DELETE FROM izin WHERE tanggal_selesai < ?", (cutoff_str,)).rowcount

    conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('last_auto_cleanup_date', ?)", (today_str,))
    conn.commit()

    foto_deleted = 0
    for f in absen_files:
        if _safe_remove_upload(f):
            foto_deleted += 1
    for f in koreksi_files:
        if _safe_remove_upload(f, default_subdir="bukti_koreksi"):
            foto_deleted += 1
    for f in izin_files:
        if _safe_remove_upload(f, default_subdir="izin"):
            foto_deleted += 1

    total_rows = del_absen + del_k_cnt + del_d_cnt + del_i_cnt
    if total_rows > 0 or foto_deleted > 0:
        ringkasan = (
            f"Auto-cleanup (< {cutoff_str}, sisakan {keep_months} bulan): "
            f"{del_absen} absensi, {del_k_cnt} koreksi, {del_d_cnt} darurat, "
            f"{del_i_cnt} izin, {foto_deleted} file dihapus."
        )
        print(f"🧹 [AUTO-CLEANUP] {ringkasan}")
        try:
            conn.execute(
                """INSERT INTO audit_logs (user_id, username, action, module, details, ip_address, created_at)
                   VALUES (0, 'SYSTEM (Auto)', 'AUTO_CLEANUP_HISTORY', 'System', ?, '127.0.0.1', ?)""",
                (ringkasan, now.strftime("%Y-%m-%d %H:%M:%S"))
            )
            conn.commit()
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
        except Exception:
            pass


def birthday_worker_loop():
    lock_path = os.path.join(BASE_DIR, ".birthday_worker.lock")
    lock_file = open(lock_path, "w")
    try:
        fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock_file.close()
        return

    print("🎂 [BIRTHDAY & CLEANUP] Background Worker berjalan (Single Leader)...")

    while True:
        conn = None
        try:
            conn = get_db_connection()
            now = get_wib_now().replace(tzinfo=None)
            waktu_skrg_str = now.strftime("%Y-%m-%d %H:%M:%S")

            # 1. Auto-delete pengumuman expired
            conn.execute("DELETE FROM pengumuman WHERE expired_at < ?", (waktu_skrg_str,))
            conn.commit()

            # 2. Auto-birthday
            is_active = conn.execute("SELECT value FROM settings WHERE key='auto_birthday_active'").fetchone()
            if is_active and is_active['value'] == '1':
                today_str = now.strftime("%Y-%m-%d")
                today_mmdd = now.strftime("%m-%d")

                last_check = conn.execute("SELECT value FROM settings WHERE key='last_birthday_check_date'").fetchone()
                last_check_date = last_check['value'] if last_check else ""

                if last_check_date != today_str:
                    users = conn.execute(
                        "SELECT full_name, department FROM users WHERE tanggal_lahir LIKE ? AND is_active = 1",
                        (f"%{today_mmdd}",)
                    ).fetchall()

                    for u in users:
                        judul = f"🎉 Selamat Ulang Tahun, {u['full_name']}!"
                        konten = (
                            f"Hari ini adalah hari yang sangat spesial bagi rekan kita, {u['full_name']} "
                            f"dari departemen {u['department']}. Mari kita ucapkan selamat ulang tahun! "
                            f"Semoga senantiasa diberikan kesehatan, kebahagiaan, dan sukses selalu. 🎂🥳"
                        )
                        waktu = now.strftime("%Y-%m-%d %H:%M:%S")
                        expired_at = f"{today_str} 23:59:59"

                        conn.execute(
                            "INSERT INTO pengumuman (judul, konten, created_at, expired_at) VALUES (?, ?, ?, ?)",
                            (judul, konten, waktu, expired_at)
                        )
                        print(f"🎂 [BIRTHDAY] Pengumuman ultah untuk {u['full_name']} berhasil disiarkan!")

                    conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('last_birthday_check_date', ?)", (today_str,))
                    conn.commit()

            # 3. Auto-cleanup history absensi
            _run_auto_cleanup_if_due(conn, now)

            conn.close()
            conn = None
            time.sleep(3600)

        except Exception as e:
            print(f"⚠️ [BIRTHDAY/CLEANUP] Error: {e}")
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass
            time.sleep(60)


def start_birthday_worker():
    thread = threading.Thread(target=birthday_worker_loop, daemon=True)
    thread.start()