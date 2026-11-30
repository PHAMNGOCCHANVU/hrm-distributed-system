import pytest
import uuid
import json
import psycopg2
from tests.test_rbac_masking import get_auth_token

def test_case_insensitive_role_detection_and_scope(client):
    """
    1. Kiểm tra nhận diện vai trò case-insensitive và phân tách scope (BRANCH vs GLOBAL):
    - tp_hr_dn: 'Phòng Nhân sự Chi nhánh Đà Nẵng' (LoaiDonVi = 'CHI_NHANH') -> role HR_SPECIALIST, scope == 'BRANCH'
    - tp_fin_dn: 'Phòng Tài vụ Chi nhánh Đà Nẵng' (LoaiDonVi = 'CHI_NHANH') -> role FINANCE_SPECIALIST, scope == 'BRANCH'
    - nv_hr_hcm: 'Phòng Nhân sự Chi nhánh TP.HCM' -> role HR_SPECIALIST, scope == 'BRANCH'
    - nv_fin_hcm: 'Phòng Tài vụ Chi nhánh TP.HCM' -> role FINANCE_SPECIALIST, scope == 'BRANCH'
    - finance_user: 'Phòng Tài Vụ' (LoaiDonVi = 'TAP_DOAN') -> scope == 'GLOBAL'
    """
    # Test tp_hr_dn
    token_hr_dn = get_auth_token(client, "tp_hr_dn")
    res_hr_dn = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token_hr_dn}"})
    assert res_hr_dn.status_code == 200
    user_hr_dn = res_hr_dn.json()["data"]
    assert "HR_SPECIALIST" in user_hr_dn.get("system_roles", [])
    assert user_hr_dn.get("scope") == "BRANCH"
    assert user_hr_dn.get("branch") == "DN"

    # Test tp_fin_dn
    token_fin_dn = get_auth_token(client, "tp_fin_dn")
    res_fin_dn = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token_fin_dn}"})
    assert res_fin_dn.status_code == 200
    user_fin_dn = res_fin_dn.json()["data"]
    assert "FINANCE_SPECIALIST" in user_fin_dn.get("system_roles", [])
    assert user_fin_dn.get("scope") == "BRANCH"
    assert user_fin_dn.get("branch") == "DN"

    # Test nv_hr_hcm
    token_hr_hcm = get_auth_token(client, "nv_hr_hcm")
    res_hr_hcm = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token_hr_hcm}"})
    assert res_hr_hcm.status_code == 200
    user_hr_hcm = res_hr_hcm.json()["data"]
    assert "HR_SPECIALIST" in user_hr_hcm.get("system_roles", [])
    assert user_hr_hcm.get("scope") == "BRANCH"
    assert user_hr_hcm.get("branch") == "HCM"

    # Test nv_fin_hcm
    token_fin_hcm = get_auth_token(client, "nv_fin_hcm")
    res_fin_hcm = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token_fin_hcm}"})
    assert res_fin_hcm.status_code == 200
    user_fin_hcm = res_fin_hcm.json()["data"]
    assert "FINANCE_SPECIALIST" in user_fin_hcm.get("system_roles", [])
    assert user_fin_hcm.get("scope") == "BRANCH"
    assert user_fin_hcm.get("branch") == "HCM"

    # Test finance_user (HQ Finance retains GLOBAL scope)
    token_fin_global = get_auth_token(client, "finance_user")
    res_fin_global = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token_fin_global}"})
    assert res_fin_global.status_code == 200
    user_fin_global = res_fin_global.json()["data"]
    assert user_fin_global.get("scope") == "GLOBAL"

