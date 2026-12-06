
import {
  useQuery,
  useMutation,
  useQueryClient,
} from '@tanstack/react-query'

import {
  getGraph,
  getKeywordGraph,
  saveGraphEdges,
} from './api'

// 전체 그래프 조회
export function useGraph() {
  return useQuery({
    queryKey: ['graph'],
    queryFn: getGraph,
    refetchOnMount: 'always',
  })
}

// 키워드별 연관 그래프 조회
export function useKeywordGraph(keywordId) {
  return useQuery({
    queryKey: ['graph', 'keyword', keywordId],
    queryFn: () => getKeywordGraph(keywordId),
    enabled: Boolean(keywordId),
  })
}

// 그래프 연결 관계 저장
export function useSaveGraphEdges() {
  const qc = useQueryClient()

  return useMutation({
    mutationFn: saveGraphEdges,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['graph'] })
      qc.invalidateQueries({ queryKey: ['photos'] })
    },
  })
}
