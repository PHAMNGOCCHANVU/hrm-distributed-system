import csv
from io import BytesIO, StringIO

import pytest
from fastapi import HTTPException
from openpyxl import load_workbook

from app.api.deps import get_current_user
from app.main import app
from app.repositories import payroll_repo
from app.schemas.auth import CurrentUser
from app.services import payroll_service


_MISSING = object()


@pytest.fixture
def override_current_user():
    """Temporarily override only this dependency and restore its prior value."""
    previous = app.dependency_overrides.get(get_current_user, _MISSING)

    def set_user(user):
        app.dependency_overrides[get_current_user] = lambda: user

    try:
        yield set_user
    finally:
        if previous is _MISSING:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            app.dependency_overrides[get_current_user] = previous


def make_user(*, role_id=1, role_name="Nhân viên", department_id="PB_HN_TV",
              department_name="Phòng Tài Vụ", branch="HN", scope="BRANCH",
              system_roles=None, org_type="CHI_NHANH"):
    return CurrentUser(
        ma_nv="NV_HN_TV_01",
        username="finance_user",
        full_name="Người dùng Tài vụ",
        role_id=role_id,
        role_name=role_name,
        department_id=department_id,
        department_name=department_name,
        branch=branch,
        scope=scope,
        position="NV",
        cap_bac=4,
        system_roles=system_roles or [],
        org_type=org_type,
    )


def sample_record(**overrides):
    record = {
        "maluong": "L_HN_01_0326",
        "manv": "NV_HN_01",
        "hoten": "Nguyễn Văn An",
        "sodienthoai": "0900000000",
        "email": "an@example.test",
        "masothue": "0012345678",
        "chinhanh": "HN",
        "tenphongban": "Phòng Nhân Sự",
        "mapb": "PB_HN_NS",
        "thang": 3,
        "nam": 2026,
        "luongcoban": 20000000,
        "phucap": 1000000,
        "thuong": 500000,
        "khautru": 250000,
        "luongthuclinh": 21250000,
    }
    record.update(overrides)
    return record


def test_export_service_reuses_filters_scope_and_existing_pii_policy(monkeypatch):
    calls = []

    def fake_get_payrolls(**kwargs):
        calls.append(kwargs)
        return [
            sample_record(),
            sample_record(
                manv="NV_HN_TV_02",
                hoten="Lê Tài Vụ",
                sodienthoai="0911222333",
                email="tv@example.test",
                masothue="0098765432",
                mapb="PB_HN_TV",
            ),
        ]

    monkeypatch.setattr(payroll_repo, "get_payrolls", fake_get_payrolls)
    rows = payroll_service.get_payroll_export_rows(
        make_user(system_roles=["FINANCE_SPECIALIST"]), month=3, year=2026, branch="DN"
    )

    assert calls == [{"month": 3, "year": 2026, "branch": "HN", "site_key": payroll_service.SITE_HN}]
    # Cross-department masking matches get_payroll_list. Employee code remains
    # visible by policy; tax ID is hidden when the row is marked as PII-masked.
    assert rows[0]["ma_nv"] == "NV_HN_01"
    assert rows[0]["ho_ten"] == "*** Bảo mật ***"
    assert rows[0]["so_dien_thoai"] == "*** Bảo mật ***"
    assert rows[0]["email"] == "*** Bảo mật ***"
    assert rows[0]["ma_so_thue"] == "*** Bảo mật ***"
    # Same-department information remains visible under the existing policy.
    assert rows[1]["ma_nv"] == "NV_HN_TV_02"
    assert rows[1]["ma_so_thue"] == "0098765432"

    csv_rows = list(csv.reader(StringIO(payroll_service.build_payroll_csv(rows).decode("utf-8-sig"))))
    assert csv_rows[1][0] == "NV_HN_01"
    assert csv_rows[1][4] == "*** Bảo mật ***"
    assert csv_rows[2][0] == "NV_HN_TV_02"
    assert csv_rows[2][4] == "0098765432"

    workbook = load_workbook(BytesIO(payroll_service.build_payroll_xlsx(rows)))
    assert workbook["Payroll"]["A2"].value == "NV_HN_01"
    assert workbook["Payroll"]["E2"].value == "*** Bảo mật ***"
    assert workbook["Payroll"]["A3"].value == "NV_HN_TV_02"
    assert workbook["Payroll"]["E3"].value == "0098765432"


