import axios from 'axios'

// Vite proxies /api locally. A separate deployment may supply its public API base URL.
const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || '/api',
})

export default api
