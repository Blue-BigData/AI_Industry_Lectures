
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  getPhotos,
  uploadPhoto,
  updateKeywords,
  deletePhotoKeyword,
  registerPhoto,
} from './api'

export const usePhotos = () =>
  useQuery({
    queryKey: ['photos'],
    queryFn: getPhotos,
    refetchOnMount: 'always',
  })

function refresh(qc) {
  qc.invalidateQueries({ queryKey: ['graph'] })
  qc.invalidateQueries({ queryKey: ['photos'] })
}

export function useUploadPhoto() {
  const qc = useQueryClient()

  return useMutation({
    mutationFn: uploadPhoto,
    onSuccess: () => refresh(qc),
  })
}

// 사진 메타데이터 등록
export function useRegisterPhoto() {
  const qc = useQueryClient()

  return useMutation({
    mutationFn: registerPhoto,
    onSuccess: () => refresh(qc),
  })
}

export function useUpdateKeywords() {
  const qc = useQueryClient()

  return useMutation({
    mutationFn: ({ photoId, keywords }) =>
      updateKeywords(photoId, keywords),
    onSuccess: () => refresh(qc),
  })
}

// 사진에 연결된 키워드 해제
export function useDeletePhotoKeyword() {
  const qc = useQueryClient()

  return useMutation({
    mutationFn: ({ photoId, keywordId }) =>
      deletePhotoKeyword(photoId, keywordId),
    onSuccess: () => refresh(qc),
  })
}
