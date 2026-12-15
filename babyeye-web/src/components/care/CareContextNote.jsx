import { useEffect, useState } from 'react'
import { ChevronDown, ChevronRight, MoonStar } from 'lucide-react'
import { Navigate, useSearchParams } from 'react-router-dom'
import QuickCareDialog from './QuickCareDialog'
import { apiGet } from '../../api/client'
import { getAccessToken } from '../../api/authToken'
import { careTime } from '../../utils/careTime'
export default function CareContextNote({ context, light=false }) {
  const [open,setOpen]=useState(null),[notice,setNotice]=useState('')
  const [latest,setLatest]=useState(null),[revision,setRevision]=useState(0)
  useEffect(()=>{
    const controller=new AbortController(),token=getAccessToken()
    apiGet('/api/care/summary',{signal:controller.signal}).then(value=>{
      if(!controller.signal.aborted&&token===getAccessToken())setLatest(value)
    }).catch(()=>{})
    return()=>controller.abort()
  },[revision])
  const [params,setParams]=useSearchParams()
  const requested=params.get('care')
  const panel=['input','history'].includes(requested)?requested:open
  function close(){setOpen(null);setRevision(value=>value+1);if(requested){const next=new URLSearchParams(params);next.delete('care');setParams(next,{replace:true})}}
  const showContext=context && context.reason !== 'snapshot_missing'
  const reasons = { child_age_missing:'아이 월령을 입력하면 육아 기록을 판단에 참고할 수 있어요.', age_timing_not_supported:'현재 월령은 시간 기록으로 AI 점수를 보정하지 않아요.', parent_disabled:'육아 기록 참고가 꺼져 있어요.', no_records:'참고할 육아 기록이 아직 없어요.',
    capture_time_unknown:'촬영 시각을 확인하지 못해 육아 기록은 참고하지 않았어요.', capture_time_out_of_range:'촬영 시각에 맞는 기록을 참고하지 않았어요.' }
  if(requested==='settings')return <Navigate to="/settings/child" replace/>
  return <div className={light?'mt-3':'mt-3 rounded-2xl bg-white p-3'}>
    <button type="button" onClick={()=>{setNotice('');setOpen('input')}} className="group flex min-h-16 w-full items-center gap-3 rounded-2xl border border-[var(--status-border,#BFDBFE)] bg-[var(--status-tint,#EFF6FF)] px-3 py-4 text-left text-sm font-semibold text-slate-800 shadow-sm transition hover:brightness-110 active:scale-[0.99] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-300"><span aria-hidden="true" className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-white/80 text-[var(--status-accent,#2563EB)]"><MoonStar size={22}/></span><span className="min-w-0 flex-1 break-keep">더 정확하게 판단하기</span><ChevronRight aria-hidden="true" size={18} className="shrink-0 text-[var(--status-accent,#2563EB)] transition-transform group-hover:translate-x-0.5"/></button>
    {notice&&<p role="status" className="mt-2 text-xs text-emerald-700">{notice}</p>}
    {(latest?.context?.lastMealAt||latest?.context?.lastSleepEndedAt)&&<div aria-label="최근 저장한 시간 기록" className="mt-3 space-y-1 rounded-xl border border-slate-200 bg-slate-50 px-3 py-3 text-xs leading-5 text-slate-600">
      <p className="font-semibold text-slate-700">최근 저장한 기록</p>
      {latest.context.lastMealAt&&<p>최근 식사: {careTime(latest.context.lastMealAt)}</p>}
      {latest.context.lastSleepEndedAt&&<p>최근 기상: {careTime(latest.context.lastSleepEndedAt)}</p>}
      {latest.context.recordFreshness?.feeding==='expired'&&<p>식사 기록이 6시간 이상 지났어요. 새로 입력하기 전에는 판단에 반영하지 않아요.</p>}
      {latest.context.recordFreshness?.sleep==='expired'&&<p>기상 기록이 8시간 이상 지났어요. 새로 입력하기 전에는 판단에 반영하지 않아요.</p>}
      <p>{latest.contextEnabled===false?'기록 참고가 꺼져 있어요. 설정에서 켜주세요.':'유효한 기록은 다음 분석부터 참고해요. 이전 분석 결과는 바뀌지 않아요.'}</p>
    </div>}
    {showContext&&<details className="group mt-3 rounded-2xl border border-slate-200 bg-slate-50 text-xs text-slate-600">
    <summary className="flex min-h-12 cursor-pointer list-none items-center justify-between gap-2 rounded-2xl px-4 py-3 font-medium text-slate-600 focus-visible:outline focus-visible:outline-2 focus-visible:outline-blue-300 [&::-webkit-details-marker]:hidden">이번 분석에 참고한 기록<ChevronDown aria-hidden="true" size={16} className="shrink-0 transition-transform motion-reduce:transition-none group-open:rotate-180"/></summary>
    <div className="space-y-2 border-t border-slate-200 px-4 py-3 leading-5">
      {context.lastMealAt&&<p>분석 당시 최근 식사: {careTime(context.lastMealAt)}</p>}
      {context.lastSleepEndedAt&&<p>분석 당시 최근 기상: {careTime(context.lastSleepEndedAt)}</p>}
      {context.recordFreshness?.feeding==='expired'&&<p>분석 당시 식사 기록이 6시간 이상 지나 반영하지 않았어요.</p>}
      {context.recordFreshness?.sleep==='expired'&&<p>분석 당시 기상 기록이 8시간 이상 지나 반영하지 않았어요.</p>}
      {context.ageMonths!=null&&<p>분석 시점 추정 월령: 약 {context.ageMonths}개월</p>}
      {context.applied ? <>{context.adjustments?.map(row => <p key={row.need}>{row.reason}</p>)}<p>{context.policyVersion==='care-time-multiplier-v3'?'식사·수면 시간에 따른 배율을 함께 적용하고 전체 점수를 100%로 맞췄어요. 실제 상태의 확률을 검증한 값은 아니에요.':'영상·소리 결과에 시간 기록을 더해 점수를 최대 6%p 범위에서 조정했어요.'}</p></>
        : <p>{reasons[context.reason] || '기록을 확인했지만 시간만으로 판단을 바꾸지 않았어요.'}</p>}
      {context.recordedSleepMinutes24h != null && <p>지난 24시간에 기록된 수면: {Math.round(context.recordedSleepMinutes24h/60*10)/10}시간. 누락된 기록이 있을 수 있어요.</p>}
      <button type="button" onClick={()=>setOpen('history')} className="inline-block text-blue-700 underline">육아 기록 확인</button>
    </div>
  </details>}
    {panel&&<QuickCareDialog initialPanel={panel} close={close} saved={()=>setNotice('기록했어요. 다음 분석부터 참고해요.')}/>}
  </div>
}
