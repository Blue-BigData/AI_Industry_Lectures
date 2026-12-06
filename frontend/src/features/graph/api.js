
import apiClient from '@/lib/apiClient'

// 전체 그래프 조회
export const getGraph = () =>
  apiClient.get('/api/graph').then((r) => r.data)

// 키워드별 연관 그래프 조회
export const getKeywordGraph = (keywordId) =>
  apiClient
    .get(`/api/graph/keywords/${keywordId}`)
    .then((r) => r.data)

// 그래프 연결 관계 저장
export const saveGraphEdges = (body) =>
  apiClient
    .post('/api/graph/edges', body)
    .then((r) => r.data)
