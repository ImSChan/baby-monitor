"""Ephemeral, owner/session-scoped live-view hint; never a push notification."""
import hashlib
import json
from app.services.inference_queue_service import redis_client
from app.utils.time import kst_now


def key(user_id, session_id):
    return f'face_status:{user_id}:' + hashlib.sha256(session_id.encode()).hexdigest()


def publish(user_id, session_id, status, captured_at=None):
    if session_id:
        redis_client.set(key(user_id,session_id), json.dumps({
            'status': status, 'checkedAt': kst_now().isoformat(), 'capturedAt': captured_at,
        }), ex=15)


def read(user_id, session_id):
    value = redis_client.get(key(user_id,session_id))
    return json.loads(value) if value else {'status':'unknown'}
