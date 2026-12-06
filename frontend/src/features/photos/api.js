
import apiClient from '@/lib/apiClient'

const MOCK = import.meta.env.VITE_USE_MOCK === 'true'

// 목업 전용: 이미지 크기 줄이기
const resizeToDataUrl = (file, max = 600) =>
  new Promise((resolve, reject) => {
    const fail = () => {
      reject(
        Object.assign(new Error('unsupported image'), {
          response: {
            status: 415,
            data: {
              message: '지원하지 않는 사진 형식이에요. JPG나 PNG로 올려주세요.',
            },
          },
        }),
      )
    }

    const reader = new FileReader()

    reader.onload = () => {
      const img = new Image()

      img.onload = () => {
        const s = Math.min(1, max / Math.max(img.width, img.height))
        const c = document.createElement('canvas')

        c.width = Math.round(img.width * s)
        c.height = Math.round(img.height * s)

        c.getContext('2d').drawImage(img, 0, 0, c.width, c.height)

        resolve(c.toDataURL('image/jpeg', 0.8))
      }

      img.onerror = fail
      img.src = reader.result
    }

    reader.onerror = fail
    reader.readAsDataURL(file)
  })

// 사진 파일 업로드
export const uploadPhoto = async (file, options = {}) => {
  if (MOCK) {
    const image = await resizeToDataUrl(file)

    return apiClient
      .post('/api/photos', { image })
      .then((r) => r.data)
  }

  const formData = new FormData()

  formData.append('file', file)

  if (options.nickname) {
    formData.append('nickname', options.nickname)
  }

  if (options.keywords) {
    formData.append(
      'keywords',
      Array.isArray(options.keywords)
        ? options.keywords.join(',')
        : options.keywords,
    )
  }

  if (options.auto_analyze !== undefined) {
    formData.append('auto_analyze', String(options.auto_analyze))
  }

  return apiClient
    .post('/api/photos', formData)
    .then((r) => r.data)
}

// 사진 메타데이터 등록
export const registerPhoto = (body) =>
  apiClient
    .post('/api/photos/register', body)
    .then((r) => r.data)

// 사진 전체 조회
export const getPhotos = () =>
  apiClient.get('/api/photos').then((r) => r.data)

// 사진 상세 조회
export const getPhoto = (photoId) =>
  apiClient.get(`/api/photos/${photoId}`).then((r) => r.data)

// 사진 삭제
export const deletePhoto = (photoId) =>
  apiClient.delete(`/api/photos/${photoId}`)

// 사진 키워드 수정
export const updateKeywords = (photoId, keywords) =>
  apiClient
    .patch(`/api/photos/${photoId}/keywords`, { keywords })
    .then((r) => r.data)

// 사진에 연결된 키워드 해제
export const deletePhotoKeyword = (photoId, keywordId) =>
  apiClient
    .delete(`/api/photos/${photoId}/keywords/${keywordId}`)
    .then((r) => r.data)

// 관련 사진 조회
export const getRelatedPhotos = (photoId) =>
  apiClient
    .get(`/api/photos/${photoId}/related`)
    .then((r) => r.data)
