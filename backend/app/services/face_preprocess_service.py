"""Local CPU face localization; no identity or age recognition."""
from functools import lru_cache
from pathlib import Path
from threading import Lock
import hashlib
import math

VERSION = 'yunet-face-crop-v1'
MODEL = Path(__file__).resolve().parents[1] / 'assets/face_detection/yunet.onnx'
MODEL_SHA256 = '8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4'
_lock = Lock()


@lru_cache(maxsize=1)
def detector():
    import cv2
    if hashlib.sha256(MODEL.read_bytes()).hexdigest() != MODEL_SHA256:
        raise RuntimeError('Face detector model checksum mismatch')
    return cv2.FaceDetectorYN.create(str(MODEL), '', (320, 320), .8, .3, 1000)


def detect_faces(image):
    import cv2
    import numpy as np
    scale = min(1.0, 960 / max(image.size))
    small = image.resize((max(1, round(image.width*scale)), max(1, round(image.height*scale))))
    pixels = cv2.cvtColor(np.asarray(small), cv2.COLOR_RGB2BGR)
    with _lock:
        model = detector()
        model.setInputSize(small.size)
        _, faces = model.detect(pixels)
    return [] if faces is None else [
        [float(v)/scale for v in face[:4]] + [float(face[-1])] for face in faces]


def crop_face(frame_path, request_dir):
    from PIL import Image, ImageOps
    directory = Path(request_dir).resolve()
    if not frame_path:
        return None, {'version': VERSION, 'status': 'no_face', 'reason': 'frame_missing'}
    path = Path(frame_path).resolve()
    if not path.is_relative_to(directory):
        raise ValueError('Face input is outside request directory')
    with Image.open(path) as source:
        if source.width*source.height > 12000000:
            raise ValueError('Frame is too large for face detection')
        image = ImageOps.exif_transpose(source).convert('RGB')
    faces = [box for box in detect_faces(image) if len(box)==5 and
             all(math.isfinite(v) for v in box) and box[2]>=16 and box[3]>=16 and box[4]>=.8
             and box[0]<image.width and box[1]<image.height and box[0]+box[2]>0 and box[1]+box[3]>0]
    if not faces:
        return None, {'version': VERSION, 'status': 'no_face', 'faceCount': 0}
    x,y,w,h,confidence = max(faces, key=lambda box: (box[2]*box[3],box[4]))
    # Ten percent margin on every side; keep the raw live stream unchanged.
    bounds = (max(0,math.floor(x-w*.1)),max(0,math.floor(y-h*.1)),
              min(image.width,math.ceil(x+w*1.1)),min(image.height,math.ceil(y+h*1.1)))
    crop = image.crop(bounds)
    target = directory/'face_crop.jpg'
    temporary = directory/'face_crop.tmp'
    crop.save(temporary,format='JPEG',quality=95)
    temporary.replace(target)
    return str(target), {'version': VERSION, 'status': 'detected', 'faceCount': len(faces),
        'selection': 'largest_face', 'box': [round(v,2) for v in (x,y,w,h)],
        'cropBox': list(bounds), 'confidence': round(confidence,6)}