def test_export_service_rejects_unauthorized_role(monkeypatch):
    monkeypatch.setattr(payroll_repo, "get_payrolls", lambda **kwargs: pytest.fail("DB query must not run"))
    with pytest.raises(HTTPException) as error:
        payroll_service.get_payroll_export_rows(
            make_user(
                department_id="PB_HN_NS",
                department_name="Phòng Nhân Sự",
                system_roles=["EMPLOYEE"],
            ),
            month=3,
            year=2026,
        )
    assert getattr(error.value, "status_code", None) == 403


def test_global_finance_export_honors_requested_branch_filter(monkeypatch):
    calls = []
    monkeypatch.setattr(payroll_repo, "get_payrolls", lambda **kwargs: calls.append(kwargs) or [])
    payroll_service.get_payroll_export_rows(
        make_user(
            department_id="PB_HQ_TV",
            department_name="Phòng Tài vụ Hội sở",
            scope="GLOBAL",
            org_type="TAP_DOAN",
            system_roles=["FINANCE_SPECIALIST"],
        ),
        branch="DN",
    )
    assert calls[0]["branch"] == "DN"


def test_branch_director_cannot_override_assigned_branch(monkeypatch):
    calls = []
    monkeypatch.setattr(payroll_repo, "get_payrolls", lambda **kwargs: calls.append(kwargs) or [])
    payroll_service.get_payroll_export_rows(
        make_user(
            role_id=3,
            role_name="Giám đốc chi nhánh",
            department_id="PB_HN_BGĐ",
            department_name="Ban Giám Đốc",
            system_roles=["BRANCH_DIRECTOR"],
        ),
        branch="DN",
    )
    assert calls[0]["branch"] == "HN"


@pytest.mark.parametrize("path", ["csv", "xlsx"])
def test_export_endpoints_enforce_authorization_through_real_service(
    client, monkeypatch, override_current_user, path
):
    repository_calls = []
    monkeypatch.setattr(
        payroll_repo,
        "get_payrolls",
        lambda **kwargs: repository_calls.append(kwargs) or [sample_record()],
    )
    override_current_user(
        make_user(
            department_id="PB_HN_NS",
            department_name="Phòng Nhân Sự",
            system_roles=["EMPLOYEE"],
        )
    )

    response = client.get(f"/api/payroll/export/{path}?month=3&year=2026&branch=HN")

    assert response.status_code == 403
    assert response.json()["success"] is False
    assert "data" not in response.json()
    assert b"NV_HN_01" not in response.content
    assert repository_calls == []


