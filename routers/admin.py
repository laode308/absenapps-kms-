from fastapi import APIRouter, Request, Form, UploadFile, File, BackgroundTasks, Query, Depends
from fastapi.responses import JSONResponse, HTMLResponse, RedirectResponse
from fastapi.concurrency import run_in_threadpool
from config import templates, UPLOAD_DIR
from database import get_db_connection, DB_PATH, get_cuti_bersama_map
from security import get_current_user, get_password_hash
from utils import (
    get_wib_now,
    generate_nik,
    check_and_reset_quota,
    cleanup_old_resigned_users,
    log_activity,
    resolve_user_schedule,
    get_schedule_summary,
    send_notification_email,
    create_email_token,
)
import os
import json
import holidays
import io
import magic
import sqlite3
from PIL import Image
from datetime import datetime, date, timedelta
from sqlite3 import IntegrityError
from auto_backup import create_safe_db_snapshot
import calendar

router = APIRouter()


def proses_dan_simpan_gambar(image_bytes, save_path, size=(400, 400), quality=80):
    img = Image.open(io.BytesIO(image_bytes))
    if img.mode in ("RGBA", "P"):
        img = img.convert("RGB")
    img.thumbnail(size)
    img.save(save_path, quality=quality)

def _send_manual_backup_task(subject: str, body: str, target_email: str):
    snapshot_path = None
    try:
        snapshot_path = create_safe_db_snapshot()
        send_notification_email(subject, body, snapshot_path, target_email)
    finally:
        if snapshot_path and os.path.exists(snapshot_path):
            try:
                os.remove(snapshot_path)
            except Exception:
                pass


@router.get("/admin", response_class=HTMLResponse)
async def admin_dashboard(request: Request):
    check_and_reset_quota()
    cleanup_old_resigned_users(days_limit=32)

    user = get_current_user(request)
    if not user:
        return RedirectResponse(url="/")

    conn = get_db_connection()
    try:
        today = get_wib_now()

        # --- 0. CEK AKSES & SCOPE USER ---
        u_db = conn.execute("SELECT role, department, akses_modul, akses_scope, akses_custom_dept FROM users WHERE id=?", (user['id'],)).fetchone()
        if not u_db:
            return RedirectResponse(url="/auth/logout")

        user_role = u_db['role']
        user_akses = u_db['akses_modul'].split(',') if u_db['akses_modul'] else []
        user_scope = u_db['akses_scope']
        user_dept = u_db['department'].split(',')[0].strip() if u_db['department'] else ""
        user_custom_depts = u_db['akses_custom_dept'].split(',') if u_db['akses_custom_dept'] else []

        if user_role not in ['super_admin', 'admin'] and not user_akses:
            return RedirectResponse(url="/dashboard")

        # --- FILTER DATA SCOPE DINAMIS (GABUNGAN MULTI-DEPT) ---
        filter_sql = ""
        params_query = []

        if user_role not in ['super_admin', 'admin']:
            if user_scope == 'departemen':
                filter_sql = " AND u.department LIKE ? "
                params_query.append(f"%{user_dept}%")
            elif user_scope == 'custom' and user_custom_depts:
                sub_conditions = []
                for d in user_custom_depts:
                    if d.strip():
                        sub_conditions.append("u.department LIKE ?")
                        params_query.append(f"%{d.strip()}%")
                if sub_conditions:
                    filter_sql = f" AND ({ ' OR '.join(sub_conditions) }) "

        # 1. Update Query Karyawan
        users_list = conn.execute(f"""
            SELECT u.*, s.full_name AS supervisor_name, b.name AS branch_name
            FROM users u
            LEFT JOIN users s ON u.supervisor_id = s.id
            LEFT JOIN branches b ON u.branch_id = b.id
            WHERE u.role != 'super_admin' AND u.is_active = 1 {filter_sql}
            ORDER BY u.full_name ASC
        """, params_query).fetchall()

        # 2. Query Departemen, Cabang, & Master Template Jadwal
        departments = conn.execute("SELECT * FROM departments ORDER BY name").fetchall()
        branches = conn.execute("SELECT * FROM branches ORDER BY id ASC").fetchall()

        raw_schedules = conn.execute("SELECT * FROM work_schedules ORDER BY id DESC").fetchall()
        work_schedules = []
        schedules_cache = {}
        for s in raw_schedules:
            sd = dict(s)
            sd["summary"] = get_schedule_summary(sd["schedule_type"], sd["daily_config"])
            work_schedules.append(sd)
            schedules_cache[sd["id"]] = sd

        total_staff = conn.execute(f"""
            SELECT COUNT(*) FROM users u
            WHERE u.role != 'super_admin' AND u.is_active = 1 {filter_sql}
        """, params_query).fetchone()[0]

        # 3. Query Hadir (Deduplikasi Jam Masuk & Pulang)
        raw_hadir = conn.execute(f"""
            SELECT a.user_id, u.full_name, u.department, u.profile_pic, a.waktu, a.tipe, a.latitude, a.longitude, a.foto_path, a.status_kehadiran
            FROM absensi a JOIN users u ON a.user_id = u.id
            WHERE date(a.waktu) = ? AND u.is_active = 1 {filter_sql}
            ORDER BY u.full_name ASC, a.waktu ASC
        """, [today.strftime("%Y-%m-%d")] + params_query).fetchall()

        hadir_map = {}
        hadir_user_ids = set()

        for row in raw_hadir:
            uid = row['user_id']
            hadir_user_ids.add(uid)
            jam = row['waktu'].split(' ')[1][:5]

            if uid not in hadir_map:
                hadir_map[uid] = {
                    "full_name": row['full_name'],
                    "department": row['department'],
                    "profile_pic": row['profile_pic'],
                    "masuk": None,
                    "pulang": None
                }

            data_detail = {
                "jam": jam,
                "status": row['status_kehadiran'],
                "foto": row['foto_path'],
                "lat": row['latitude'],
                "long": row['longitude']
            }

            if row['tipe'] == 'Masuk':
                if hadir_map[uid]['masuk'] is None:
                    hadir_map[uid]['masuk'] = data_detail
            elif row['tipe'] == 'Pulang':
                hadir_map[uid]['pulang'] = data_detail

        hadir_list_grouped = list(hadir_map.values())

        # 4. Logika Tidak Hadir (Realtime Status & Resign Filter)
        raw_izin_today = conn.execute(f"""
            SELECT u.id as user_id, i.id as izin_id, u.full_name, u.department, u.profile_pic, i.tipe, i.keterangan, i.tanggal_mulai, i.tanggal_selesai, i.bukti_path
            FROM izin i JOIN users u ON i.user_id = u.id
            WHERE i.status = 'Approved' AND ? BETWEEN i.tanggal_mulai AND i.tanggal_selesai AND u.is_active = 1 {filter_sql}
        """, [today.strftime("%Y-%m-%d")] + params_query).fetchall()

        izin_user_ids = set()
        tidak_hadir_list = []

        for row in raw_izin_today:
            item = dict(row)
            izin_user_ids.add(item['user_id'])
            item['kategori'] = 'Izin'
            tidak_hadir_list.append(item)

        today_dt = today.date()
        today_str = today.strftime("%Y-%m-%d")
        id_holidays = holidays.ID()
        cuti_bersama_map = get_cuti_bersama_map(conn, today_dt.year)
        is_holiday = (today_dt in id_holidays) or (today_str in cuti_bersama_map)

        all_active_users = conn.execute(
            f"""SELECT u.id, u.full_name, u.department, u.profile_pic, u.work_days, u.schedule_id,
                       u.shift_start, u.shift_end, u.shift_start_sabtu, u.shift_end_sabtu, u.resign_date
                FROM users u WHERE u.is_active=1 AND u.role != 'super_admin' {filter_sql}""",
            params_query
        ).fetchall()

        current_time_str = today.strftime("%H:%M")
        jam_cutoff_realtime = "13:00"

        for u in all_active_users:
            uid = u['id']

            if uid in hadir_user_ids or uid in izin_user_ids:
                continue

            if u['resign_date'] and today.strftime("%Y-%m-%d") >= u['resign_date']:
                continue

            sched_today = resolve_user_schedule(u, today_dt, schedules_cache=schedules_cache)
            is_scheduled = sched_today["is_scheduled"]

            if is_scheduled and not is_holiday:
                is_alpha_now = current_time_str >= jam_cutoff_realtime

                tidak_hadir_list.append({
                    "user_id": uid,
                    "full_name": u['full_name'],
                    "department": u['department'],
                    "profile_pic": u['profile_pic'],
                    "tipe": "Belum Absen" if not is_alpha_now else "Alpha",
                    "kategori": "Belum Absen" if not is_alpha_now else "Alpha",
                    "keterangan": "Belum melakukan absen masuk hari ini." if not is_alpha_now else "Mangkir / Tidak hadir tanpa keterangan.",
                    "tanggal_mulai": today.strftime("%Y-%m-%d"),
                    "tanggal_selesai": today.strftime("%Y-%m-%d"),
                    "bukti_path": None
                })

        tidak_hadir_list.sort(key=lambda x: (x['kategori'], x['full_name']))

        # 5. Query Pending Approval
        query_pending = f"""
            SELECT i.id, 'Izin' as jenis, i.tipe as sub_tipe, i.tanggal_mulai as tanggal,
                i.keterangan, i.bukti_path, u.full_name as nama, u.department, u.profile_pic,
                i.jam_estimasi as jam_masuk, NULL as jam_pulang, i.created_at
            FROM izin i JOIN users u ON i.user_id = u.id
            WHERE i.status = 'Pending' {filter_sql}

            UNION ALL

            SELECT k.id, 'Koreksi' as jenis, 'Absen' as sub_tipe, k.tanggal, k.alasan as keterangan,
                k.bukti_path, u.full_name as nama, u.department, u.profile_pic,
                k.jam_masuk_baru as jam_masuk, k.jam_pulang_baru as jam_pulang, k.created_at
            FROM koreksi_absen k JOIN users u ON k.user_id = u.id
            WHERE k.status = 'Pending' {filter_sql}

            UNION ALL

            SELECT d.id, 'Darurat' as jenis, d.tipe as sub_tipe, DATE(d.waktu) as tanggal,
                d.alasan as keterangan, NULL as bukti_path, u.full_name as nama, u.department, u.profile_pic,
                CASE WHEN d.tipe='Masuk' THEN STRFTIME('%H:%M', d.waktu) ELSE NULL END as jam_masuk,
                CASE WHEN d.tipe='Pulang' THEN STRFTIME('%H:%M', d.waktu) ELSE NULL END as jam_pulang, d.created_at
            FROM absen_darurat d JOIN users u ON d.user_id = u.id
            WHERE d.status = 'Pending' {filter_sql}

            ORDER BY created_at DESC
        """

        izin_pending = []
        try:
            raw_rows = conn.execute(query_pending, params_query * 3).fetchall()

            for row in raw_rows:
                item = dict(row)
                path = item.get('bukti_path')
                if path and path != 'None':
                    if path.startswith('IZIN_') and '/' not in path:
                        item['bukti_path'] = f"izin/{path}"
                    elif path.startswith('KOREKSI_') and '/' not in path:
                        item['bukti_path'] = f"bukti_koreksi/{path}"
                izin_pending.append(item)
        except Exception as e:
            print(f"❌ [DEBUG] ERROR SQL PENDING: {e}", flush=True)
            izin_pending = []

        real_hadir_count = conn.execute(f"""
            SELECT COUNT(DISTINCT a.user_id)
            FROM absensi a
            JOIN users u ON a.user_id = u.id
            WHERE date(a.waktu) = ? AND u.is_active = 1 {filter_sql}
        """, [today.strftime("%Y-%m-%d")] + params_query).fetchone()[0]

        default_quota_row = conn.execute("SELECT value FROM settings WHERE key='default_correction_quota'").fetchone()
        default_quota = int(default_quota_row['value']) if default_quota_row else 3

        limit_max = int(os.getenv("MAX_EMPLOYEES", 100))

        return templates.TemplateResponse("admin.html", {
            "request": request,
            "user_name": user['full_name'],
            "user_role": user_role,
            "user_akses": user_akses,
            "users": users_list,
            "departments": departments,
            "branches": branches,
            "work_schedules": work_schedules,
            "limit_max": limit_max,
            "default_quota": default_quota,
            "stats": {
                "total": total_staff,
                "hadir_count": real_hadir_count,
                "hadir_list": hadir_list_grouped,
                "tidak_hadir_count": len(tidak_hadir_list),
                "tidak_hadir_list": tidak_hadir_list
            },
            "izin_pending": izin_pending,
            "server_time": today.strftime("%Y-%m-%d %H:%M:%S")
        })
    finally:
        conn.close()


