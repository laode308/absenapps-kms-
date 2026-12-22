import sqlite3
from security import get_password_hash
from database import get_db_connection, init_db  # <--- UPDATE IMPORT

def create_super_admin():
    print("--- SETUP DATABASE & ADMIN ---")
    
    # 1. INISIALISASI TABEL DULU (PENTING!)
    print("⚙️  Memeriksa/Membuat Struktur Tabel...")
    try:
        init_db()
        print("✅ Tabel berhasil dibuat.")
    except Exception as e:
        print(f"⚠️ Warning saat init_db (bisa diabaikan jika tabel sudah ada): {e}")

    print("\n--- INPUT DATA ADMIN ---")
    username = input("Masukkan Username Baru: ").strip().lower()
    password = input("Masukkan Password Baru: ").strip()
    
    if not username or not password:
        print("❌ Username/Password tidak boleh kosong!")
        return

    hashed_pw = get_password_hash(password)
    conn = get_db_connection()
    
    try:
        # Hapus user lama jika ada (biar bersih)
        conn.execute("DELETE FROM users WHERE username = ?", (username,))
        
        # Insert User Baru
        conn.execute("""
            INSERT INTO users (
                username, password, full_name, role, 
                employee_id, department, position, 
                status_karyawan, join_date, is_active, 
                leave_balance, company_code, work_days
            ) VALUES (
                ?, ?, 'Super Admin Internal', 'super_admin',
                'ADM-MANUAL', 'IT', 'System Owner', 
                'Tetap', '2024-01-01', 1, 
                12, 'INTERNAL', 'Senin - Jumat'
            )
        """, (username, hashed_pw))
        
        conn.commit()
        print(f"\n🎉 SUKSES BESAR! User '{username}' berhasil dibuat.")
        print("👉 Silakan login sekarang di browser.")
        
    except Exception as e:
        print(f"❌ ERROR INSERT: {e}")
    finally:
        conn.close()

if __name__ == "__main__":
    create_super_admin()