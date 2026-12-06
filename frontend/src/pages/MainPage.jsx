
import { useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useQueryClient } from '@tanstack/react-query'

import KeywordGraph from '@/features/graph/components/KeywordGraph'
import RelatedPanel from '@/features/graph/components/RelatedPanel'

import { useGraph } from '@/features/graph/hooks'
import { usePhotos } from '@/features/photos/hooks'
import { deletePhoto } from '@/features/photos/api'

const HIDDEN_PHOTOS_KEY = 'memoryGraphHiddenPhotos'

function getHiddenPhotoIds() {
  try {
    return JSON.parse(
      localStorage.getItem(HIDDEN_PHOTOS_KEY) || '[]',
    ).map((id) => String(id))
  } catch {
    return []
  }
}

export default function MainPage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()

  const {
    data: graphResponse,
    isLoading: graphLoading,
    isError: graphError,
  } = useGraph()

  const {
    data: photoResponse,
    isLoading: photoLoading,
    isError: photoError,
  } = usePhotos()

  const [center, setCenter] = useState(null)
  const [selectedPhoto, setSelectedPhoto] = useState(null)
  const [isDeleting, setIsDeleting] = useState(false)
  const [deleteError, setDeleteError] = useState('')

  // 숨김 사진 ID
  const hiddenPhotoIds = useMemo(
    () => new Set(getHiddenPhotoIds()),
    [],
  )

  // 사진 API 응답을 배열로 정리
  const photos = useMemo(() => {
    let result = []

    if (Array.isArray(photoResponse)) {
      result = photoResponse
    } else if (Array.isArray(photoResponse?.photos)) {
      result = photoResponse.photos
    }

    // 업로드 버튼을 누르지 않은 사진 제외
    return result.filter(
      (photo) => !hiddenPhotoIds.has(String(photo.id)),
    )
  }, [photoResponse, hiddenPhotoIds])

  // 홈에 표시할 사진 ID
  const visiblePhotoIds = useMemo(
    () => new Set(photos.map((photo) => String(photo.id))),
    [photos],
  )

  // 그래프 API 응답 변환
  const graphData = useMemo(() => {
    if (!graphResponse) {
      return {
        nodes: [],
        links: [],
      }
    }

    const nodes = []
    const links = []

    // 사진 노드: 홈에 표시할 사진만 사용
    const graphPhotos = (graphResponse.nodes || []).filter(
      (photo) => visiblePhotoIds.has(String(photo.id)),
    )

    graphPhotos.forEach((photo) => {
      nodes.push({
        id: `p:${photo.id}`,
        type: 'photo',
        photoId: photo.id,
        url: photo.thumb_url || photo.blob_url,
      })
    })

    // 사진과 키워드 연결
    const visiblePhotoKeywordEdges = (
      graphResponse.photo_keyword_edges || []
    ).filter((edge) =>
      visiblePhotoIds.has(String(edge.photo_id)),
    )

    const connectedKeywordIds = new Set()

    visiblePhotoKeywordEdges.forEach((edge) => {
      connectedKeywordIds.add(String(edge.keyword_id))

      links.push({
        source: `p:${edge.photo_id}`,
        target: `k:${edge.keyword_id}`,
        score: Number(edge.score) * 100,
      })
    })

    // 연결된 키워드 노드만 표시
    ;(graphResponse.keyword_nodes || [])
      .filter((keyword) =>
        connectedKeywordIds.has(String(keyword.id)),
      )
      .forEach((keyword) => {
        nodes.push({
          id: `k:${keyword.id}`,
          type: 'keyword',
          keywordId: keyword.id,
          label: keyword.name_ko,
          count: Number(keyword.photo_count) || 1,
        })
      })

    // 사진 간 연결: 표시되는 사진끼리만 연결
    ;(graphResponse.edges || [])
      .filter(
        (edge) =>
          visiblePhotoIds.has(String(edge.src_id)) &&
          visiblePhotoIds.has(String(edge.dst_id)),
      )
      .forEach((edge) => {
        links.push({
          source: `p:${edge.src_id}`,
          target: `p:${edge.dst_id}`,
          score: Number(edge.weight) * 100,
        })
      })

    return {
      nodes,
      links,
    }
  }, [graphResponse, visiblePhotoIds])

  const isLoading = graphLoading || photoLoading
  const isError = graphError || photoError

  // 사진 또는 키워드 노드 클릭
  const handleNodeClick = (node) => {
    setDeleteError('')

    if (node.type === 'keyword') {
      setCenter(node.label)
      setSelectedPhoto(null)
      return
    }

    if (node.type === 'photo') {
      setSelectedPhoto(node)
      setCenter(null)
    }
  }

  // 사진 삭제
  const handleDeletePhoto = async () => {
    if (!selectedPhoto?.photoId || isDeleting) return

    const confirmed = window.confirm(
      '이 사진을 삭제할까요?\n삭제하면 그래프에서도 사라집니다.',
    )

    if (!confirmed) return

    try {
      setIsDeleting(true)
      setDeleteError('')

      await deletePhoto(selectedPhoto.photoId)

      setSelectedPhoto(null)
      setCenter(null)

      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['photos'] }),
        queryClient.invalidateQueries({ queryKey: ['graph'] }),
      ])
    } catch (error) {
      console.error('사진 삭제 실패:', error)

      setDeleteError(
        error.response?.data?.message ||
        '사진 삭제에 실패했어요. 잠시 후 다시 시도해 주세요.',
      )
    } finally {
      setIsDeleting(false)
    }
  }

  if (isLoading) {
    return (
      <div className="flex h-full min-h-[500px] items-center justify-center bg-neutral-900">
        <p className="text-white">
          사진과 그래프를 불러오는 중...
        </p>
      </div>
    )
  }

  if (isError) {
    return (
      <div className="flex h-full min-h-[500px] flex-col items-center justify-center gap-3 bg-neutral-900">
        <p className="text-red-400">
          데이터를 불러오지 못했어요.
        </p>

        <p className="text-sm text-neutral-400">
          백엔드 서버와 API 연결 상태를 확인해 주세요.
        </p>
      </div>
    )
  }

  return (
    <div className="relative h-full min-h-[500px] overflow-hidden bg-neutral-900">

      {/* 사진이 없는 경우 */}
      {photos.length === 0 && (
        <div className="flex h-full flex-col items-center justify-center gap-3 text-neutral-300">
          <p>아직 사진이 없어요. 첫 사진을 올려보세요.</p>

          <Link
            to="/upload"
            className="rounded-lg bg-amber-300 px-4 py-2 font-semibold text-neutral-900"
          >
            사진 올리기
          </Link>
        </div>
      )}

      {/* 그래프 */}
      {photos.length > 0 && graphData.nodes.length > 0 && (
        <KeywordGraph
          data={graphData}
          selectedId={selectedPhoto?.id}
          onNodeClick={handleNodeClick}
        />
      )}

      {/* 그래프 데이터가 없는 경우 */}
      {photos.length > 0 && graphData.nodes.length === 0 && (
        <div className="flex h-full items-center justify-center text-neutral-300">
          그래프 데이터를 찾을 수 없어요.
        </div>
      )}

      {/* 사진 선택 시 삭제 버튼 */}
      {selectedPhoto && (
        <div className="absolute right-4 top-4 z-20 flex flex-col items-end gap-2">
          <div className="rounded-lg bg-neutral-800/95 p-3 shadow-lg">
            <p className="mb-2 text-sm text-white">
              선택한 사진을 삭제할까요?
            </p>

            <div className="flex gap-2">
              <button
                onClick={() => {
                  setSelectedPhoto(null)
                  setDeleteError('')
                }}
                disabled={isDeleting}
                className="rounded-md bg-neutral-600 px-3 py-2 text-sm text-white"
              >
                취소
              </button>

              <button
                onClick={handleDeletePhoto}
                disabled={isDeleting}
                className="rounded-md bg-red-500 px-3 py-2 text-sm font-semibold text-white disabled:opacity-50"
              >
                {isDeleting ? '삭제 중...' : '사진 삭제'}
              </button>
            </div>
          </div>

          {deleteError && (
            <p className="max-w-64 rounded-lg bg-red-900/90 p-2 text-sm text-red-200">
              {deleteError}
            </p>
          )}
        </div>
      )}

      {/* 키워드 선택 안내 */}
      {!center && !selectedPhoto && photos.length > 0 && (
        <p className="absolute bottom-4 left-1/2 z-10 -translate-x-1/2 rounded-full bg-neutral-800/90 px-4 py-2 text-sm text-neutral-200">
          사진을 누르면 삭제할 수 있고, 노란 키워드를 누르면 연결된 사진을 볼 수 있어요
        </p>
      )}

      {/* 관련 키워드 패널 */}
      {center && (
        <RelatedPanel
          key={center}
          center={center}
          photos={photos}
          onClose={() => setCenter(null)}
          onStart={(keywords) => {
            navigate('/exhibitions/new', {
              state: {
                keywords,
              },
            })
          }}
        />
      )}

    </div>
  )
}