def test_branch_finance_isolation_and_pii_masking(client):
    """
    tp_fin_dn gọi GET /api/payroll:
    - Chỉ thấy các bản ghi thuộc chi nhánh DN (không thấy HN, HCM).
    - Nhân viên ngoài phòng Tài vụ (PB_DN_FIN) bị PII masking.
    Trong khi finance_user (GLOBAL) thấy bản ghi toàn quốc.
    """
    token_fin_dn = get_auth_token(client, "tp_fin_dn")
    res = client.get("/api/payroll", headers={"Authorization": f"Bearer {token_fin_dn}"})
    assert res.status_code == 200
    items = res.json()["data"]
    assert len(items) > 0
    for item in items:
        assert item.get("chi_nhanh") == "DN", f"Tài vụ chi nhánh DN lại thấy bản ghi chi nhánh khác: {item.get('chi_nhanh')}"
        if item.get("ten_phong_ban") != "Phòng Tài vụ Chi nhánh Đà Nẵng" and item.get("ma_pb") != "PB_DN_FIN":
            assert item.get("is_pii_masked") is True or "***" in (item.get("ho_ten") or "")

    # Global finance user sees nationwide
    token_fin_global = get_auth_token(client, "finance_user")
    res_global = client.get("/api/payroll", headers={"Authorization": f"Bearer {token_fin_global}"})
    assert res_global.status_code == 200
    global_items = res_global.json()["data"]
    branches = set(i.get("chi_nhanh") for i in global_items)
    assert len(branches) >= 2, f"Tài vụ Tập đoàn phải thấy nhiều chi nhánh, thực tế chỉ thấy: {branches}"

def test_latest_salary_period_without_hardcode(client):
    """
    2. Kiểm tra không còn hardcode kỳ lương 3/2026:
    - GET /api/employees/{ma_nv} lấy lương kỳ mới nhất (không bị None nếu có lương tháng 11/2026).
    - GET /api/payroll/my-slip không truyền tham số month/year trả về kỳ lương mới nhất.
    - GET /api/reports/headcount mặc định sử dụng v_LuongMoiNhat và hỗ trợ lọc ?month=11&year=2026.
    """
    # 1. Test get employee detail with latest salary
    token_ceo = get_auth_token(client, "giap_ceo")
    res_emp = client.get("/api/employees/NV_HN_KD_01", headers={"Authorization": f"Bearer {token_ceo}"})
    assert res_emp.status_code == 200
    emp_data = res_emp.json()["data"]
    assert emp_data.get("luong_thuc_linh") is not None
    assert emp_data.get("luong_thuc_linh") == 30500000.0

    # 2. Test my-slip without month/year query
    token_emp = get_auth_token(client, "nv_kd_hn")
    res_slip = client.get("/api/payroll/my-slip", headers={"Authorization": f"Bearer {token_emp}"})
    assert res_slip.status_code == 200
    slip_data = res_slip.json()["data"]
    assert "thang" in slip_data
    assert "nam" in slip_data
    assert slip_data.get("luong_thuc_linh") is not None

    # 3. Test reports/headcount with and without month/year
    res_rep_default = client.get("/api/reports/headcount", headers={"Authorization": f"Bearer {token_ceo}"})
    assert res_rep_default.status_code == 200
    rep_default = res_rep_default.json()["data"]
    assert rep_default.get("total_employees") > 0

    res_rep_nov = client.get("/api/reports/headcount?month=11&year=2026", headers={"Authorization": f"Bearer {token_ceo}"})
    assert res_rep_nov.status_code == 200
    rep_nov = res_rep_nov.json()["data"]
    assert rep_nov.get("total_employees") > 0

