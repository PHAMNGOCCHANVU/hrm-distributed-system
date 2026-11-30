from typing import Optional, List, Dict, Any
from fastapi import HTTPException, status

from app.schemas.auth import CurrentUser
from app.schemas.appointment import (
    AppointmentCreateRequest, AppointmentApproveRequest, AppointmentResponse
)
import app.repositories.appointment_repo as appointment_repo
import app.repositories.employee_repo as employee_repo
import app.repositories.health_repo as health_repo
from app.core.db_router import get_write_pool, SITE_HN


def create_appointment(
    req: AppointmentCreateRequest,
    current_user: CurrentUser
) -> AppointmentResponse:
    """
    Tạo đề xuất Bổ nhiệm / Điều chuyển (Maker):
    - Kiểm tra thẩm quyền người tạo: Chỉ HR, Trưởng phòng, Giám đốc CN, Tổng giám đốc.
    - Chặn Quản trị viên Kỹ thuật (SYSTEM_OPERATOR) và Nhân viên thuần.
    - Kiểm tra thông tin nhân viên mục tiêu và phạm vi chi nhánh.
    - Lưu đề xuất với trạng thái PENDING.
    """
    # 1. Kiểm tra thẩm quyền Maker
    is_ceo = (current_user.role_id == 4 or current_user.role_name == "Tổng giám đốc" or "GROUP_EXECUTIVE" in current_user.system_roles)
    is_branch_dir = (current_user.role_id == 3 or current_user.role_name in ["Giám đốc", "Giám đốc chi nhánh"] or "BRANCH_DIRECTOR" in current_user.system_roles)
    is_hr = ("HR_SPECIALIST" in current_user.system_roles or "nhân sự" in (current_user.department_name or "").lower())
    is_manager = (current_user.role_id == 2 or current_user.role_name == "Trưởng phòng" or "DEPT_MANAGER" in current_user.system_roles)

    if not (is_ceo or is_branch_dir or is_hr or is_manager):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "FORBIDDEN", "message": "Bạn không có quyền tạo đề xuất bổ nhiệm hoặc điều chuyển!"}
        )

    # 2. Kiểm tra nhân viên mục tiêu
    target_emp = employee_repo.get_employee_by_id(req.ma_nv, SITE_HN)
    if not target_emp:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "NOT_FOUND", "message": f"Không tìm thấy nhân viên {req.ma_nv}"}
        )

    target_branch = target_emp.get("chinhanh", "HN")

    # 3. Kiểm tra phạm vi chi nhánh của Maker
    if current_user.scope == "BRANCH" and not is_ceo:
        if target_branch != current_user.branch:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={"code": "FORBIDDEN", "message": "Bạn chỉ có thể tạo đề xuất cho nhân sự thuộc chi nhánh quản lý!"}
            )

    # 4. Xác định loại quyết định
    loai_qd = req.loai_quyet_dinh or "BO_NHIEM"
    if target_branch != req.ma_cn_moi:
        loai_qd = "DIEU_CHUYEN_CHI_NHANH"

    payload = {
        "ma_nv": req.ma_nv,
        "loai_quyet_dinh": loai_qd,
        "ma_pb_cu": target_emp.get("mapb"),
        "ma_pb_moi": req.ma_pb_moi,
        "ma_cv_cu": target_emp.get("macv"),
        "chuc_vu_moi": req.chuc_vu_moi,
        "ma_cn_cu": target_branch,
        "ma_cn_moi": req.ma_cn_moi,
        "nguoi_de_xuat": current_user.ma_nv,
        "ly_do": req.ly_do,
        "ngay_hieu_luc": req.ngay_hieu_luc
    }

    res = appointment_repo.create_appointment(payload)
    return AppointmentResponse(
        ma_quyet_dinh=res["maquyetdinh"],
        loai_quyet_dinh=res.get("loaiquyetdinh", loai_qd),
        ma_nv=res["manv"],
        ma_pb_cu=target_emp.get("mapb"),
        ma_pb_moi=res.get("mapbmoi"),
        ma_cv_cu=target_emp.get("macv"),
        ma_cv_moi=res.get("macvmoi"),
        ma_cn_cu=target_branch,
        ma_cn_moi=res.get("macnmoi"),
        nguoi_de_xuat=current_user.ma_nv,
        trang_thai="PENDING",
        ly_do=res.get("lydo"),
        ngay_de_xuat=res.get("ngaydexuat"),
        ngay_hieu_luc=res.get("ngayhieuluc")
    )


