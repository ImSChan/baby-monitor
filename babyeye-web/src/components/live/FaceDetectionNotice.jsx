import useAccountStatus from '../../hooks/useAccountStatus'
import { analysisDate } from '../../utils/babyStatus'

export default function FaceDetectionNotice({ sessionId }) {
  const { data, error } = useAccountStatus('/api/inference/face-status?live_session_id='+encodeURIComponent(sessionId), { intervalMs: 5000 })
  const checked = analysisDate(data?.capturedAt || data?.checkedAt)
  if(error || data?.status!=='no_face' || !checked || Date.now()-checked.getTime()>15000) return null
  return <p role="status" className="mb-4 rounded-xl bg-amber-50 px-3 py-2 text-sm text-amber-800">얼굴이 보이지 않아 분석을 기다리고 있어요.</p>
}
