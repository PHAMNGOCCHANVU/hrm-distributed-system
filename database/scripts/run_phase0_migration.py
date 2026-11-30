import os
import psycopg2

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

SITES = [
    {"name": "site_hn", "port": 5431, "dbname": "qlns_hn", "user": "postgres", "password": "PasswordHN_123", "branch": "HN"},
    {"name": "site_dn", "port": 5434, "dbname": "qlns_dn", "user": "postgres", "password": "PasswordDN_123", "branch": "DN"},
    {"name": "site_hcm", "port": 5433, "dbname": "qlns_hcm", "user": "postgres", "password": "PasswordHCM_123", "branch": "HCM"},
]

def run_phase0_migration():
    print("=== BẮT ĐẦU NÂNG CẤP SCHEMA (08_phase0_baseline_fixes.sql) ===")
    fixes_path = os.path.join(BASE_DIR, "08_phase0_baseline_fixes.sql")
    with open(fixes_path, "r", encoding="utf-8") as f:
        fixes_sql = f.read()

    for site in SITES:
        print(f"[*] Chạy fixes trên {site['name']} (Port {site['port']})...")
        conn = psycopg2.connect(
            host="localhost",
            port=site["port"],
            dbname=site["dbname"],
            user=site["user"],
            password=site["password"]
        )
        conn.autocommit = True
        cur = conn.cursor()
        cur.execute(fixes_sql)
        # Điền MaCN cho log cũ nếu thiếu
        cur.execute("UPDATE LichSuHoatDong SET MaCN = %s WHERE MaCN IS NULL;", (site["branch"],))
        cur.close()
        conn.close()
        print(f"[+] Thành công trên {site['name']}!")

    print("\n=== CẬP NHẬT FDW VÀ GLOBAL VIEWS TRÊN COORDINATOR (07_update_fdw_global_views.sql) ===")
    fdw_path = os.path.join(BASE_DIR, "07_update_fdw_global_views.sql")
    with open(fdw_path, "r", encoding="utf-8") as f:
        fdw_sql = f.read()

    conn_hn = psycopg2.connect(host="localhost", port=5431, dbname="qlns_hn", user="postgres", password="PasswordHN_123")
    conn_hn.autocommit = True
    cur_hn = conn_hn.cursor()
    cur_hn.execute(fdw_sql)
    cur_hn.close()
    conn_hn.close()
    print("[+] Hoàn tất nâng cấp Schema và FDW Views!")

if __name__ == "__main__":
    run_phase0_migration()