def approve_appointment(
    decision_id: str,
    req: AppointmentApproveRequest,
    current_user: CurrentUser
) -> AppointmentResponse:
    """
    Phê duyệt đề xuất Bổ nhiệm / Điều chuyển (Checker):
    - Chống tự duyệt (Anti-Self-Approval): Người đề xuất không được tự phê duyệt quyết định (trừ CEO).
    - CEO (Group Executive): Toàn quyền duyệt mọi đề xuất toàn quốc, điều chuyển liên chi nhánh và chức vụ lãnh đạo.
    - Giám đốc Chi nhánh (Branch Director): Chỉ được duyệt đề xuất nội bộ chi nhánh của mình.
    - Chống Race Condition: Kiểm tra trạng thái PENDING trước khi thực thi.
    - Khi điều chuyển liên chi nhánh: Thực thi Cross-Shard Employee Transfer Saga.
    """
    record = appointment_repo.get_appointment_by_id(decision_id)
    if not record:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "NOT_FOUND", "message": f"Không tìm thấy phiếu quyết định {decision_id}"}
        )

    is_ceo = (current_user.role_id == 4 or current_user.role_name == "Tổng giám đốc" or "GROUP_EXECUTIVE" in current_user.system_roles)
    is_branch_dir = (current_user.role_id == 3 or current_user.role_name in ["Giám đốc", "Giám đốc chi nhánh"] or "BRANCH_DIRECTOR" in current_user.system_roles)

    # 1. Chống tự duyệt (Anti-Self-Approval Rule)
    if record.get("nguoidexuat") == current_user.ma_nv and not is_ceo:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "FORBIDDEN", "message": "Quy tắc chống tự duyệt: Người đề xuất không được tự phê duyệt quyết định của mình!"}
        )

    # 2. Kiểm tra trạng thái PENDING
    if record.get("trangthai") != "PENDING":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "ALREADY_PROCESSED", "message": "Phiếu quyết định đã được xử lý trước đó!"}
        )

    src_branch = record.get("macncu") or "HN"
    dst_branch = record.get("macnmoi") or src_branch
    is_cross_branch = (src_branch != dst_branch)
    is_leadership = (record.get("macvmoi") in ("CEO", "TGD", "GD_CN", "GD"))

    # 3. Phân quyền phê duyệt
    if is_cross_branch or is_leadership:
        if not is_ceo:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={"code": "FORBIDDEN", "message": "Chỉ Tổng giám đốc (CEO) mới có quyền phê duyệt điều chuyển chi nhánh hoặc bổ nhiệm cán bộ lãnh đạo!"}
            )
    else:
        # Bổ nhiệm / điều chuyển nội bộ chi nhánh
        if not is_ceo:
            if not is_branch_dir or current_user.branch != src_branch:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail={"code": "FORBIDDEN", "message": "Giám đốc chi nhánh không có quyền phê duyệt đề xuất bổ nhiệm cho nhân sự thuộc chi nhánh khác!"}
                )

    decision_status = req.decision.upper()
    if decision_status not in ["APPROVED", "REJECTED"]:
        decision_status = "APPROVED"

    # 4. Kiểm tra Single Manager Rule khi duyệt bổ nhiệm Trưởng phòng
    if decision_status == "APPROVED" and record.get("macvmoi") == "TP":
        target_site = get_write_pool(dst_branch)
        if employee_repo.check_department_manager_exists(record.get("mapbmoi"), target_site, exclude_ma_nv=record["manv"]):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"code": "DEPARTMENT_MANAGER_EXISTS", "message": "Phòng ban này đã có Trưởng phòng!"}
            )

    # 5. Cập nhật trạng thái phiếu trong DB (chống race condition với AND TrangThai = 'PENDING')
    updated = appointment_repo.update_appointment_status(
        decision_id=decision_id,
        new_status=decision_status,
        approver_id=current_user.ma_nv,
        comment=req.comment
    )
    if not updated:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "ALREADY_PROCESSED", "message": "Phiếu quyết định đã được xử lý bởi người khác!"}
        )

    # 6. Nếu phê duyệt thành công -> Áp dụng thay đổi vào hồ sơ nhân viên
    if decision_status == "APPROVED":
        if not is_cross_branch:
            # Điều chuyển / bổ nhiệm nội bộ chi nhánh
            appointment_repo.apply_appointment_to_employee(
                ma_nv=record["manv"],
                chuc_vu_moi=record.get("macvmoi", "NV"),
                ma_pb_moi=record.get("mapbmoi"),
                ma_cn_moi=dst_branch
            )
        else:
            # Điều chuyển liên chi nhánh: Chạy Cross-Shard Transfer Saga
            appointment_repo.transfer_employee_cross_shard(
                ma_nv=record["manv"],
                src_branch=src_branch,
                dst_branch=dst_branch,
                new_position=record.get("macvmoi", "NV"),
                new_dept=record.get("mapbmoi")
            )

        health_repo.insert_audit_log(
            manv_thuc_hien=current_user.ma_nv,
            tennv_thuc_hien=current_user.full_name,
            thao_tac="PHE_DUYET_BO_NHIEM",
            tac_dong_len_nv=record["manv"],
            chi_tiet=f"Phê duyệt bổ nhiệm {decision_id}: chức vụ {record.get('macvmoi')}, phòng {record.get('mapbmoi')}, chi nhánh {dst_branch}",
            site_key=get_write_pool(dst_branch),
            branch=dst_branch
        )

    return AppointmentResponse(
        ma_quyet_dinh=record["maquyetdinh"],
        loai_quyet_dinh=record.get("loaiquyetdinh", "BO_NHIEM"),
        ma_nv=record["manv"],
        ma_pb_cu=record.get("mapbcu"),
        ma_pb_moi=record.get("mapbmoi"),
        ma_cv_cu=record.get("macvcu"),
        ma_cv_moi=record.get("macvmoi"),
        ma_cn_cu=record.get("macncu"),
        ma_cn_moi=record.get("macnmoi"),
        nguoi_de_xuat=record.get("nguoidexuat"),
        nguoi_phe_duyet=current_user.ma_nv,
        trang_thai=decision_status,
        ly_do=record.get("lydo"),
        ngay_de_xuat=record.get("ngaydexuat"),
        ngay_hieu_luc=record.get("ngayhieuluc")
    )


