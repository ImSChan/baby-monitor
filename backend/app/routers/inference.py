
import json
import shutil
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, Query, Response
from fastapi.responses import FileResponse, JSONResponse
from sqlmodel import Session, select
from app.utils.metadata_io import atomic_write_metadata

from app.database import get_session
from app.deps import get_current_user_id
from app.models import Camera
from app.services.care_context_service import build_care_snapshot, to_kst
from app.services.inference_queue_service import (
    enqueue_inference_job,
    get_job_result,
    get_job_status,
)
from app.utils.time import kst_now


router = APIRouter()

UPLOAD_ROOT = Path("/app/uploads/inference")


# ============================================================
# Security: request ownership / path validation
# ============================================================

def validate_request_id(request_id: str) -> str:
    """
    UUID 형식 검증.
    경로 탐색 및 잘못된 request_id 차단.
    """
    try:
        parsed = uuid.UUID(request_id)
    except (ValueError, AttributeError, TypeError):
        raise HTTPException(
            status_code=404,
            detail="Request not found",
        )

    if str(parsed) != request_id:
        raise HTTPException(
            status_code=404,
            detail="Request not found",
        )

    return request_id


def get_owned_request_metadata(
    request_id: str,
    current_user_id: int,
) -> dict:
    """
    요청 메타데이터에서 소유자 확인.

    다른 사용자 또는 소유권 정보가 없는 요청은
    모두 404를 반환한다.
    """
    validate_request_id(request_id)

    metadata = read_request_metadata(request_id)

    try:
        owner_id = int(metadata["user_id"])
    except (KeyError, TypeError, ValueError):
        raise HTTPException(
            status_code=404,
            detail="Request not found",
        )

    if owner_id != current_user_id:
        raise HTTPException(
            status_code=404,
            detail="Request not found",
        )

    if metadata.get("request_id") != request_id:
        raise HTTPException(
            status_code=404,
            detail="Request not found",
        )

    return metadata


def get_safe_request_file(
    request_id: str,
    file_path: str | None,
    detail: str,
) -> Path:
    """
    파일이 현재 request_id 폴더 내부에 있는지 검사.
    다른 요청이나 외부 시스템 경로 접근 방지.
    """
    validate_request_id(request_id)

    if not file_path:
        raise HTTPException(
            status_code=404,
            detail=detail,
        )

    request_dir = (
        UPLOAD_ROOT / request_id
    ).resolve()

    target = Path(file_path).resolve()

    if not target.is_relative_to(request_dir):
        raise HTTPException(
            status_code=404,
            detail=detail,
        )

    if not target.is_file():
        raise HTTPException(
            status_code=404,
            detail=detail,
        )

    return target


# ============================================================
# User inference history
# ============================================================

@router.get("/history")
def get_inference_history(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user_id: int = Depends(get_current_user_id),
):
    """
    로그인한 사용자의 완료된 추론 이력 조회.

    원본 파일 경로나 내부 메타데이터는 반환하지 않음.
    """
    if not UPLOAD_ROOT.exists():
        return {
            "total": 0,
            "items": [],
            "limit": limit,
            "offset": offset,
        }

    history = []

    request_dirs = sorted(
        (
            path for path in UPLOAD_ROOT.iterdir()
            if path.is_dir()
        ),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )

    for request_dir in request_dirs:
        request_id = request_dir.name

        try:
            metadata = get_owned_request_metadata(
                request_id,
                current_user_id,
            )
        except HTTPException:
            # 본인 데이터가 아니거나 손상된 요청은 제외
            continue

        if metadata.get("status") != "completed":
            continue

        result = metadata.get("result")

        if not isinstance(result, dict):
            continue

        if not result.get("emotion"):
            continue

        history.append({
            "requestId": request_id,
            "emotionEventId": result.get("emotionEventId"),
            "cameraId": metadata.get("camera_id"),
            "emotion": result.get("emotion"),
            "careContext": result.get("careContext"),
            "confidence": result.get("confidence"),
            "need": result.get("need"),
            "message": result.get("message"),
            "topPredictions": result.get(
                "topPredictions",
                [],
            ),
            "capturedAt": result.get("capturedAt"),
            "createdAt": result.get("createdAt"),
            "completedAt": metadata.get("completed_at"),
            "hasAudio": bool(metadata.get("audio_path")),
            "hasFrame": bool(
                metadata.get("selected_frame_path")
            ),
            "feedbackStatus": "not_submitted",
        })

    history.sort(
        key=lambda item: item["completedAt"] or "",
        reverse=True,
    )

    return {
        "total": len(history),
        "items": history[offset:offset + limit],
        "limit": limit,
        "offset": offset,
    }