# --- HELPER: CARI ATASAN OTOMATIS ---
def cari_atasan_otomatis(role_anak, department_str, conn):
    target_role = None
    if role_anak == 'employee':
        target_role = 'supervisor'
    elif role_anak == 'supervisor':
        target_role = 'manager'
    elif role_anak == 'manager':
        target_role = 'director'

    if not target_role or not department_str:
        return None

    dept_utama = department_str.split(',')[0].strip()

    calon_atasan = conn.execute("""
        SELECT id, full_name FROM users
        WHERE role = ? AND department LIKE ? AND is_active = 1
        LIMIT 1
    """, (target_role, f'%{dept_utama}%')).fetchone()

    return calon_atasan['id'] if calon_atasan else None


def _resolve_template_fields(conn, schedule_id_raw, work_days, shift_start, shift_end, shift_start_sabtu, shift_end_sabtu):
    """Sinkronkan schedule_id dengan kolom jadwal lama agar kompatibel di seluruh sistem."""
    clean_schedule_id = None
    if schedule_id_raw and str(schedule_id_raw).strip() not in ("", "0", "None"):
        clean_schedule_id = int(schedule_id_raw)
        tpl = conn.execute("SELECT * FROM work_schedules WHERE id=?", (clean_schedule_id,)).fetchone()
        if tpl:
            work_days = tpl["name"]
            try:
                cfg = json.loads(tpl["daily_config"] or "{}")
                first_day = next((cfg[str(i)] for i in range(7) if cfg.get(str(i), {}).get("active")), None)
                if first_day:
                    shift_start = first_day.get("start", shift_start)
                    shift_end = first_day.get("end", shift_end)
                if cfg.get("5", {}).get("active"):
                    shift_start_sabtu = cfg["5"].get("start", shift_start_sabtu)
                    shift_end_sabtu = cfg["5"].get("end", shift_end_sabtu)
            except Exception:
                pass
    return clean_schedule_id, work_days, shift_start, shift_end, shift_start_sabtu, shift_end_sabtu


# --- ENDPOINT EDIT USER ---
@router.post("/admin/edit_user")
async def edit_user(
    request: Request,
    user_id: str = Form(None),
    full_name: str = Form(None),
    email: str = Form(None),
    role: str = Form(None),
    position: str = Form(None),
    status_karyawan: str = Form(None),
    tanggal_lahir: str = Form(None),
    nik_perusahaan: str = Form(None),
    join_date: str = Form("2020-01-01"),
    gaji_pokok: str = Form("0"),
    leave_balance: str = Form("0"),
    correction_quota: str = Form("3"),
    bpjs_kesehatan: str = Form(None),
    bpjs_ketenagakerjaan: str = Form(None),
    supervisor_id: str = Form(None),
    password: str = Form(None),
    foto_profil: UploadFile = File(None),
    work_days: str = Form("Senin - Jumat"),
    schedule_id: str = Form(None),
    shift_start: str = Form("08:00"),
    shift_end: str = Form("17:00"),
    shift_start_sabtu: str = Form(None),
    shift_end_sabtu: str = Form(None),
    branch_id: int = Form(1),
    use_radius: str = Form(None)
):
    user = get_current_user(request)
    if not user or user['role'] not in ['super_admin', 'admin']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"}, 403)

    if not user_id:
        return JSONResponse({"status": "error", "pesan": "User ID tidak terdeteksi!"})

    form_data = await request.form()
    dept_list = form_data.getlist('department')
    department_str = ",".join(dept_list)

    akses_list = form_data.getlist('akses_modul')
    akses_modul_str = ",".join(akses_list)
    akses_scope = form_data.get('akses_scope', 'departemen')

    custom_dept_list = form_data.getlist('akses_custom_dept')
    akses_custom_dept_str = ",".join(custom_dept_list)

    try:
        u_id = int(user_id)
        clean_gaji = 0
        clean_cuti = int(leave_balance) if leave_balance and leave_balance.strip() else 0
        clean_koreksi = int(correction_quota) if correction_quota and correction_quota.strip() else 3
        clean_use_radius = 1 if use_radius == "1" else 0
    except Exception:
        return JSONResponse({"status": "error", "pesan": "Format angka (Gaji/Cuti) salah!"})

    conn = get_db_connection()
    try:
        final_spv_id = None
        if supervisor_id and supervisor_id.strip() and supervisor_id != 'None':
            final_spv_id = int(supervisor_id)
        else:
            final_spv_id = cari_atasan_otomatis(role, department_str, conn)

        (
            clean_schedule_id,
            work_days,
            shift_start,
            shift_end,
            shift_start_sabtu,
            shift_end_sabtu,
        ) = _resolve_template_fields(
            conn, schedule_id, work_days, shift_start, shift_end, shift_start_sabtu, shift_end_sabtu
        )

        # Logic Update Foto
        if foto_profil and foto_profil.filename:
            file_header = await foto_profil.read(2048)
            await foto_profil.seek(0)
            mime_type = magic.from_buffer(file_header, mime=True)
            if mime_type not in ["image/jpeg", "image/png"]:
                return JSONResponse({"status": "error", "pesan": "Format foto profil harus JPG atau PNG!"})

            user_curr = conn.execute("SELECT username FROM users WHERE id=?", (u_id,)).fetchone()
            username_str = user_curr['username'] if user_curr else "user"

            ext = foto_profil.filename.split('.')[-1]
            raw_name = f"PROFILE_{username_str}_{get_wib_now().strftime('%Y%m%d%H%M%S')}.{ext}"

            save_path = os.path.join(UPLOAD_DIR, "profile")
            if not os.path.exists(save_path):
                os.makedirs(save_path)

            full_path = os.path.join(UPLOAD_DIR, f"profile/{raw_name}")
            image_bytes = await foto_profil.read()
            await run_in_threadpool(proses_dan_simpan_gambar, image_bytes, full_path)

            query_foto = ", profile_pic=?"
            param_foto = [f"profile/{raw_name}"]
        else:
            query_foto = ""
            param_foto = []

        # Logic Update Password
        if password and password.strip():
            hashed_pw = get_password_hash(password)
            query_pass = ", password=?"
            param_pass = [hashed_pw]
        else:
            query_pass = ""
            param_pass = []

        base_query = f"""
            UPDATE users SET
                full_name=?, email=?, role=?, department=?, position=?,
                status_karyawan=?, tanggal_lahir=?, gaji_pokok=?,
                leave_balance=?, correction_quota=?, supervisor_id=?, work_days=?, schedule_id=?,
                shift_start=?, shift_end=?, shift_start_sabtu=?, shift_end_sabtu=?, join_date=?,
                bpjs_kesehatan=?, bpjs_ketenagakerjaan=?, branch_id=?, use_radius=?, nik_perusahaan=?,
                akses_modul=?, akses_scope=?, akses_custom_dept=? {query_pass} {query_foto}
            WHERE id=?
        """

        params = [
            full_name, email, role, department_str, position,
            status_karyawan, tanggal_lahir, clean_gaji,
            clean_cuti, clean_koreksi, final_spv_id, work_days, clean_schedule_id,
            shift_start, shift_end, shift_start_sabtu, shift_end_sabtu, join_date,
            bpjs_kesehatan, bpjs_ketenagakerjaan, int(branch_id), clean_use_radius, nik_perusahaan,
            akses_modul_str, akses_scope, akses_custom_dept_str
        ] + param_pass + param_foto + [u_id]

        conn.execute(base_query, tuple(params))
        conn.commit()

        log_activity(
            user_id=user['id'],
            username=user['full_name'],
            action="EDIT_KARYAWAN",
            module="Karyawan",
            details=f"Memperbarui profil karyawan ID={u_id} ({full_name})",
            request=request
        )

        return JSONResponse({"status": "success", "pesan": "Data berhasil diperbarui!"})

    except Exception as e:
        print(f"❌ [DEBUG EDIT] Error SQL: {e}")
        return JSONResponse({"status": "error", "pesan": str(e)})
    finally:
        conn.close()


@router.post("/admin/delete_user")
async def delete_user(request: Request, user_id: int = Form(...)):
    user = get_current_user(request)
    if not user or user['role'] not in ['super_admin', 'admin']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"})

    conn = get_db_connection()
    try:
        target = conn.execute("SELECT username, full_name FROM users WHERE id=?", (user_id,)).fetchone()
        if not target:
            return JSONResponse({"status": "error", "pesan": "User tidak ditemukan"})

        wib_now = get_wib_now()
        timestamp = int(wib_now.timestamp())
        new_username = f"{target['username']}_deleted_{timestamp}"
        tgl_resign = wib_now.strftime("%Y-%m-%d")

        conn.execute(
            "UPDATE users SET is_active=0, username=?, resign_date=? WHERE id=?",
            (new_username, tgl_resign, user_id)
        )
        conn.commit()

        log_activity(
            user_id=user['id'],
            username=user['full_name'],
            action="HAPUS_KARYAWAN",
            module="Karyawan",
            details=f"Menghapus/nonaktifkan karyawan: {target['full_name']} (ID: {user_id})",
            request=request
        )

        return JSONResponse({"status": "success", "pesan": f"User {target['full_name']} berhasil dihapus & username dibebaskan!"})

    except Exception as e:
        return JSONResponse({"status": "error", "pesan": str(e)})
    finally:
        conn.close()


