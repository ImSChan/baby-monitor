import { apiGet, apiPostFormData } from './client'

export function requestMultimodalInference({
  audioFile,
  frameFiles = [],
  cameraId,
  liveSessionId,
  capturedAt,
  frameRate,
  durationSeconds,
  audioRmsDbfs,
  audioPeakDbfs,
  quietAudio,
  careContextAllowed = false,
  signal,
}) {
  const formData = new FormData()
  if (liveSessionId) formData.append('live_session_id', liveSessionId)
  formData.append('care_context_allowed', careContextAllowed ? 'true' : 'false')

  if (audioFile) {
    formData.append('audio_file', audioFile)
  }

  frameFiles.forEach((frameFile) => {
    formData.append('frame_files', frameFile)
  })

  if (cameraId) {
    formData.append('camera_id', String(cameraId))
  }

  if (capturedAt) {
    formData.append('captured_at', capturedAt)
  }

  if (frameRate) {
    formData.append('frame_rate', String(frameRate))
  }

  if (durationSeconds) {
    formData.append('duration_seconds', String(durationSeconds))
  }

  if (typeof audioRmsDbfs === 'number' && Number.isFinite(audioRmsDbfs)) {
    formData.append('audio_rms_dbfs', String(audioRmsDbfs))
  }

  if (typeof audioPeakDbfs === 'number' && Number.isFinite(audioPeakDbfs)) {
    formData.append('audio_peak_dbfs', String(audioPeakDbfs))
  }

  if (typeof quietAudio === 'boolean') {
    formData.append('quiet_audio', quietAudio ? 'true' : 'false')
  }

  return apiPostFormData('/api/inference/multimodal', formData, { signal })
}

export function getInferenceStatus(requestId, options = {}) {
  return apiGet('/api/inference/requests/' + requestId + '/status', options)
}

export function getInferenceResult(requestId, options = {}) {
  return apiGet('/api/inference/requests/' + requestId + '/result', options)
}

export function getInferenceMetadata(requestId) {
  return apiGet('/api/inference/requests/' + requestId + '/metadata')
}