# ============================================================
# Multimodal inference upload
# ============================================================

@router.post("/multimodal")
async def analyze_multimodal_upload(
    audio_file: Annotated[
        Optional[UploadFile],
        File(description="프론트에서 추출한 음성 파일"),
    ] = None,
    frame_files: Annotated[
        list[UploadFile],
        File(description="프론트에서 추출한 프레임 이미지 목록"),
    ] = [],
    camera_id: Annotated[
        Optional[int],
        Form(description="분석 대상 카메라 ID"),
    ] = None,
    captured_at: Annotated[
        Optional[str],
        Form(description="영상 캡처 또는 업로드 기준 시각"),
    ] = None,
    frame_rate: Annotated[
        Optional[float],
        Form(description="초당 추출한 프레임 수"),
    ] = None,
    duration_seconds: Annotated[
        Optional[float],
        Form(description="원본 영상 길이"),
    ] = None,
    audio_rms_dbfs: Annotated[
        Optional[float],
        Form(description="프론트에서 계산한 오디오 RMS dBFS"),
    ] = None,
    audio_peak_dbfs: Annotated[
        Optional[float],
        Form(description="프론트에서 계산한 오디오 Peak dBFS"),
    ] = None,
    quiet_audio: Annotated[
        Optional[bool],
        Form(description="오디오가 조용한 상태인지 여부"),
    ] = None,
    live_session_id: Annotated[Optional[str], Form(max_length=100)] = None,
    care_context_allowed: Annotated[bool, Form(description="촬영 시각에 맞는 육아 기록 참고 허용")] = False,
    session: Session = Depends(get_session),
    current_user_id: int = Depends(get_current_user_id),
):
    if live_session_id:
        from app.services.live_signaling_service import live_session_manager
        if await live_session_manager.get_session(live_session_id, current_user_id) is None:
            raise HTTPException(404, 'Live session not found')
    if audio_file is None and len(frame_files) == 0:
        raise HTTPException(
            status_code=400,
            detail="audio_file 또는 frame_files 중 하나 이상이 필요합니다.",
        )

    # 카메라 소유권 확인
    if camera_id is not None:
        camera = session.exec(
            select(Camera)
            .where(Camera.id == camera_id)
            .where(Camera.user_id == current_user_id)
        ).first()

        if camera is None:
            raise HTTPException(
                status_code=404,
                detail="Camera not found",
            )

    reference = kst_now()
    if care_context_allowed:
        try:
            if not captured_at:
                raise ValueError('Missing capture time')
            reference = to_kst(captured_at)
            if reference > kst_now() + timedelta(minutes=2):
                raise ValueError('Future capture time')
        except (ValueError, TypeError, OverflowError):
            raise HTTPException(422, '기록을 참고하려면 올바른 촬영 날짜와 시각이 필요합니다.')
    care_snapshot = build_care_snapshot(session, current_user_id, reference, allowed=care_context_allowed)
    session.close()  # Do not hold a DB transaction during media upload.
    request_id = str(uuid.uuid4())
    request_dir = UPLOAD_ROOT / request_id
    frames_dir = request_dir / "frames"

    request_dir.mkdir(
        parents=True,
        exist_ok=True,
    )
    frames_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    audio_path = None
    saved_frame_paths: list[str] = []
    selected_frame_path = None
    selected_frame_index = None

    try:
        # --------------------
        # Audio upload
        # --------------------
        if audio_file is not None:
            validate_audio_file(audio_file)

            audio_ext = get_safe_extension(
                audio_file.filename,
                default_ext=".wav",
            )

            audio_path_obj = (
                request_dir / ("audio_original" + audio_ext)
            )

            await save_upload_file(
                audio_file,
                audio_path_obj,
            )

            audio_path = str(audio_path_obj)

        # --------------------
        # Frame uploads
        # --------------------
        for index, frame_file in enumerate(frame_files):
            validate_image_file(frame_file)

            frame_ext = get_safe_extension(
                frame_file.filename,
                default_ext=".jpg",
            )

            frame_path = (
                frames_dir
                / (f"frame_{index:05d}" + frame_ext)
            )

            await save_upload_file(
                frame_file,
                frame_path,
            )

            saved_frame_paths.append(str(frame_path))

        # --------------------
        # Representative frame
        # --------------------
        if saved_frame_paths:
            selected_frame_index = (
                len(saved_frame_paths) // 2
            )
            selected_frame_path = (
                saved_frame_paths[selected_frame_index]
            )

        # --------------------
        # Metadata
        # --------------------
        metadata = {
            "request_id": request_id,
            "status": "queued",
            "user_id": current_user_id,
            "camera_id": camera_id,
            "captured_at": captured_at,
            "care_context": care_snapshot,
            "live_session_id": live_session_id,
            "frame_rate": frame_rate,
            "duration_seconds": duration_seconds,
            "audio_rms_dbfs": audio_rms_dbfs,
            "audio_peak_dbfs": audio_peak_dbfs,
            "quiet_audio": quiet_audio,
            "audio_filename": (
                audio_file.filename if audio_file else None
            ),
            "audio_content_type": (
                audio_file.content_type if audio_file else None
            ),
            "audio_path": audio_path,
            "converted_audio_path": None,
            "model_audio_path": None,
            "frame_count": len(saved_frame_paths),
            "frame_paths": saved_frame_paths,
            "selected_frame_index": selected_frame_index,
            "selected_frame_path": selected_frame_path,
            "model_frame_paths": (
                [selected_frame_path]
                if selected_frame_path
                else []
            ),
            "received_at": kst_now().isoformat(),
            "preprocess_method": "frontend_audio_and_frames",
            "model_input_policy": "middle_frame_only",
        }

        write_metadata(request_id, metadata)

        # --------------------
        # Redis inference job
        # --------------------
        job = {
            "request_id": request_id,
            "user_id": current_user_id,
            "camera_id": camera_id,
            "captured_at": captured_at,
            "request_dir": str(request_dir),
            "audio_path": audio_path,
            "frame_paths": saved_frame_paths,
            "selected_frame_path": selected_frame_path,
            "selected_frame_index": selected_frame_index,
            "metadata_path": str(
                request_dir / "metadata.json"
            ),
        }

        enqueue_inference_job(job)

        return {
            "requestId": request_id,
            "status": "queued",
            "message": "분석 작업이 대기열에 등록되었습니다.",
            "saved": {
                "audio": audio_path is not None,
                "frameCount": len(saved_frame_paths),
                "selectedFrameIndex": selected_frame_index,
                "audioRmsDbfs": audio_rms_dbfs,
                "audioPeakDbfs": audio_peak_dbfs,
                "quietAudio": quiet_audio,
            },
            "debug": {
                "lastFrameUrl": (
                    f"/api/inference/requests/{request_id}/last-frame"
                ),
                "audioUrl": (
                    f"/api/inference/requests/{request_id}/audio"
                ),
                "metadataUrl": (
                    f"/api/inference/requests/{request_id}/metadata"
                ),
                "statusUrl": (
                    f"/api/inference/requests/{request_id}/status"
                ),
                "resultUrl": (
                    f"/api/inference/requests/{request_id}/result"
                ),
            },
        }

    except HTTPException:
        raise

    except Exception as exc:
        if request_dir.exists():
            shutil.rmtree(
                request_dir,
                ignore_errors=True,
            )

        raise HTTPException(
            status_code=500,
            detail="멀티모달 분석 요청 등록 중 오류가 발생했습니다.",
        ) from exc


