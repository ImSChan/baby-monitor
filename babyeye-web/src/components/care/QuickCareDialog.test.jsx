import React from 'react'
import { beforeEach,afterEach,it,expect,vi } from 'vitest'
import { render,screen,fireEvent,waitFor,cleanup } from '@testing-library/react'
import { MemoryRouter, Routes, Route } from 'react-router-dom'
import ChildSettingsPage from '../../pages/ChildSettingsPage'
import CareContextNote from './CareContextNote'
import { localInput } from '../../utils/careTime'
const mock=vi.hoisted(()=>({get:vi.fn(),post:vi.fn(),token:'one'}))
vi.mock('../../api/client',()=>({apiGet:mock.get,apiPost:mock.post}))
vi.mock('../../contexts/AuthContext',()=>({useAuth:()=>({user:{id:1}})}))
vi.mock('../../api/authToken',()=>({getAccessToken:()=>mock.token}))
beforeEach(()=>{
  vi.resetAllMocks();mock.token='one';mock.get.mockResolvedValue({ageMonths:10,contextEnabled:true});mock.post.mockResolvedValue({})
  HTMLDialogElement.prototype.showModal=function(){this.setAttribute('open','')}
  HTMLDialogElement.prototype.close=function(){this.removeAttribute('open')}
})
afterEach(cleanup)
it('shows expired care records as excluded from the analysis',()=>{
  render(<MemoryRouter><CareContextNote context={{policyVersion:'care-time-multiplier-v3',reason:'records_available',recordFreshness:{feeding:'expired',sleep:'expired'}}}/></MemoryRouter>)
  expect(screen.getByText('분석 당시 식사 기록이 6시간 이상 지나 반영하지 않았어요.')).toBeTruthy()
  expect(screen.getByText('분석 당시 기상 기록이 8시간 이상 지나 반영하지 않았어요.')).toBeTruthy()
})
it('describes multiplier scores for new analyses and keeps the old explanation for old snapshots',()=>{
  const context={applied:true,policyVersion:'care-time-multiplier-v3',adjustments:[]}
  const view=render(<MemoryRouter><CareContextNote context={context}/></MemoryRouter>)
  expect(screen.getByText(/전체 점수를 100%로/)).toBeTruthy()
  expect(screen.queryByText(/최대 6%p/)).toBeNull()
  view.rerender(<MemoryRouter><CareContextNote context={{...context,policyVersion:'care-age-v2'}}/></MemoryRouter>)
  expect(screen.getByText(/최대 6%p/)).toBeTruthy()
})
it('refreshes saved meal and wake times without rewriting the old analysis snapshot',async()=>{
  const oldMeal='2026-12-14T08:00:00+09:00'
  mock.get.mockResolvedValue({ageMonths:10,contextEnabled:true,context:{lastMealAt:oldMeal}})
  render(<MemoryRouter><CareContextNote context={{lastMealAt:oldMeal,reason:'records_available'}}/></MemoryRouter>)
  await screen.findByLabelText('최근 저장한 시간 기록')
  fireEvent.click(screen.getByRole('button',{name:/더 정확하게 판단하기/}))
  await screen.findByRole('dialog',{name:'시간 입력'})
  fireEvent.click(screen.getByRole('button',{name:'방금 먹었어요'}))
  mock.get.mockResolvedValue({ageMonths:10,contextEnabled:true,context:{lastMealAt:'2026-12-15T10:00:00+09:00',lastSleepEndedAt:'2026-12-15T09:00:00+09:00'}})
  save()
  await waitFor(()=>expect(screen.getByLabelText('최근 저장한 시간 기록').textContent).toContain('최근 기상:'))
  expect(screen.getByLabelText('최근 저장한 시간 기록').textContent).toContain('이전 분석 결과는 바뀌지 않아요.')
  expect(screen.getByText(/분석 당시 최근 식사:/).textContent).toContain('12. 14.')
})
async function open(){
  render(<MemoryRouter><CareContextNote/></MemoryRouter>)
  fireEvent.click(screen.getByRole('button',{name:/더 정확하게 판단하기/}))
  await screen.findByRole('dialog',{name:'시간 입력'})
}
function fillSleep(){
  fireEvent.change(screen.getByLabelText('잠든 시각'),{target:{value:localInput(Date.now()-3*3600000)}})
  fireEvent.change(screen.getByLabelText('깬 시각'),{target:{value:localInput(Date.now()-3600000)}})
}
function save(){fireEvent.click(screen.getByRole('button',{name:'입력한 기록 저장'}))}
it('opens without an analysis snapshot and saves both records through existing APIs',async()=>{
  await open();fillSleep();fireEvent.click(screen.getByRole('button',{name:'방금 먹었어요'}));save()
  await screen.findByText('기록했어요. 다음 분석부터 참고해요.')
  expect(mock.post).toHaveBeenCalledTimes(2)
  expect(mock.post.mock.calls.map(call=>call[1].kind)).toEqual(['sleep','feeding'])
  expect(mock.post.mock.calls[0][1].ended_at).toBeTruthy()
  expect(mock.post.mock.calls[1][1].ended_at).toBeNull()
  expect(mock.post.mock.calls[0][1].id).not.toBe(mock.post.mock.calls[1][1].id)
})
it('saves only the known feeding time',async()=>{
  mock.get.mockResolvedValue({ageMonths:3,contextEnabled:true});await open()
  fireEvent.click(screen.getByRole('button',{name:'방금 먹었어요'}));save()
  await screen.findByText('기록했어요. 다음 분석부터 참고해요.')
  expect(mock.post).toHaveBeenCalledTimes(1);expect(mock.post.mock.calls[0][1]).toMatchObject({kind:'feeding',meal_type:'milk'})
})
it('requires some input and both sleep endpoints',async()=>{
  await open();save();expect(screen.getByRole('alert').textContent).toContain('시간을 입력')
  fireEvent.change(screen.getByLabelText('잠든 시각'),{target:{value:localInput(Date.now()-3600000)}});save()
  expect(screen.getByRole('alert').textContent).toContain('모두 입력');expect(mock.post).not.toHaveBeenCalled()
})
it('keeps successful sleep saved when feeding fails, then retries only feeding with the same id',async()=>{
  mock.post.mockResolvedValueOnce({}).mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce({})
  await open();fillSleep();fireEvent.click(screen.getByRole('button',{name:'방금 먹었어요'}));save()
  await screen.findByText('offline');expect(screen.getByLabelText('잠든 시각').closest('fieldset').disabled).toBe(true)
  save();await screen.findByText('기록했어요. 다음 분석부터 참고해요.')
  expect(mock.post.mock.calls.map(call=>call[1].kind)).toEqual(['sleep','feeding','feeding'])
  expect(mock.post.mock.calls[1][1].id).toBe(mock.post.mock.calls[2][1].id)
})
it('stops a second save if the login account changes during the first request',async()=>{
  mock.post.mockImplementationOnce(async()=>{mock.token='two';return {}})
  await open();fillSleep();fireEvent.click(screen.getByRole('button',{name:'방금 먹었어요'}));save()
  await screen.findByText('로그인 계정이 변경됐어요. 다시 열어주세요.')
  expect(mock.post).toHaveBeenCalledTimes(1)
  save();expect(mock.post).toHaveBeenCalledTimes(1)
})
it('preserves disabled context settings and offers profile guidance instead of changing preferences',async()=>{
  mock.get.mockResolvedValue({contextEnabled:false,ageMonths:null});await open()
  await screen.findByText(/육아 기록 참고가 꺼져/);expect(screen.getByRole('link',{name:'설정에서 아이 정보를 입력해주세요.'})).toBeTruthy()
  expect(mock.post).not.toHaveBeenCalled()
})