def list_appointments(
    current_user: CurrentUser,
    status_filter: Optional[str] = None
) -> List[AppointmentResponse]:
    """Danh sách các phiếu đề xuất bổ nhiệm theo phạm vi người dùng."""
    is_ceo = (current_user.role_id == 4 or current_user.role_name == "Tổng giám đốc" or "GROUP_EXECUTIVE" in current_user.system_roles)
    is_hr = ("HR_SPECIALIST" in current_user.system_roles or "nhân sự" in (current_user.department_name or "").lower())
    is_branch_dir = (current_user.role_id == 3 or current_user.role_name in ["Giám đốc", "Giám đốc chi nhánh"] or "BRANCH_DIRECTOR" in current_user.system_roles)
    is_manager = (current_user.role_id == 2 or current_user.role_name == "Trưởng phòng" or "DEPT_MANAGER" in current_user.system_roles)

    branch_filter = None
    dept_filter = None

    if current_user.scope == "GLOBAL" or is_ceo or (is_hr and current_user.scope == "GLOBAL"):
        branch_filter = None
    elif is_branch_dir or (is_hr and current_user.scope == "BRANCH"):
        branch_filter = current_user.branch
    elif is_manager:
        dept_filter = current_user.department_id
    else:
        # Nhân viên thuần không xem được danh sách đề xuất
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "FORBIDDEN", "message": "Bạn không có quyền truy cập danh sách đề xuất bổ nhiệm!"}
        )

    rows = appointment_repo.get_appointments(
        status=status_filter,
        branch_filter=branch_filter,
        dept_filter=dept_filter
    )
    return [
        AppointmentResponse(
            ma_quyet_dinh=r["maquyetdinh"],
            loai_quyet_dinh=r.get("loaiquyetdinh", "BO_NHIEM"),
            ma_nv=r["manv"],
            ma_pb_cu=r.get("mapbcu"),
            ma_pb_moi=r.get("mapbmoi"),
            ma_cv_cu=r.get("macvcu"),
            ma_cv_moi=r.get("macvmoi"),
            ma_cn_cu=r.get("macncu"),
            ma_cn_moi=r.get("macnmoi"),
            nguoi_de_xuat=r.get("nguoidexuat"),
            nguoi_phe_duyet=r.get("nguoipheduyet"),
            trang_thai=r.get("trangthai", "PENDING"),
            ly_do=r.get("lydo"),
            ngay_de_xuat=r.get("ngaydexuat"),
            ngay_hieu_luc=r.get("ngayhieuluc"),
            ngay_phe_duyet=r.get("ngaypheduyet")
        ) for r in rows
    ]
