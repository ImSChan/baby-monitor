import React from 'react'
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import FaceDetectionNotice from './FaceDetectionNotice'
const state=vi.hoisted(()=>({data:null,error:'',hook:vi.fn()}))
vi.mock('../../hooks/useAccountStatus',()=>({default:(...args)=>{state.hook(...args);return state}}))
afterEach(()=>{cleanup();vi.useRealTimers();state.error='';state.hook.mockClear()})
it('shows a recent no-face hint and clears it after detection recovers',()=>{
 state.data={status:'no_face',checkedAt:new Date().toISOString()}
 const view=render(<FaceDetectionNotice sessionId="mine"/>)
 expect(screen.getByRole('status').textContent).toContain('얼굴이 보이지 않아')
 expect(state.hook).toHaveBeenCalledWith('/api/inference/face-status?live_session_id=mine',{intervalMs:5000})
 state.data={status:'detected',checkedAt:new Date().toISOString()}
 view.rerender(<FaceDetectionNotice sessionId="mine"/>);expect(screen.queryByRole('status')).toBeNull()
})
it('does not show a delayed old frame as a current face check',()=>{
 state.data={status:'no_face',checkedAt:new Date().toISOString(),capturedAt:new Date(Date.now()-60000).toISOString()}
 render(<FaceDetectionNotice sessionId="mine"/>);expect(screen.queryByRole('status')).toBeNull()
})
it('hides expired or failed hints instead of presenting them as current',()=>{
 state.data={status:'no_face',checkedAt:new Date(Date.now()-16000).toISOString()}
 const view=render(<FaceDetectionNotice sessionId="mine"/>)
 expect(screen.queryByRole('status')).toBeNull()
 state.data={status:'no_face',checkedAt:new Date().toISOString()};state.error='offline'
 view.rerender(<FaceDetectionNotice sessionId="mine"/>);expect(screen.queryByRole('status')).toBeNull()
})