@router.post("/admin/add_user")
async def add_user(
    request: Request,
    username: str = Form(None),
    password: str = Form(None),
    full_name: str = Form(None),
    email: str = Form(None),
    role: str = Form("employee"),
    position: str = Form(None),
    status_karyawan: str = Form("Tetap"),
    join_date: str = Form("2020-01-01"),
    tanggal_lahir: str = Form(None),
    nik_perusahaan: str = Form(None),
    gaji_pokok: str = Form("0"),
    leave_balance: str = Form("0"),
    correction_quota: str = Form("3"),
    bpjs_kesehatan: str = Form(None),
    bpjs_ketenagakerjaan: str = Form(None),
    supervisor_id: str = Form(None),
    foto_profil: UploadFile = File(None),
    work_days: str = Form("Senin - Jumat"),
    schedule_id: str = Form(None),
    shift_start: str = Form("08:00"),
    shift_end: str = Form("17:00"),
    shift_start_sabtu: str = Form(None),
    shift_end_sabtu: str = Form(None),
    branch_id: str = Form("1"),
    use_radius: str = Form(None)
):
    user = get_current_user(request)
    if not user or user['role'] not in ['super_admin', 'admin']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"}, 403)

    if not username or not password or not full_name:
        return JSONResponse({"status": "error", "pesan": "Gagal! Username, Password, dan Nama Lengkap wajib diisi."})

    form_data = await request.form()
    dept_list = form_data.getlist('department')
    department_str = ",".join(dept_list)

    akses_list = form_data.getlist('akses_modul')
    akses_modul_str = ",".join(akses_list)
    akses_scope = form_data.get('akses_scope', 'departemen')
    custom_dept_list = form_data.getlist('akses_custom_dept')
    akses_custom_dept_str = ",".join(custom_dept_list)

    employee_id = generate_nik()
    hashed_password = get_password_hash(password)

    conn = get_db_connection()
    try:
        try:
            clean_gaji = 0
            clean_cuti = int(leave_balance) if leave_balance and str(leave_balance).strip() else 0
            if correction_quota and str(correction_quota).strip() != "":
                clean_koreksi = int(correction_quota)
            else:
                def_q = conn.execute("SELECT value FROM settings WHERE key='default_correction_quota'").fetchone()
                clean_koreksi = int(def_q['value']) if def_q else 3
            clean_branch = int(branch_id) if branch_id and str(branch_id).strip() else 1
            clean_use_radius = 1 if use_radius == "1" else 0
        except Exception:
            return JSONResponse({"status": "error", "pesan": "Format input angka tidak valid!"})

        # Handle Foto Profil
        filename_foto = None
        if foto_profil and foto_profil.filename:
            file_header = await foto_profil.read(2048)
            await foto_profil.seek(0)
            mime_type = magic.from_buffer(file_header, mime=True)
            if mime_type not in ["image/jpeg", "image/png"]:
                return JSONResponse({"status": "error", "pesan": "Format foto profil harus JPG atau PNG!"})

            ext = foto_profil.filename.split('.')[-1]
            raw_name = f"PROFILE_{username}_{get_wib_now().strftime('%Y%m%d%H%M%S')}.{ext}"

            save_path = os.path.join(UPLOAD_DIR, "profile")
            if not os.path.exists(save_path):
                os.makedirs(save_path)

            full_path = os.path.join(UPLOAD_DIR, f"profile/{raw_name}")
            image_bytes = await foto_profil.read()
            await run_in_threadpool(proses_dan_simpan_gambar, image_bytes, full_path)
            filename_foto = f"profile/{raw_name}"

        # Fitur Pembatas Lisensi
        max_limit = int(os.getenv("MAX_EMPLOYEES", 100))
        current_total = conn.execute("SELECT COUNT(*) FROM users WHERE role != 'super_admin' AND is_active = 1").fetchone()[0]

        if current_total >= max_limit:
            return JSONResponse({
                "status": "error",
                "pesan": f"⛔ BATAS LISENSI TERCAPAI!\n\nKuota karyawan: {max_limit}.\nHubungi Vendor untuk upgrade paket."
            })

        # Logika Hierarki Atasan
        final_spv_id = None
        if supervisor_id and str(supervisor_id).strip() and str(supervisor_id) != 'None':
            final_spv_id = int(supervisor_id)
        else:
            final_spv_id = cari_atasan_otomatis(role, department_str, conn)

        (
            clean_schedule_id,
            work_days,
            shift_start,
            shift_end,
            shift_start_sabtu,
            shift_end_sabtu,
        ) = _resolve_template_fields(
            conn, schedule_id, work_days, shift_start, shift_end, shift_start_sabtu, shift_end_sabtu
        )

        conn.execute("""
            INSERT INTO users (
                username, password, full_name, email, role, employee_id, department, position,
                status_karyawan, tanggal_lahir, gaji_pokok, supervisor_id, leave_balance, correction_quota,
                work_days, schedule_id, shift_start, shift_end, shift_start_sabtu, shift_end_sabtu,
                join_date, bpjs_kesehatan, bpjs_ketenagakerjaan, is_active, company_code, profile_pic,
                use_radius, branch_id, nik_perusahaan, akses_modul, akses_scope, akses_custom_dept
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 'INTERNAL', ?, ?, ?, ?, ?, ?, ?)
        """, (
            username.lower().strip(), hashed_password, full_name, email, role, employee_id,
            department_str, position, status_karyawan, tanggal_lahir,
            clean_gaji, final_spv_id, clean_cuti, clean_koreksi,
            work_days, clean_schedule_id, shift_start, shift_end, shift_start_sabtu, shift_end_sabtu,
            join_date, bpjs_kesehatan, bpjs_ketenagakerjaan, filename_foto,
            clean_use_radius, clean_branch, nik_perusahaan, akses_modul_str, akses_scope, akses_custom_dept_str
        ))

        conn.commit()

        log_activity(
            user_id=user['id'],
            username=user['full_name'],
            action="TAMBAH_KARYAWAN",
            module="Karyawan",
            details=f"Menambahkan karyawan baru: {full_name} (Username: {username})",
            request=request
        )

        return JSONResponse({"status": "success", "pesan": f"Karyawan {full_name} berhasil dibuat!"})

    except sqlite3.IntegrityError as e:
        if "users.username" in str(e):
            return JSONResponse({"status": "error", "pesan": "Username tersebut sudah dipakai!"})
        return JSONResponse({"status": "error", "pesan": str(e)})
    except Exception as e:
        return JSONResponse({"status": "error", "pesan": str(e)})
    finally:
        conn.close()


# --- MASTER TEMPLATE JADWAL KERJA (CRUD) ---
@router.get("/admin/get_work_schedules")
async def get_work_schedules(request: Request):
    user = get_current_user(request)
    if not user or user['role'] not in ['super_admin', 'admin']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"}, 403)

    conn = get_db_connection()
    try:
        rows = conn.execute("SELECT * FROM work_schedules ORDER BY id DESC").fetchall()
        data = []
        for r in rows:
            item = dict(r)
            item["summary"] = get_schedule_summary(item["schedule_type"], item["daily_config"])
            data.append(item)
        return JSONResponse({"status": "success", "data": data})
    finally:
        conn.close()


@router.post("/admin/save_work_schedule")
async def save_work_schedule(
    request: Request,
    schedule_id: str = Form(None),
    name: str = Form(...),
    schedule_type: str = Form("fixed"),
    monthly_work_days: int = Form(22),
    daily_config: str = Form(...)
):
    user = get_current_user(request)
    if not user or user['role'] not in ['super_admin', 'admin']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"}, 403)

    clean_name = name.strip()
    if not clean_name:
        return JSONResponse({"status": "error", "pesan": "Nama template jadwal wajib diisi!"})

    try:
        parsed_cfg = json.loads(daily_config)
        if not isinstance(parsed_cfg, dict):
            return JSONResponse({"status": "error", "pesan": "Konfigurasi hari tidak valid."})
    except Exception:
        return JSONResponse({"status": "error", "pesan": "Format konfigurasi jadwal tidak valid."})

    conn = get_db_connection()
    try:
        now_str = get_wib_now().strftime("%Y-%m-%d %H:%M:%S")
        if schedule_id and str(schedule_id).strip() not in ("", "0", "None"):
            sid = int(schedule_id)
            conn.execute("""
                UPDATE work_schedules
                SET name=?, schedule_type=?, monthly_work_days=?, daily_config=?
                WHERE id=?
            """, (clean_name, schedule_type, monthly_work_days, daily_config, sid))
            conn.execute("UPDATE users SET work_days=? WHERE schedule_id=?", (clean_name, sid))
            pesan = f"Template jadwal '{clean_name}' berhasil diperbarui."
            action_name = "EDIT_JADWAL_TEMPLATE"
        else:
            conn.execute("""
                INSERT INTO work_schedules (name, schedule_type, monthly_work_days, daily_config, created_at)
                VALUES (?, ?, ?, ?, ?)
            """, (clean_name, schedule_type, monthly_work_days, daily_config, now_str))
            pesan = f"Template jadwal '{clean_name}' berhasil dibuat."
            action_name = "TAMBAH_JADWAL_TEMPLATE"

        conn.commit()
        log_activity(
            user_id=user['id'],
            username=user['full_name'],
            action=action_name,
            module="System",
            details=pesan,
            request=request
        )
        return JSONResponse({"status": "success", "pesan": pesan})
    except sqlite3.IntegrityError:
        return JSONResponse({"status": "error", "pesan": "Nama template jadwal sudah digunakan!"})
    except Exception as e:
        return JSONResponse({"status": "error", "pesan": str(e)})
    finally:
        conn.close()


@router.post("/admin/delete_work_schedule")
async def delete_work_schedule(request: Request, id: int = Form(...)):
    user = get_current_user(request)
    if not user or user['role'] not in ['super_admin', 'admin']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"}, 403)

    conn = get_db_connection()
    try:
        dipakai = conn.execute("SELECT COUNT(*) as c FROM users WHERE schedule_id=? AND is_active=1", (id,)).fetchone()['c']
        if dipakai > 0:
            return JSONResponse({"status": "error", "pesan": f"Gagal! Template ini sedang dipakai oleh {dipakai} karyawan aktif."})

        row = conn.execute("SELECT name FROM work_schedules WHERE id=?", (id,)).fetchone()
        conn.execute("DELETE FROM work_schedules WHERE id=?", (id,))
        conn.commit()

        if row:
            log_activity(
                user_id=user['id'],
                username=user['full_name'],
                action="HAPUS_JADWAL_TEMPLATE",
                module="System",
                details=f"Menghapus template jadwal: {row['name']}",
                request=request
            )
        return JSONResponse({"status": "success", "pesan": "Template jadwal berhasil dihapus."})
    except Exception as e:
        return JSONResponse({"status": "error", "pesan": str(e)})
    finally:
        conn.close()


@router.post("/admin/add_dept")
async def add_dept(request: Request, dept_name: str = Form(...)):
    user = get_current_user(request)
    if not user or user['role'] not in ['super_admin', 'admin']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"}, 403)

    conn = get_db_connection()
    try:
        conn.execute("INSERT INTO departments (name) VALUES (?)", (dept_name.strip(),))
        conn.commit()
        res = JSONResponse({"status": "success", "pesan": "Oke"})
    except Exception:
        res = JSONResponse({"status": "error", "pesan": "Gagal"})
    finally:
        conn.close()
    return res


