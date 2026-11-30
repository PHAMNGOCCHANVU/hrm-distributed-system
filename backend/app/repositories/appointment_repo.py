import uuid
from typing import Dict, Any, List, Optional
from psycopg2.extras import RealDictCursor
from app.core.db_router import get_db_connection, get_write_pool, SITE_HN, SITE_DN, SITE_HCM


def create_appointment(data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Tạo mới phiếu đề xuất Bổ nhiệm / Điều chuyển với trạng thái PENDING.
    Lưu trên Shard mục tiêu và Coordinator.
    """
    decision_id = f"QD_BN_{uuid.uuid4().hex[:8].upper()}"
    insert_sql = """
        INSERT INTO DieuChuyenBoNhiem (
            MaQuyetDinh, LoaiQuyetDinh, MaNV, MaPBCu, MaPBMoi, 
            MaCVCu, MaCVMoi, MaCNCu, MaCNMoi, NguoiDeXuat, TrangThai, LyDo, NgayHieuLuc
        ) VALUES (
            %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'PENDING', %s, %s
        )
        RETURNING MaQuyetDinh, LoaiQuyetDinh, MaNV, MaPBMoi, MaCVMoi, MaCNMoi, TrangThai, LyDo, NgayDeXuat, NgayHieuLuc;
    """

    target_branch = data.get("ma_cn_moi", "HN")
    target_site = get_write_pool(target_branch)

    params = (
        decision_id,
        data.get("loai_quyet_dinh", "BO_NHIEM"),
        data["ma_nv"],
        data.get("ma_pb_cu"),
        data.get("ma_pb_moi"),
        data.get("ma_cv_cu"),
        data.get("chuc_vu_moi"),
        data.get("ma_cn_cu"),
        data.get("ma_cn_moi"),
        data.get("nguoi_de_xuat"),
        data.get("ly_do"),
        data.get("ngay_hieu_luc")
    )

    with get_db_connection(target_site) as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(insert_sql, params)
            row = cur.fetchone()
        conn.commit()

    # Nếu target_site khác SITE_HN, đồng bộ lưu trên SITE_HN để FDW/Global tra cứu
    if target_site != SITE_HN:
        try:
            with get_db_connection(SITE_HN) as conn_hn:
                with conn_hn.cursor() as cur_hn:
                    cur_hn.execute("""
                        INSERT INTO DieuChuyenBoNhiem (
                            MaQuyetDinh, LoaiQuyetDinh, MaNV, MaPBCu, MaPBMoi, 
                            MaCVCu, MaCVMoi, MaCNCu, MaCNMoi, NguoiDeXuat, TrangThai, LyDo, NgayHieuLuc
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'PENDING', %s, %s)
                        ON CONFLICT (MaQuyetDinh) DO NOTHING;
                    """, params)
                conn_hn.commit()
        except Exception:
            pass

    return dict(row) if row else {}


def get_appointment_by_id(decision_id: str) -> Optional[Dict[str, Any]]:
    """Tra cứu phiếu đề xuất bổ nhiệm trên các sites."""
    query = """
        SELECT MaQuyetDinh, LoaiQuyetDinh, MaNV, MaPBCu, MaPBMoi, 
               MaCVCu, MaCVMoi, MaCNCu, MaCNMoi, NguoiDeXuat, NguoiPheDuyet, 
               TrangThai, LyDo, NgayDeXuat, NgayHieuLuc, NgayPheDuyet
        FROM DieuChuyenBoNhiem
        WHERE MaQuyetDinh = %s;
    """
    for site in [SITE_HN, SITE_DN, SITE_HCM]:
        try:
            with get_db_connection(site) as conn:
                with conn.cursor(cursor_factory=RealDictCursor) as cur:
                    cur.execute(query, (decision_id,))
                    row = cur.fetchone()
                    if row:
                        return dict(row)
        except Exception:
            continue
    return None


def get_appointments(
    status: Optional[str] = None,
    branch_filter: Optional[str] = None,
    dept_filter: Optional[str] = None
) -> List[Dict[str, Any]]:
    """Lấy danh sách đề xuất bổ nhiệm / điều chuyển có lọc theo phạm vi."""
    conditions = ["1=1"]
    params: List[Any] = []

    if status:
        conditions.append("TrangThai = %s")
        params.append(status.upper().strip())

    if branch_filter:
        conditions.append("(MaCNCu = %s OR MaCNMoi = %s)")
        params.extend([branch_filter.upper().strip(), branch_filter.upper().strip()])

    if dept_filter:
        conditions.append("(MaPBCu = %s OR MaPBMoi = %s)")
        params.extend([dept_filter.strip(), dept_filter.strip()])

    where_clause = " AND ".join(conditions)
    query = f"""
        SELECT MaQuyetDinh, LoaiQuyetDinh, MaNV, MaPBCu, MaPBMoi, 
               MaCVCu, MaCVMoi, MaCNCu, MaCNMoi, NguoiDeXuat, NguoiPheDuyet, 
               TrangThai, LyDo, NgayDeXuat, NgayHieuLuc, NgayPheDuyet
        FROM DieuChuyenBoNhiem
        WHERE {where_clause}
        ORDER BY NgayDeXuat DESC;
    """

    with get_db_connection(SITE_HN) as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(query, tuple(params))
            return [dict(r) for r in cur.fetchall()]


def update_appointment_status(
    decision_id: str,
    new_status: str,
    approver_id: str,
    comment: Optional[str] = None
) -> bool:
    """
    Cập nhật trạng thái phiếu bổ nhiệm với điều kiện chống race condition (AND TrangThai = 'PENDING').
    Trả về True nếu cập nhật thành công ít nhất 1 site.
    """
    update_sql = """
        UPDATE DieuChuyenBoNhiem
        SET TrangThai = %s, NguoiPheDuyet = %s, NgayPheDuyet = NOW()
        WHERE MaQuyetDinh = %s AND TrangThai = 'PENDING';
    """
    updated = False
    for site in [SITE_HN, SITE_DN, SITE_HCM]:
        try:
            with get_db_connection(site) as conn:
                with conn.cursor() as cur:
                    cur.execute(update_sql, (new_status, approver_id, decision_id))
                    if cur.rowcount > 0:
                        updated = True
                conn.commit()
        except Exception:
            pass
    return updated


def sync_employee_roles_on_appointment(ma_nv: str, chuc_vu: str, branch: str, site_key: str):
    """Đồng bộ Vai trò hệ thống khi có quyết định bổ nhiệm mới."""
    role_map = {
        "CEO": (4, "GROUP_EXECUTIVE", "GLOBAL", None),
        "TGD": (4, "GROUP_EXECUTIVE", "GLOBAL", None),
        "GD_CN": (3, "BRANCH_DIRECTOR", "BRANCH", branch),
        "GD": (3, "BRANCH_DIRECTOR", "BRANCH", branch),
        "TP": (2, "DEPT_MANAGER", "DEPARTMENT", None),
        "NV": (1, "EMPLOYEE", "PERSONAL", None)
    }

    role_info = role_map.get(chuc_vu, (1, "EMPLOYEE", "PERSONAL", None))
    role_id, role_code, pham_vi, don_vi = role_info

    try:
        with get_db_connection(site_key) as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE NhanVien SET MaVaiTro = %s WHERE MaNV = %s;", (role_id, ma_nv))
                cur.execute("""
                    INSERT INTO NhanVien_VaiTro (MaNV, MaVaiTro, PhamViApDung, MaDonViApDung)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT (MaNV, MaVaiTro, PhamViApDung) DO NOTHING;
                """, (ma_nv, role_code, pham_vi, don_vi))
            conn.commit()
    except Exception:
        pass


def apply_appointment_to_employee(ma_nv: str, chuc_vu_moi: str, ma_pb_moi: str, ma_cn_moi: str):
    """Thực thi bổ nhiệm vào hồ sơ nhân viên trên CSDL Shard nội bộ chi nhánh."""
    target_site = get_write_pool(ma_cn_moi)
    role_map = {
        "CEO": 4, "TGD": 4,
        "GD_CN": 3, "GD": 3,
        "TP": 2, "NV": 1
    }
    role_id = role_map.get(chuc_vu_moi, 1)

    update_nv = """
        UPDATE NhanVien
        SET MaCV = %s, MaPB = %s, MaCN = %s, MaVaiTro = %s
        WHERE MaNV = %s;
    """
    with get_db_connection(target_site) as conn:
        with conn.cursor() as cur:
            cur.execute(update_nv, (chuc_vu_moi, ma_pb_moi, ma_cn_moi, role_id, ma_nv))
        conn.commit()

    sync_employee_roles_on_appointment(ma_nv, chuc_vu_moi, ma_cn_moi, target_site)


def transfer_employee_cross_shard(
    ma_nv: str,
    src_branch: str,
    dst_branch: str,
    new_position: str,
    new_dept: str
):
    """
    Cross-Shard Employee Transfer Saga:
    - Pha 1: Sao chép toàn bộ hồ sơ (NhanVien, NguoiDungDangNhap, HoSoMoRong, VaiTro) sang Shard Đích.
    - Pha 2: Đóng bản ghi trên Shard Nguồn (TrangThai = 'DaChuyenChiNhanh', IsActive = FALSE).
    - Có cơ chế bù trừ Rollback nếu Pha 2 gặp lỗi.
    """
    src_site = get_write_pool(src_branch)
    dst_site = get_write_pool(dst_branch)

    # 1. Đọc dữ liệu nhân viên từ Shard Nguồn
    with get_db_connection(src_site) as conn_src:
        with conn_src.cursor(cursor_factory=RealDictCursor) as cur_src:
            cur_src.execute("SELECT * FROM NhanVien WHERE MaNV = %s;", (ma_nv,))
            emp_data = cur_src.fetchone()
            if not emp_data:
                raise ValueError(f"Không tìm thấy nhân viên {ma_nv} tại {src_branch}")

            cur_src.execute("SELECT * FROM NguoiDungDangNhap WHERE MaNV = %s;", (ma_nv,))
            user_data = cur_src.fetchone()

            cur_src.execute("SELECT * FROM HoSoMoRong WHERE MaNV = %s;", (ma_nv,))
            profile_data = cur_src.fetchone()

    role_map = {"CEO": 4, "TGD": 4, "GD_CN": 3, "GD": 3, "TP": 2, "NV": 1}
    new_role_id = role_map.get(new_position, 1)

    # 2. Pha 1 - Ghi dữ liệu sang Shard Đích (Transaction)
    try:
        with get_db_connection(dst_site) as conn_dst:
            with conn_dst.cursor() as cur_dst:
                # 2.1. Insert/Update NhanVien
                cur_dst.execute("""
                    INSERT INTO NhanVien (
                        MaNV, HoTen, Phai, NgaySinh, SoDienThoai, Email, MaSoThue,
                        MaPB, MaCV, MaVaiTro, MaCN, TrangThai
                    ) VALUES (
                        %(manv)s, %(hoten)s, %(phai)s, %(ngaysinh)s, %(sodienthoai)s, %(email)s, %(masothue)s,
                        %(mapb)s, %(macv)s, %(mavaitro)s, %(macn)s, 'DangLamViec'
                    )
                    ON CONFLICT (MaNV) DO UPDATE
                    SET TrangThai = 'DangLamViec',
                        MaPB = EXCLUDED.MaPB,
                        MaCV = EXCLUDED.MaCV,
                        MaVaiTro = EXCLUDED.MaVaiTro,
                        MaCN = EXCLUDED.MaCN,
                        HoTen = EXCLUDED.HoTen,
                        Phai = EXCLUDED.Phai,
                        NgaySinh = EXCLUDED.NgaySinh,
                        SoDienThoai = EXCLUDED.SoDienThoai,
                        Email = EXCLUDED.Email,
                        MaSoThue = EXCLUDED.MaSoThue;
                """, {
                    "manv": emp_data["manv"],
                    "hoten": emp_data["hoten"],
                    "phai": emp_data.get("phai"),
                    "ngaysinh": emp_data.get("ngaysinh"),
                    "sodienthoai": emp_data.get("sodienthoai"),
                    "email": emp_data["email"],
                    "masothue": emp_data.get("masothue"),
                    "mapb": new_dept,
                    "macv": new_position,
                    "mavaitro": new_role_id,
                    "macn": dst_branch
                })

                # 2.2. Insert/Update NguoiDungDangNhap
                if user_data:
                    cur_dst.execute("""
                        INSERT INTO NguoiDungDangNhap (TenDangNhap, MatKhauHash, MaNV, IsActive)
                        VALUES (%s, %s, %s, TRUE)
                        ON CONFLICT (TenDangNhap) DO UPDATE
                        SET IsActive = TRUE, MatKhauHash = EXCLUDED.MatKhauHash, MaNV = EXCLUDED.MaNV;
                    """, (user_data["tendangnhap"], user_data["matkhauhash"], emp_data["manv"]))

                # 2.3. Insert/Update HoSoMoRong
                if profile_data:
                    import json
                    json_str = json.dumps(profile_data["dulieujson"]) if isinstance(profile_data["dulieujson"], (dict, list)) else profile_data["dulieujson"]
                    cur_dst.execute("""
                        INSERT INTO HoSoMoRong (MaNV, DuLieuJSON)
                        VALUES (%s, %s)
                        ON CONFLICT (MaNV) DO UPDATE
                        SET DuLieuJSON = EXCLUDED.DuLieuJSON, NgayCapNhat = NOW();
                    """, (emp_data["manv"], json_str))

            conn_dst.commit()

        # Đồng bộ vai trò trên shard đích
        sync_employee_roles_on_appointment(ma_nv, new_position, dst_branch, dst_site)

    except Exception as e:
        raise RuntimeError(f"Pha 1 thất bại khi ghi sang Shard đích {dst_branch}: {str(e)}")

    # 3. Pha 2 - Vô hiệu hóa bản ghi trên Shard Nguồn
    try:
        with get_db_connection(src_site) as conn_src:
            with conn_src.cursor() as cur_src:
                cur_src.execute("UPDATE NhanVien SET TrangThai = 'DaChuyenChiNhanh' WHERE MaNV = %s;", (ma_nv,))
                cur_src.execute("UPDATE NguoiDungDangNhap SET IsActive = FALSE WHERE MaNV = %s;", (ma_nv,))
            conn_src.commit()
    except Exception as e:
        # Bù trừ Rollback: Vô hiệu hóa bản ghi vừa tạo tại Shard Đích
        try:
            with get_db_connection(dst_site) as conn_dst:
                with conn_dst.cursor() as cur_dst:
                    cur_dst.execute("UPDATE NhanVien SET TrangThai = 'DaChuyenChiNhanh' WHERE MaNV = %s;", (ma_nv,))
                    cur_dst.execute("UPDATE NguoiDungDangNhap SET IsActive = FALSE WHERE MaNV = %s;", (ma_nv,))
                conn_dst.commit()
        except Exception:
            pass
        raise RuntimeError(f"Pha 2 thất bại trên Shard nguồn {src_branch}, đã thực hiện bù trừ: {str(e)}")
