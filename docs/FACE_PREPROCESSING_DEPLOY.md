# 얼굴 영역 전처리

## 변경 동작

분석 Worker가 기존 대표 프레임을 YuNet으로 얼굴 검출한 뒤 모델 추론을 실행한다. 모델은 앱에 포함하고 SHA-256을 확인하며 실행 중 네트워크에서 받지 않는다. 얼굴 검출 임계 점수는 0.8, 긴 변 최대 960픽셀에서 검출한 좌표를 원본 크기로 복원한다. 여러 얼굴이면 면적이 가장 큰 얼굴을 선택하고 사방 약 10% 여백을 포함해 경계 안에서 자른다. 분류 모델의 기존 리사이즈·정규화는 이 크롭에 적용된다.

검출은 얼굴 위치 확인이며 특정 아이 식별·연령 판별이 아니다. 보호자 얼굴이 더 크게 보이면 그 얼굴이 선택될 수 있다. 어두움·가림·옆얼굴·작은 얼굴과 영아별 검출률은 실제 홈캠 검증이 필요하다. 검출 실패를 안정 상태로 해석하지 않는다.

- 얼굴 있음: `face_crop.jpg`를 영상 분류기에 전달한다. 메타데이터의 대표 프레임과 학습용 영상도 이 크롭을 사용한다. 새 전처리 자료의 크롭이 없으면 전체 화면으로 되돌아가 학습하지 않는다.
- 얼굴 없음/프레임 없음: `skipped/no_face`로 종료한다. 음성 변환·시청각 모델 추론·EmotionEvent·알림·피드백·학습 자료를 생성하지 않는다. 푸시도 보내지 않는다. 처리 오류는 `failed`로 구분한다.
- 건너뛴 회차는 내부 NotificationObservation의 `__no_face__` 표식으로 연속 관측을 끊는다. 이전 대표 상태는 보존하지만 건너뛴 회차 앞뒤 관측을 새 3연속으로 묶지 않는다.
- 실시간 영상 송출 자체는 크롭하지 않는다. 홈·알림 화면에 얼굴 안내를 추가하지 않는다.
- 라이브 확인 화면은 소유 계정의 선택한 라이브 세션만 5초마다 확인하고, 실제 영상이 재생 중일 때만 짧은 안내를 표시한다. 얼굴이 다시 검출되면 해제한다. 상태 TTL은 15초이며 오래된 촬영 프레임이나 통신 실패 상태를 현재 안내로 표시하지 않는다.
- 새 `live_session_id`는 서버에서 계정 소유권을 확인한다. 얼굴 상태 조회도 같은 검사를 하고 응답은 no-store다.

원본 업로드 파일은 기존 요청 저장 정책을 유지한다. 새 전처리는 원본 저장 자체를 없애는 변경이 아니다. 모델 및 라이선스 출처·체크섬은 `backend/app/assets/face_detection/README.md`에 있다.

## 배포 PC 적용

이번 변경에는 **분석 Worker 이미지 재빌드가 필요**하다. OpenCV 의존성이 추가되어 소스만 pull하고 재시작하면 부족하다. PyTorch 2.2 기반 Worker와의 호환성을 위해 NumPy는 2 미만으로 제한했다.

아래는 기본 경로·compose 조합 예시다. 실제 운영 파일과 옵션이 다르면 기존 구성을 유지한다. 새 분석 유입을 멈추고 기존 대기·처리 작업을 비운 뒤 적용한다. 앱 소스가 학습 서비스에도 공유되므로 실행 중 학습은 강제 종료하지 말고 안전한 시점에 진행한다.

```powershell
Set-Location C:\deploy\baby-monitor
git status --short
git pull --ff-only origin main
docker compose -f docker-compose.yml -f docker-compose.push.yml build backend-worker
docker compose -f docker-compose.yml -f docker-compose.push.yml up -d --no-deps --force-recreate backend-worker
docker compose -f docker-compose.yml -f docker-compose.push.yml restart backend-api
docker compose -f docker-compose.yml -f docker-compose.push.yml logs --tail 80 backend-api backend-worker
```

새 DB 마이그레이션은 없다. 기존 001~007은 적용되어 있어야 한다. DB·큐·가중치 볼륨을 삭제하거나 초기화하지 않는다. 코드 롤백 시 이전 분석 Worker 이미지도 보존해 두어 사용한다.

