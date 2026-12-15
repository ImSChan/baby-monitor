import json
from datetime import timedelta
from pathlib import Path
from uuid import uuid4
import pytest
from PIL import Image
from sqlmodel import Session, select
from app.models import EmotionEvent, NotificationEvent, NotificationObservation, InferenceFeedback
from app.services import face_preprocess_service as faces
from app.services.confirmed_state_service import latest_confirmed_summary
from app.utils.time import kst_now


def test_real_yunet_loads_packaged_model_and_rejects_blank_image(tmp_path):
    source=tmp_path/'blank.png';Image.new('RGB',(320,240),'white').save(source)
    crop,meta=faces.crop_face(str(source),tmp_path)
    assert crop is None and meta['status']=='no_face'
    assert not (tmp_path/'face_crop.jpg').exists()


def test_crop_uses_largest_face_with_clipped_margin_and_preserves_original(tmp_path,monkeypatch):
    source=tmp_path/'frame.png';Image.new('RGB',(200,120),'blue').save(source)
    original=source.read_bytes()
    monkeypatch.setattr(faces,'detect_faces',lambda image:[[10,10,20,20,.99],[150,60,50,60,.9]])
    crop,meta=faces.crop_face(str(source),tmp_path)
    assert meta['faceCount']==2 and meta['cropBox']==[145,54,200,120]
    assert Image.open(crop).size==(55,66)
    assert source.read_bytes()==original


def test_no_detection_never_falls_back_to_uncropped_frame(tmp_path,monkeypatch):
    source=tmp_path/'frame.png';Image.new('RGB',(100,100)).save(source)
    monkeypatch.setattr(faces,'detect_faces',lambda image:[])
    assert faces.crop_face(str(source),tmp_path)[0] is None
    with pytest.raises(ValueError):faces.crop_face(str(source),tmp_path/'other')


def job(tmp_path,user_id=1):
    rid=str(uuid4());directory=tmp_path/rid;directory.mkdir()
    frame=directory/'frame.jpg';Image.new('RGB',(100,100)).save(frame)
    metadata={'request_id':rid,'user_id':user_id,'status':'queued','selected_frame_path':str(frame)}
    path=directory/'metadata.json';path.write_text(json.dumps(metadata))
    return {'request_id':rid,'user_id':user_id,'camera_id':None,'request_dir':str(directory),
            'metadata_path':str(path),'selected_frame_path':str(frame),'audio_path':'must-not-convert.wav'}


def prepare_worker(db,monkeypatch):
    from app.workers import analysis_worker as worker
    monkeypatch.setattr(worker,'engine',db)
    monkeypatch.setattr(worker,'set_job_status',lambda *a,**k:None)
    monkeypatch.setattr(worker,'set_job_result',lambda *a,**k:None)
    monkeypatch.setattr(worker,'publish_face_status',lambda *a:None)
    return worker


def test_missing_face_skips_audio_model_event_notification_and_feedback(db,tmp_path,monkeypatch):
    worker=prepare_worker(db,monkeypatch);item=job(tmp_path)
    monkeypatch.setattr(worker,'crop_face',lambda *a:(None,{'status':'no_face','version':faces.VERSION}))
    def forbidden(*a,**k):raise AssertionError('must not run inference/audio conversion')
    monkeypatch.setattr(worker,'convert_audio_to_wav',forbidden)
    monkeypatch.setattr(worker,'run_multimodal_inference',forbidden)
    worker.process_job(item)
    data=json.loads(Path(item['metadata_path']).read_text(encoding='utf-8'))
    assert data['status']=='skipped' and data['skip_reason']=='no_face'
    with Session(db) as session:
        for model in [EmotionEvent,NotificationEvent,InferenceFeedback]:
            assert not session.exec(select(model)).all()
        assert not session.exec(select(NotificationObservation)).all()


