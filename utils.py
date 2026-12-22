import os
import json
import jwt
import time
import smtplib
from fastapi import Request
from datetime import datetime, timedelta
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders
from config import SECRET_KEY, WIB, SMTP_SERVER, SMTP_PORT, SMTP_USER, SMTP_PASSWORD
from database import get_db_connection

HARI_NAMA_SHORT = ["Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min"]
HARI_NAMA_FULL = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]

DEFAULT_DAILY_CONFIG = {
    "0": {"active": True,  "start": "08:00", "end": "17:00"},
    "1": {"active": True,  "start": "08:00", "end": "17:00"},
    "2": {"active": True,  "start": "08:00", "end": "17:00"},
    "3": {"active": True,  "start": "08:00", "end": "17:00"},
    "4": {"active": True,  "start": "08:00", "end": "17:00"},
    "5": {"active": False, "start": "08:00", "end": "13:00"},
    "6": {"active": False, "start": "08:00", "end": "17:00"},
}

def get_wib_now():
    return datetime.now(WIB)

def get_setting(key, default_val):
    conn = get_db_connection()
    try:
        row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row['value'] if row else default_val
    finally:
        conn.close()

def generate_nik():
    conn = get_db_connection()
    try:
        year = get_wib_now().strftime("%Y")
        last = conn.execute(f"SELECT employee_id FROM users WHERE employee_id LIKE '{year}-%' ORDER BY id DESC LIMIT 1").fetchone()
        if last and last['employee_id']:
            try:
                seq = int(last['employee_id'].split('-')[1]) + 1
            except Exception:
                seq = 1
        else:
            seq = 1
        return f"{year}-{seq:04d}"
    finally:
        conn.close()

def get_schedule_summary(schedule_type: str, daily_config_raw) -> str:
    try:
        cfg = json.loads(daily_config_raw) if isinstance(daily_config_raw, str) else (daily_config_raw or {})
    except Exception:
        cfg = DEFAULT_DAILY_CONFIG

    if schedule_type == "dinamis":
        aktif = [HARI_NAMA_SHORT[i] for i in range(7) if cfg.get(str(i), {}).get("active")]
        return f"Bebas Jam ({', '.join(aktif) if aktif else 'Fleksibel'})"

    parts = []
    for i in range(7):
        d = cfg.get(str(i), {})
        if d.get("active"):
            parts.append(f"{HARI_NAMA_SHORT[i]} {d.get('start', '08:00')}-{d.get('end', '17:00')}")
    return " • ".join(parts) if parts else "Tidak ada hari aktif"

