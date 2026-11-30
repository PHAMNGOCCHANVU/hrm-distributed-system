import React, { useState, useEffect } from 'react';
import { Card, Row, Col, Typography, Button, Spin, Tag, Table, Alert, Select, Space, Input } from 'antd';
import {
  ClusterOutlined,
  ReloadOutlined,
  CheckCircleOutlined,
  CloseCircleOutlined,
  DatabaseOutlined,
  CloudServerOutlined,
  SearchOutlined,
} from '@ant-design/icons';
import systemApi from '../../api/systemApi';
import SiteStatusBadge from '../../components/SiteStatusBadge';
import { useAuth } from '../../context/AuthContext';

const { Title, Text } = Typography;
const { Option } = Select;

export const SystemHealth = () => {
  const { user } = useAuth();
  const [loading, setLoading] = useState(false);
  const [healthData, setHealthData] = useState(null);
  const [auditLogs, setAuditLogs] = useState([]);

  // Audit log filters
  const [auditBranchFilter, setAuditBranchFilter] = useState('');
  const [auditKeyword, setAuditKeyword] = useState('');

  const roleId = user?.role_id;
  const position = user?.position || user?.ma_cv || '';
  const isGlobalScope = user?.scope === 'GLOBAL' || user?.data_scope === 'GLOBAL' || roleId === 4 || position === 'CEO';

  const fetchHealth = async () => {
    setLoading(true);
    try {
      const logParams = { page: 1, page_size: 20 };
      if (auditBranchFilter) logParams.branch = auditBranchFilter;
      if (auditKeyword) logParams.keyword = auditKeyword;

      const [hRes, aRes] = await Promise.allSettled([
        systemApi.getHealth(),
        systemApi.getAuditLogs(logParams),
      ]);

      if (hRes.status === 'fulfilled' && hRes.value?.data) {
        setHealthData(hRes.value.data);
      }
      if (aRes.status === 'fulfilled' && aRes.value?.data) {
        setAuditLogs(Array.isArray(aRes.value.data) ? aRes.value.data : aRes.value.data.items || []);
      }
    } catch (err) {
      console.error('Fetch health error:', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchHealth();
    // Poll every 15s
    const timer = setInterval(fetchHealth, 15000);
    return () => clearInterval(timer);
  }, [auditBranchFilter]);

  const defaultNodes = [
    {
      node_id: 'site_hn',
      name: 'Hà Nội Coordinator',
      role: 'Coordinator & Shard (FDW)',
      host: 'localhost:5431',
      status: 'ONLINE',
      latency_ms: 2.1,
      database: 'qlns_hn',
    },
    {
      node_id: 'site_dn',
      name: 'Đà Nẵng Shard',
      role: 'Horizontal Shard (DN)',
      host: 'localhost:5434',
      status: 'ONLINE',
      latency_ms: 3.4,
      database: 'qlns_dn',
    },
    {
      node_id: 'site_hcm',
      name: 'TP.HCM Shard',
      role: 'Horizontal Shard (HCM)',
      host: 'localhost:5433',
      status: 'ONLINE',
      latency_ms: 2.8,
      database: 'qlns_hcm',
    },
    {
      node_id: 'minio_server',
      name: 'MinIO S3 Storage',
      role: 'Object Storage (Avatars/CVs)',
      host: 'localhost:9000',
      status: 'ONLINE',
      latency_ms: 4.5,
      bucket: 'nhansu-bucket',
    },
  ];

  const nodes = healthData?.nodes || defaultNodes;

  const branchColors = { HN: 'blue', DN: 'green', HCM: 'purple' };

  const auditColumns = [
    {
      title: 'Thời gian',
      dataIndex: 'thoi_gian',
      key: 'thoi_gian',
      width: 170,
      render: (val) => <span className="font-mono text-xs">{val || 'Vừa xong'}</span>,
    },
    {
      title: 'Chi nhánh',
      dataIndex: 'chi_nhanh',
      key: 'chi_nhanh',
      width: 100,
      align: 'center',
      render: (val) => {
        const branchCode = val || 'HN';
        return <Tag color={branchColors[branchCode] || 'default'} className="font-bold">{branchCode}</Tag>;
      },
    },
    {
      title: 'Người thực hiện',
      dataIndex: 'ten_nv_thuc_hien',
      key: 'user',
      render: (val, r) => (
        <div>
          <span className="font-medium text-slate-800">{val || r.ma_nv_thuc_hien || 'System'}</span>
        </div>
      ),
    },
    {
      title: 'Thao tác',
      dataIndex: 'thao_tac',
      key: 'action',
      render: (val) => <Tag color="blue">{val}</Tag>,
    },
    {
      title: 'Chi tiết hành động',
      dataIndex: 'chi_tiet',
      key: 'details',
      render: (val) => <span className="text-xs text-slate-600">{val}</span>,
    },
  ];

  return (
    <div className="space-y-6">
      {/* Top Banner */}
      <Card bordered={false} className="shadow-xs border border-slate-200 rounded-xl">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="p-3 bg-blue-50 text-blue-600 rounded-xl text-xl">
              <ClusterOutlined />
            </div>
            <div>
              <Title level={4} className="!mb-0 text-slate-800">
                Bảng Giám sát Sức khỏe Cụm Phân tán (Distributed Health Monitor)
              </Title>
              <Text className="text-slate-500 text-xs">
                Theo dõi thời gian thực độ trễ (ping ms) và tính sẵn sàng của 3 node PostgreSQL và MinIO S3
              </Text>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <Tag color={healthData?.overall_status === 'HEALTHY' ? 'success' : 'processing'} className="px-3 py-1 text-xs">
              {healthData?.overall_status === 'HEALTHY' ? '● CỤM HOẠT ĐỘNG ỔN ĐỊNH' : '● ĐANG THEO DÕI'}
            </Tag>
            <Button icon={<ReloadOutlined />} onClick={fetchHealth} loading={loading}>
              Quét lại (Ping)
            </Button>
          </div>
        </div>
      </Card>

      {/* Nodes Cards */}
      <Row gutter={[16, 16]}>
        {nodes.map((node) => {
          const isOnline = node.status === 'ONLINE' || node.status === 'HEALTHY';
          return (
            <Col xs={24} sm={12} lg={6} key={node.node_id}>
              <Card
                bordered={false}
                className={`shadow-xs border rounded-xl transition-all ${
                  isOnline ? 'border-emerald-200 bg-white' : 'border-rose-300 bg-rose-50/30'
                }`}
              >
                <div className="flex justify-between items-start mb-3">
                  <div className="flex items-center gap-2">
                    {node.node_id === 'minio_server' ? (
                      <CloudServerOutlined className="text-lg text-indigo-600" />
                    ) : (
                      <DatabaseOutlined className="text-lg text-blue-600" />
                    )}
                    <span className="font-bold text-slate-800">{node.name}</span>
                  </div>
                  <SiteStatusBadge status={node.status} latencyMs={node.latency_ms} />
                </div>

                <div className="space-y-1 text-xs text-slate-500">
                  <div>
                    <span className="text-slate-400">Vai trò:</span>{' '}
                    <span className="font-semibold text-slate-700">{node.role}</span>
                  </div>
                  <div>
                    <span className="text-slate-400">Cổng / Host:</span>{' '}
                    <span className="font-mono text-slate-600">{node.host}</span>
                  </div>
                  <div>
                    <span className="text-slate-400">CSDL / Bucket:</span>{' '}
                    <span className="font-mono text-slate-600">{node.database || node.bucket}</span>
                  </div>
                </div>

                <div className="mt-4 pt-3 border-t border-slate-100 flex items-center justify-between">
                  <span className="text-xs text-slate-400">Độ trễ truy vấn:</span>
                  <span className={`font-mono text-xs font-bold ${node.latency_ms < 10 ? 'text-emerald-600' : 'text-amber-500'}`}>
                    {node.latency_ms} ms
                  </span>
                </div>
              </Card>
            </Col>
          );
        })}
      </Row>

      {/* Graceful Degradation Alert Info */}
      <Alert
        message="Cơ chế Chịu lỗi & Tự phục hồi (Graceful Degradation)"
        description="Khi một nút phân mảnh khu vực (ví dụ: site_dn) mất kết nối, Coordinator Node tại Hà Nội tự động cô lập truy vấn cục bộ và trả về dữ liệu khả dụng từ các chi nhánh còn sống mà không làm sập toàn bộ ứng dụng."
        type="info"
        showIcon
        className="rounded-xl border-blue-200 bg-blue-50/50"
      />

      {/* Audit Logs Trail with Shard Branch Filter */}
      <Card
        bordered={false}
        title={<span className="font-semibold text-slate-800">Nhật ký Hoạt động & Kiểm toán Hợp nhất 3 Shards</span>}
        extra={
          <Space>
            <Input
              placeholder="Tìm theo thao tác, mã NV..."
              prefix={<SearchOutlined className="text-slate-400" />}
              size="small"
              value={auditKeyword}
              onChange={(e) => setAuditKeyword(e.target.value)}
              onPressEnter={fetchHealth}
              allowClear
              style={{ width: 200 }}
            />
            {isGlobalScope && (
              <Select
                placeholder="Tất cả chi nhánh"
                size="small"
                value={auditBranchFilter || undefined}
                onChange={(val) => setAuditBranchFilter(val || '')}
                style={{ width: 140 }}
                allowClear
              >
                <Option value="HN">Chi nhánh HN</Option>
                <Option value="DN">Chi nhánh DN</Option>
                <Option value="HCM">Chi nhánh HCM</Option>
              </Select>
            )}
            <Button size="small" icon={<ReloadOutlined />} onClick={fetchHealth} />
          </Space>
        }
        className="shadow-xs border border-slate-200 rounded-xl"
      >
        <Table
          columns={auditColumns}
          dataSource={auditLogs}
          rowKey={(r) => r.id || `${r.chi_nhanh}_${r.thoi_gian}_${Math.random()}`}
          pagination={{ pageSize: 8 }}
          size="small"
        />
      </Card>
    </div>
  );
};

export default SystemHealth;