def test_worker_passes_only_crop_to_model_and_saves_it_for_training(db,tmp_path,monkeypatch):
    worker=prepare_worker(db,monkeypatch);item=job(tmp_path);item['audio_path']=None
    cropped=Path(item['request_dir'])/'face_crop.jpg';Image.new('RGB',(40,40)).save(cropped)
    monkeypatch.setattr(worker,'crop_face',lambda *a:(str(cropped),{'status':'detected','version':faces.VERSION}))
    received=[]
    def infer(**kwargs):
        received.append(kwargs['frame_paths'])
        return {'need':'feeding','emotion':'배고픔','confidence':.8,'topPredictions':[{'need':'feeding','confidence':.8}]}
    monkeypatch.setattr(worker,'run_multimodal_inference',infer)
    worker.process_job(item)
    data=json.loads(Path(item['metadata_path']).read_text(encoding='utf-8'))
    assert data['status']=='completed'
    assert received==[[str(cropped)]]
    assert data['selected_frame_path']==str(cropped) and data['model_frame_paths']==[str(cropped)]


def test_skipped_face_check_keeps_two_hits_then_confirms_third_valid_result(db,tmp_path,monkeypatch):
    now=kst_now()
    with Session(db) as session:
        initial=[]
        for i in range(2):
            row=EmotionEvent(user_id=1,need='feeding',emotion='배고픔',confidence=.8,created_at=now-timedelta(seconds=10-i))
            session.add(row);session.flush();initial.append(row.id)
        session.commit()
        assert latest_confirmed_summary(session,1) is None
    worker=prepare_worker(db,monkeypatch)
    monkeypatch.setattr(worker,'crop_face',lambda *a:(None,{'status':'no_face','version':faces.VERSION}))
    worker.process_job(job(tmp_path))
    with Session(db) as session:
        assert latest_confirmed_summary(session,1) is None
        row=EmotionEvent(user_id=1,need='feeding',emotion='배고픔',confidence=.8)
        session.add(row);session.commit();session.refresh(row)
        assert latest_confirmed_summary(session,1)['sampleIds']==initial+[row.id]


def test_face_live_status_requires_owned_active_session_and_expires(db,client,auth,monkeypatch):
    from app.routers import inference
    from app.services.live_signaling_service import live_session_manager
    from app.services import face_status_service
    client.app.include_router(inference.router,prefix='/api/inference')
    async def owned(sid,uid):return {'sessionId':sid} if uid==1 and sid=='mine' else None
    monkeypatch.setattr(live_session_manager,'get_session',owned)
    monkeypatch.setattr(face_status_service,'read',lambda uid,sid:{'status':'unknown'})
    url='/api/inference/face-status?live_session_id=mine'
    assert client.get(url).status_code==403
    assert client.get(url,headers=auth(2)).status_code==404
    assert client.get(url,headers=auth(1)).json()=={'status':'unknown'}
    assert client.get(url,headers=auth(1)).headers['cache-control']=='private, no-store'


def test_live_hint_is_ephemeral_and_scoped_to_user_and_session(monkeypatch):
    from app.services import face_status_service as status
    calls=[];monkeypatch.setattr(status.redis_client,'set',lambda *a,**kw:calls.append((a,kw)))
    status.publish(1,'mine','no_face')
    assert calls[0][1]['ex']==15
    assert calls[0][0][0]!=status.key(2,'mine') and calls[0][0][0]!=status.key(1,'other')


def test_skipped_face_and_legacy_marker_preserve_notification_streak(db,tmp_path,monkeypatch):
    from test_notification_inbox import observe, enable
    enable(db)
    assert observe(db,'feeding') is None
    assert observe(db,'feeding') is None
    worker=prepare_worker(db,monkeypatch)
    monkeypatch.setattr(worker,'crop_face',lambda *a:(None,{'status':'no_face','version':faces.VERSION}))
    worker.process_job(job(tmp_path))
    # Existing markers from the earlier release are ignored, never deleted.
    with Session(db) as session:
        session.add(NotificationObservation(user_id=1,request_id=str(uuid4()),camera_key=0,state='__no_face__'))
        session.commit()
    assert observe(db,'feeding') is not None
    assert observe(db,'feeding') is None


def test_training_does_not_fall_back_to_full_frame_when_face_crop_is_missing(db,tmp_path):
    from training_helpers import add_feedback
    from app.services.training_data_service import load_feedback_sample
    ids=add_feedback(db,tmp_path,'feeding',metadata_changes={'facePreprocessing':{'version':faces.VERSION,'status':'detected'}})
    with Session(db) as session:
        feedback=session.get(InferenceFeedback,ids[0])
        with pytest.raises(ValueError,match='Missing face crop'):
            load_feedback_sample(feedback,root=tmp_path)