def test_cross_shard_transfer_saga_and_rbac(client, db_conn_hn, db_conn_dn):
    """
    3. Kiểm tra Cross-Shard Transfer (DIEU_CHUYEN_CHI_NHANH) & Maker/Checker RBAC:
    - Chặn EMPLOYEE và SYSTEM_OPERATOR gọi POST /api/appointments (403).
    - Tạo nhân viên tạm ở HN.
    - HR Specialist tạo đề xuất chuyển nhân viên từ HN sang DN.
    - Giám đốc chi nhánh DN duyệt -> 403 Forbidden (chỉ CEO duyệt chuyển liên chi nhánh).
    - CEO duyệt -> 200 OK.
    - Kiểm tra CSDL: Shard HN có TrangThai = 'DaChuyenChiNhanh', IsActive = FALSE.
      Shard DN có TrangThai = 'DangLamViec', IsActive = TRUE.
    - Duyệt lần 2 -> 400 Bad Request (ALREADY_PROCESSED).
    """
    token_emp = get_auth_token(client, "cuong_dn")
    token_ops = get_auth_token(client, "nv_ops_hn")
    token_ceo = get_auth_token(client, "giap_ceo")
    token_hr = get_auth_token(client, "tp_hr_hn")
    token_dir_dn = get_auth_token(client, "tuan_gd_dn")

    # 1. Chặn Maker không đủ quyền (EMPLOYEE, SYSTEM_OPERATOR) -> 403
    res_emp_create = client.post("/api/appointments", json={
        "ma_nv": "NV_HN_02",
        "loai_quyet_dinh": "DIEU_CHUYEN_CHI_NHANH",
        "chuc_vu_moi": "NV",
        "ma_pb_moi": "PB_DN_01",
        "ma_cn_moi": "DN",
        "ly_do": "Test employee create"
    }, headers={"Authorization": f"Bearer {token_emp}"})
    assert res_emp_create.status_code == 403, f"EMPLOYEE tạo bổ nhiệm phải bị 403, got {res_emp_create.status_code}"

    res_ops_create = client.post("/api/appointments", json={
        "ma_nv": "NV_HN_02",
        "loai_quyet_dinh": "DIEU_CHUYEN_CHI_NHANH",
        "chuc_vu_moi": "NV",
        "ma_pb_moi": "PB_DN_01",
        "ma_cn_moi": "DN",
        "ly_do": "Test ops create"
    }, headers={"Authorization": f"Bearer {token_ops}"})
    assert res_ops_create.status_code == 403, f"SYSTEM_OPERATOR tạo bổ nhiệm phải bị 403, got {res_ops_create.status_code}"

    # 2. Tạo một nhân viên test tạm tại HN để làm đối tượng điều chuyển
    uid = uuid.uuid4().hex[:6]
    test_manv = f"NV_XFER_{uid}"
    test_user = f"user_xfer_{uid}"
    try:
        with db_conn_hn.cursor() as cur:
            cur.execute("""
                INSERT INTO NhanVien (MaNV, HoTen, Phai, NgaySinh, SoDienThoai, Email, MaSoThue, MaPB, MaCV, MaVaiTro, MaCN, TrangThai)
                VALUES (%s, 'Nhân Viên Điều Chuyển Test', 'Nam', '1995-05-05', '0912999888', %s, 'MST_XFER', 'PB_HN_KD', 'NV', 1, 'HN', 'DangLamViec');
            """, (test_manv, f"xfer_{uid}@x.corp"))
            import hashlib
            cur.execute("""
                INSERT INTO NguoiDungDangNhap (TenDangNhap, MatKhauHash, MaNV, IsActive)
                VALUES (%s, %s, %s, TRUE);
            """, (test_user, hashlib.sha256(b"123456").hexdigest(), test_manv))
            cur.execute("""
                INSERT INTO HoSoMoRong (MaNV, DuLieuJSON)
                VALUES (%s, '{"skills": [], "avatar_key": "avatars/default.png"}');
            """, (test_manv,))

        # 3. HR tạo đề xuất điều chuyển từ HN sang DN
        res_prop = client.post("/api/appointments", json={
            "ma_nv": test_manv,
            "loai_quyet_dinh": "DIEU_CHUYEN_CHI_NHANH",
            "chuc_vu_moi": "NV",
            "ma_pb_moi": "PB_DN_01",
            "ma_cn_moi": "DN",
            "ly_do": "Điều chuyển chi nhánh phục vụ dự án",
            "ngay_hieu_luc": "2026-12-01"
        }, headers={"Authorization": f"Bearer {token_hr}"})
        assert res_prop.status_code in [200, 201], f"HR tạo đề xuất thất bại: {res_prop.text}"
        decision_id = res_prop.json()["data"]["ma_quyet_dinh"]

        # 4. Giám đốc CN Đà Nẵng cố duyệt điều chuyển liên chi nhánh -> 403 Forbidden
        res_dir_approve = client.put(f"/api/appointments/{decision_id}/approve", json={
            "decision": "APPROVED",
            "comment": "Giám đốc ĐN duyệt trái thẩm quyền"
        }, headers={"Authorization": f"Bearer {token_dir_dn}"})
        assert res_dir_approve.status_code == 403, f"GĐ CN không được duyệt điều chuyển liên chi nhánh, got {res_dir_approve.status_code}"

        # 5. CEO duyệt điều chuyển liên chi nhánh -> 200 OK
        res_ceo_approve = client.put(f"/api/appointments/{decision_id}/approve", json={
            "decision": "APPROVED",
            "comment": "CEO đồng ý điều chuyển nhân sự"
        }, headers={"Authorization": f"Bearer {token_ceo}"})
        assert res_ceo_approve.status_code == 200, f"CEO duyệt điều chuyển thất bại: {res_ceo_approve.text}"

        # 6. Kiểm tra trực tiếp CSDL:
        # Shard HN: TrangThai = 'DaChuyenChiNhanh', IsActive = FALSE
        with db_conn_hn.cursor() as cur:
            cur.execute("SELECT TrangThai FROM NhanVien WHERE MaNV = %s;", (test_manv,))
            hn_st = cur.fetchone()
            assert hn_st and hn_st[0] == "DaChuyenChiNhanh"

            cur.execute("SELECT IsActive FROM NguoiDungDangNhap WHERE TenDangNhap = %s;", (test_user,))
            hn_act = cur.fetchone()
            assert hn_act and hn_act[0] is False

        # Shard DN: TrangThai = 'DangLamViec', IsActive = TRUE
        with db_conn_dn.cursor() as cur:
            cur.execute("SELECT TrangThai, MaCN, MaPB FROM NhanVien WHERE MaNV = %s;", (test_manv,))
            dn_st = cur.fetchone()
            assert dn_st is not None, "Bản ghi chưa được chuyển sang Shard DN"
            assert dn_st[0] == "DangLamViec"
            assert dn_st[1] == "DN"
            assert dn_st[2] == "PB_DN_01"

            cur.execute("SELECT IsActive FROM NguoiDungDangNhap WHERE TenDangNhap = %s;", (test_user,))
            dn_act = cur.fetchone()
            assert dn_act and dn_act[0] is True

        # 7. Thử duyệt lại lần 2 -> 400 Bad Request
        res_dup_approve = client.put(f"/api/appointments/{decision_id}/approve", json={
            "decision": "APPROVED",
            "comment": "Duyệt lần 2"
        }, headers={"Authorization": f"Bearer {token_ceo}"})
        assert res_dup_approve.status_code == 400, f"Duyệt lần 2 phải trả 400, got {res_dup_approve.status_code}"

    finally:
        # Dọn dẹp dữ liệu test trên cả 2 shards
        with db_conn_hn.cursor() as cur:
            cur.execute("DELETE FROM DieuChuyenBoNhiem WHERE MaNV = %s;", (test_manv,))
            cur.execute("DELETE FROM NhanVien_VaiTro WHERE MaNV = %s;", (test_manv,))
            cur.execute("DELETE FROM HoSoMoRong WHERE MaNV = %s;", (test_manv,))
            cur.execute("DELETE FROM NguoiDungDangNhap WHERE TenDangNhap = %s;", (test_user,))
            cur.execute("DELETE FROM NhanVien WHERE MaNV = %s;", (test_manv,))
        with db_conn_dn.cursor() as cur:
            cur.execute("DELETE FROM DieuChuyenBoNhiem WHERE MaNV = %s;", (test_manv,))
            cur.execute("DELETE FROM NhanVien_VaiTro WHERE MaNV = %s;", (test_manv,))
            cur.execute("DELETE FROM HoSoMoRong WHERE MaNV = %s;", (test_manv,))
            cur.execute("DELETE FROM NguoiDungDangNhap WHERE TenDangNhap = %s;", (test_user,))
            cur.execute("DELETE FROM NhanVien WHERE MaNV = %s;", (test_manv,))