@router.post("/admin/delete_department")
async def delete_department(request: Request, id: int = Form(...)):
    user = get_current_user(request)
    if not user or user['role'] not in ['super_admin', 'admin']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"})

    conn = get_db_connection()
    try:
        dept = conn.execute("SELECT name FROM departments WHERE id=?", (id,)).fetchone()
        if not dept:
            return JSONResponse({"status": "error", "pesan": "Departemen tidak ditemukan"})

        target_dept = dept['name'].strip()

        active_users = conn.execute(
            "SELECT id, full_name, department FROM users WHERE is_active = 1 AND role NOT IN ('super_admin')"
        ).fetchall()

        assigned_names = []
        for u in active_users:
            if u['department']:
                user_depts = [d.strip() for d in u['department'].split(',')]
                if target_dept in user_depts:
                    assigned_names.append(u['full_name'])

        if assigned_names:
            daftar_nama = ", ".join(assigned_names)
            return JSONResponse({
                "status": "error",
                "pesan": f"Gagal! Masih ada {len(assigned_names)} karyawan di departemen {target_dept}: ({daftar_nama}). Pindahkan/ubah departemen mereka dulu."
            })

        conn.execute("DELETE FROM departments WHERE id=?", (id,))

        users_with_dept = conn.execute("SELECT id, department FROM users WHERE department LIKE ?", (f"%{target_dept}%",)).fetchall()
        for u in users_with_dept:
            if u['department']:
                depts = [d.strip() for d in u['department'].split(',') if d.strip() != target_dept]
                new_dept_str = ", ".join(depts)
                conn.execute("UPDATE users SET department=? WHERE id=?", (new_dept_str, u['id']))

        conn.commit()

        log_activity(
            user_id=user['id'],
            username=user['full_name'],
            action="HAPUS_DEPARTEMEN",
            module="System",
            details=f"Menghapus departemen: {target_dept}",
            request=request
        )

        return JSONResponse({"status": "success", "pesan": f"Departemen {target_dept} berhasil dihapus!"})
    except Exception as e:
        return JSONResponse({"status": "error", "pesan": str(e)})
    finally:
        conn.close()


@router.post("/admin/update_profile")
async def update_profile_admin(request: Request, password: str = Form(...)):
    user = get_current_user(request)
    if not user:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"})

    hashed_pw = get_password_hash(password)
    conn = get_db_connection()
    try:
        conn.execute("UPDATE users SET password=? WHERE id=?", (hashed_pw, user['id']))
        conn.commit()
        return JSONResponse({"status": "success", "pesan": "Password berhasil diperbarui!"})
    except Exception as e:
        return JSONResponse({"status": "error", "pesan": f"Error: {e}"})
    finally:
        conn.close()


@router.post("/admin/add_department")
async def add_department(request: Request, name: str = Form(...)):
    user = get_current_user(request)
    if not user or user['role'] != 'super_admin':
        return RedirectResponse(url="/admin", status_code=303)

    conn = get_db_connection()
    try:
        conn.execute("INSERT OR IGNORE INTO departments (name) VALUES (?)", (name.strip(),))
        conn.commit()
    except Exception as e:
        print(f"Error tambah dept: {e}")
    finally:
        conn.close()

    return RedirectResponse(url="/admin", status_code=303)


@router.get("/admin/get_location_settings")
async def get_location_settings(request: Request):
    user = get_current_user(request)
    if not user or user['role'] not in ['super_admin', 'admin']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"})

    conn = get_db_connection()
    try:
        lat = conn.execute("SELECT value FROM settings WHERE key='office_lat'").fetchone()
        long = conn.execute("SELECT value FROM settings WHERE key='office_long'").fetchone()
        rad = conn.execute("SELECT value FROM settings WHERE key='office_radius'").fetchone()

        return JSONResponse({
            "status": "success",
            "lat": lat['value'] if lat else "",
            "long": long['value'] if long else "",
            "radius": rad['value'] if rad else "50"
        })
    finally:
        conn.close()


@router.post("/admin/save_location_settings")
async def save_location_settings(
    request: Request,
    lat: str = Form(...),
    long: str = Form(...),
    radius: str = Form(...)
):
    user = get_current_user(request)
    if not user or user['role'] not in ['super_admin', 'admin']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"})

    conn = get_db_connection()
    try:
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('office_lat', ?)", (lat,))
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('office_long', ?)", (long,))
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('office_radius', ?)", (radius,))
        conn.commit()
        return JSONResponse({"status": "success", "pesan": "Setting lokasi tersimpan."})
    except Exception as e:
        return JSONResponse({"status": "error", "pesan": str(e)})
    finally:
        conn.close()


@router.post("/admin/delete_location_settings")
async def delete_location_settings(request: Request):
    user = get_current_user(request)
    if not user or user['role'] not in ['super_admin', 'admin']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"})

    conn = get_db_connection()
    try:
        conn.execute("DELETE FROM settings WHERE key IN ('office_lat', 'office_long', 'office_radius')")
        conn.commit()
        return JSONResponse({"status": "success", "pesan": "Lokasi kantor dihapus. Absen bebas radius."})
    except Exception as e:
        return JSONResponse({"status": "error", "pesan": str(e)})
    finally:
        conn.close()


# 1. GET: Ambil Semua Tipe Izin
@router.get("/admin/get_leave_types")
async def get_leave_types(request: Request):
    user = get_current_user(request)
    if not user:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"})

    conn = get_db_connection()
    try:
        rows = conn.execute("SELECT * FROM leave_types ORDER BY id ASC").fetchall()
        data = [dict(row) for row in rows]
        return JSONResponse({"status": "success", "data": data})
    finally:
        conn.close()


# 2. POST: Tambah Tipe Izin Baru
@router.post("/admin/add_leave_type")
async def add_leave_type(
    request: Request,
    name: str = Form(...),
    requires_file: int = Form(0),
    deducts_quota: int = Form(0),
    deducts_salary: int = Form(0),
    color: str = Form("blue")
):
    user = get_current_user(request)
    if not user or user['role'] not in ['super_admin', 'admin']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"})

    conn = get_db_connection()
    try:
        exist = conn.execute("SELECT id FROM leave_types WHERE name = ?", (name,)).fetchone()
        if exist:
            return JSONResponse({"status": "error", "pesan": f"Tipe izin '{name}' sudah ada!"})

        conn.execute("""
            INSERT INTO leave_types (name, requires_file, deducts_quota, deducts_salary, color)
            VALUES (?, ?, ?, ?, ?)
        """, (name, requires_file, deducts_quota, deducts_salary, color))
        conn.commit()
        return JSONResponse({"status": "success", "pesan": "Tipe izin berhasil ditambahkan"})
    except Exception as e:
        return JSONResponse({"status": "error", "pesan": str(e)})
    finally:
        conn.close()


# 3. POST: Hapus Tipe Izin
@router.post("/admin/delete_leave_type")
async def delete_leave_type(request: Request, id: int = Form(...)):
    user = get_current_user(request)
    if not user or user['role'] != 'super_admin':
        return JSONResponse({"status": "error", "pesan": "Hanya Super Admin yang boleh menghapus."})

    conn = get_db_connection()
    try:
        row = conn.execute("SELECT name FROM leave_types WHERE id=?", (id,)).fetchone()
        if row:
            name = row['name']
            count = conn.execute("SELECT count(*) as c FROM izin WHERE tipe=?", (name,)).fetchone()['c']
            if count > 0:
                return JSONResponse({"status": "error", "pesan": f"Gagal! Ada {count} riwayat izin karyawan menggunakan tipe '{name}'. Hapus datanya dulu jika ingin menghapus tipe ini."})

        conn.execute("DELETE FROM leave_types WHERE id=?", (id,))
        conn.commit()
        return JSONResponse({"status": "success", "pesan": "Tipe izin dihapus."})
    except Exception as e:
        return JSONResponse({"status": "error", "pesan": str(e)})
    finally:
        conn.close()


@router.get("/admin/get_quota_settings")
async def get_quota_settings(request: Request):
    user = get_current_user(request)
    if not user or user['role'] not in ['super_admin', 'admin']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"})

    conn = get_db_connection()
    try:
        def_quota = conn.execute("SELECT value FROM settings WHERE key='default_correction_quota'").fetchone()
        auto_reset = conn.execute("SELECT value FROM settings WHERE key='auto_reset_quota'").fetchone()
        return JSONResponse({
            "status": "success",
            "default_quota": int(def_quota['value']) if def_quota else 3,
            "auto_reset": int(auto_reset['value']) if auto_reset else 1
        })
    finally:
        conn.close()


@router.post("/admin/save_quota_settings")
async def save_quota_settings(request: Request, default_quota: int = Form(...), auto_reset: int = Form(...)):
    user = get_current_user(request)
    if not user or user['role'] not in ['super_admin', 'admin']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"})

    conn = get_db_connection()
    try:
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('default_correction_quota', ?)", (str(default_quota),))
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('auto_reset_quota', ?)", (str(auto_reset),))
        conn.commit()
        return JSONResponse({"status": "success", "pesan": "Pengaturan kuota berhasil disimpan."})
    except Exception as e:
        return JSONResponse({"status": "error", "pesan": str(e)})
    finally:
        conn.close()


@router.get("/admin/get_email_settings")
async def get_email_settings(request: Request):
    user = get_current_user(request)
    if not user or user['role'] not in ['super_admin', 'admin']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"})

    conn = get_db_connection()
    try:
        emails = conn.execute("SELECT value FROM settings WHERE key='notification_emails'").fetchone()
        return JSONResponse({
            "status": "success",
            "emails": emails['value'] if emails else ""
        })
    finally:
        conn.close()


@router.post("/admin/save_email_settings")
async def save_email_settings(request: Request, emails: str = Form("")):
    user = get_current_user(request)
    if not user or user['role'] not in ['super_admin', 'admin']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"})

    conn = get_db_connection()
    try:
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('notification_emails', ?)", (emails,))
        conn.commit()
        return JSONResponse({"status": "success", "pesan": "Email notifikasi tersimpan."})
    except Exception as e:
        return JSONResponse({"status": "error", "pesan": str(e)})
    finally:
        conn.close()


@router.post("/admin/koreksi_manual")
async def admin_koreksi_manual(
    request: Request,
    user_id: str = Form(...),
    tanggal: str = Form(...),
    jam_masuk: str = Form(None),
    jam_pulang: str = Form(None),
    keterangan: str = Form("Koreksi manual oleh Admin")
):
    user = get_current_user(request)
    if not user:
        return JSONResponse({"status": "error", "pesan": "Sesi Anda telah habis!"}, 403)

    conn = get_db_connection()
    try:
        u_db = conn.execute("SELECT role, akses_modul FROM users WHERE id=?", (user['id'],)).fetchone()
        user_role = u_db['role']
        user_akses = u_db['akses_modul'].split(',') if u_db['akses_modul'] else []

        if user_role not in ['super_admin', 'admin'] and 'absen' not in user_akses:
            return JSONResponse({"status": "error", "pesan": "Akses Ditolak! Anda tidak memiliki wewenang untuk input absen manual."}, 403)

        u_id = int(user_id)

        # 1. Update Jam Masuk
        if jam_masuk and jam_masuk.strip() != "":
            waktu_masuk_baru = f"{tanggal} {jam_masuk}:00"
            existing_masuk = conn.execute("SELECT waktu FROM absensi WHERE user_id=? AND date(waktu)=? AND tipe='Masuk'", (u_id, tanggal)).fetchone()

            if existing_masuk:
                jam_lama = existing_masuk['waktu'].split(" ")[1][:5]
                if jam_lama != jam_masuk:
                    conn.execute("DELETE FROM absensi WHERE user_id=? AND date(waktu)=? AND tipe='Masuk'", (u_id, tanggal))
                    conn.execute("""
                        INSERT INTO absensi (user_id, waktu, tipe, status_kehadiran, foto_path, latitude, longitude)
                        VALUES (?, ?, 'Masuk', ?, 'manual.png', 0, 0)
                    """, (u_id, waktu_masuk_baru, keterangan))
            else:
                conn.execute("""
                    INSERT INTO absensi (user_id, waktu, tipe, status_kehadiran, foto_path, latitude, longitude)
                    VALUES (?, ?, 'Masuk', ?, 'manual.png', 0, 0)
                """, (u_id, waktu_masuk_baru, keterangan))

        # 2. Update Jam Pulang
        if jam_pulang and jam_pulang.strip() != "":
            waktu_pulang_baru = f"{tanggal} {jam_pulang}:00"
            existing_pulang = conn.execute("SELECT waktu FROM absensi WHERE user_id=? AND date(waktu)=? AND tipe='Pulang'", (u_id, tanggal)).fetchone()

            if existing_pulang:
                jam_lama_pulang = existing_pulang['waktu'].split(" ")[1][:5]
                if jam_lama_pulang != jam_pulang:
                    conn.execute("DELETE FROM absensi WHERE user_id=? AND date(waktu)=? AND tipe='Pulang'", (u_id, tanggal))
                    conn.execute("""
                        INSERT INTO absensi (user_id, waktu, tipe, status_kehadiran, foto_path, latitude, longitude)
                        VALUES (?, ?, 'Pulang', ?, 'manual.png', 0, 0)
                    """, (u_id, waktu_pulang_baru, keterangan))
            else:
                conn.execute("""
                    INSERT INTO absensi (user_id, waktu, tipe, status_kehadiran, foto_path, latitude, longitude)
                    VALUES (?, ?, 'Pulang', ?, 'manual.png', 0, 0)
                """, (u_id, waktu_pulang_baru, keterangan))

        conn.commit()

        log_activity(
            user_id=user['id'],
            username=user['full_name'],
            action="INPUT_ABSEN_MANUAL",
            module="Absensi",
            details=f"Input absen manual karyawan ID={u_id} Tgl={tanggal} (Masuk: {jam_masuk or '-'}, Pulang: {jam_pulang or '-'})",
            request=request
        )

        return JSONResponse({"status": "success", "pesan": "Data berhasil disimpan!"})
    except Exception as e:
        print(f"ERROR ADMIN KOREKSI: {e}")
        return JSONResponse({"status": "error", "pesan": str(e)})
    finally:
        conn.close()