# ============================================================
# Inference status
# ============================================================

@router.get("/requests/{request_id}/status")
def get_inference_status(
    request_id: str,
    current_user_id: int = Depends(get_current_user_id),
):
    metadata = get_owned_request_metadata(
        request_id,
        current_user_id,
    )

    status = get_job_status(request_id)

    if status is None:
        return {
            "requestId": request_id,
            "status": metadata.get(
                "status",
                "unknown",
            ),
            "message": metadata.get("status_message"),
            "reason": metadata.get("skip_reason"),
        }

    return status


# ============================================================
# Inference result
# ============================================================

@router.get("/requests/{request_id}/result")
def get_inference_result(
    request_id: str,
    current_user_id: int = Depends(get_current_user_id),
):
    metadata = get_owned_request_metadata(
        request_id,
        current_user_id,
    )

    result = get_job_result(request_id)

    if result is not None:
        return result

    if metadata.get('status') == 'skipped':
        return {'requestId':request_id,'status':'skipped','reason':metadata.get('skip_reason'),
                'message':metadata.get('status_message')}
    if (
        metadata.get("status") == "completed"
        and metadata.get("result")
    ):
        return {
            "requestId": request_id,
            "status": "completed",
            "result": metadata.get("result"),
            "saved": {
                "audio": (
                    metadata.get("audio_path") is not None
                ),
                "convertedAudio": (
                    metadata.get("converted_audio_path") is not None
                ),
                "frameCount": metadata.get(
                    "frame_count",
                    0,
                ),
                "selectedFrameIndex": metadata.get(
                    "selected_frame_index"
                ),
                "audioRmsDbfs": metadata.get(
                    "audio_rms_dbfs"
                ),
                "audioPeakDbfs": metadata.get(
                    "audio_peak_dbfs"
                ),
                "quietAudio": metadata.get(
                    "quiet_audio"
                ),
            },
            "debug": {
                "lastFrameUrl": (
                    f"/api/inference/requests/{request_id}/last-frame"
                ),
                "audioUrl": (
                    f"/api/inference/requests/{request_id}/audio"
                ),
                "metadataUrl": (
                    f"/api/inference/requests/{request_id}/metadata"
                ),
            },
        }

    return {
        "requestId": request_id,
        "status": metadata.get(
            "status",
            "queued",
        ),
        "message": metadata.get(
            "status_message",
            "아직 분석이 완료되지 않았습니다.",
        ),
    }