def test_soft_offboarding_and_account_disable(client, db_conn_hn):
    """
    4. Kiểm tra Soft-Offboarding (DELETE /api/employees/{ma_nv}):
    - Chặn tự xóa chính mình (400 CANNOT_DELETE_SELF).
    - Chặn SYSTEM_OPERATOR và EMPLOYEE gọi DELETE (403).
    - Chặn Trưởng phòng xóa Trưởng phòng khác (Manager Equality Rule - 403).
    - HR/CEO gọi DELETE -> 200 OK, TrangThai = 'DaNghiViec', IsActive = FALSE.
    - Đăng nhập lại bằng tài khoản đó -> 403 ACCOUNT_DISABLED.
    """
    token_ceo = get_auth_token(client, "giap_ceo")
    token_hr = get_auth_token(client, "tp_hr_hn")
    token_emp = get_auth_token(client, "cuong_dn")
    token_ops = get_auth_token(client, "nv_ops_hn")

    # 1. Chặn tự xóa chính mình
    res_self = client.delete("/api/employees/NV_HQ_CEO", headers={"Authorization": f"Bearer {token_ceo}"})
    assert res_self.status_code == 400, f"Tự xóa phải trả 400, got {res_self.status_code}"
    assert res_self.json().get("error", {}).get("code") == "CANNOT_DELETE_SELF"

    # 2. Chặn EMPLOYEE và SYSTEM_OPERATOR gọi DELETE -> 403
    res_emp_del = client.delete("/api/employees/NV_HN_KD_02", headers={"Authorization": f"Bearer {token_emp}"})
    assert res_emp_del.status_code == 403

    res_ops_del = client.delete("/api/employees/NV_HN_KD_02", headers={"Authorization": f"Bearer {token_ops}"})
    assert res_ops_del.status_code == 403

    # 3. Manager Equality Rule: Trưởng phòng không được xóa Trưởng phòng khác -> 403
    res_mgr_del = client.delete("/api/employees/NV_HN_KD_01", headers={"Authorization": f"Bearer {token_hr}"})
    assert res_mgr_del.status_code == 403, f"TP không được xóa TP khác, got {res_mgr_del.status_code}"

    # 4. Tạo nhân viên test tạm để thực hiện Soft-Offboarding
    uid = uuid.uuid4().hex[:6]
    test_manv = f"NV_OFFB_{uid}"
    test_user = f"user_offb_{uid}"
    try:
        import hashlib
        with db_conn_hn.cursor() as cur:
            cur.execute("""
                INSERT INTO NhanVien (MaNV, HoTen, Phai, NgaySinh, SoDienThoai, Email, MaSoThue, MaPB, MaCV, MaVaiTro, MaCN, TrangThai)
                VALUES (%s, 'Nhân Viên Nghỉ Việc Test', 'Nữ', '1998-08-08', '0912111222', %s, 'MST_OFFB', 'PB_HN_KD', 'NV', 1, 'HN', 'DangLamViec');
            """, (test_manv, f"offb_{uid}@x.corp"))
            cur.execute("""
                INSERT INTO NguoiDungDangNhap (TenDangNhap, MatKhauHash, MaNV, IsActive)
                VALUES (%s, %s, %s, TRUE);
            """, (test_user, hashlib.sha256(b"123456").hexdigest(), test_manv))

        # Thực hiện DELETE bằng tài khoản HR
        res_del = client.delete(f"/api/employees/{test_manv}", headers={"Authorization": f"Bearer {token_hr}"})
        assert res_del.status_code == 200, f"Xóa nhân viên thất bại: {res_del.text}"
        data_del = res_del.json()["data"]
        assert data_del.get("trang_thai") == "DaNghiViec"
        assert data_del.get("account_disabled") is True

        # Thử đăng nhập lại bằng tài khoản đã bị vô hiệu hóa -> 403 ACCOUNT_DISABLED
        res_login_disabled = client.post("/api/auth/login", json={
            "username": test_user,
            "password": "Password123"
        })
        if res_login_disabled.status_code != 403:
            res_login_disabled = client.post("/api/auth/login", json={
                "username": test_user,
                "password": "123456"
            })
        assert res_login_disabled.status_code == 403, f"Đăng nhập tài khoản bị disable phải trả 403, got {res_login_disabled.status_code}"
        assert res_login_disabled.json().get("error", {}).get("code") == "ACCOUNT_DISABLED"

    finally:
        with db_conn_hn.cursor() as cur:
            cur.execute("DELETE FROM LichSuHoatDong WHERE TacDongLenNV = %s;", (test_manv,))
            cur.execute("DELETE FROM NguoiDungDangNhap WHERE TenDangNhap = %s;", (test_user,))
            cur.execute("DELETE FROM NhanVien WHERE MaNV = %s;", (test_manv,))

