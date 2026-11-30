-- ==============================================================================
-- 08_phase0_baseline_fixes.sql
-- Áp dụng trên cả 3 nodes: site_hn (5431), site_dn (5434), site_hcm (5433)
-- ==============================================================================

-- 1. Hỗ trợ khóa đăng nhập khi nhân viên nghỉ việc hoặc chuyển chi nhánh
ALTER TABLE NguoiDungDangNhap
ADD COLUMN IF NOT EXISTS IsActive BOOLEAN NOT NULL DEFAULT TRUE;

-- 2. Mở rộng độ dài mã phòng ban trên DieuChuyenBoNhiem (tránh lỗi tràn VARCHAR(10))
ALTER TABLE DieuChuyenBoNhiem
ALTER COLUMN MaPBCu TYPE VARCHAR(20),
ALTER COLUMN MaPBMoi TYPE VARCHAR(20);

-- 3. Chuẩn hóa & đảm bảo tồn tại bảng LichSuHoatDong trên cả 3 shards
CREATE TABLE IF NOT EXISTS LichSuHoatDong (
    ID SERIAL PRIMARY KEY,
    ThoiGian TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    MaNVThucHien VARCHAR(20),
    TenNVThucHien VARCHAR(100),
    ThaoTac VARCHAR(50) NOT NULL,
    TacDongLenNV VARCHAR(20),
    ChiTiet TEXT
);

-- Bổ sung cột nhận diện chi nhánh phát sinh log và dữ liệu kiểm toán có cấu trúc
ALTER TABLE LichSuHoatDong
ADD COLUMN IF NOT EXISTS MaCN VARCHAR(10),
ADD COLUMN IF NOT EXISTS DoiTuongLoai VARCHAR(30),
ADD COLUMN IF NOT EXISTS GiaTriCu JSONB,
ADD COLUMN IF NOT EXISTS GiaTriMoi JSONB;

-- 4. Chỉ mục tối ưu truy vấn kỳ lương mới nhất, trạng thái nhân viên và audit log
CREATE INDEX IF NOT EXISTS idx_luong_nv_ky ON Luong(MaNV, Nam DESC, Thang DESC);
CREATE INDEX IF NOT EXISTS idx_nv_trangthai ON NhanVien(TrangThai);
CREATE INDEX IF NOT EXISTS idx_audit_thoigian ON LichSuHoatDong(ThoiGian DESC);

-- 5. Cấp quyền SELECT trên các bảng mới cho FDW reader users (dn_reader, hcm_reader)
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dn_reader') THEN
        GRANT USAGE ON SCHEMA public TO dn_reader;
        GRANT SELECT ON ALL TABLES IN SCHEMA public TO dn_reader;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hcm_reader') THEN
        GRANT USAGE ON SCHEMA public TO hcm_reader;
        GRANT SELECT ON ALL TABLES IN SCHEMA public TO hcm_reader;
    END IF;
END $$;
