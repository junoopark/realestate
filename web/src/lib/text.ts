/** 검색: 띄어 쓴 낱말이 모두 들어 있으면 맞는 것으로 본다 (대소문자 구분 없음). */
export function matches(haystack: string, query: string): boolean {
  const text = haystack.toLowerCase()
  return query.toLowerCase().split(/\s+/).filter(Boolean).every((word) => text.includes(word))
}
