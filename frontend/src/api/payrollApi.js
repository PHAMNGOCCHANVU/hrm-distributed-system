import axiosClient from './axiosClient';

export const payrollApi = {
  getPayroll: (params) => axiosClient.get('/payroll', { params }),
  exportPayrollCsv: (params) => axiosClient.get('/payroll/export/csv', { params, responseType: 'blob' }),
  exportPayrollXlsx: (params) => axiosClient.get('/payroll/export/xlsx', { params, responseType: 'blob' }),
  updatePayroll: (maNv, data) => axiosClient.put(`/payroll/${maNv}`, data),
  getMySlip: (params) => axiosClient.get('/payroll/my-slip', { params }),
};

export default payrollApi;
