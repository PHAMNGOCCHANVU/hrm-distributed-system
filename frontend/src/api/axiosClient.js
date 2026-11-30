import axios from 'axios';
import { message } from 'antd';

const axiosClient = axios.create({
  baseURL: 'http://localhost:8000/api',
  timeout: 15000,
  headers: {
    'Content-Type': 'application/json',
  },
});

// Request Interceptor: Attach Bearer token from localStorage
axiosClient.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem('access_token');
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  },
  (error) => Promise.reject(error)
);

// Response Interceptor: Handle 401, 403, network errors
axiosClient.interceptors.response.use(
  (response) => {
    // Return the response data directly
    return response.data;
  },
  (error) => {
    const { response } = error;
    if (response) {
      const { status, data } = response;
      const errorMsg = data?.error?.message || data?.message || 'Đã có lỗi xảy ra';
      const isBlobRequest = response.config?.responseType === 'blob';
      const requestUrl = response.config?.url?.split('?')[0] || '';
      const isLoginRequest = requestUrl.endsWith('/auth/login');

      if (status === 401) {
        if (isLoginRequest) {
          // Invalid credentials are handled by LoginPage. A login request must
          // never invalidate an existing session or be treated as expired JWT.
          if (data?.error?.code !== 'INVALID_CREDENTIALS') {
            message.error(errorMsg);
          }
        } else {
          localStorage.removeItem('access_token');
          localStorage.removeItem('user_info');
          message.error('Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.');
          if (!window.location.pathname.includes('/login')) {
            window.location.href = '/login';
          }
        }
      } else if (status === 403) {
        if (!isBlobRequest) message.error(errorMsg || 'Bạn không có quyền thực hiện thao tác này!');
      } else if (status === 400) {
        if (!isBlobRequest) message.error(errorMsg || 'Yêu cầu không hợp lệ.');
      } else if (status === 500) {
        if (!isBlobRequest) message.error(errorMsg || 'Lỗi máy chủ nội bộ. Vui lòng thử lại sau.');
      } else {
        if (!isBlobRequest) message.error(errorMsg);
      }
    } else {
      if (error.config?.responseType !== 'blob') {
        message.error('Không thể kết nối đến máy chủ. Vui lòng kiểm tra mạng hoặc trạng thái backend.');
      }
    }
    return Promise.reject(error);
  }
);

export default axiosClient;
