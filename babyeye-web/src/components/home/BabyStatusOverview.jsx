import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Clock3 } from 'lucide-react'
import { analysisDate, analysisTime, babyStatus, formatAnalysisTime, score } from '../../utils/babyStatus'
import CareContextNote from '../care/CareContextNote'

const themes = {
  stable: { accent: '#059669', tint: '#ECFDF5', border: '#A7F3D0' },
  feeding: { accent: '#B45309', tint: '#FFFBEB', border: '#FDE68A' },
  care: { accent: '#C2410C', tint: '#FFF7ED', border: '#FED7AA' },
  sleep: { accent: '#B45309', tint: '#FFF7ED', border: '#FED7AA' },
  unknown: { accent: '#2563EB', tint: '#EFF6FF', border: '#BFDBFE' },
}

function StatusGauge({ state, value, theme }) {
  return <svg viewBox="0 0 112 112" className="h-20 w-20 shrink-0 min-[360px]:h-28 min-[360px]:w-28" role="img" aria-label={value == null ? '예측 점수 확인 중' : `예측 점수 ${value}%`}>
    <circle cx="56" cy="56" r="48" fill="none" stroke="#CBD5E1" strokeOpacity=".5" strokeWidth="6"/>
    {value != null && <circle cx="56" cy="56" r="48" fill="none" stroke={theme.accent} strokeWidth="6" strokeLinecap="round" pathLength="100" strokeDasharray={`${value} 100`} transform="rotate(-90 56 56)"/>}
    <circle cx="56" cy="56" r="39" fill={theme.tint}/>
    <g stroke="#F7D9B3" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
      <circle cx="31" cy="59" r="5" fill="#F7D9B3"/><circle cx="81" cy="59" r="5" fill="#F7D9B3"/>
      <ellipse cx="56" cy="58" rx="25" ry="26" fill="#F7D9B3" stroke="none"/>
      <path d="M53 33q-4-10 4-10q7 1 2 7" fill="none"/>
    </g>
    <g fill="none" stroke="#654836" strokeWidth="2.5" strokeLinecap="round">
      {state === 'sleep' ? <><path d="M41 56q4 4 8 0M63 56q4 4 8 0"/><ellipse cx="56" cy="70" rx="3" ry="4"/></> : state === 'care' ? <><path d="m41 51 8 3m14 0 8-3M42 59h4m20 0h4M50 73q6-6 12 0"/></> : <><path d="M43 55v3m26-3v3"/>{state === 'feeding' ? <ellipse cx="56" cy="70" rx="4" ry="5"/> : <path d="M49 68q7 9 14 0"/>}</>}
    </g>
    <ellipse cx="39" cy="65" rx="5" ry="3" fill="#EFAB99" opacity=".7"/><ellipse cx="73" cy="65" rx="5" ry="3" fill="#EFAB99" opacity=".7"/>
    {state === 'sleep' && <text x="82" y="33" fill={theme.accent} fontSize="13" fontWeight="bold">z</text>}
  </svg>
}

function AnalysisTimestamp({ time }) {
  const [now, setNow] = useState(Date.now)
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [])
  const date = analysisDate(time)
  const elapsed = date ? Math.max(0, Math.floor((now - date.getTime()) / 1000)) : null
  const ago = elapsed == null ? null : elapsed < 60 ? `${elapsed}초 전` : elapsed < 3600 ? `${Math.floor(elapsed / 60)}분 전` : elapsed < 86400 ? `${Math.floor(elapsed / 3600)}시간 전` : `${Math.floor(elapsed / 86400)}일 전`
  return <div key={time} className="analysis-timestamp mb-5 rounded-2xl border border-slate-200 bg-slate-50 px-3 py-3">
    <div className="mb-1 flex items-center justify-between gap-2 text-xs"><span className="flex items-center gap-1.5 font-semibold text-slate-600"><Clock3 size={14}/>대표 상태 분석 시각</span>{ago && <span className="rounded-full bg-white px-2 py-1 font-semibold tabular-nums text-slate-600">{ago}</span>}</div>
    <time dateTime={date?.toISOString()} className="text-sm font-semibold tabular-nums text-slate-800">{date ? date.toLocaleString('ko-KR', {year:'numeric',month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit'}) + ' 분석' : formatAnalysisTime(time)}</time>
  </div>
}

export default function BabyStatusOverview({ result, loading, unavailable }) {
  const status = babyStatus(result), time = analysisTime(result)
  const confidence = result?.aggregationPending ? null : score(result?.confidence)
  const theme = themes[status.key] || themes.unknown
  const seen = new Set([status.key])
  const alternatives = (result?.topPredictions?.length ? result.topPredictions : result?.top_predictions || []).filter(item => score(item.confidence) != null).filter(item => { const key = babyStatus(item).key; if (seen.has(key)) return false; seen.add(key); return true }).sort((a, b) => Number(b.confidence) - Number(a.confidence)).slice(0, 1)
  return <section id="baby-status" aria-label="최근 아기 상태" style={{ '--status-accent': theme.accent, '--status-tint': theme.tint, '--status-border': theme.border }} className="scroll-mt-5 rounded-3xl border border-[var(--status-border)] bg-white p-5 text-slate-900 shadow-[0_8px_28px_rgba(15,23,42,0.05)]">
    {result ? <>
      <AnalysisTimestamp time={time}/>
      <div className="flex items-center justify-between gap-2">
        <div className="min-w-0 flex-1"><div aria-label="대표 상태" className="flex flex-wrap items-baseline gap-x-1.5 gap-y-1"><h2 className="text-2xl font-bold tracking-tight min-[360px]:text-3xl text-slate-900">{status.label}</h2><span className="text-base font-semibold tabular-nums text-[var(--status-accent)]">{result.aggregationPending ? '평균 확인 중' : confidence == null ? '점수 없음' : confidence + '%'}</span></div></div>
        <StatusGauge state={status.key} value={confidence} theme={theme}/>
      </div>
      {!alternatives[0] && !result.aggregationPending && <p className="mt-3 text-xs text-slate-500">다른 상태의 3회 평균을 계산할 점수 기록이 없어요.</p>}
      {alternatives[0] && <div aria-label="다른 예측 상태" className="mb-5 mt-4 inline-flex items-center gap-2 rounded-full border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-600"><span>{babyStatus(alternatives[0]).label}</span>{!result.aggregationPending && score(alternatives[0].confidence) != null && <span className="font-semibold tabular-nums">{score(alternatives[0].confidence)}%</span>}</div>}

    </> : <div className="py-3"><p className="text-sm font-semibold text-slate-800">{loading ? '분석 상태를 확인하고 있어요' : unavailable ? '대표 상태를 불러오지 못했어요' : '3회 연속 감지 대기 중'}</p><p className="mt-2 text-xs leading-5 text-slate-600">{unavailable ? '연결 상태를 확인하고 다시 시도해주세요.' : '같은 상태가 3회 연속 감지되면 해당 3건의 평균 점수를 표시해요.'}</p>{!loading && <Link to="/camera-host" className="mt-4 inline-flex rounded-xl border border-blue-200 bg-blue-50 px-4 py-3 text-sm font-semibold text-blue-700">홈캠 분석 시작</Link>}</div>}
    <CareContextNote light context={result?.careContext}/>
  </section>
}
