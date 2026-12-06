
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  getPhotos,
  uploadPhoto,
  updateKeywords,
  deletePhotoKeyword,
  registerPhoto,
} from './api'

export const HIDDEN_PHOTOS_KEY = 'memoryGraphHiddenPhotos'

// 숨김 사진 목록 가져오기
export function getHiddenPhotoIds() {
  try {
    const saved = JSON.parse(
      localStorage.getItem(HIDDEN_PHOTOS_KEY) || '[]',
    )

    return Array.isArray(saved) ? saved : []
  } catch (error) {
    console.error('숨김 사진 목록 조회 실패:', error)
    return []
  }
}

// 사진 숨기기
export function hidePhoto(photoId) {
  if (!photoId) return

  const hiddenIds = getHiddenPhotoIds()

  if (!hiddenIds.includes(String(photoId))) {
    hiddenIds.push(String(photoId))
  }

  localStorage.setItem(
    HIDDEN_PHOTOS_KEY,
    JSON.stringify(hiddenIds),
  )
}

// 사진 숨김 해제
export function showPhoto(photoId) {
  if (!photoId) return

  const hiddenIds = getHiddenPhotoIds()
  const nextIds = hiddenIds.filter(
    (id) => String(id) !== String(photoId),
  )

  localStorage.setItem(
    HIDDEN_PHOTOS_KEY,
    JSON.stringify(nextIds),
  )
}

// 사진 전체 조회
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

// 사진 업로드
export function useUploadPhoto() {
  const qc = useQueryClient()

  return useMutation({
    mutationFn: uploadPhoto,

    onSuccess: (data) => {
      // 업로드 직후에는 홈 그래프에서 숨김
      if (data?.id) {
        hidePhoto(data.id)
      }

      refresh(qc)
    },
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

// 키워드 수정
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
