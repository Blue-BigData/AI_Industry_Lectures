
import apiClient from '@/lib/apiClient'

// 전시장 전체 조회
export const getExhibitions = () =>
  apiClient.get('/api/exhibitions').then((r) => r.data)

// 전시장 상세 조회
export const getExhibition = (id) =>
  apiClient.get(`/api/exhibitions/${id}`).then((r) => r.data)

// 전시장 생성
export const createExhibition = (body) =>
  apiClient.post('/api/exhibitions', body).then((r) => r.data)

// 전시장 삭제
export const deleteExhibition = (id) =>
  apiClient.delete(`/api/exhibitions/${id}`).then((r) => r.data)