def test_unified_audit_log_across_shards(client, db_conn_dn):
    """
    5. Kiểm tra Nhật ký kiểm toán hợp nhất 3 Shards (GET /api/system/audit-logs):
    - Ghi log thử nghiệm tại site_dn.
    - CEO (giap_ceo) xem log -> thấy log với chi_nhanh = 'DN'.
    - Giám đốc CN Đà Nẵng (tuan_gd_dn) xem log -> chỉ thấy log có chi_nhanh = 'DN'.
    """
    token_ceo = get_auth_token(client, "giap_ceo")
    token_dir_dn = get_auth_token(client, "tuan_gd_dn")

    uid = uuid.uuid4().hex[:6]
    test_action = f"TEST_AUDIT_{uid}"
    try:
        # Ghi 1 bản ghi audit log trực tiếp tại site_dn
        with db_conn_dn.cursor() as cur:
            cur.execute("""
                INSERT INTO LichSuHoatDong (MaNVThucHien, TenNVThucHien, ThaoTac, TacDongLenNV, ChiTiet, MaCN)
                VALUES ('NV_DN_DIR_02', 'Nguyễn Anh Tuấn', %s, 'NV_DN_01', 'Test audit log unification across shards', 'DN');
            """, (test_action,))

        # 1. CEO xem audit logs toàn quốc
        res_ceo = client.get(f"/api/system/audit-logs?keyword={test_action}", headers={"Authorization": f"Bearer {token_ceo}"})
        assert res_ceo.status_code == 200, f"CEO lấy audit logs thất bại: {res_ceo.text}"
        items_ceo = res_ceo.json()["data"]["items"]
        assert len(items_ceo) > 0, f"Không tìm thấy audit log vừa tạo trên Coordinator: {test_action}"
        matched_item = items_ceo[0]
        assert matched_item.get("chi_nhanh") == "DN", f"Audit log thiếu thông tin chi nhánh: {matched_item}"

        # 2. Giám đốc CN Đà Nẵng xem audit logs chi nhánh
        res_dir = client.get(f"/api/system/audit-logs?keyword={test_action}", headers={"Authorization": f"Bearer {token_dir_dn}"})
        assert res_dir.status_code == 200
        items_dir = res_dir.json()["data"]["items"]
        assert len(items_dir) > 0
        for item in items_dir:
            assert item.get("chi_nhanh") == "DN", f"Giám đốc CN Đà Nẵng lại thấy log chi nhánh khác: {item.get('chi_nhanh')}"

    finally:
        with db_conn_dn.cursor() as cur:
            cur.execute("DELETE FROM LichSuHoatDong WHERE ThaoTac = %s;", (test_action,))
