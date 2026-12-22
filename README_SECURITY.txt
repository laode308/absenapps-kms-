===================================================================
📄 DOKUMENTASI STANDAR KEAMANAN VPS (SERVER HARDENING)
===================================================================
Tanggal Penerapan : [Isi Tanggal Hari Ini]
Server            : AbsenApps (Production)
Diterapkan Oleh   : [Nama Anda]
Metode            : Auto Script (security.sh) & Manual Config
===================================================================

Berikut adalah 6 lapisan keamanan yang telah diterapkan pada server ini
untuk meminimalisir risiko peretasan, serangan bot, dan pencurian data.

1. MANAJEMEN AKSES USER (User Privilege Management)
   ----------------------------------------------------------------
   - Tindakan: Membuat user admin baru (sudoer) dan tidak lagi menggunakan
     user 'root' untuk operasional harian.
   - Tujuan: Membatasi "Blast Radius". Jika akun user terkena virus atau
     kompromi, hacker tidak langsung mendapatkan akses penuh ke inti sistem.
   - Status: ✅ AKTIF via Script.

2. PENGAMANAN PINTU MASUK (SSH Hardening)
   ----------------------------------------------------------------
   - Tindakan: 
     a. Mengubah Default Port SSH dari 22 menjadi 2200 (Custom Port).
     b. Mematikan akses login langsung untuk user 'root' (PermitRootLogin no).
   - Tujuan: 
     a. Menghindari 99% serangan bot otomatis yang menargetkan port 22.
     b. Mencegah serangan Brute Force langsung ke akun root.
   - Cara Akses Baru: ssh -p 2200 username@ip_address
   - Status: ✅ AKTIF via Script.

3. FIREWALL JARINGAN (UFW - Uncomplicated Firewall)
   ----------------------------------------------------------------
   - Tindakan: Menutup seluruh port (pintu) server kecuali yang diizinkan.
   - Whitelist Port:
     a. Port 2200 (Akses SSH Admin)
     b. Port 80 (HTTP Web Server)
     c. Port 443 (HTTPS SSL)
   - Tujuan: Mencegah akses tidak sah ke layanan sistem yang seharusnya
     tersembunyi (seperti database internal).
   - Status: ✅ AKTIF via Script.

4. PROTEKSI SERANGAN BERULANG (Fail2Ban Intrusion Prevention)
   ----------------------------------------------------------------
   - Tindakan: Memasang sistem monitoring log otomatis.
   - Logika: Jika ada IP Address yang gagal login SSH sebanyak 3-5 kali
     berturut-turut, IP tersebut akan diblokir permanen/sementara.
   - Tujuan: Menghentikan serangan Brute Force (menebak password) secara real-time.
   - Status: ✅ AKTIF via Script.

5. PEMBARUAN KEAMANAN OTOMATIS (Unattended Upgrades)
   ----------------------------------------------------------------
   - Tindakan: Mengkonfigurasi server untuk mengunduh dan menginstal
     "Security Patch" Linux secara otomatis.
   - Tujuan: Menutup celah keamanan (vulnerability) baru sesegera mungkin
     tanpa menunggu tindakan manual admin.
   - Status: ✅ AKTIF via Script.

6. PROTEKSI ASET WEB & DATABASE (Nginx Hardening)
   ----------------------------------------------------------------
   - Tindakan: Memblokir akses browser ke file sensitif.
   - File Terblokir:
     a. Database SQLite (.db, .sqlite3)
     b. Konfigurasi Environment (.env)
     c. File Git (.git)
   - Tujuan: Mencegah hacker mengunduh seluruh database karyawan atau
     melihat password sistem hanya dengan mengetik URL di browser.
   - Konfigurasi: Diatur manual pada /etc/nginx/sites-available/
   - Status: ✅ AKTIF (Manual Configuration).


server { ... }
location ~ /\.(env|git|svn) { deny all; return 404; }
location ~ \.(db|sqlite|sqlite3)$ { deny all; return 404; }

===================================================================
CATATAN PENTING UNTUK ADMIN:
1. Jangan pernah mematikan service UFW (Firewall).
2. Jika lupa password user, akses Console via Panel VPS Provider.
3. Selalu gunakan Port 2200 saat melakukan SSH / SFTP.
===================================================================