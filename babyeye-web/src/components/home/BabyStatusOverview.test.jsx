import React from 'react'
import { afterEach, it, expect, vi } from 'vitest'
import { cleanup, render, screen, act } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import BabyStatusOverview from './BabyStatusOverview'

afterEach(()=>{cleanup();vi.useRealTimers()})
const show=result=>render(<MemoryRouter><BabyStatusOverview result={result}/></MemoryRouter>)
it('shows only the winner and next candidate without rank labels or help',()=>{
 show({need:'care',confidence:.87,created_at:'2026-11-24T10:22:00',topPredictions:[{need:'care',confidence:.87},{need:'feeding',confidence:.2},{need:'sleep',confidence:.12}]})
 expect(screen.getByRole('heading',{name:'불편함',exact:true})).toBeTruthy()
 expect(screen.getByText('87%')).toBeTruthy();expect(screen.getByText('20%')).toBeTruthy()
 expect(screen.queryByText('12%')).toBeNull();expect(screen.queryByText('졸림')).toBeNull()
 expect(screen.queryByText(/순위/)).toBeNull()
 expect(screen.queryByRole('button',{name:'AI 예측 점수 설명'})).toBeNull()
 expect(screen.queryByText(/AI 예측 점수 ·/)).toBeNull()
})
it('does not invent a secondary candidate when none was recorded',()=>{
 show({need:'stable',confidence:1,topPredictions:[{need:'stable',confidence:1}]})
 expect(screen.queryByLabelText('다른 예측 상태')).toBeNull()
 expect(screen.queryByText('기록 없음')).toBeNull()
})
it('never presents an old alert score as an average before samples are available',()=>{
 show({need:'care',confidence:.87,aggregationPending:true,topPredictions:[]})
 expect(screen.getByText('평균 확인 중')).toBeTruthy();expect(screen.queryByText('87%')).toBeNull()
 expect(screen.getByRole('img',{name:'예측 점수 확인 중'}).querySelector('[stroke-dasharray]')).toBeNull()
})
it('binds the gauge to the score and changes the accessible light theme per state',()=>{
 const view=show({need:'stable',confidence:.67})
 const gauge=screen.getByRole('img',{name:'예측 점수 67%'})
 expect(gauge.querySelector('[stroke-dasharray]').getAttribute('stroke-dasharray')).toBe('67 100')
 expect(gauge.querySelector('[stroke-dasharray]').getAttribute('stroke')).toBe('#059669')
 view.unmount();show({need:'feeding',confidence:.82})
 expect(screen.getByRole('img',{name:'예측 점수 82%'}).querySelector('[stroke-dasharray]').getAttribute('stroke')).toBe('#B45309')
})
it('updates the elapsed age without inventing a new analysis timestamp and shows new seconds when data changes',()=>{
 vi.useFakeTimers();vi.setSystemTime(new Date('2026-11-30T10:00:30+09:00'))
 const view=show({need:'stable',confidence:.67,created_at:'2026-11-30T10:00:00'})
 expect(screen.getByText('30초 전')).toBeTruthy()
 const time=document.querySelector('time');expect(time.getAttribute('datetime')).toBe('2026-11-30T01:00:00.000Z')
 act(()=>vi.advanceTimersByTime(30000));expect(screen.getByText('1분 전')).toBeTruthy()
 expect(time.getAttribute('datetime')).toBe('2026-11-30T01:00:00.000Z')
 view.rerender(<MemoryRouter><BabyStatusOverview result={{need:'stable',confidence:.68,created_at:'2026-11-30T10:00:55'}}/></MemoryRouter>)
 expect(screen.getByText('5초 전')).toBeTruthy()
 expect(document.querySelector('time').getAttribute('datetime')).toBe('2026-11-30T01:00:55.000Z')
})
