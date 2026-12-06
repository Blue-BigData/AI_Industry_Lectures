
import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import {
  useUploadPhoto,
  useUpdateKeywords,
  showPhoto,
} from '@/features/photos/hooks'
import { useNavigate } from 'react-router-dom'

const HARMFUL_MESSAGE = `이 사진은 업로드할 수 없어요.
AI가 사진을 자동으로 검사한 결과, 폭력적이거나 선정적인 내용 등이 포함되었을 수 있다고 판단했어요.
차단된 사진은 저장되지 않아요.`

const CONFIRMED_KEYWORDS_KEY = 'memoryGraphConfirmedKeywords'

export default function UploadPage() {
  const queryClient = useQueryClient()
  const upload = useUploadPhoto()
  const update = useUpdateKeywords()
  const nav = useNavigate()

  const [photo, setPhoto] = useState(null)
  const [text, setText] = useState('')
  const [confirmed, setConfirmed] = useState(false)

  // AI 키워드 최대 3개
  const allKeywords = photo?.keywords ?? []

  const aiKeywords = allKeywords
    .filter((k) => k.source !== 'user')
    .slice(0, 3)

  // 사용자 키워드 최대 1개
  const userKeywords = allKeywords
    .filter((k) => k.source === 'user')
    .slice(0, 1)

  const mine = userKeywords[0]
  const isRejected = photo?.moderation === 'rejected'

  // 사진 선택
  const handleFile = (e) => {
    const file = e.target.files?.[0]

    if (!file) return

    setPhoto(null)
    setText('')
    setConfirmed(false)

    upload.reset()
    update.reset()

    upload.mutate(file, {
      onSuccess: (data) => {
        setPhoto(data)
      },
    })

    e.target.value = ''
  }

  // 키워드 수정
  const save = (next) => {
    if (!photo?.id || isRejected || confirmed) return

    update.mutate(
      {
        photoId: photo.id,
        keywords: next,
      },
      {
        onSuccess: (data) => {
          setPhoto((prev) => ({
            ...prev,
            ...(data ?? {}),
            keywords: data?.keywords ?? next,
          }))
        },
      },
    )
  }

  // AI 키워드 삭제
  const removeKeyword = (keywordText) => {
    const next = [
      ...aiKeywords.filter((k) => k.text !== keywordText),
      ...userKeywords,
    ]

    save(next)
  }

  // 사용자 키워드 추가 및 수정
  const addMine = () => {
    const value = text.trim().replace(/^#/, '')

    if (!value || confirmed) return

    const next = [
      ...aiKeywords,
      {
        text: value,
        score: 100,
        source: 'user',
      },
    ]

    save(next)
    setText('')
  }

  // 업로드 버튼 클릭
  const handleConfirmUpload = async () => {
    if (!photo?.id || isRejected || update.isPending) return

    // 업로드 화면에 실제 표시된 키워드만 가져오기
    const confirmedKeywords = [
      ...aiKeywords,
      ...userKeywords,
    ]
      .map((keyword) => String(keyword.text || '').trim())
      .filter((keyword) => keyword.length > 0)

    // 중복 키워드 제거
    const uniqueKeywords = [...new Set(confirmedKeywords)]

    // 사진 ID별 확정 키워드 저장
    try {
      const saved = JSON.parse(
        localStorage.getItem(CONFIRMED_KEYWORDS_KEY) || '{}',
      )

      saved[String(photo.id)] = uniqueKeywords

      localStorage.setItem(
        CONFIRMED_KEYWORDS_KEY,
        JSON.stringify(saved),
      )
    } catch (error) {
      console.error('확정 키워드 저장 실패:', error)
      return
    }

    // 숨김 해제하여 홈 그래프에 표시
    showPhoto(photo.id)

    setConfirmed(true)

    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['photos'] }),
      queryClient.invalidateQueries({ queryKey: ['graph'] }),
    ])
  }

  // 유해성 오류 판별
  const responseMessage = String(
    upload.error?.response?.data?.message ??
    upload.error?.response?.data?.detail ??
    '',
  ).toLowerCase()

  const isHarmfulError =
    responseMessage.includes('harmful') ||
    responseMessage.includes('violence') ||
    responseMessage.includes('violent') ||
    responseMessage.includes('sexual') ||
    responseMessage.includes('moderation') ||
    responseMessage.includes('rejected') ||
    responseMessage.includes('유해') ||
    responseMessage.includes('폭력') ||
    responseMessage.includes('선정') ||
    responseMessage.includes('차단')

  const uploadErrorMessage = isHarmfulError
    ? HARMFUL_MESSAGE
    : upload.error?.response?.data?.message ??
      upload.error?.response?.data?.detail ??
      '사진 업로드에 실패했어요. 다시 시도해 주세요.'

  return (
    <div className="mx-auto max-w-4xl p-6">
      <h1 className="mb-6 text-2xl font-bold">
        사진 올리기
      </h1>

      <div className="grid gap-6 md:grid-cols-2">
        {/* 사진 선택 및 미리보기 */}
        <label className="flex min-h-80 cursor-pointer items-center justify-center overflow-hidden rounded-xl border-2 border-dashed border-neutral-600 hover:bg-neutral-800/50">
          {photo?.url || photo?.blob_url || photo?.thumb_url ? (
            <img
              src={photo.url || photo.blob_url || photo.thumb_url}
              alt="선택한 사진"
              className="h-full max-h-96 w-full object-cover"
            />
          ) : (
            <span className="text-sm text-neutral-400">
              {upload.isPending
                ? 'AI가 사진을 분석하고 있어요...'
                : '공유하고 싶은 사진 1장 선택'}
            </span>
          )}

          <input
            type="file"
            accept="image/*"
            className="hidden"
            onChange={handleFile}
            disabled={upload.isPending}
          />
        </label>

        <div className="space-y-5 rounded-xl bg-neutral-800 p-5">
          {/* 업로드 오류 */}
          {upload.isError && (
            <div className="space-y-3">
              <p className="whitespace-pre-line rounded-lg bg-red-900/60 px-3 py-3 text-sm leading-6 text-red-200">
                {uploadErrorMessage}
              </p>

              <label className="block cursor-pointer rounded-lg bg-amber-300 py-3 text-center font-semibold text-neutral-900">
                다른 사진 업로드하기
                <input
                  type="file"
                  accept="image/*"
                  className="hidden"
                  onChange={handleFile}
                />
              </label>
            </div>
          )}

          {update.isError && (
            <p className="text-sm text-red-400">
              키워드 수정에 실패했어요.
            </p>
          )}

          {/* 분석 중 */}
          {upload.isPending && (
            <p className="text-sm text-neutral-300">
              AI가 키워드를 추천하고 유해성을 검사하고 있어요.
            </p>
          )}

          {/* 사진 선택 전 */}
          {!photo && !upload.isPending && !upload.isError && (
            <p className="text-sm text-neutral-400">
              사진을 선택하면 AI가 키워드를 추천해 줘요.
            </p>
          )}

          {/* 분석 성공 */}
          {photo && (
            <>
              {isRejected ? (
                <>
                  <p className="whitespace-pre-line rounded-lg bg-red-900/60 px-3 py-3 text-sm leading-6 text-red-200">
                    {HARMFUL_MESSAGE}
                  </p>

                  <label className="block cursor-pointer rounded-lg bg-amber-300 py-3 text-center font-semibold text-neutral-900">
                    다른 사진 업로드하기
                    <input
                      type="file"
                      accept="image/*"
                      className="hidden"
                      onChange={handleFile}
                    />
                  </label>
                </>
              ) : (
                <>
                  {/* AI 키워드 */}
                  <div>
                    <p className="mb-2 font-semibold">
                      AI 키워드{' '}
                      <span className="text-xs font-normal text-neutral-400">
                        최대 3개
                      </span>
                    </p>

                    <div className="flex flex-wrap gap-2">
                      {aiKeywords.map((k) => (
                        <span
                          key={k.text}
                          className="inline-flex items-center gap-1.5 rounded-full bg-amber-200 px-3 py-1.5 text-sm text-neutral-900"
                        >
                          #{k.text}

                          {!confirmed && (
                            <button
                              onClick={() => removeKeyword(k.text)}
                              disabled={update.isPending}
                              className="font-bold opacity-60 hover:opacity-100"
                            >
                              ×
                            </button>
                          )}
                        </span>
                      ))}
                    </div>
                  </div>

                  {/* 사용자 키워드 */}
                  <div>
                    <p className="mb-2 font-semibold">
                      내 키워드 {mine ? '수정' : '추가'}{' '}
                      <span className="text-xs font-normal text-neutral-400">
                        (선택, 1개)
                      </span>
                    </p>

                    {/* 추가된 사용자 키워드 태그 */}
                    {mine && (
                      <div className="mb-3 flex flex-wrap gap-2">
                        <span className="inline-flex items-center gap-1.5 rounded-full bg-green-200 px-3 py-1.5 text-sm text-neutral-900">
                          #{mine.text}

                          {!confirmed && (
                            <button
                              onClick={() => setText(mine.text)}
                              className="font-bold opacity-60 hover:opacity-100"
                            >
                              수정
                            </button>
                          )}
                        </span>
                      </div>
                    )}

                    {!confirmed && (
                      <div className="flex gap-2">
                        <input
                          value={text}
                          onChange={(e) => setText(e.target.value)}
                          onKeyDown={(e) => {
                            if (e.key === 'Enter') {
                              e.preventDefault()
                              addMine()
                            }
                          }}
                          maxLength={10}
                          placeholder="예: 하와이"
                          className="min-w-0 flex-1 rounded bg-neutral-900 px-3 py-2 text-sm outline-none"
                        />

                        <button
                          onClick={addMine}
                          disabled={update.isPending || !text.trim()}
                          className="rounded bg-amber-300 px-4 text-sm font-semibold text-neutral-900 disabled:opacity-50"
                        >
                          {mine ? '수정' : '추가'}
                        </button>
                      </div>
                    )}
                  </div>

                  <div className="rounded-lg bg-green-900/60 px-3 py-2 text-sm text-green-200">
                    유해성 검사 통과
                  </div>

                  {/* 업로드 완료 */}
                  {confirmed ? (
                    <div className="space-y-3">
                      <p className="rounded-lg bg-green-900/60 px-3 py-3 text-center text-sm text-green-200">
                        사진 업로드가 완료되었어요. 홈 그래프에 반영됩니다.
                      </p>

                      <button
                        onClick={() => nav('/')}
                        className="w-full rounded-lg bg-amber-300 py-3 font-semibold text-neutral-900"
                      >
                        홈으로 가기
                      </button>

                      <label className="block w-full cursor-pointer rounded-lg border border-amber-300 py-3 text-center font-semibold text-amber-300">
                        다른 사진 업로드하기

                        <input
                          type="file"
                          accept="image/*"
                          className="hidden"
                          onChange={handleFile}
                        />
                      </label>
                    </div>
                  ) : (
                    <button
                      onClick={handleConfirmUpload}
                      disabled={update.isPending}
                      className="w-full rounded-lg bg-amber-300 py-3 font-semibold text-neutral-900 disabled:opacity-50"
                    >
                      업로드
                    </button>
                  )}
                </>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  )
}
