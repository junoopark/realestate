// 화면이 가질 수 있는 네 가지 상태 중 '정상'을 뺀 세 가지: 불러오는 중 · 오류 · 빈 결과.

export function Loading({ label, lines = 3 }: { label: string; lines?: number }) {
  return (
    <div className="state" role="status" aria-live="polite">
      <p className="state-label">{label}</p>
      <div className="skeleton" aria-hidden="true">
        {Array.from({ length: lines }, (_, index) => (
          <span key={index} style={{ width: `${92 - index * 14}%` }} />
        ))}
      </div>
    </div>
  )
}

export function ErrorBox({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div className="state state-error" role="alert">
      <p className="state-title">불러오지 못했습니다</p>
      <p className="state-label">{message}</p>
      <button type="button" className="button" onClick={onRetry}>
        다시 시도
      </button>
    </div>
  )
}

export function Empty({ message }: { message: string }) {
  return (
    <div className="state" role="status">
      <p className="state-title">보여 드릴 자료가 없습니다</p>
      <p className="state-label">{message}</p>
    </div>
  )
}
