
import { useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'

import KeywordGraph from '@/features/graph/components/KeywordGraph'
import RelatedPanel from '@/features/graph/components/RelatedPanel'

import { useGraph } from '@/features/graph/hooks'
import { usePhotos } from '@/features/photos/hooks'

export default function MainPage() {
  const navigate = useNavigate()

  // 실제 백엔드 그래프 API
  const {
    data: graphResponse,
    isLoading: graphLoading,
    isError: graphError,
  } = useGraph()

  // 실제 백엔드 사진 API
  const {
    data: photoResponse,
    isLoading: photoLoading,
    isError: photoError,
  } = usePhotos()

  const [center, setCenter] = useState(null)

  // 사진 API 응답을 배열로 정리
  const photos = useMemo(() => {
    if (Array.isArray(photoResponse)) {
      return photoResponse
    }

    if (Array.isArray(photoResponse?.photos)) {
      return photoResponse.photos
    }

    return []
  }, [photoResponse])

  // 그래프 API 응답을 기존 KeywordGraph 형식으로 변환
  const graphData = useMemo(() => {
    if (!graphResponse) {
      return {
        nodes: [],
        links: [],
      }
    }

    const nodes = []
    const links = []

    // 1. 사진 노드 생성
    ;(graphResponse.nodes || []).forEach((photo) => {
      nodes.push({
        id: `p:${photo.id}`,
        type: 'photo',
        photoId: photo.id,
        url: photo.thumb_url || photo.blob_url,
      })
    })

    // 2. 키워드 노드 생성
    ;(graphResponse.keyword_nodes || []).forEach((keyword) => {
      nodes.push({
        id: `k:${keyword.id}`,
        type: 'keyword',
        keywordId: keyword.id,
        label: keyword.name_ko,
        count: Number(keyword.photo_count) || 1,
      })
    })

    // 3. 사진과 키워드 연결
    ;(graphResponse.photo_keyword_edges || []).forEach((edge) => {
      links.push({
        source: `p:${edge.photo_id}`,
        target: `k:${edge.keyword_id}`,
        score: Number(edge.score) * 100,
      })
    })

    // 4. 사진 간 연결 (현재 백엔드 응답에서는 빈 배열)
    ;(graphResponse.edges || []).forEach((edge) => {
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
  }, [graphResponse])

  const isLoading = graphLoading || photoLoading
  const isError = graphError || photoError

  // 로딩 화면
  if (isLoading) {
    return (
      <div className="flex h-full min-h-[500px] items-center justify-center bg-neutral-900">
        <p className="text-white">사진과 그래프를 불러오는 중...</p>
      </div>
    )
  }

  // 오류 화면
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

      {/* 그래프 표시 */}
      {photos.length > 0 && graphData.nodes.length > 0 && (
        <KeywordGraph
          data={graphData}
          onNodeClick={(node) => {
            if (node.type === 'keyword') {
              setCenter(node.label)
            }
          }}
        />
      )}

      {/* 그래프 데이터가 없는 경우 */}
      {photos.length > 0 && graphData.nodes.length === 0 && (
        <div className="flex h-full items-center justify-center text-neutral-300">
          그래프 데이터를 찾을 수 없어요.
        </div>
      )}

      {/* 키워드 선택 안내 */}
      {!center && photos.length > 0 && (
        <p className="absolute bottom-4 left-1/2 z-10 -translate-x-1/2 rounded-full bg-neutral-800/90 px-4 py-2 text-sm text-neutral-200">
          노란 키워드를 누르면 연결된 키워드를 볼 수 있어요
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
