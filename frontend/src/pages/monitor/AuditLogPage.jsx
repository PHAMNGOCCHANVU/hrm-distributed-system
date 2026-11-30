import React, { useCallback, useEffect, useState } from 'react';
import { Alert, Card, Table, Tag, Typography } from 'antd';
import systemApi from '../../api/systemApi';

const { Title, Text } = Typography;

export const AuditLogPage = () => {
  const [auditLogs, setAuditLogs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [pagination, setPagination] = useState({
    current: 1,
    pageSize: 10,
    total: 0,
  });

  const fetchAuditLogs = useCallback(async (page, pageSize) => {
    setLoading(true);
    setError(null);

    try {
      const response = await systemApi.getAuditLogs({ page, page_size: pageSize });
      const result = response?.data;

      if (!result || !Array.isArray(result.items)) {
        throw new Error('Phản hồi nhật ký không hợp lệ.');
      }

      setAuditLogs(result.items);
      setPagination((current) => ({
        ...current,
        total: result.total ?? 0,
      }));
    } catch (err) {
      setAuditLogs([]);
      setError(err.response?.data?.error?.message || err.message || 'Không thể tải nhật ký hoạt động.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchAuditLogs(pagination.current, pagination.pageSize);
  }, [fetchAuditLogs, pagination.current, pagination.pageSize]);

  const columns = [
    {
      title: 'Thời gian',
      dataIndex: 'thoi_gian',
      key: 'thoi_gian',
      width: 180,
      render: (value) => {
        if (!value) return '—';
        const date = new Date(value);
        return Number.isNaN(date.getTime()) ? value : date.toLocaleString('vi-VN');
      },
    },
    {
      title: 'Mã nhân viên',
      dataIndex: 'ma_nv_thuc_hien',
      key: 'ma_nv_thuc_hien',
      width: 140,
      render: (value) => value || '—',
    },
    {
      title: 'Tên nhân viên',
      dataIndex: 'ten_nv_thuc_hien',
      key: 'ten_nv_thuc_hien',
      width: 180,
      render: (value) => value || 'System',
    },
    {
      title: 'Thao tác',
      dataIndex: 'thao_tac',
      key: 'thao_tac',
      width: 180,
      render: (value) => <Tag color="blue">{value || '—'}</Tag>,
    },
    {
      title: 'Đối tượng tác động',
      dataIndex: 'tac_dong_len_nv',
      key: 'tac_dong_len_nv',
      width: 180,
      render: (value) => value || '—',
    },
    {
      title: 'Chi tiết',
      dataIndex: 'chi_tiet',
      key: 'chi_tiet',
      render: (value) => value || '—',
    },
  ];

  return (
    <div className="space-y-4">
      <Card bordered={false} className="shadow-xs border border-slate-200 rounded-xl">
        <Title level={4} className="!mb-1 text-slate-800">
          Nhật ký hoạt động hệ thống
        </Title>
        <Text className="text-slate-500 text-xs">
          Theo dõi các thao tác và đối tượng được ghi nhận trong hệ thống.
        </Text>
      </Card>

      {error && (
        <Alert
          type="error"
          showIcon
          message="Không thể tải nhật ký hoạt động"
          description={error}
        />
      )}

      <Table
        columns={columns}
        dataSource={auditLogs}
        rowKey="id"
        loading={loading}
        locale={{ emptyText: loading ? 'Đang tải nhật ký...' : 'Chưa có nhật ký hoạt động.' }}
        pagination={{
          current: pagination.current,
          pageSize: pagination.pageSize,
          total: pagination.total,
          showSizeChanger: true,
          pageSizeOptions: ['10', '20', '50', '100'],
          showTotal: (total) => `Tổng cộng ${total} bản ghi`,
        }}
        onChange={(nextPagination) => {
          setPagination((current) => ({
            ...current,
            current: nextPagination.current || 1,
            pageSize: nextPagination.pageSize || current.pageSize,
          }));
        }}
        scroll={{ x: 1040 }}
        className="border border-slate-200 rounded-lg overflow-hidden bg-white shadow-sm"
      />
    </div>
  );
};

export default AuditLogPage;