# ============================================================
# Representative frame
# ============================================================

@router.get("/requests/{request_id}/last-frame")
def get_last_frame(
    request_id: str,
    current_user_id: int = Depends(get_current_user_id),
):
    metadata = get_owned_request_metadata(
        request_id,
        current_user_id,
    )

    selected_frame_path = metadata.get(
        "selected_frame_path"
    )

    safe_path = get_safe_request_file(
        request_id,
        selected_frame_path,
        "Last frame not found",
    )

    media_types = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
    }

    return FileResponse(
        path=safe_path,
        media_type=media_types.get(
            safe_path.suffix.lower(),
            "application/octet-stream",
        ),
        filename=safe_path.name,
    )


# ============================================================
# Audio download / preview
# ============================================================

@router.get("/requests/{request_id}/audio")
def get_audio(
    request_id: str,
    current_user_id: int = Depends(get_current_user_id),
):
    metadata = get_owned_request_metadata(
        request_id,
        current_user_id,
    )

    audio_path = (
        metadata.get("converted_audio_path")
        or metadata.get("model_audio_path")
        or metadata.get("audio_path")
    )

    safe_path = get_safe_request_file(
        request_id,
        audio_path,
        "Audio file not found",
    )

    media_types = {
        ".wav": "audio/wav",
        ".mp3": "audio/mpeg",
        ".m4a": "audio/mp4",
        ".mp4": "audio/mp4",
        ".aac": "audio/aac",
        ".ogg": "audio/ogg",
        ".webm": "audio/webm",
    }

    return FileResponse(
        path=safe_path,
        media_type=media_types.get(
            safe_path.suffix.lower(),
            "application/octet-stream",
        ),
        filename=safe_path.name,
    )


# ============================================================
# Inference metadata
# ============================================================

