import sqlite3
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, 'absen.db')

def get_db_connection():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=30000;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    return conn

DEFAULT_CUTI_BERSAMA_2026 = [
    ("2026-02-16", "Tahun Baru Imlek 2577 Kongzili"),
    ("2026-03-18", "Hari Suci Nyepi (Tahun Baru Saka 1948)"),
    ("2026-03-20", "Idul Fitri 1447 Hijriah"),
    ("2026-03-23", "Idul Fitri 1447 Hijriah"),
    ("2026-03-24", "Idul Fitri 1447 Hijriah"),
    ("2026-05-15", "Kenaikan Yesus Kristus"),
    ("2026-05-28", "Idul Adha 1447 Hijriah"),
    ("2026-12-24", "Kelahiran Yesus Kristus"),
]


def get_cuti_bersama_map(conn, year: int = None) -> dict:
    """Ambil dict { 'YYYY-MM-DD': 'Keterangan' } dari tabel cuti_bersama."""
    try:
        if year:
            rows = conn.execute(
                "SELECT tanggal, keterangan FROM cuti_bersama WHERE tanggal LIKE ? ORDER BY tanggal ASC",
                (f"{year}-%",)
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT tanggal, keterangan FROM cuti_bersama ORDER BY tanggal ASC"
            ).fetchall()
        return {r['tanggal']: r['keterangan'] for r in rows}
    except Exception:
        return {}