@pytest.mark.parametrize(
    ("path", "media_type", "filename"),
    [
        ("csv", "text/csv", "payroll_2026-03.csv"),
        ("xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "payroll_2026-03.xlsx"),
    ],
)
def test_export_endpoints_preserve_filters_and_download_headers(
    client, monkeypatch, override_current_user, path, media_type, filename
):
    captured = []

    def fake_rows(**kwargs):
        captured.append(kwargs)
        return []

    monkeypatch.setattr(payroll_service, "get_payroll_export_rows", fake_rows)
    user = make_user(system_roles=["FINANCE_SPECIALIST"])
    override_current_user(user)
    response = client.get(f"/api/payroll/export/{path}?month=3&year=2026&branch=DN")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith(media_type)
    assert filename in response.headers["content-disposition"]
    assert captured == [{"current_user": user, "month": 3, "year": 2026, "branch": "DN"}]
    if path == "csv":
        assert response.content.startswith(b"\xef\xbb\xbf")
        parsed = list(csv.reader(StringIO(response.content.decode("utf-8-sig"))))
        assert len(parsed) == 1
        assert parsed[0][0] == "Mã nhân viên"
    else:
        workbook = load_workbook(BytesIO(response.content))
        assert workbook["Payroll"].max_row == 1


@pytest.mark.parametrize("path", ["csv", "xlsx"])
def test_empty_export_keeps_headers_and_csv_preserves_identifier_zeros(path):
    rows = []
    if path == "csv":
        rows = [{"ma_nv": "NV_01", "so_dien_thoai": "0900123456", "ma_so_thue": "0012345678"}]
        content = payroll_service.build_payroll_csv(rows)
        assert content.startswith(b"\xef\xbb\xbf")
        parsed = list(csv.reader(StringIO(content.decode("utf-8-sig"))))
        assert parsed[1][2] == "0900123456"
        assert parsed[1][4] == "0012345678"
        empty = list(csv.reader(StringIO(payroll_service.build_payroll_csv([]).decode("utf-8-sig"))))
        assert empty == [parsed[0]]
    else:
        workbook = load_workbook(BytesIO(payroll_service.build_payroll_xlsx(rows)))
        assert workbook["Payroll"].max_row == 1


_FORMULA_TEXT_CASES = [
    "=1+1",
    "+1+1",
    "-1+1",
    "@SUM(1,1)",
    "\t=1+1",
    "\r=1+1",
    "\n=1+1",
    "\x00=1+1",
    "\x0b=1+1",
    "\x0c=1+1",
    "\u00a0=1+1",
    "\u2003=1+1",
    "\ufeff=1+1",
    " \x0b\u00a0=1+1",
]


@pytest.mark.parametrize("path", ["csv", "xlsx"])
@pytest.mark.parametrize("payload", _FORMULA_TEXT_CASES)
def test_formula_like_text_is_escaped_in_csv_and_xlsx(path, payload):
    row = {"ho_ten": payload}
    if path == "csv":
        content = payroll_service.build_payroll_csv([row])
        parsed = list(csv.reader(StringIO(content.decode("utf-8-sig"))))
        assert parsed[1][1] == "'" + payload
    else:
        content = payroll_service.build_payroll_xlsx([row])
        workbook = load_workbook(BytesIO(content), data_only=False)
        cell = workbook["Payroll"]["B2"]
        expected = "'" + payload
        # XML normalizes carriage returns to line feeds when XLSX is reloaded.
        expected = expected.replace("\r", "\n")
        for character in ("\x00", "\x0b", "\x0c"):
            expected = expected.replace(character, f"\\x{ord(character):02x}")
        assert cell.value == expected
        assert cell.value.startswith("'")
        assert cell.data_type != "f"


@pytest.mark.parametrize("path", ["csv", "xlsx"])
def test_ordinary_text_and_negative_numeric_values_are_preserved(path):
    row = {"ho_ten": "\u2003Nguyễn Văn An", "luong_co_ban": -125.5}
    if path == "csv":
        parsed = list(csv.reader(StringIO(payroll_service.build_payroll_csv([row]).decode("utf-8-sig"))))
        assert parsed[1][1] == row["ho_ten"]
        assert parsed[1][9] == "-125.5"
    else:
        workbook = load_workbook(BytesIO(payroll_service.build_payroll_xlsx([row])), data_only=False)
        sheet = workbook["Payroll"]
        assert sheet["B2"].value == row["ho_ten"]
        assert sheet["J2"].value == -125.5
        assert sheet["J2"].data_type == "n"


@pytest.mark.parametrize("query", ["month=13", "year=2019", "branch=XX"])
def test_export_endpoints_reject_invalid_filters(client, monkeypatch, override_current_user, query):
    monkeypatch.setattr(
        payroll_service,
        "get_payroll_export_rows",
        lambda **kwargs: pytest.fail("Invalid filters must be rejected before export"),
    )
    override_current_user(make_user(system_roles=["FINANCE_SPECIALIST"]))
    response = client.get(f"/api/payroll/export/csv?{query}")
    assert response.status_code == 422
