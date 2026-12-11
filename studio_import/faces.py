"""Local research embedding adapters. One authorized class, no identity assignment."""
from pathlib import Path
import cv2
import numpy as np

def recognition_blob(image):
    return ((image[:,:,::-1].astype(np.float32)-127.5)/127.5).transpose(2,0,1)[None]

class FaceLab:
    def __init__(self,root):
        root=Path(root)
        self.detector=cv2.FaceDetectorYN.create(str(root/'opencv/yunet.onnx'),'',(320,320),score_threshold=.7)
        self.sface=cv2.FaceRecognizerSF.create(str(root/'opencv/sface.onnx'),'')
        self.aura=__import__('onnxruntime').InferenceSession(str(root/'auraface/glintr100.onnx'),providers=['CPUExecutionProvider'])
    def embed(self,data,engine):
        image=cv2.imdecode(np.frombuffer(data,np.uint8),cv2.IMREAD_COLOR)
        if image is None: raise ValueError('Unsupported test image')
        self.detector.setInputSize((image.shape[1],image.shape[0]));_,faces=self.detector.detect(image)
        out=[]
        for face in [] if faces is None else faces:
            aligned=self.sface.alignCrop(image,face)
            if engine=='sface': embedding=self.sface.feature(aligned)[0]
            elif engine=='auraface':
                tensor=recognition_blob(aligned)
                name=self.aura.get_inputs()[0].name; embedding=self.aura.run(None,{name:tensor})[0][0]
            else: raise ValueError('Unknown research engine')
            embedding=np.asarray(embedding,dtype=np.float64); embedding/=np.linalg.norm(embedding)
            out.append({'embedding':embedding.tolist(),'box':face[:4].tolist(),'detector_score':float(face[-1])})
        return {'faces':out}
