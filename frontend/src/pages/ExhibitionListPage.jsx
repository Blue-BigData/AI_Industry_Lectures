
import { useState, useEffect } from 'react'
import { Link } from 'react-router-dom'
import DoorCard from '@/features/exhibitions/components/DoorCard'
import { useExhibitions } from '@/features/exhibitions/hooks'
import { usePhotos } from '@/features/photos/hooks'
import { getVisited } from '@/lib/visited'

const STORAGE_KEY = 'hiddenExhibitions'

export default function ExhibitionListPage() {
  const { data: exhibitionResponse = [], isLoading, isError } = useExhibitions()
  const { data: photoResponse = [] } = usePhotos()

  const exhibitions = Array.isArray(exhibitionResponse)
    ? exhibitionResponse
    : exhibitionResponse?.exhibitions || []

  const photos = Array.isArray(photoResponse)
    ? photoResponse
    : photoResponse?.photos || []

  // 삭제한 전시장 ID 저장
  const [hiddenIds, setHiddenIds] = useState(() => {
    try {
      return JSON.parse(localStorage.getItem(STORAGE_KEY) || '[]')
    } catch {
      return []
    }
  })

  // 삭제 목록 localStorage에 저장
  useEffect(() => {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(hiddenIds))
  }, [hiddenIds])

  // 삭제하지 않은 전시장만 표시
  const visibleExhibitions = exhibitions.filter(
    (e) => !hiddenIds.includes(String(e.id))
  )

  const visited = getVisited().filter((id) =>
    visibleExhibitions.some((e) => String(e.id) === String(id))
  )

  const percent = visibleExhibitions.length
    ? Math.round((visited.length / visibleExhibitions.length) * 100)
    : 0

  // 이미지 파일 이름 추출
  const getFileName = (url) => {
    if (!url) return ''
    return url.split('/').pop().split('?')[0]
  }

  // 전시장 대표 사진 연결
  const getExhibitionCover = (exhibition) => {
    const coverUrl =
      exhibition.cover_thumb_url ||
      exhibition.cover ||
      ''

    const coverPhotoId =
      exhibition.cover_photo_id ||
      exhibition.coverPhotoId

    let photo = photos.find(
      (p) => String(p.id) === String(coverPhotoId)
    )

    if (!photo && coverUrl) {
      const coverFileName = getFileName(coverUrl)

      photo = photos.find(
        (p) =>
          getFileName(p.thumb_url) === coverFileName ||
          getFileName(p.blob_url) === coverFileName
      )
    }

    return photo?.thumb_url || photo?.blob_url || coverUrl
  }

  // 전시장 삭제
  const deleteExhibition = (id) => {
    const confirmed = window.confirm(
      '이 전시장을 목록에서 삭제할까요?\n실제 서버 데이터는 삭제되지 않습니다.'
    )

    if (!confirmed) return

    setHiddenIds((prev) => [
      ...new Set([...prev, String(id)])
    ])
  }

  return (
    <div className="min-h-full bg-gradient-to-b from-stone-900 via-stone-800 to-stone-950">
      <div className="mx-auto max-w-6xl px-6 py-10">

        {/* 상단 제목 */}
        <header className="mb-12 flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="mb-2 font-display text-sm uppercase tracking-[0.4em] text-[#c9ad73]">
              Gallery Hall
            </p>

            <h1 className="font-ko text-4xl font-semibold tracking-wide text-[#f4efe6]">
              전시장 모아보기
            </h1>

            <p className="mt-3 text-sm text-stone-400">
              문을 열고 들어가 친구들의 전시를 구경해요. 다녀온 전시장에는 깃발이 꽂혀요.
            </p>
          </div>

          {/* 방문 진행률 */}
          <div className="w-52">
            <div className="mb-1 flex justify-between text-xs text-stone-400">
              <span>방문한 전시장</span>
              <span>
                {visited.length}/{visibleExhibitions.length}
              </span>
            </div>

            <div className="h-1.5 rounded-full bg-stone-700">
              <div
                className="h-1.5 rounded-full bg-amber-300 transition-all"
                style={{ width: `${percent}%` }}
              />
            </div>
          </div>
        </header>

        {/* 로딩 */}
        {isLoading && (
          <p className="text-stone-300">불러오는 중...</p>
        )}

        {/* 오류 */}
        {isError && (
          <p className="text-red-400">
            전시장을 불러오지 못했어요.
          </p>
        )}

        {/* 전시장이 없을 때 */}
        {!isLoading && !isError && visibleExhibitions.length === 0 && (
          <div className="rounded-2xl border border-dashed border-stone-600 py-20 text-center">
            <p className="mb-4 text-stone-300">
              아직 열린 전시장이 없어요.
            </p>

            <Link
              to="/"
              className="rounded-lg bg-amber-300 px-5 py-2.5 font-semibold text-neutral-900"
            >
              홈에서 첫 전시장 만들기
            </Link>
          </div>
        )}

        {/* 전시장 목록 */}
        <div className="grid grid-cols-[repeat(auto-fill,minmax(13rem,1fr))] justify-items-center gap-x-8 gap-y-16">
          {visibleExhibitions.map((exhibition) => (
            <div
              key={exhibition.id}
              className="flex flex-col items-center"
            >
              <DoorCard
                exhibition={{
                  ...exhibition,
                  cover: getExhibitionCover(exhibition),
                }}
                visited={visited.some(
                  (id) => String(id) === String(exhibition.id)
                )}
              />

              {/* 삭제 버튼 */}
              <button
                type="button"
                onClick={() => deleteExhibition(exhibition.id)}
                className="mt-3 rounded-md border border-red-400/40 px-4 py-1.5 text-xs text-red-300 transition hover:bg-red-500/20 hover:text-red-200"
              >
                전시장 삭제
              </button>
            </div>
          ))}
        </div>
      </div>

      {/* 바닥 */}
      <div className="h-16 bg-[repeating-linear-gradient(90deg,#451a03_0,#451a03_72px,#341301_72px,#341301_74px)] shadow-[inset_0_12px_20px_-8px_rgba(0,0,0,0.8)]" />
    </div>
  )
}