@router.get("/admin/get_absen_by_user_date")
async def admin_get_absen_by_user_date(request: Request, user_id: int, tanggal: str):
    user = get_current_user(request)
    if not user:
        return JSONResponse({"status": "error", "pesan": "Akses Ditolak!"}, status_code=403)

    conn = get_db_connection()
    try:
        u_db = conn.execute("SELECT role, akses_modul FROM users WHERE id=?", (user['id'],)).fetchone()
        user_role = u_db['role'] if u_db else ""
        user_akses = u_db['akses_modul'].split(',') if (u_db and u_db['akses_modul']) else []

        if user_role not in ['super_admin', 'admin', 'hrd'] and 'absen' not in user_akses:
            return JSONResponse({"status": "error", "pesan": "Akses Ditolak!"}, status_code=403)

        absen = conn.execute("SELECT tipe, waktu FROM absensi WHERE user_id=? AND date(waktu)=?", (user_id, tanggal)).fetchall()

        jam_masuk = ""
        jam_pulang = ""
        for row in absen:
            jam = row['waktu'].split(" ")[1][:5]
            if row['tipe'] == 'Masuk':
                jam_masuk = jam
            elif row['tipe'] == 'Pulang':
                jam_pulang = jam

        return JSONResponse({"status": "success", "jam_masuk": jam_masuk, "jam_pulang": jam_pulang})
    except Exception as e:
        return JSONResponse({"status": "error", "pesan": str(e)})
    finally:
        conn.close()


@router.post("/admin/resend_email")
async def resend_email_notification(
    request: Request,
    background_tasks: BackgroundTasks,
    id: int = Form(...),
    jenis: str = Form(...)
):
    user = get_current_user(request)
    if not user or user['role'] not in ['super_admin', 'admin']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak."}, 403)

    conn = get_db_connection()
    try:
        app_url = str(request.base_url).rstrip('/')
        target_email = None

        if jenis == 'Izin':
            row = conn.execute("""
                SELECT i.*, u.full_name, u.department, u.supervisor_id, u.role
                FROM izin i JOIN users u ON i.user_id = u.id WHERE i.id = ?
            """, (id,)).fetchone()

            if not row:
                return JSONResponse({"status": "error", "pesan": "Data tidak ditemukan."})
            if row['status'] != 'Pending':
                return JSONResponse({"status": "error", "pesan": "Pengajuan sudah diproses."})

            if row['supervisor_id']:
                spv = conn.execute("SELECT email FROM users WHERE id=?", (row['supervisor_id'],)).fetchone()
                if spv and spv['email']:
                    target_email = spv['email']
            else:
                target_role = 'supervisor' if row['role'] == 'employee' else 'manager' if row['role'] == 'supervisor' else 'director' if row['role'] == 'manager' else None
                if target_role and row['department']:
                    dept_utama = row['department'].split(',')[0].strip()
                    atasans = conn.execute("SELECT email FROM users WHERE role = ? AND department LIKE ? AND is_active = 1", (target_role, f"%{dept_utama}%")).fetchall()
                    emails = [s['email'] for s in atasans if s['email']]
                    if emails:
                        target_email = ",".join(emails)

            token_terima = create_email_token({"id": id, "action": "terima", "tipe": "izin"})
            token_tolak = create_email_token({"id": id, "action": "tolak", "tipe": "izin"})
            link_terima = f"{app_url}/api/quick_action?token={token_terima}"
            link_tolak = f"{app_url}/api/quick_action?token={token_tolak}"

            subject = f"[RESEND] Pengajuan {row['tipe']} Baru - {row['full_name']}"
            body = f"""
            <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 25px; border: 1px solid #e5e7eb; border-top: 4px solid #2563eb; border-radius: 8px;">
                <h3 style="color: #1f2937; margin-top: 0;">[KIRIM ULANG] Pemberitahuan Pengajuan</h3>
                <p style="color: #4b5563; font-size: 14px;">Halo Bapak/Ibu, berikut kirim ulang tautan persetujuan <strong>{row['tipe']}</strong>:</p>
                <p style="font-size:14px;"><b>Nama:</b> {row['full_name']} ({row['department']})<br><b>Keterangan:</b> {row['keterangan']}</p>
                <div style="text-align: center; margin: 25px 0;">
                    <a href="{link_terima}" style="background-color: #10b981; color: white; padding: 12px 24px; text-decoration: none; border-radius: 6px; font-weight: bold; margin-right: 15px; display: inline-block;">✅ Setujui</a>
                    <a href="{link_tolak}" style="background-color: #ef4444; color: white; padding: 12px 24px; text-decoration: none; border-radius: 6px; font-weight: bold; display: inline-block;">❌ Tolak</a>
                </div>
            </div>
            """
            file_path_absolute = os.path.join(UPLOAD_DIR, "izin", row['bukti_path']) if row['bukti_path'] else None
            background_tasks.add_task(send_notification_email, subject, body, file_path_absolute, target_email)

        elif jenis == 'Koreksi':
            row = conn.execute("""
                SELECT k.*, u.full_name, u.department, u.supervisor_id, u.role
                FROM koreksi_absen k JOIN users u ON k.user_id = u.id WHERE k.id = ?
            """, (id,)).fetchone()

            if not row:
                return JSONResponse({"status": "error", "pesan": "Data tidak ditemukan."})
            if row['status'] != 'Pending':
                return JSONResponse({"status": "error", "pesan": "Pengajuan sudah diproses."})

            if row['supervisor_id']:
                spv = conn.execute("SELECT email FROM users WHERE id=?", (row['supervisor_id'],)).fetchone()
                if spv and spv['email']:
                    target_email = spv['email']
            else:
                target_role = 'supervisor' if row['role'] == 'employee' else 'manager' if row['role'] == 'supervisor' else 'director' if row['role'] == 'manager' else None
                if target_role and row['department']:
                    dept_utama = row['department'].split(',')[0].strip()
                    atasans = conn.execute("SELECT email FROM users WHERE role = ? AND department LIKE ? AND is_active = 1", (target_role, f"%{dept_utama}%")).fetchall()
                    emails = [s['email'] for s in atasans if s['email']]
                    if emails:
                        target_email = ",".join(emails)

            token_terima = create_email_token({"id": id, "action": "terima", "tipe": "koreksi"})
            token_tolak = create_email_token({"id": id, "action": "tolak", "tipe": "koreksi"})
            link_terima = f"{app_url}/api/quick_action?token={token_terima}"
            link_tolak = f"{app_url}/api/quick_action?token={token_tolak}"

            subject = f"[RESEND] Pengajuan Koreksi Absen - {row['full_name']}"
            body = f"""
            <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 25px; border: 1px solid #e5e7eb; border-top: 4px solid #0ea5e9; border-radius: 8px;">
                <h3 style="color: #1f2937; margin-top: 0;">[KIRIM ULANG] Permintaan Koreksi Absensi</h3>
                <p style="font-size:14px;"><b>Nama:</b> {row['full_name']}<br><b>Tanggal:</b> {row['tanggal']}<br><b>Alasan:</b> {row['alasan']}</p>
                <div style="text-align: center; margin: 25px 0;">
                    <a href="{link_terima}" style="background-color: #10b981; color: white; padding: 12px 24px; text-decoration: none; border-radius: 6px; font-weight: bold; margin-right: 15px; display: inline-block;">✅ Setujui</a>
                    <a href="{link_tolak}" style="background-color: #ef4444; color: white; padding: 12px 24px; text-decoration: none; border-radius: 6px; font-weight: bold; display: inline-block;">❌ Tolak</a>
                </div>
            </div>
            """
            file_path_absolute = os.path.join(UPLOAD_DIR, row['bukti_path']) if row['bukti_path'] else None
            background_tasks.add_task(send_notification_email, subject, body, file_path_absolute, target_email)

        return JSONResponse({"status": "success", "pesan": "Email notifikasi berhasil dikirim ulang ke atasan!"})
    except Exception as e:
        return JSONResponse({"status": "error", "pesan": str(e)})
    finally:
        conn.close()


@router.post("/admin/add_branch")
async def add_branch(request: Request, name: str = Form(...), lat: str = Form(...), long: str = Form(...), radius: str = Form(...)):
    user = get_current_user(request)
    if not user or user['role'] != 'super_admin':
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"})
    conn = get_db_connection()
    try:
        conn.execute("INSERT INTO branches (name, latitude, longitude, radius) VALUES (?, ?, ?, ?)", (name, lat, long, radius))
        conn.commit()
        log_activity(
            user_id=user['id'],
            username=user['full_name'],
            action="TAMBAH_CABANG",
            module="System",
            details=f"Menambahkan lokasi cabang baru: {name} (Radius: {radius}m)",
            request=request
        )

        return JSONResponse({"status": "success", "pesan": "Cabang berhasil ditambahkan!"})
    except Exception as e:
        return JSONResponse({"status": "error", "pesan": str(e)})
    finally:
        conn.close()


@router.post("/admin/delete_branch")
async def delete_branch(request: Request, id: int = Form(...)):
    user = get_current_user(request)
    if not user or user['role'] != 'super_admin':
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"})
    conn = get_db_connection()
    try:
        count = conn.execute("SELECT COUNT(*) as c FROM users WHERE branch_id=?", (id,)).fetchone()['c']
        if count > 0:
            return JSONResponse({"status": "error", "pesan": f"Gagal! Ada {count} karyawan di cabang ini. Pindahkan mereka dulu!"})
        conn.execute("DELETE FROM branches WHERE id=?", (id,))
        conn.commit()
        return JSONResponse({"status": "success", "pesan": "Cabang dihapus."})
    except Exception as e:
        return JSONResponse({"status": "error", "pesan": str(e)})
    finally:
        conn.close()