Vercel 배포 뒤 원격 화면 앱을 다시 열면 된다. 네이티브 플러그인 변경은 없어 APK 재빌드는 필요 없다. 운영 재배포·실제 푸시 발송은 개발 PC에서 수행하지 않는다.

## 확인 방법

테스트 계정으로 홈캠과 별도 기기의 라이브 보기를 연결한다. 얼굴을 화면 밖으로 옮기면 라이브 화면에 안내가 표시되고 새 상태 결과·알림이 생성되지 않아야 한다. 얼굴을 다시 보이면 안내가 사라지고 분석이 재개되어야 한다. 새 요청 메타데이터의 `facePreprocessing`, `model_input_policy=detected_face_crop` 및 실제 분류기에 전달된 크롭을 확인한다. 일반 API 이용자는 내부 파일 경로를 조회할 수 없다.

개발 PC 검증: 실제 YuNet의 빈 이미지 검출 없음, 공개 NASA 인물 사진의 얼굴 검출·크롭 성공을 확인했다. 영아 얼굴의 실제 검출률·운영 GPU 추론·실기기 라이브·실제 푸시는 별도 검증 대상이다. 자동 테스트는 임시 DB·파일과 모의 분류기를 사용한다.

관련 서버 테스트 132개, 프런트엔드 테스트 12개 통과 및 Vite 프로덕션 빌드 성공을 확인했다.

## 배포 PC Codex 전달용 프롬프트

```text
C:\deploy\baby-monitor의 BabyEye에 얼굴 검출·크롭 전처리 변경을 적용해줘.
이번 적용 작업을 승인한다. 운영 compose 파일·Docker context·프로젝트 이름과 로컬 수정 상태를 먼저 확인하고 기존 환경을 보존해줘.

docs/FACE_PREPROCESSING_DEPLOY.md와 AGENTS.md를 읽고 main의 변경 범위를 검토해줘. backend/app/services/face_preprocess_service.py와 패키지된 YuNet 모델·라이선스가 포함되는지 확인해줘. 선행 001~007이 누락되어 있다면 자동 SQL 적용 없이 보고해줘. 얼굴 기능 자체에는 새 마이그레이션이 없어.

현재 API health와 분석 대기·처리 작업, 실행 중 학습을 확인하고 새 분석 유입이 없는 안전한 시점에 진행해줘. 큐나 진행 중 학습을 버리거나 강제 종료하지 마. 소스가 API·분석·학습 서비스에 공유되므로 운영 폴더 갱신 전 안전한 전환 시점을 확보해줘.

git pull --ff-only로 승인한 main을 반영하되 로컬 변경을 강제 덮어쓰지 마. 이번에는 OpenCV가 추가됐으므로 backend-worker 이미지를 실제로 빌드하고 해당 컨테이너를 재생성해줘. API도 재시작해줘. 실제 운영 compose 파일과 옵션을 유지하고 다른 서비스는 불필요하게 재시작하지 마.

새 Worker에서 cv2 버전·패키지된 YuNet 체크섬·검출기 로딩과 API health를 확인해줘. 가능하면 테스트 계정으로 얼굴 없음→skipped/no_face 및 얼굴 있음→face_crop.jpg 모델 입력을 확인해줘. 얼굴 없는 회차에서 새 분석 결과·알림·학습 자료가 생성되지 않는지 확인해줘. 실제 푸시는 보내지 마. 테스트·합성 자료는 기존 학습 제외 정책을 지켜줘.

DB·과거 분석·가중치·기록·비밀키·볼륨을 보존하고 down -v, DB 초기화, 임의 모델 활성화는 금지해줘. 이전 이미지와 커밋을 기록해 서비스 기동 실패 시 안전하게 복귀할 수 있게 해줘. 운영 DB 내용을 출력하거나 백업을 외부로 보내지 마.

완료 후 적용 전후 커밋, Worker 빌드·재생성 여부, API/Worker 상태, 검증 성공/실패/미검증, DB·가중치 보존, 실기기에서 확인할 항목과 롤백 방법을 요약해줘. 실제 영아 검출률이나 운영 GPU 분류를 검증하지 않았다면 명확히 미검증으로 표시해줘. APK 재빌드는 필요 없어.
```