# --- FUNGSI INISIALISASI DATABASE ---
def init_db():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.execute("PRAGMA journal_mode=WAL;")
    c = conn.cursor()

    # 1. Tabel Users
    c.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            full_name TEXT NOT NULL,
            role TEXT NOT NULL,
            employee_id TEXT,
            department TEXT,
            position TEXT,
            status_karyawan TEXT,
            tanggal_lahir TEXT,
            gaji_pokok INTEGER DEFAULT 0,
            supervisor_id INTEGER,
            leave_balance INTEGER DEFAULT 12,
            correction_quota INTEGER DEFAULT 3,
            bpjs_kesehatan TEXT,
            bpjs_ketenagakerjaan TEXT,
            work_days TEXT DEFAULT 'Senin - Jumat',
            shift_start TEXT DEFAULT '08:00',
            shift_end TEXT DEFAULT '17:00',
            schedule_id INTEGER DEFAULT NULL,
            is_active INTEGER DEFAULT 1,
            company_code TEXT DEFAULT 'INTERNAL',
            profile_pic TEXT,
            resign_date TEXT,
            join_date TEXT DEFAULT '2020-01-01',
            branch_id INTEGER DEFAULT 1
        )
    ''')

    # 2. Tabel Absensi
    c.execute('''
        CREATE TABLE IF NOT EXISTS absensi (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            waktu TEXT,
            tipe TEXT,
            status_kehadiran TEXT,
            latitude REAL,
            longitude REAL,
            foto_path TEXT,
            FOREIGN KEY(user_id) REFERENCES users(id)
        )
    ''')

    # 3. Tabel Izin / Cuti
    c.execute('''
        CREATE TABLE IF NOT EXISTS izin (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            tipe TEXT,
            tanggal_mulai TEXT,
            tanggal_selesai TEXT,
            keterangan TEXT,
            status TEXT DEFAULT 'Pending',
            bukti_path TEXT,
            created_at TEXT,
            jam_estimasi TEXT DEFAULT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id)
        )
    ''')

    # 4. Tabel Koreksi Absen
    c.execute('''
        CREATE TABLE IF NOT EXISTS koreksi_absen (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            tanggal TEXT,
            jam_masuk_baru TEXT,
            jam_pulang_baru TEXT,
            alasan TEXT,
            bukti_path TEXT,
            status TEXT DEFAULT 'Pending',
            created_at TEXT,
            FOREIGN KEY(user_id) REFERENCES users(id)
        )
    ''')

    # 5. Tabel Cabang (Branches)
    c.execute('''
        CREATE TABLE IF NOT EXISTS branches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL,
            latitude REAL,
            longitude REAL,
            radius REAL
        )
    ''')

    # 6. Tabel Departemen
    c.execute('''
        CREATE TABLE IF NOT EXISTS departments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE
        )
    ''')

    # 7. Tabel Settings
    c.execute('''
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT
        )
    ''')

    # 8. Tabel Tipe Izin (Dynamic Leave Types)
    c.execute('''
        CREATE TABLE IF NOT EXISTS leave_types (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL,
            requires_file INTEGER DEFAULT 0,
            deducts_quota INTEGER DEFAULT 0,
            deducts_salary INTEGER DEFAULT 0,
            color TEXT DEFAULT 'blue'
        )
    ''')

    # 9. Tabel Absen Darurat
    c.execute('''
        CREATE TABLE IF NOT EXISTS absen_darurat (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            waktu TEXT,
            tipe TEXT,
            alasan TEXT,
            latitude REAL,
            longitude REAL,
            status TEXT DEFAULT 'Pending',
            created_at TEXT,
            FOREIGN KEY(user_id) REFERENCES users(id)
        )
    ''')

    # 10. Tabel Papan Pengumuman
    c.execute('''
        CREATE TABLE IF NOT EXISTS pengumuman (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            judul TEXT NOT NULL,
            konten TEXT NOT NULL,
            created_at TEXT NOT NULL,
            expired_at TEXT
        )
    ''')

    # 11. Tabel Audit Logs
    c.execute('''
        CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            username TEXT,
            action VARCHAR(100),
            module VARCHAR(50),
            details TEXT,
            ip_address VARCHAR(50),
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # 12. Tabel Master Template Jadwal Kerja
    c.execute('''
        CREATE TABLE IF NOT EXISTS work_schedules (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL,
            schedule_type TEXT DEFAULT 'fixed',
            monthly_work_days INTEGER DEFAULT 22,
            daily_config TEXT NOT NULL,
            created_at TEXT
        )
    ''')

    # --- SEEDING DATA ---
    try:
        admin_exist = c.execute("SELECT id FROM users WHERE role IN ('admin', 'super_admin') LIMIT 1").fetchone()
        if not admin_exist:
            print("⚙️ Membuat User Super Admin Default...")
            from security import get_password_hash
            env_user = os.getenv("DEFAULT_ADMIN_USER", "admin")
            env_pass = os.getenv("DEFAULT_ADMIN_PASS", "admin123")
            default_pw_hash = get_password_hash(env_pass)
            c.execute('''
                INSERT INTO users (
                    username, password, full_name, role, employee_id,
                    department, position, status_karyawan, work_days, join_date
                ) VALUES (
                    ?, ?, 'Super Administrator', 'super_admin', 'ADM001',
                    'IT', 'Head of IT', 'Permanen', 'Senin - Jumat', '2020-01-01'
                )
            ''', (env_user, default_pw_hash))
            conn.commit()
    except Exception as e:
        print(f"Error seeding admin: {e}")

    try:
        cek_tipe = c.execute("SELECT count(*) FROM leave_types").fetchone()[0]
        if cek_tipe == 0:
            print("⚙️ Membuat Tipe Izin Default...")
            default_types = [
                ('Cuti Tahunan', 0, 1, 0, 'blue'),
                ('Sakit', 1, 0, 0, 'rose'),
                ('Izin (Potong Gaji)', 0, 0, 1, 'amber'),
                ('Perjalanan Dinas', 1, 0, 0, 'purple')
            ]
            c.executemany('''
                INSERT INTO leave_types (name, requires_file, deducts_quota, deducts_salary, color)
                VALUES (?, ?, ?, ?, ?)
            ''', default_types)
            conn.commit()
    except Exception as e:
        print(f"Error seeding leave types: {e}")

    conn.commit()
    conn.close()