@router.get("/admin/get_backup_settings")
async def get_backup_settings(request: Request):
    user = get_current_user(request)
    if not user or user['role'] not in ['super_admin', 'admin']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"})

    conn = get_db_connection()
    try:
        email = conn.execute("SELECT value FROM settings WHERE key='backup_email_target'").fetchone()
        interval = conn.execute("SELECT value FROM settings WHERE key='backup_interval'").fetchone()
        time = conn.execute("SELECT value FROM settings WHERE key='backup_time'").fetchone()
        note = conn.execute("SELECT value FROM settings WHERE key='backup_note'").fetchone()

        return JSONResponse({
            "status": "success",
            "email": email['value'] if email else "",
            "interval": interval['value'] if interval else "1",
            "time": time['value'] if time else "00:00",
            "note": note['value'] if note else ""
        })
    finally:
        conn.close()


@router.post("/admin/save_backup_settings")
async def save_backup_settings(
    request: Request,
    email: str = Form(""),
    interval: str = Form("1"),
    time: str = Form("00:00"),
    note: str = Form("")
):
    user = get_current_user(request)
    if not user or user['role'] not in ['super_admin', 'admin']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"})

    conn = get_db_connection()
    try:
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('backup_email_target', ?)", (email,))
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('backup_interval', ?)", (interval,))
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('backup_time', ?)", (time,))
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('backup_note', ?)", (note,))
        conn.commit()
        return JSONResponse({"status": "success", "pesan": "Konfigurasi auto-backup email berhasil disimpan."})
    except Exception as e:
        return JSONResponse({"status": "error", "pesan": str(e)})
    finally:
        conn.close()


@router.post("/admin/trigger_backup")
async def trigger_manual_backup(request: Request, background_tasks: BackgroundTasks):
    user = get_current_user(request)
    if not user or user['role'] not in ['super_admin', 'admin']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"})

    conn = get_db_connection()
    try:
        email_row = conn.execute("SELECT value FROM settings WHERE key='backup_email_target'").fetchone()
        target_email = email_row['value'] if email_row else ""

        note_row = conn.execute("SELECT value FROM settings WHERE key='backup_note'").fetchone()
        app_note = note_row['value'] if note_row and note_row['value'] else "Sistem Absensi KMS"

        if not target_email:
            return JSONResponse({"status": "error", "pesan": "Email penerima belum diatur. Silakan isi dan Simpan Pengaturan terlebih dahulu."})

        if not os.path.exists(DB_PATH):
            return JSONResponse({"status": "error", "pesan": "File absen.db tidak ditemukan di server!"})

        today_str = get_wib_now().strftime("%Y-%m-%d")
        current_time_str = get_wib_now().strftime("%H:%M")

        subject = f"📦 MANUAL Backup: {app_note} - {today_str}"
        body = f"""
        <div style="font-family: Arial, sans-serif; padding: 25px; border-top: 4px solid #0284c7; border-radius: 8px; border: 1px solid #e5e7eb;">
            <h3 style="margin-top:0; color:#0f172a;">Backup Manual Berhasil!</h3>
            <p style="color:#475569; font-size:14px;">Berikut rincian backup sistem absensi Anda:</p>
            <ul style="color:#334155; font-size:14px;">
                <li><b>Klien/Aplikasi:</b> {app_note}</li>
                <li><b>Tanggal:</b> {today_str}</li>
                <li><b>Jam Eksekusi:</b> {current_time_str}</li>
                <li><b>Tipe:</b> Manual Trigger</li>
            </ul>
            <p style="color:#475569; font-size:14px;">File <strong>absen.db</strong> terlampir. Mohon simpan dengan baik.</p>
        </div>
        """

        background_tasks.add_task(_send_manual_backup_task, subject, body, target_email)

        return JSONResponse({"status": "success", "pesan": f"Permintaan backup sedang diproses dan dikirim ke {target_email}."})
    except Exception as e:
        return JSONResponse({"status": "error", "pesan": str(e)})
    finally:
        conn.close()


@router.post("/admin/api/pengumuman")
async def create_pengumuman(
    request: Request,
    judul: str = Form(...),
    konten: str = Form(...),
    expired_at: str = Form(...)
):
    user = get_current_user(request)
    if not user or user['role'] not in ['super_admin', 'admin']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"}, 403)

    conn = get_db_connection()
    try:
        waktu = get_wib_now().strftime("%Y-%m-%d %H:%M:%S")
        conn.execute("INSERT INTO pengumuman (judul, konten, created_at, expired_at) VALUES (?, ?, ?, ?)", (judul, konten, waktu, expired_at))
        conn.commit()
        return JSONResponse({"status": "success", "pesan": "Pengumuman berhasil disebarkan ke semua karyawan!"})
    except Exception as e:
        return JSONResponse({"status": "error", "pesan": str(e)})
    finally:
        conn.close()


@router.get("/admin/api/pengumuman")
async def list_pengumuman_admin(request: Request):
    user = get_current_user(request)
    if not user or user['role'] not in ['super_admin', 'admin']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"}, 403)

    conn = get_db_connection()
    try:
        rows = conn.execute("SELECT * FROM pengumuman ORDER BY id DESC").fetchall()
        list_p = [{"id": r['id'], "judul": r['judul'], "konten": r['konten'], "created_at": r['created_at']} for r in rows]
        return JSONResponse({"status": "success", "data": list_p})
    finally:
        conn.close()


@router.post("/admin/api/pengumuman/delete")
async def delete_pengumuman(request: Request, id: int = Form(...)):
    user = get_current_user(request)
    if not user or user['role'] not in ['super_admin', 'admin']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"}, 403)

    conn = get_db_connection()
    try:
        conn.execute("DELETE FROM pengumuman WHERE id = ?", (id,))
        conn.commit()
        return JSONResponse({"status": "success", "pesan": "Pengumuman berhasil dihapus."})
    except Exception as e:
        return JSONResponse({"status": "error", "pesan": str(e)})
    finally:
        conn.close()


@router.post("/admin/api/toggle_birthday")
async def toggle_birthday(request: Request, status: str = Form(...)):
    user = get_current_user(request)
    if not user or user['role'] not in ['super_admin', 'admin']:
        return JSONResponse({"status": "error"})

    conn = get_db_connection()
    try:
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('auto_birthday_active', ?)", (status,))
        conn.commit()
        pesan = "Pengingat Ultah Otomatis DIAKTIFKAN." if status == '1' else "Pengingat Ultah Otomatis DIMATIKAN."
        return JSONResponse({"status": "success", "pesan": pesan})
    finally:
        conn.close()


@router.get("/admin/api/get_birthday_status")
async def get_birthday_status(request: Request):
    conn = get_db_connection()
    try:
        row = conn.execute("SELECT value FROM settings WHERE key='auto_birthday_active'").fetchone()
        return JSONResponse({"status": "success", "active": row['value'] if row else "0"})
    finally:
        conn.close()


@router.get("/admin/api/audit_logs")
async def get_audit_logs(request: Request):
    user = get_current_user(request)
    if not user or user['role'] not in ['super_admin', 'admin']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"}, 403)

    conn = get_db_connection()
    try:
        rows = conn.execute("SELECT * FROM audit_logs ORDER BY id DESC LIMIT 100").fetchall()
        data = [dict(row) for row in rows]
        return JSONResponse({"status": "success", "data": data})
    finally:
        conn.close()


