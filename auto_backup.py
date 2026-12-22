import fcntl
import os
import sqlite3
import tempfile
import threading
import time
from datetime import datetime
from database import BASE_DIR, DB_PATH, get_db_connection
from utils import get_wib_now, send_notification_email


def create_safe_db_snapshot() -> str:
    """Buat salinan snapshot SQLite yang aman untuk WAL mode."""
    fd, tmp_path = tempfile.mkstemp(prefix="absen_backup_", suffix=".db")
    os.close(fd)
    src = sqlite3.connect(DB_PATH, timeout=30)
    dst = sqlite3.connect(tmp_path)
    try:
        with dst:
            src.backup(dst)
    finally:
        dst.close()
        src.close()
    return tmp_path


def auto_backup_loop():
    lock_path = os.path.join(BASE_DIR, ".backup_worker.lock")
    lock_file = open(lock_path, "w")
    try:
        # Hanya 1 worker Gunicorn yang boleh memegang lock ini
        fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock_file.close()
        return

    print("📦 [BACKUP] Background Worker untuk Auto Backup Email berjalan (Single Leader)...")

    while True:
        conn = None
        snapshot_path = None
        try:
            conn = get_db_connection()

            email_row = conn.execute("SELECT value FROM settings WHERE key='backup_email_target'").fetchone()
            target_email = email_row['value'] if email_row else ""

            if target_email:
                interval_row = conn.execute("SELECT value FROM settings WHERE key='backup_interval'").fetchone()
                time_row = conn.execute("SELECT value FROM settings WHERE key='backup_time'").fetchone()
                last_backup_row = conn.execute("SELECT value FROM settings WHERE key='last_backup_date'").fetchone()

                interval = int(interval_row['value']) if interval_row else 1
                time_target = time_row['value'] if time_row else "00:00"
                last_backup = last_backup_row['value'] if last_backup_row else "2000-01-01"

                now = get_wib_now().replace(tzinfo=None)
                today_str = now.strftime("%Y-%m-%d")
                current_time_str = now.strftime("%H:%M")

                last_backup_date = datetime.strptime(last_backup, "%Y-%m-%d")
                days_diff = (now - last_backup_date).days

                if days_diff >= interval and current_time_str == time_target and os.path.exists(DB_PATH):
                    note_row = conn.execute("SELECT value FROM settings WHERE key='backup_note'").fetchone()
                    app_note = note_row['value'] if note_row and note_row['value'] else "Sistem Absensi"

                    print(f"📦 [BACKUP] Membuat snapshot aman & mengirim backup {app_note} ke {target_email}...")

                    subject = f"📦 Auto Backup: {app_note} - {today_str}"
                    body = f"""
                    <div style="font-family: Arial, sans-serif; padding: 25px; border-top: 4px solid #0284c7; border-radius: 8px; border: 1px solid #e5e7eb;">
                        <h3 style="margin-top:0; color:#0f172a;">Backup Database Berhasil!</h3>
                        <p style="color:#475569; font-size:14px;">Berikut rincian backup otomatis sistem absensi Anda:</p>
                        <ul style="color:#334155; font-size:14px;">
                            <li><b>Klien/Aplikasi:</b> {app_note}</li>
                            <li><b>Tanggal:</b> {today_str}</li>
                            <li><b>Jam Eksekusi:</b> {current_time_str} WIB</li>
                        </ul>
                        <p style="color:#475569; font-size:14px;">File <strong>absen.db</strong> terlampir pada email ini. Mohon simpan dengan baik.</p>
                    </div>
                    """

                    # Tutup koneksi sebelum snapshot & kirim email agar tidak menahan lock
                    conn.close()
                    conn = None

                    snapshot_path = create_safe_db_snapshot()
                    send_notification_email(subject, body, snapshot_path, target_email)

                    conn = get_db_connection()
                    conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('last_backup_date', ?)", (today_str,))
                    conn.commit()
                    print("✅ [BACKUP] Email backup sukses terkirim!")

            if conn:
                conn.close()
                conn = None
            time.sleep(30)

        except Exception as e:
            print(f"⚠️ [BACKUP] Error: {e}")
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass
            time.sleep(60)

        finally:
            if snapshot_path and os.path.exists(snapshot_path):
                try:
                    os.remove(snapshot_path)
                except Exception:
                    pass


def start_backup_worker():
    thread = threading.Thread(target=auto_backup_loop, daemon=True)
    thread.start()