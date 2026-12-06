
import {
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query'

import {
  getExhibitions,
  getExhibition,
  createExhibition,
  deleteExhibition,
} from './api'

import {
  getGuestbook,
  addGuestbook,
} from './guestbook.api'

// 전시장 목록 조회
export const useExhibitions = () =>
  useQuery({
    queryKey: ['exhibitions'],
    queryFn: getExhibitions,
  })

// 전시장 상세 조회
export const useExhibition = (id) =>
  useQuery({
    queryKey: ['exhibitions', id],
    queryFn: () => getExhibition(id),
    enabled: Boolean(id),
  })

// 전시장 생성
export function useCreateExhibition() {
  const qc = useQueryClient()

  return useMutation({
    mutationFn: createExhibition,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['exhibitions'] })
    },
  })
}

// 전시장 삭제
export function useDeleteExhibition() {
  const qc = useQueryClient()

  return useMutation({
    mutationFn: deleteExhibition,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['exhibitions'] })
      qc.invalidateQueries({ queryKey: ['guestbook'] })
    },
  })
}

// 방명록 조회
export const useGuestbook = (id) =>
  useQuery({
    queryKey: ['guestbook', id],
    queryFn: () => getGuestbook(id),
    enabled: Boolean(id),
  })

// 방명록 작성
export function useAddGuestbook(id) {
  const qc = useQueryClient()

  return useMutation({
    mutationFn: (body) => addGuestbook(id, body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['guestbook', id] })
    },
  })
}