@router.get("/admin/api/reports/analytics")
@router.get("/api/admin/report_analytics")
async def get_report_analytics(
    request: Request,
    start_date: str = Query(None),
    end_date: str = Query(None),
    month: str = Query(None),
    dept: str = Query("all")
):
    user = get_current_user(request)
    if not user or user['role'] not in ['super_admin', 'admin', 'client_admin']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"}, 403)

    now = get_wib_now()
    if not start_date or not end_date:
        if month:
            start_date = f"{month}-01"
            year_num, month_num = map(int, month.split('-'))
            if month_num == 12:
                next_m = date(year_num + 1, 1, 1)
            else:
                next_m = date(year_num, month_num + 1, 1)
            end_date = (next_m - timedelta(days=1)).strftime("%Y-%m-%d")
        else:
            start_date = now.strftime("%Y-%m-01")
            end_date = now.strftime("%Y-%m-%d")

    conn = get_db_connection()
    try:
        absensi_cols = [c['name'] for c in conn.execute("PRAGMA table_info(absensi)").fetchall()]
        tables = [t['name'] for t in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
        izin_table = "izin" if "izin" in tables else "izin_cuti"
        izin_cols = [c['name'] for c in conn.execute(f"PRAGMA table_info({izin_table})").fetchall()]

        date_col = "a.waktu" if "waktu" in absensi_cols else "a.tanggal"

        if "status_kehadiran" in absensi_cols:
            late_condition = "(a.status_kehadiran LIKE '%Terlambat%' AND a.status_kehadiran NOT LIKE '%Approved%')"
        elif "status_masuk" in absensi_cols:
            late_condition = "(a.status_masuk LIKE '%Terlambat%' AND a.status_masuk NOT LIKE '%Approved%')"
        elif "status" in absensi_cols:
            late_condition = "(a.status LIKE '%Terlambat%' AND a.status NOT LIKE '%Approved%')"
        else:
            late_condition = "0"

        type_col = f"i.{'tipe' if 'tipe' in izin_cols else 'tipe_izin'}"
        start_date_col = f"i.{'tanggal_mulai' if 'tanggal_mulai' in izin_cols else 'tanggal'}"
        end_date_col = f"i.{'tanggal_selesai' if 'tanggal_selesai' in izin_cols else ('tanggal_mulai' if 'tanggal_mulai' in izin_cols else 'tanggal')}"
        reason_col = f"i.{'keterangan' if 'keterangan' in izin_cols else 'alasan'}"

        dept_filter_user = ""
        params_user = []
        if dept and dept != "all":
            dept_filter_user = " AND department LIKE ? "
            params_user.append(f"%{dept}%")

        # 1. Total Karyawan Aktif
        total_karyawan = conn.execute(
            f"SELECT COUNT(*) FROM users WHERE is_active = 1 AND role NOT IN ('super_admin'){dept_filter_user}",
            params_user
        ).fetchone()[0]

        # 2. Total Absensi & Terlambat
        dept_filter_absen = ""
        params_absen = [start_date, end_date]
        if dept and dept != "all":
            dept_filter_absen = " AND u.department LIKE ? "
            params_absen.append(f"%{dept}%")

        absen_stats = conn.execute(
            f"""
            SELECT
                SUM(CASE WHEN a.tipe = 'Masuk' THEN 1 ELSE 0 END) as total_masuk,
                SUM(CASE WHEN a.tipe = 'Pulang' THEN 1 ELSE 0 END) as total_pulang,
                SUM(CASE WHEN {late_condition} THEN 1 ELSE 0 END) as total_terlambat
            FROM absensi a
            JOIN users u ON a.user_id = u.id
            WHERE DATE({date_col}) >= ? AND DATE({date_col}) <= ? AND u.is_active = 1 {dept_filter_absen}
            """,
            params_absen
        ).fetchone()

        total_masuk = absen_stats['total_masuk'] or 0
        total_pulang = absen_stats['total_pulang'] or 0
        total_terlambat = absen_stats['total_terlambat'] or 0

        # 3. Karyawan Cuti / Sakit / Izin
        dept_filter_izin = ""
        params_izin = [end_date, start_date]
        if dept and dept != "all":
            dept_filter_izin = " AND u.department LIKE ? "
            params_izin.append(f"%{dept}%")

        list_izin_raw = conn.execute(
            f"""
            SELECT
                u.full_name,
                u.department,
                {type_col} as tipe_izin,
                {start_date_col} as tanggal_mulai,
                {end_date_col} as tanggal_selesai,
                {reason_col} as alasan,
                i.status as status
            FROM {izin_table} i
            JOIN users u ON i.user_id = u.id
            WHERE DATE({start_date_col}) <= ? AND DATE(COALESCE({end_date_col}, {start_date_col})) >= ?
              {dept_filter_izin}
            ORDER BY {start_date_col} DESC
            """,
            params_izin
        ).fetchall()

        list_cuti_data = []
        total_sakit = 0
        total_izin = 0
        total_cuti = 0

        for c in list_izin_raw:
            cd = dict(c)
            st_lower = (cd.get('status') or '').lower()

            if st_lower in ['approved', 'terima']:
                t_lower = (cd.get('tipe_izin') or '').lower()
                if 'sakit' in t_lower:
                    total_sakit += 1
                elif 'cuti' in t_lower:
                    total_cuti += 1
                else:
                    total_izin += 1

            list_cuti_data.append(cd)

        # 4. Total Koreksi Absen Disetujui
        total_koreksi = conn.execute(
            f"""
            SELECT COUNT(*) FROM koreksi_absen k
            JOIN users u ON k.user_id = u.id
            WHERE DATE(k.tanggal) >= ? AND DATE(k.tanggal) <= ? AND (k.status = 'Approved' OR k.status = 'terima') {dept_filter_absen}
            """,
            params_absen
        ).fetchone()[0]

        # 5. Top 5 Karyawan Paling Sering Terlambat + Durasi (Dukungan Template Jadwal)
        schedules_cache = {r['id']: dict(r) for r in conn.execute("SELECT * FROM work_schedules").fetchall()}

        top_terlambat_rows = conn.execute(
            f"""
            SELECT
                u.id as user_id, u.full_name, u.department, u.shift_start, u.shift_start_sabtu,
                u.work_days, u.schedule_id, COUNT(a.id) as frekuensi_terlambat
            FROM absensi a
            JOIN users u ON a.user_id = u.id
            WHERE DATE({date_col}) >= ? AND DATE({date_col}) <= ?
              AND {late_condition}
              AND u.is_active = 1 {dept_filter_absen}
            GROUP BY u.id
            ORDER BY frekuensi_terlambat DESC
            LIMIT 5
            """,
            params_absen
        ).fetchall()

        top_terlambat_data = []
        for t in top_terlambat_rows:
            t_dict = dict(t)
            late_logs = conn.execute(
                f"""
                SELECT DATE({date_col}) as tanggal, STRFTIME('%H:%M', {date_col}) as jam_masuk
                FROM absensi a
                WHERE a.user_id = ? AND DATE({date_col}) >= ? AND DATE({date_col}) <= ? AND {late_condition}
                ORDER BY {date_col} DESC
                """,
                (t_dict['user_id'], start_date, end_date)
            ).fetchall()

            total_menit_terlambat = 0
            processed_logs = []

            for l in late_logs:
                l_dict = dict(l)
                tgl_obj = datetime.strptime(l_dict['tanggal'], "%Y-%m-%d")
                sched_log = resolve_user_schedule(t_dict, tgl_obj.date(), schedules_cache=schedules_cache)
                active_start = sched_log["shift_start"] or "08:00"

                menit_telat = 0
                try:
                    dt_masuk = datetime.strptime(l_dict['jam_masuk'], "%H:%M")
                    dt_start = datetime.strptime(active_start, "%H:%M")
                    if dt_masuk > dt_start:
                        menit_telat = int((dt_masuk - dt_start).total_seconds() / 60)
                except Exception:
                    pass

                l_dict['menit_terlambat'] = menit_telat
                total_menit_terlambat += menit_telat
                processed_logs.append(l_dict)

            t_dict['total_menit_terlambat'] = total_menit_terlambat
            t_dict['late_logs'] = processed_logs
            top_terlambat_data.append(t_dict)

        # 6. Lupa Absen Pulang
        today_str = now.strftime("%Y-%m-%d")
        lupa_pulang_params = [start_date, end_date, today_str]
        if dept and dept != "all":
            lupa_pulang_params.append(f"%{dept}%")

        lupa_pulang_rows = conn.execute(
            f"""
            SELECT
                u.id as user_id, u.full_name, u.department, DATE(a_in.waktu) as tanggal, STRFTIME('%H:%M', a_in.waktu) as jam_masuk
            FROM absensi a_in
            JOIN users u ON a_in.user_id = u.id
            WHERE a_in.tipe = 'Masuk'
              AND DATE(a_in.waktu) >= ? AND DATE(a_in.waktu) <= ?
              AND DATE(a_in.waktu) < ?
              AND u.is_active = 1 {dept_filter_absen}
              AND NOT EXISTS (
                  SELECT 1 FROM absensi a_out
                  WHERE a_out.user_id = a_in.user_id
                    AND DATE(a_out.waktu) = DATE(a_in.waktu)
                    AND a_out.tipe = 'Pulang'
              )
              AND NOT EXISTS (
                  SELECT 1 FROM koreksi_absen k
                  WHERE k.user_id = a_in.user_id
                    AND k.tanggal = DATE(a_in.waktu)
                    AND (k.status = 'Approved' OR k.status = 'Pending')
              )
            ORDER BY DATE(a_in.waktu) DESC, u.full_name ASC
            LIMIT 20
            """,
            lupa_pulang_params
        ).fetchall()

        lupa_pulang_data = [dict(lp) for lp in lupa_pulang_rows]

        # 7. Riwayat Koreksi Absen
        koreksi_rows = conn.execute(
            f"""
            SELECT
                k.id, u.full_name, u.department, k.tanggal,
                k.jam_masuk_baru, k.jam_pulang_baru, k.alasan, k.status, k.created_at
            FROM koreksi_absen k
            JOIN users u ON k.user_id = u.id
            WHERE DATE(k.tanggal) >= ? AND DATE(k.tanggal) <= ?
              {dept_filter_absen}
            ORDER BY k.tanggal DESC, k.id DESC
            LIMIT 30
            """,
            params_absen
        ).fetchall()

        list_koreksi_data = [dict(kr) for kr in koreksi_rows]

        data_payload = {
            "selected_start_date": start_date,
            "selected_end_date": end_date,
            "total_karyawan": total_karyawan,
            "total_masuk": total_masuk,
            "total_pulang": total_pulang,
            "total_terlambat": total_terlambat,
            "frekuensi_terlambat": total_terlambat,
            "total_sakit": total_sakit,
            "total_izin": total_izin,
            "total_cuti": total_cuti,
            "total_koreksi": total_koreksi,
            "total_lupa_pulang": len(lupa_pulang_data),
            "list_cuti": list_cuti_data,
            "top_terlambat": top_terlambat_data,
            "lupa_pulang_list": lupa_pulang_data,
            "list_koreksi": list_koreksi_data
        }

        return JSONResponse({
            "status": "success",
            "data": data_payload,
            **data_payload
        })

    except Exception as e:
        print("Error Report Analytics:", e)
        return JSONResponse({"status": "error", "pesan": str(e)}, status_code=500)
    finally:
        conn.close()

@router.get("/admin/get_theme")
async def get_theme_setting():
    conn = get_db_connection()
    try:
        row_theme = conn.execute("SELECT value FROM settings WHERE key='app_theme'").fetchone()
        row_effect = conn.execute("SELECT value FROM settings WHERE key='app_effect'").fetchone()
        row_wave = conn.execute("SELECT value FROM settings WHERE key='app_wave'").fetchone()
        return JSONResponse({
            "status": "success",
            "theme": row_theme['value'] if row_theme else "blue",
            "effect": row_effect['value'] if row_effect else "none",
            "wave": row_wave['value'] if row_wave else "1"
        })
    finally:
        conn.close()


@router.post("/admin/save_effect")
async def save_effect_setting(request: Request, effect: str = Form("none")):
    user = get_current_user(request)
    if not user or user['role'] not in ['super_admin', 'admin']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"}, 403)

    allowed_effects = [
    "none", "gradient", "orbs", "snow", "sakura", "sparkle",
    "ramadan", "merdeka", "imlek"
    ]
    
    if effect not in allowed_effects:
        return JSONResponse({"status": "error", "pesan": "Efek tidak valid."})

    conn = get_db_connection()
    try:
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('app_effect', ?)", (effect,))
        conn.commit()
        return JSONResponse({"status": "success", "pesan": f"Efek animasi diubah ke {effect.upper()}!"})
    except Exception as e:
        return JSONResponse({"status": "error", "pesan": str(e)})
    finally:
        conn.close()


@router.post("/admin/save_theme")
async def save_theme_setting(request: Request, theme: str = Form("blue")):
    user = get_current_user(request)
    if not user or user['role'] not in ['super_admin', 'admin']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"}, 403)

    allowed_themes = [
    "auto", "blue", "pink", "red", "emerald", "purple", "amber",
    "sunset", "ocean", "aurora", "midnight",
    "ramadan", "merdeka", "imlek", "natal"
    ]

    if theme not in allowed_themes:
        return JSONResponse({"status": "error", "pesan": "Tema tidak valid."})

    conn = get_db_connection()
    try:
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('app_theme', ?)", (theme,))
        conn.commit()
        return JSONResponse({"status": "success", "pesan": f"Tema berhasil diubah ke {theme.upper()}!"})
    except Exception as e:
        return JSONResponse({"status": "error", "pesan": str(e)})
    finally:
        conn.close()

@router.post("/admin/save_wave")
async def save_wave_setting(request: Request, wave: str = Form("1")):
    user = get_current_user(request)
    if not user or user['role'] not in ['super_admin', 'admin']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"}, 403)

    clean_wave = "1" if wave == "1" else "0"
    conn = get_db_connection()
    try:
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('app_wave', ?)", (clean_wave,))
        conn.commit()
        return JSONResponse({"status": "success", "pesan": "Pengaturan gelombang disimpan."})
    except Exception as e:
        return JSONResponse({"status": "error", "pesan": str(e)})
    finally:
        conn.close()

def _safe_delete_upload(rel_path: str, default_subdir: str = None) -> bool:
    """Hapus file di dalam UPLOAD_DIR dengan aman (cegah path traversal & skip file dummy)."""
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


@router.get("/admin/api/cleanup_preview")
async def cleanup_history_preview(
    request: Request,
    start_date: str = Query(...),
    end_date: str = Query(...)
):
    user = get_current_user(request)
    if not user or user['role'] not in ['super_admin', 'admin']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"}, 403)

    try:
        s_dt = datetime.strptime(start_date, "%Y-%m-%d").date()
        e_dt = datetime.strptime(end_date, "%Y-%m-%d").date()
        if s_dt > e_dt:
            return JSONResponse({"status": "error", "pesan": "Tanggal mulai tidak boleh lebih besar dari tanggal selesai."})
    except ValueError:
        return JSONResponse({"status": "error", "pesan": "Format tanggal tidak valid."})

    conn = get_db_connection()
    try:
        jml_absen = conn.execute(
            "SELECT COUNT(*) FROM absensi WHERE DATE(waktu) BETWEEN ? AND ?",
            (start_date, end_date)
        ).fetchone()[0]

        jml_foto = conn.execute(
            "SELECT COUNT(*) FROM absensi WHERE DATE(waktu) BETWEEN ? AND ? AND foto_path LIKE 'absen/%'",
            (start_date, end_date)
        ).fetchone()[0]

        jml_koreksi = conn.execute(
            "SELECT COUNT(*) FROM koreksi_absen WHERE tanggal BETWEEN ? AND ?",
            (start_date, end_date)
        ).fetchone()[0]

        jml_darurat = conn.execute(
            "SELECT COUNT(*) FROM absen_darurat WHERE DATE(waktu) BETWEEN ? AND ?",
            (start_date, end_date)
        ).fetchone()[0]

        jml_izin = conn.execute(
            "SELECT COUNT(*) FROM izin WHERE tanggal_mulai >= ? AND tanggal_selesai <= ?",
            (start_date, end_date)
        ).fetchone()[0]

        return JSONResponse({
            "status": "success",
            "data": {
                "absensi": jml_absen,
                "foto_absen": jml_foto,
                "koreksi": jml_koreksi,
                "darurat": jml_darurat,
                "izin": jml_izin
            }
        })
    except Exception as e:
        return JSONResponse({"status": "error", "pesan": str(e)}, 500)
    finally:
        conn.close()


@router.post("/admin/api/cleanup_history")
async def cleanup_history_execute(
    request: Request,
    start_date: str = Form(...),
    end_date: str = Form(...),
    delete_photos: int = Form(1),
    delete_koreksi_darurat: int = Form(0),
    delete_izin: int = Form(0)
):
    user = get_current_user(request)
    if not user or user['role'] not in ['super_admin', 'admin']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"}, 403)

    try:
        s_dt = datetime.strptime(start_date, "%Y-%m-%d").date()
        e_dt = datetime.strptime(end_date, "%Y-%m-%d").date()
        if s_dt > e_dt:
            return JSONResponse({"status": "error", "pesan": "Tanggal mulai tidak boleh lebih besar dari tanggal selesai."})
    except ValueError:
        return JSONResponse({"status": "error", "pesan": "Format tanggal tidak valid."})

    conn = get_db_connection()
    foto_deleted = 0
    try:
        # 1. Kumpulkan path file sebelum record dihapus
        absen_files = []
        if delete_photos == 1:
            rows_foto = conn.execute(
                "SELECT foto_path FROM absensi WHERE DATE(waktu) BETWEEN ? AND ? AND foto_path LIKE 'absen/%'",
                (start_date, end_date)
            ).fetchall()
            absen_files = [r['foto_path'] for r in rows_foto if r['foto_path']]

        koreksi_files = []
        if delete_koreksi_darurat == 1 and delete_photos == 1:
            rows_k = conn.execute(
                "SELECT bukti_path FROM koreksi_absen WHERE tanggal BETWEEN ? AND ? AND bukti_path IS NOT NULL",
                (start_date, end_date)
            ).fetchall()
            koreksi_files = [r['bukti_path'] for r in rows_k if r['bukti_path']]

        izin_files = []
        if delete_izin == 1 and delete_photos == 1:
            rows_i = conn.execute(
                "SELECT bukti_path FROM izin WHERE tanggal_mulai >= ? AND tanggal_selesai <= ? AND bukti_path IS NOT NULL",
                (start_date, end_date)
            ).fetchall()
            izin_files = [r['bukti_path'] for r in rows_i if r['bukti_path']]

        # 2. Hapus record di database
        cur_absen = conn.execute(
            "DELETE FROM absensi WHERE DATE(waktu) BETWEEN ? AND ?",
            (start_date, end_date)
        )
        del_absen = cur_absen.rowcount

        del_koreksi = 0
        del_darurat = 0
        if delete_koreksi_darurat == 1:
            del_koreksi = conn.execute(
                "DELETE FROM koreksi_absen WHERE tanggal BETWEEN ? AND ?",
                (start_date, end_date)
            ).rowcount
            del_darurat = conn.execute(
                "DELETE FROM absen_darurat WHERE DATE(waktu) BETWEEN ? AND ?",
                (start_date, end_date)
            ).rowcount

        del_izin = 0
        if delete_izin == 1:
            del_izin = conn.execute(
                "DELETE FROM izin WHERE tanggal_mulai >= ? AND tanggal_selesai <= ?",
                (start_date, end_date)
            ).rowcount

        conn.commit()

        # 3. Hapus file fisik di disk setelah commit DB berhasil
        for f in absen_files:
            if _safe_delete_upload(f):
                foto_deleted += 1
        for f in koreksi_files:
            if _safe_delete_upload(f, default_subdir="bukti_koreksi"):
                foto_deleted += 1
        for f in izin_files:
            if _safe_delete_upload(f, default_subdir="izin"):
                foto_deleted += 1

        # 4. Rapikan WAL & kecilkan ukuran file absen.db
        try:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
            conn.execute("VACUUM;")
        except Exception as ve:
            print(f"⚠️ [CLEANUP] Skip VACUUM (DB sedang sibuk): {ve}")

        ringkasan = (
            f"Periode {start_date} s/d {end_date}: "
            f"{del_absen} absensi, {del_koreksi} koreksi, {del_darurat} darurat, "
            f"{del_izin} izin, {foto_deleted} file lampiran/foto dihapus."
        )

        log_activity(
            user_id=user['id'],
            username=user['full_name'],
            action="BERSIHKAN_HISTORY_ABSEN",
            module="System",
            details=ringkasan,
            request=request
        )

        return JSONResponse({
            "status": "success",
            "pesan": f"Pembersihan selesai! {ringkasan}"
        })
    except Exception as e:
        conn.rollback()
        return JSONResponse({"status": "error", "pesan": f"Gagal membersihkan data: {str(e)}"}, 500)
    finally:
        conn.close()

@router.get("/admin/api/cuti_bersama")
async def list_cuti_bersama(request: Request):
    user = get_current_user(request)
    if not user or user['role'] not in ['super_admin', 'admin']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"}, 403)

    conn = get_db_connection()
    try:
        rows = conn.execute(
            "SELECT id, tanggal, keterangan FROM cuti_bersama ORDER BY tanggal ASC"
        ).fetchall()
        return JSONResponse({"status": "success", "data": [dict(r) for r in rows]})
    finally:
        conn.close()


@router.post("/admin/api/cuti_bersama/add")
async def add_cuti_bersama(
    request: Request,
    tanggal: str = Form(...),
    keterangan: str = Form(...)
):
    user = get_current_user(request)
    if not user or user['role'] not in ['super_admin', 'admin']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"}, 403)

    clean_ket = keterangan.strip()
    if not clean_ket:
        return JSONResponse({"status": "error", "pesan": "Keterangan cuti bersama wajib diisi!"})

    try:
        datetime.strptime(tanggal, "%Y-%m-%d")
    except ValueError:
        return JSONResponse({"status": "error", "pesan": "Format tanggal tidak valid."})

    conn = get_db_connection()
    try:
        conn.execute(
            "INSERT INTO cuti_bersama (tanggal, keterangan) VALUES (?, ?)",
            (tanggal, clean_ket)
        )
        conn.commit()
        log_activity(
            user_id=user['id'],
            username=user['full_name'],
            action="TAMBAH_CUTI_BERSAMA",
            module="System",
            details=f"Menambahkan cuti bersama: {tanggal} ({clean_ket})",
            request=request
        )
        return JSONResponse({"status": "success", "pesan": "Jadwal cuti bersama berhasil ditambahkan!"})
    except sqlite3.IntegrityError:
        return JSONResponse({"status": "error", "pesan": f"Tanggal {tanggal} sudah terdaftar!"})
    except Exception as e:
        return JSONResponse({"status": "error", "pesan": str(e)}, 500)
    finally:
        conn.close()


@router.post("/admin/api/cuti_bersama/delete")
async def delete_cuti_bersama(request: Request, id: int = Form(...)):
    user = get_current_user(request)
    if not user or user['role'] not in ['super_admin', 'admin']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"}, 403)

    conn = get_db_connection()
    try:
        row = conn.execute("SELECT tanggal, keterangan FROM cuti_bersama WHERE id=?", (id,)).fetchone()
        conn.execute("DELETE FROM cuti_bersama WHERE id=?", (id,))
        conn.commit()
        if row:
            log_activity(
                user_id=user['id'],
                username=user['full_name'],
                action="HAPUS_CUTI_BERSAMA",
                module="System",
                details=f"Menghapus cuti bersama: {row['tanggal']} ({row['keterangan']})",
                request=request
            )
        return JSONResponse({"status": "success", "pesan": "Jadwal cuti bersama dihapus."})
    except Exception as e:
        return JSONResponse({"status": "error", "pesan": str(e)}, 500)
    finally:
        conn.close()

@router.get("/admin/api/cleanup_auto_settings")
async def get_cleanup_auto_settings(request: Request):
    user = get_current_user(request)
    if not user or user['role'] not in ['super_admin', 'admin']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"}, 403)

    conn = get_db_connection()
    try:
        keys = [
            'auto_cleanup_active', 'auto_cleanup_months',
            'auto_cleanup_photos', 'auto_cleanup_koreksi',
            'auto_cleanup_izin', 'last_auto_cleanup_date'
        ]
        rows = conn.execute(
            f"SELECT key, value FROM settings WHERE key IN ({','.join(['?']*len(keys))})",
            keys
        ).fetchall()
        s = {r['key']: r['value'] for r in rows}

        return JSONResponse({
            "status": "success",
            "active": s.get('auto_cleanup_active', '0'),
            "months": int(s.get('auto_cleanup_months', '3')),
            "delete_photos": s.get('auto_cleanup_photos', '1'),
            "delete_koreksi": s.get('auto_cleanup_koreksi', '0'),
            "delete_izin": s.get('auto_cleanup_izin', '0'),
            "last_run": s.get('last_auto_cleanup_date', '-')
        })
    finally:
        conn.close()


@router.post("/admin/api/cleanup_auto_settings")
async def save_cleanup_auto_settings(
    request: Request,
    active: str = Form("0"),
    months: int = Form(3),
    delete_photos: str = Form("1"),
    delete_koreksi: str = Form("0"),
    delete_izin: str = Form("0")
):
    user = get_current_user(request)
    if not user or user['role'] not in ['super_admin', 'admin']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"}, 403)

    if months < 1 or months > 36:
        return JSONResponse({"status": "error", "pesan": "Batas penyimpanan harus antara 1 sampai 36 bulan."})

    clean_active = "1" if active == "1" else "0"
    clean_photos = "1" if delete_photos == "1" else "0"
    clean_koreksi = "1" if delete_koreksi == "1" else "0"
    clean_izin = "1" if delete_izin == "1" else "0"

    conn = get_db_connection()
    try:
        pairs = [
            ('auto_cleanup_active', clean_active),
            ('auto_cleanup_months', str(months)),
            ('auto_cleanup_photos', clean_photos),
            ('auto_cleanup_koreksi', clean_koreksi),
            ('auto_cleanup_izin', clean_izin),
        ]
        conn.executemany("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", pairs)
        conn.commit()

        status_txt = f"AKTIF (sisakan {months} bulan terakhir)" if clean_active == "1" else "NONAKTIF"
        log_activity(
            user_id=user['id'],
            username=user['full_name'],
            action="SETTING_AUTO_CLEANUP",
            module="System",
            details=f"Pengaturan pembersihan otomatis: {status_txt}",
            request=request
        )
        return JSONResponse({"status": "success", "pesan": f"Pengaturan otomatis disimpan ({status_txt})."})
    except Exception as e:
        return JSONResponse({"status": "error", "pesan": str(e)}, 500)
    finally:
        conn.close()