# --- FUNGSI MIGRASI ---
def run_db_migration():
    print("Memeriksa struktur database...")
    conn = get_db_connection()
    c = conn.cursor()

    # 1. Migrasi jam_estimasi di tabel izin
    try:
        c.execute("SELECT jam_estimasi FROM izin LIMIT 1")
    except Exception:
        print("Migrasi: Menambahkan kolom jam_estimasi ke tabel izin...")
        c.execute("ALTER TABLE izin ADD COLUMN jam_estimasi TEXT DEFAULT NULL")

    # 2. Migrasi leave_types
    try:
        c.execute("SELECT id FROM leave_types LIMIT 1")
    except Exception:
        print("Migrasi: Membuat tabel leave_types...")
        c.execute('''
            CREATE TABLE IF NOT EXISTS leave_types (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL,
                requires_file INTEGER DEFAULT 0,
                deducts_quota INTEGER DEFAULT 0,
                deducts_salary INTEGER DEFAULT 0,
                color TEXT DEFAULT 'blue'
            )
        ''')
        default_types = [
            ('Cuti Tahunan', 0, 1, 0, 'blue'),
            ('Sakit', 1, 0, 0, 'rose'),
            ('Izin (Potong Gaji)', 0, 0, 1, 'amber'),
            ('Perjalanan Dinas', 1, 0, 0, 'purple')
        ]
        for dt in default_types:
            try:
                c.execute('INSERT INTO leave_types (name, requires_file, deducts_quota, deducts_salary, color) VALUES (?, ?, ?, ?, ?)', dt)
            except Exception:
                pass

    try:
        c.execute("SELECT correction_quota FROM users LIMIT 1")
    except Exception:
        print("Migrasi: Menambahkan kolom correction_quota ke tabel users...")
        c.execute("ALTER TABLE users ADD COLUMN correction_quota INTEGER DEFAULT 3")

    try:
        c.execute("SELECT bpjs_kesehatan FROM users LIMIT 1")
    except Exception:
        print("Migrasi: Menambahkan kolom BPJS ke tabel users...")
        c.execute("ALTER TABLE users ADD COLUMN bpjs_kesehatan TEXT")
        c.execute("ALTER TABLE users ADD COLUMN bpjs_ketenagakerjaan TEXT")

    try:
        c.execute("ALTER TABLE users ADD COLUMN email TEXT")
        print("✅ Migrasi: Kolom 'email' berhasil ditambahkan ke tabel users.")
    except sqlite3.OperationalError:
        pass

    try:
        c.execute("SELECT shift_start_sabtu FROM users LIMIT 1")
    except Exception:
        print("Migrasi: Menambahkan kolom shift khusus Sabtu...")
        c.execute("ALTER TABLE users ADD COLUMN shift_start_sabtu TEXT")
        c.execute("ALTER TABLE users ADD COLUMN shift_end_sabtu TEXT")

    try:
        c.execute("SELECT use_radius FROM users LIMIT 1")
    except Exception:
        print("Migrasi: Menambahkan kolom use_radius ke tabel users...")
        c.execute("ALTER TABLE users ADD COLUMN use_radius INTEGER DEFAULT 1")

    try:
        c.execute("SELECT akses_modul FROM users LIMIT 1")
    except Exception:
        print("Migrasi: Menambahkan kolom akses_modul dan akses_scope ke tabel users...")
        c.execute("ALTER TABLE users ADD COLUMN akses_modul TEXT DEFAULT ''")
        c.execute("ALTER TABLE users ADD COLUMN akses_scope TEXT DEFAULT 'departemen'")

    try:
        c.execute("SELECT akses_custom_dept FROM users LIMIT 1")
    except Exception:
        print("Migrasi: Menambahkan kolom akses_custom_dept ke tabel users...")
        c.execute("ALTER TABLE users ADD COLUMN akses_custom_dept TEXT DEFAULT ''")

    try:
        c.execute("SELECT nik_perusahaan FROM users LIMIT 1")
    except Exception:
        print("Migrasi: Menambahkan kolom nik_perusahaan ke tabel users...")
        c.execute("ALTER TABLE users ADD COLUMN nik_perusahaan TEXT")

    try:
        c.execute("ALTER TABLE pengumuman ADD COLUMN expired_at TEXT")
        print("✅ Migrasi: Kolom 'expired_at' berhasil ditambahkan ke tabel pengumuman.")
    except sqlite3.OperationalError:
        pass

    # Multi-branch migration
    cek_cabang = c.execute("SELECT COUNT(*) as jml FROM branches").fetchone()
    if cek_cabang['jml'] == 0:
        print("Migrasi: Tabel branches kosong. Menarik data Kantor Pusat...")
        try:
            lat_row = c.execute("SELECT value FROM settings WHERE key='office_lat'").fetchone()
            long_row = c.execute("SELECT value FROM settings WHERE key='office_long'").fetchone()
            rad_row = c.execute("SELECT value FROM settings WHERE key='office_radius'").fetchone()

            lat_val = float(lat_row['value']) if lat_row and lat_row['value'] else 0.0
            long_val = float(long_row['value']) if long_row and long_row['value'] else 0.0
            rad_val = float(rad_row['value']) if rad_row and rad_row['value'] else 50.0

            c.execute('''
                INSERT INTO branches (id, name, latitude, longitude, radius)
                VALUES (1, ?, ?, ?, ?)
            ''', ('Kantor Pusat', lat_val, long_val, rad_val))
            print("✅ Migrasi: Berhasil memindahkan kordinat lama ke 'Kantor Pusat'.")
        except Exception as e:
            print(f"⚠️ Warning saat migrasi cabang pertama: {e}")

    try:
        c.execute("SELECT branch_id FROM users LIMIT 1")
    except Exception:
        print("Migrasi: Menambahkan kolom branch_id ke tabel users...")
        c.execute("ALTER TABLE users ADD COLUMN branch_id INTEGER DEFAULT 1")

    # Tabel Absen Darurat
    c.execute('''
        CREATE TABLE IF NOT EXISTS absen_darurat (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            waktu TEXT,
            tipe TEXT,
            alasan TEXT,
            latitude REAL,
            longitude REAL,
            status TEXT DEFAULT 'Pending',
            created_at TEXT,
            FOREIGN KEY(user_id) REFERENCES users(id)
        )
    ''')

    # Tabel Papan Pengumuman
    c.execute('''
        CREATE TABLE IF NOT EXISTS pengumuman (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            judul TEXT NOT NULL,
            konten TEXT NOT NULL,
            created_at TEXT NOT NULL,
            expired_at TEXT
        )
    ''')

    # Tabel Master Template Jadwal Kerja
    c.execute('''
        CREATE TABLE IF NOT EXISTS work_schedules (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL,
            schedule_type TEXT DEFAULT 'fixed',
            monthly_work_days INTEGER DEFAULT 22,
            daily_config TEXT NOT NULL,
            created_at TEXT
        )
    ''')

    try:
        c.execute("SELECT schedule_id FROM users LIMIT 1")
    except Exception:
        print("Migrasi: Menambahkan kolom schedule_id ke tabel users...")
        c.execute("ALTER TABLE users ADD COLUMN schedule_id INTEGER DEFAULT NULL")

    # Tabel Cuti Bersama
    c.execute('''
        CREATE TABLE IF NOT EXISTS cuti_bersama (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tanggal TEXT UNIQUE NOT NULL,
            keterangan TEXT NOT NULL
        )
    ''')
    cek_cb = c.execute("SELECT COUNT(*) FROM cuti_bersama").fetchone()[0]
    if cek_cb == 0:
        c.executemany(
            "INSERT OR IGNORE INTO cuti_bersama (tanggal, keterangan) VALUES (?, ?)",
            DEFAULT_CUTI_BERSAMA_2026
        )

    conn.commit()
    conn.close()
    print("Database siap!")