def resolve_user_schedule(user_row, target_date=None, conn=None, schedules_cache=None):
    """
    Menghasilkan konfigurasi jadwal efektif pada `target_date` baik dari
    Template Custom (`schedule_id`) maupun 7 opsi standar bawaan (`work_days`).
    """
    u = dict(user_row) if not isinstance(user_row, dict) else user_row
    if target_date is None:
        target_date = get_wib_now().date()
    weekday = target_date.weekday()  # 0=Senin .. 6=Minggu

    sched_id = u.get("schedule_id")
    tpl = None

    if sched_id and str(sched_id) not in ("", "0", "None"):
        try:
            sid_int = int(sched_id)
            if schedules_cache is not None:
                tpl = schedules_cache.get(sid_int)
            elif conn is not None:
                row = conn.execute("SELECT * FROM work_schedules WHERE id = ?", (sid_int,)).fetchone()
                tpl = dict(row) if row else None
        except Exception:
            tpl = None

    # A. JIKA MENGGUNAKAN TEMPLATE JADWAL CUSTOM
    if tpl:
        stype = tpl.get("schedule_type") or "fixed"
        try:
            cfg = json.loads(tpl.get("daily_config") or "{}")
        except Exception:
            cfg = DEFAULT_DAILY_CONFIG

        day_cfg = cfg.get(str(weekday), {"active": False, "start": "08:00", "end": "17:00"})
        monthly_days = int(tpl.get("monthly_work_days") or 22)

        if stype == "dinamis":
            return {
                "schedule_name": tpl["name"],
                "schedule_type": "dinamis",
                "is_dinamis": True,
                "is_overnight": False,
                "is_scheduled": bool(day_cfg.get("active", True)),
                "shift_start": None,
                "shift_end": None,
                "monthly_work_days": monthly_days,
                "daily_config": cfg,
            }

        s_start = day_cfg.get("start") or u.get("shift_start") or "08:00"
        s_end = day_cfg.get("end") or u.get("shift_end") or "17:00"
        is_overnight = (stype == "overnight") or (s_end < s_start)

        return {
            "schedule_name": tpl["name"],
            "schedule_type": stype,
            "is_dinamis": False,
            "is_overnight": is_overnight,
            "is_scheduled": bool(day_cfg.get("active", False)),
            "shift_start": s_start,
            "shift_end": s_end,
            "monthly_work_days": monthly_days,
            "daily_config": cfg,
        }

    # B. JIKA MENGGUNAKAN 7 OPSI STANDAR BAWAAN (BACKWARD COMPATIBLE)
    work_days_str = u.get("work_days") or "Senin - Jumat"
    is_dinamis = "Dinamis" in work_days_str

    if "Minggu" in work_days_str or "Full" in work_days_str:
        monthly_days = 30
    elif "Sabtu" in work_days_str or "6 Hari" in work_days_str:
        monthly_days = 25
    else:
        monthly_days = 22

    is_scheduled = True
    if monthly_days == 22 and weekday in (5, 6):
        is_scheduled = False
    elif monthly_days == 25 and weekday == 6:
        is_scheduled = False

    if is_dinamis:
        return {
            "schedule_name": work_days_str,
            "schedule_type": "dinamis",
            "is_dinamis": True,
            "is_overnight": False,
            "is_scheduled": is_scheduled,
            "shift_start": None,
            "shift_end": None,
            "monthly_work_days": monthly_days,
            "daily_config": None,
        }

    s_start = u.get("shift_start") or "08:00"
    s_end = u.get("shift_end") or "17:00"
    if weekday == 5 and work_days_str == "Senin - Sabtu (Sabtu Beda Jam)":
        s_start = u.get("shift_start_sabtu") or s_start
        s_end = u.get("shift_end_sabtu") or s_end

    is_overnight = bool(s_end < s_start)

    return {
        "schedule_name": work_days_str,
        "schedule_type": "overnight" if is_overnight else "fixed",
        "is_dinamis": False,
        "is_overnight": is_overnight,
        "is_scheduled": is_scheduled,
        "shift_start": s_start,
        "shift_end": s_end,
        "monthly_work_days": monthly_days,
        "daily_config": None,
    }

def check_and_reset_quota():
    conn = get_db_connection()
    try:
        now = get_wib_now()
        current_month = now.strftime("%Y-%m")

        # 1. Cek apakah fitur auto-reset aktif (Default: Aktif/1)
        auto_reset = conn.execute("SELECT value FROM settings WHERE key='auto_reset_quota'").fetchone()
        auto_reset_val = auto_reset['value'] if auto_reset else "1"

        if auto_reset_val == "1":
            # 2. Cek bulan terakhir reset
            last_reset = conn.execute("SELECT value FROM settings WHERE key='last_reset_quota_month'").fetchone()
            last_reset_month = last_reset['value'] if last_reset else ""

            # 3. Jika berganti bulan, lakukan eksekusi RESET
            if last_reset_month != current_month:
                # Ambil nilai default kuota dari pengaturan admin (Default: 3)
                def_quota = conn.execute("SELECT value FROM settings WHERE key='default_correction_quota'").fetchone()
                quota_val = int(def_quota['value']) if def_quota else 3

                # Reset kuota semua user aktif (kecuali super_admin)
                conn.execute("UPDATE users SET correction_quota = ? WHERE is_active = 1 AND role != 'super_admin'", (quota_val,))

                # Update catatan bulan terakhir reset
                conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('last_reset_quota_month', ?)", (current_month,))
                conn.commit()
                print(f"🔄 [SISTEM] Auto-reset kuota koreksi untuk bulan {current_month} berhasil. (Default: {quota_val})")
    except Exception as e:
        print(f"❌ Error auto-reset kuota: {e}")
    finally:
        conn.close()

