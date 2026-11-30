import React, { useState, useEffect } from 'react';
import {
  Card,
  Table,
  Button,
  Modal,
  Form,
  Input,
  Select,
  DatePicker,
  Tag,
  Typography,
  Space,
  Row,
  Col,
  message,
} from 'antd';
import {
  SolutionOutlined,
  PlusOutlined,
  CheckCircleOutlined,
  CloseCircleOutlined,
  ReloadOutlined,
} from '@ant-design/icons';
import appointmentApi from '../../api/appointmentApi';
import catalogApi from '../../api/catalogApi';
import { useAuth } from '../../context/AuthContext';

const { Title, Text } = Typography;
const { Option } = Select;

export const AppointmentPage = () => {
  const { user } = useAuth();
  const [loading, setLoading] = useState(false);
  const [appointments, setAppointments] = useState([]);
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [approveModalOpen, setApproveModalOpen] = useState(false);
  const [selectedAppointment, setSelectedAppointment] = useState(null);
  const [submitting, setSubmitting] = useState(false);

  const [departments, setDepartments] = useState([]);
  const [form] = Form.useForm();
  const [approveForm] = Form.useForm();

  const roleId = user?.role_id;
  const position = user?.position || user?.ma_cv || '';
  const systemRoles = Array.isArray(user?.system_roles)
    ? user.system_roles
    : (user?.system_roles ? [user.system_roles] : []);
  const deptName = user?.department_name || '';

  const isCEO = roleId === 4 || position === 'CEO' || position === 'TGD' || systemRoles.includes('GROUP_EXECUTIVE');
  const isBranchDirector = (roleId === 3 || position === 'GD_CN' || position === 'GD' || systemRoles.includes('BRANCH_DIRECTOR')) && !isCEO;
  const isHR =
    systemRoles.includes('HR_SPECIALIST') ||
    deptName.toLowerCase().includes('nhân sự') ||
    user?.department_id?.includes('HR');
  const isDeptManager = roleId === 2 || position === 'TP' || systemRoles.includes('DEPT_MANAGER');

  const canPropose = isHR || isCEO || isBranchDirector || isDeptManager;
  const canApprove = isCEO || isBranchDirector;

  const fetchAppointments = async () => {
    setLoading(true);
    try {
      const res = await appointmentApi.getAppointments();
      if (res && res.data) {
        setAppointments(Array.isArray(res.data) ? res.data : res.data.items || []);
      }
    } catch (err) {
      console.error('Fetch appointments error:', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchAppointments();
    catalogApi.getDepartments().then((res) => {
      if (res && res.data) setDepartments(res.data);
    });
  }, []);

  const handleCreate = async () => {
    try {
      const values = await form.validateFields();
      setSubmitting(true);
      const payload = {
        ma_nv: values.ma_nv,
        loai_quyet_dinh: values.loai_quyet_dinh || 'BO_NHIEM',
        chuc_vu_moi: values.chuc_vu_moi,
        ma_pb_moi: values.ma_pb_moi,
        ma_cn_moi: values.ma_cn_moi,
        ly_do: values.ly_do,
        ngay_hieu_luc: values.ngay_hieu_luc ? values.ngay_hieu_luc.format('YYYY-MM-DD') : null,
      };

      await appointmentApi.createAppointment(payload);
      message.success('Tạo phiếu đề xuất thành công! Đang chờ Lãnh đạo thẩm định và phê duyệt.');
      setIsModalOpen(false);
      form.resetFields();
      fetchAppointments();
    } catch (err) {
      console.error('Create appointment error:', err);
    } finally {
      setSubmitting(false);
    }
  };

  const handleApproveSubmit = async (decision) => {
    try {
      const values = await approveForm.validateFields();
      setSubmitting(true);
      const id = selectedAppointment.id || selectedAppointment.ma_quyet_dinh;

      await appointmentApi.approveAppointment(id, {
        decision,
        comment: values.comment || (decision === 'APPROVED' ? 'Chấp thuận đề xuất' : 'Từ chối đề xuất'),
      });

      message.success(`Đã xử lý quyết định ${decision === 'APPROVED' ? 'PHÊ DUYỆT' : 'TỪ CHỐI'} thành công!`);
      setApproveModalOpen(false);
      approveForm.resetFields();
      fetchAppointments();
    } catch (err) {
      console.error('Approve error:', err);
    } finally {
      setSubmitting(false);
    }
  };

  const getDecisionTypeTag = (type) => {
    switch (type) {
      case 'BO_NHIEM':
        return <Tag color="blue">Bổ nhiệm</Tag>;
      case 'MIEN_NHIEM':
        return <Tag color="orange">Miễn nhiệm</Tag>;
      case 'DIEU_CHUYEN_PHONG':
        return <Tag color="cyan">Chuyển phòng</Tag>;
      case 'DIEU_CHUYEN_CHI_NHANH':
        return <Tag color="purple">Chuyển Chi nhánh</Tag>;
      default:
        return <Tag color="default">{type || 'Bổ nhiệm'}</Tag>;
    }
  };

  const columns = [
    {
      title: 'Mã Phiếu',
      dataIndex: 'ma_quyet_dinh',
      key: 'ma_quyet_dinh',
      render: (val, r) => <span className="font-mono font-semibold">{val || r.id}</span>,
    },
    {
      title: 'Loại Quyết Định',
      dataIndex: 'loai_quyet_dinh',
      key: 'loai_quyet_dinh',
      render: (val) => getDecisionTypeTag(val),
    },
    {
      title: 'Nhân sự',
      key: 'employee',
      render: (_, r) => (
        <div>
          <div className="font-semibold text-slate-800">{r.ho_ten || r.ma_nv}</div>
          <div className="text-xs font-mono text-slate-400">
            {r.ma_nv} • Shard hiện tại: <Tag color="default">{r.ma_cn_cu || 'HN'}</Tag>
          </div>
        </div>
      ),
    },
    {
      title: 'Vị trí Bổ nhiệm / Điều chuyển',
      key: 'target',
      render: (_, r) => (
        <div>
          <Tag color="blue">{r.chuc_vu_moi || r.MaCVMoi || 'NV'}</Tag>
          <span className="text-xs text-slate-700">{r.ten_pb_moi || r.ma_pb_moi}</span>
          <div className="text-[11px] text-slate-400 font-mono">
            Chi nhánh đích: <strong>{r.ma_cn_moi}</strong>
            {r.ma_cn_cu && r.ma_cn_moi && r.ma_cn_cu !== r.ma_cn_moi && (
              <span className="text-purple-600 font-bold ml-1">(Cross-Shard)</span>
            )}
          </div>
        </div>
      ),
    },
    {
      title: 'Lý do / Căn cứ',
      dataIndex: 'ly_do',
      key: 'ly_do',
      render: (val) => <span className="text-xs text-slate-600">{val || '—'}</span>,
    },
    {
      title: 'Trạng thái',
      dataIndex: 'trang_thai',
      key: 'status',
      render: (st) => {
        const s = st || 'PENDING';
        if (s === 'APPROVED') return <Tag color="success">ĐÃ PHÊ DUYỆT</Tag>;
        if (s === 'REJECTED') return <Tag color="error">TỪ CHỐI</Tag>;
        return <Tag color="processing">CHỜ PHÊ DUYỆT</Tag>;
      },
    },
    {
      title: 'Thao tác',
      key: 'actions',
      render: (_, r) => {
        const isPending = (r.trang_thai || 'PENDING') === 'PENDING';
        if (!canApprove || !isPending) {
          return <span className="text-xs text-slate-400 italic">Đã kết thúc</span>;
        }

        return (
          <Button
            type="primary"
            size="small"
            className="bg-blue-600"
            onClick={() => {
              setSelectedAppointment(r);
              setApproveModalOpen(true);
            }}
          >
            Thẩm định & Duyệt
          </Button>
        );
      },
    },
  ];

  return (
    <div className="space-y-4">
      <Card bordered={false} className="shadow-xs border border-slate-200 rounded-xl">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="p-3 bg-blue-50 text-blue-600 rounded-xl text-xl">
              <SolutionOutlined />
            </div>
            <div>
              <Title level={4} className="!mb-0 text-slate-800">
                Quy trình Bổ nhiệm & Điều chuyển Nhân sự (Maker - Checker)
              </Title>
              <Text className="text-slate-500 text-xs">
                Hỗ trợ 4 loại quyết định: Bổ nhiệm, Miễn nhiệm, Điều chuyển phòng ban, và Điều chuyển liên Chi nhánh (Cross-Shard Transfer Saga)
              </Text>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <Button icon={<ReloadOutlined />} onClick={fetchAppointments}>
              Làm mới
            </Button>
            {canPropose && (
              <Button
                type="primary"
                icon={<PlusOutlined />}
                onClick={() => {
                  form.resetFields();
                  form.setFieldsValue({
                    loai_quyet_dinh: 'BO_NHIEM',
                    chuc_vu_moi: 'TP',
                    ma_cn_moi: user?.branch || 'HN',
                  });
                  setIsModalOpen(true);
                }}
                className="bg-blue-600 font-semibold"
              >
                Tạo Đề Xuất Bổ Nhiệm / Điều Chuyển
              </Button>
            )}
          </div>
        </div>
      </Card>

      <Table
        columns={columns}
        dataSource={appointments}
        rowKey={(r) => r.id || r.ma_quyet_dinh || Math.random()}
        loading={loading}
        className="border border-slate-200 rounded-lg overflow-hidden bg-white shadow-sm"
      />

      {/* Modal Maker: Create Appointment */}
      <Modal
        title="Lập Đề Xuất Bổ Nhiệm / Điều Chuyển Nhân Sự (Maker)"
        open={isModalOpen}
        onCancel={() => setIsModalOpen(false)}
        onOk={handleCreate}
        confirmLoading={submitting}
        okText="Gửi đề xuất"
        cancelText="Hủy"
        width={650}
      >
        <Form form={form} layout="vertical" className="mt-4">
          <Row gutter={16}>
            <Col span={12}>
              <Form.Item
                name="loai_quyet_dinh"
                label="Loại quyết định"
                rules={[{ required: true, message: 'Chọn loại quyết định' }]}
              >
                <Select placeholder="Chọn loại quyết định">
                  <Option value="BO_NHIEM">Bổ nhiệm Chức vụ (BO_NHIEM)</Option>
                  <Option value="MIEN_NHIEM">Miễn nhiệm Chức vụ (MIEN_NHIEM)</Option>
                  <Option value="DIEU_CHUYEN_PHONG">Điều chuyển Phòng ban (DIEU_CHUYEN_PHONG)</Option>
                  <Option value="DIEU_CHUYEN_CHI_NHANH">Điều chuyển Chi nhánh (DIEU_CHUYEN_CHI_NHANH)</Option>
                </Select>
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="ma_nv" label="Mã nhân sự" rules={[{ required: true, message: 'Nhập mã NV' }]}>
                <Input placeholder="VD: NV_HN_02 hoặc NV_DN_01" />
              </Form.Item>
            </Col>
          </Row>

          <Row gutter={16}>
            <Col span={12}>
              <Form.Item name="chuc_vu_moi" label="Chức vụ mới" rules={[{ required: true }]}>
                <Select placeholder="Chọn chức vụ">
                  <Option value="TP">Trưởng phòng (TP)</Option>
                  <Option value="GD_CN">Giám đốc Chi nhánh (GD_CN)</Option>
                  <Option value="NV">Nhân viên chuyên trách (NV)</Option>
                </Select>
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="ma_cn_moi" label="Chi nhánh mục tiêu" rules={[{ required: true }]}>
                <Select placeholder="Chọn chi nhánh">
                  <Option value="HN">Hà Nội (site_hn)</Option>
                  <Option value="DN">Đà Nẵng (site_dn)</Option>
                  <Option value="HCM">TP.HCM (site_hcm)</Option>
                </Select>
              </Form.Item>
            </Col>
          </Row>

          <Form.Item name="ma_pb_moi" label="Phòng ban mục tiêu" rules={[{ required: true }]}>
            <Select placeholder="Chọn phòng ban">
              {departments.map((d) => (
                <Option key={d.ma_pb} value={d.ma_pb}>
                  {d.ten_pb} ({d.ma_cn})
                </Option>
              ))}
            </Select>
          </Form.Item>

          <Form.Item name="ly_do" label="Lý do / Căn cứ đề xuất" rules={[{ required: true }]}>
            <Input.TextArea rows={3} placeholder="Điều động cán bộ nguồn, tăng cường nhân sự, đánh giá năng lực..." />
          </Form.Item>

          <Form.Item name="ngay_hieu_luc" label="Ngày có hiệu lực">
            <DatePicker className="w-full" format="YYYY-MM-DD" />
          </Form.Item>
        </Form>
      </Modal>

      {/* Modal Checker: Approve/Reject */}
      <Modal
        title={`Phê Duyệt Đề Xuất: ${selectedAppointment?.ho_ten || selectedAppointment?.ma_nv}`}
        open={approveModalOpen}
        onCancel={() => setApproveModalOpen(false)}
        footer={[
          <Button key="reject" danger onClick={() => handleApproveSubmit('REJECTED')} loading={submitting}>
            Từ chối (Reject)
          </Button>,
          <Button
            key="approve"
            type="primary"
            className="bg-emerald-600 hover:bg-emerald-500"
            onClick={() => handleApproveSubmit('APPROVED')}
            loading={submitting}
          >
            Chấp thuận & Thực thi Quyết định
          </Button>,
        ]}
      >
        <Form form={approveForm} layout="vertical" className="mt-4">
          <div className="p-3 bg-slate-50 border rounded-lg mb-4 text-xs space-y-1">
            <div><strong>Nhân sự:</strong> {selectedAppointment?.ho_ten} ({selectedAppointment?.ma_nv})</div>
            <div><strong>Loại quyết định:</strong> {selectedAppointment?.loai_quyet_dinh}</div>
            <div><strong>Vị trí bổ nhiệm:</strong> {selectedAppointment?.chuc_vu_moi} - {selectedAppointment?.ma_pb_moi} (Chi nhánh: {selectedAppointment?.ma_cn_moi})</div>
            <div><strong>Lý do:</strong> {selectedAppointment?.ly_do}</div>
          </div>
          <Form.Item name="comment" label="Ý kiến Lãnh đạo phê duyệt">
            <Input.TextArea rows={3} placeholder="Nhập ý kiến chỉ đạo hoặc nhận xét thẩm định..." />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
};

export default AppointmentPage;