it('uses drag sliders and keeps the preview unselected until the parent chooses it',async()=>{
  await open();expect(screen.getByTestId('sleep-drag-track')).toBeTruthy()
  expect(screen.getByRole('checkbox',{name:'이 수면 구간 기록'}).checked).toBe(false)
  fireEvent.change(screen.getByRole('slider',{name:'잠든 시각 조절'}),{target:{value:'100'}})
  expect(screen.getByRole('checkbox',{name:'이 수면 구간 기록'}).checked).toBe(true)
  fireEvent.click(screen.getByRole('checkbox',{name:'이 수면 구간 기록'}))
  fireEvent.click(screen.getByRole('button',{name:'방금 먹었어요'}));save()
  await screen.findByText('기록했어요. 다음 분석부터 참고해요.')
  expect(mock.post).toHaveBeenCalledTimes(1);expect(mock.post.mock.calls[0][1].kind).toBe('feeding')
})

it('keeps profile editing in settings and redirects the old query without restoring a care tab',async()=>{
  mock.get.mockImplementation(async path=>path.includes('/summary')?{ageMonths:10,childName:'별이',contextEnabled:true,context:{}}:{items:[]})
  render(<MemoryRouter initialEntries={['/?care=settings']}><Routes><Route path="/" element={<CareContextNote/>}/><Route path="/settings/child" element={<ChildSettingsPage/>}/></Routes></MemoryRouter>)
  await screen.findByRole('button',{name:'아이 정보 수정'})
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(screen.queryByRole('tab',{name:'아이·설정'})).toBeNull()
})
it('offers only time and history tabs with no meal selector or profile editor',async()=>{
 await open()
 expect(screen.getAllByRole('tab')).toHaveLength(2)
 expect(screen.queryByRole('tab',{name:'아이·설정'})).toBeNull()
 expect(screen.queryByRole('group',{name:'식사 종류'})).toBeNull()
 expect(screen.queryByRole('button',{name:'수유'})).toBeNull()
 expect(screen.getByText('최근 식사',{exact:true})).toBeTruthy()
 fireEvent.click(screen.getByRole('button',{name:'방금 먹었어요'}));save()
 await screen.findByText('기록했어요. 다음 분석부터 참고해요.')
 expect(mock.post.mock.calls[0][1]).toMatchObject({kind:'feeding',meal_type:'meal'})
})