def send_notification_email(subject: str, html_body: str, attachment_path: str = None, to_email: str = None):
    if to_email:
        target_emails_str = to_email
    else:
        target_emails_str = get_setting('notification_emails', '')

    if not target_emails_str or not SMTP_USER or not SMTP_PASSWORD:
        print("⚠️ [EMAIL DEBUG] DIBATALKAN: Email target kosong atau .env SMTP belum diisi!", flush=True)
        return

    target_emails = [e.strip() for e in target_emails_str.split(',') if e.strip()]
    if not target_emails:
        return

    msg = MIMEMultipart()
    msg['From'] = SMTP_USER
    msg['To'] = ", ".join(target_emails)
    msg['Subject'] = subject
    msg.attach(MIMEText(html_body, 'html'))

    if attachment_path and os.path.exists(attachment_path):
        with open(attachment_path, "rb") as attachment:
            part = MIMEBase("application", "octet-stream")
            part.set_payload(attachment.read())
        encoders.encode_base64(part)
        filename = os.path.basename(attachment_path)
        part.add_header("Content-Disposition", f"attachment; filename= {filename}")
        msg.attach(part)

    max_retries = 3
    for attempt in range(max_retries):
        try:
            print(f"📧 [EMAIL DEBUG] Menghubungkan ke SMTP (Percobaan {attempt + 1}/{max_retries})...", flush=True)
            server = smtplib.SMTP(SMTP_SERVER, SMTP_PORT)
            server.starttls()
            server.login(SMTP_USER, SMTP_PASSWORD)
            server.send_message(msg)
            server.quit()
            print(f"✅ [EMAIL SUCCESS] Email sukses terkirim ke: {target_emails}", flush=True)
            break
        except Exception as e:
            print(f"❌ [EMAIL ERROR] Gagal mengirim email pada percobaan {attempt + 1}: {str(e)}", flush=True)
            if attempt < max_retries - 1:
                print("⏳ Menunggu 5 detik sebelum mencoba lagi...", flush=True)
                time.sleep(5)
            else:
                print("❌ [EMAIL FATAL] Email gagal dikirim setelah 3 percobaan.", flush=True)

def create_email_token(data: dict):
    expiration = datetime.utcnow() + timedelta(hours=24)  # Link berlaku 24 jam
    data.update({"exp": expiration})
    return jwt.encode(data, SECRET_KEY, algorithm="HS256")

def decode_email_token(token: str):
    try:
        return jwt.decode(token, SECRET_KEY, algorithms=["HS256"])
    except Exception as e:
        print(f"Token invalid/expired: {e}")
        return None

def cleanup_old_resigned_users(days_limit: int = 32):
    """
    Menghapus permanen user yang sudah resign/nonaktif jika tanggal resign-nya
    sudah melewati batas hari (default: 32 hari).
    """
    conn = get_db_connection()
    try:
        cutoff_date = (get_wib_now() - timedelta(days=days_limit)).strftime("%Y-%m-%d")

        cursor = conn.execute("""
            DELETE FROM users
            WHERE is_active = 0
              AND resign_date IS NOT NULL
              AND resign_date != ''
              AND resign_date <= ?
        """, (cutoff_date,))

        deleted_count = cursor.rowcount
        conn.commit()

        if deleted_count > 0:
            print(f"🧹 [AUTO-CLEANUP] Berhasil membersihkan {deleted_count} user resign (> {days_limit} hari).", flush=True)
    except Exception as e:
        print(f"❌ [AUTO-CLEANUP ERROR]: {e}", flush=True)
    finally:
        conn.close()

def log_activity(user_id: int, username: str, action: str, module: str, details: str, request: Request = None):
    conn = get_db_connection()
    try:
        client_ip = "-"
        if request and request.client:
            client_ip = request.client.host

        waktu = get_wib_now().strftime("%Y-%m-%d %H:%M:%S")

        conn.execute("""
            INSERT INTO audit_logs (user_id, username, action, module, details, ip_address, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (user_id, username, action, module, details, client_ip, waktu))
        conn.commit()
    except Exception as e:
        print(f"⚠️ [AUDIT LOG ERROR]: {e}")
    finally:
        conn.close()