@router.get("/requests/{request_id}/metadata")
def get_inference_metadata(
    request_id: str,
    current_user_id: int = Depends(get_current_user_id),
):
    metadata = get_owned_request_metadata(
        request_id,
        current_user_id,
    )

    # 응답에서 내부 컨테이너 파일 경로 제거
    safe_metadata = dict(metadata)

    for key in (
        "audio_path",
        "converted_audio_path",
        "model_audio_path",
        "frame_paths",
        "selected_frame_path",
        "model_frame_paths",
    ):
        safe_metadata.pop(key, None)

    return JSONResponse(content=safe_metadata)


# ============================================================
# File utilities
# ============================================================

async def save_upload_file(
    upload_file: UploadFile,
    destination: Path,
) -> None:
    destination.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with destination.open("wb") as buffer:
        while True:
            chunk = await upload_file.read(
                1024 * 1024
            )

            if not chunk:
                break

            buffer.write(chunk)


def validate_audio_file(
    upload_file: UploadFile,
) -> None:
    allowed_content_types = {
        "audio/wav",
        "audio/x-wav",
        "audio/mpeg",
        "audio/mp3",
        "audio/mp4",
        "audio/aac",
        "audio/ogg",
        "audio/webm",
        "application/octet-stream",
    }

    raw_content_type = (
        upload_file.content_type
        or "application/octet-stream"
    )

    normalized_content_type = (
        raw_content_type
        .split(";")[0]
        .strip()
        .lower()
    )

    if normalized_content_type not in allowed_content_types:
        raise HTTPException(
            status_code=400,
            detail=(
                "지원하지 않는 음성 파일 형식입니다: "
                f"{raw_content_type}"
            ),
        )


def validate_image_file(
    upload_file: UploadFile,
) -> None:
    allowed_content_types = {
        "image/jpeg",
        "image/png",
        "image/webp",
        "application/octet-stream",
    }

    raw_content_type = (
        upload_file.content_type
        or "application/octet-stream"
    )

    normalized_content_type = (
        raw_content_type
        .split(";")[0]
        .strip()
        .lower()
    )

    if normalized_content_type not in allowed_content_types:
        raise HTTPException(
            status_code=400,
            detail=(
                "지원하지 않는 이미지 파일 형식입니다: "
                f"{raw_content_type}"
            ),
        )


def get_safe_extension(
    filename: str | None,
    default_ext: str,
) -> str:
    if not filename:
        return default_ext

    suffix = Path(filename).suffix.lower()

    allowed_extensions = {
        ".wav",
        ".mp3",
        ".m4a",
        ".aac",
        ".ogg",
        ".webm",
        ".jpg",
        ".jpeg",
        ".png",
        ".webp",
    }

    if suffix in allowed_extensions:
        return suffix

    return default_ext


def parse_captured_at(
    value: str | None,
) -> datetime:
    if not value:
        return kst_now()

    try:
        return datetime.fromisoformat(
            value.replace("Z", "+00:00")
        ).replace(tzinfo=None)
    except ValueError:
        return kst_now()


# ============================================================
# Metadata utilities
# ============================================================

def read_request_metadata(
    request_id: str,
) -> dict:
    validate_request_id(request_id)

    metadata_path = (
        UPLOAD_ROOT / request_id / "metadata.json"
    )

    if not metadata_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="Request not found",
        )

    try:
        metadata = json.loads(
            metadata_path.read_text(
                encoding="utf-8"
            )
        )

        if not isinstance(metadata, dict):
            raise ValueError(
                "Metadata must be a JSON object"
            )

        return metadata

    except (json.JSONDecodeError, ValueError) as exc:
        raise HTTPException(
            status_code=500,
            detail="Request metadata is corrupted",
        ) from exc


def write_metadata(
    request_id: str,
    metadata: dict,
) -> None:
    validate_request_id(request_id)

    metadata_path = (
        UPLOAD_ROOT / request_id / "metadata.json"
    )

    atomic_write_metadata(
        metadata_path,
        metadata,
    )


@router.get('/face-status')
async def face_status(live_session_id: str, response: Response,
                      current_user_id: int = Depends(get_current_user_id)):
    from app.services.live_signaling_service import live_session_manager
    from app.services.face_status_service import read
    if len(live_session_id)>100 or await live_session_manager.get_session(live_session_id,current_user_id) is None:
        raise HTTPException(404,'Live session not found')
    response.headers['Cache-Control']='private, no-store'
    return read(current_user_id,live_session_id)
