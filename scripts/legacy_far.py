import sys, os, time, numpy as np, tempfile
sys.path.insert(0, sys.argv[1]); lfw=sys.argv[2]; n=int(sys.argv[3])
import cv2
os.chdir(tempfile.mkdtemp())
from face_auth import FaceAuthSystem
a=FaceAuthSystem()
def im(name,i): return os.path.join(lfw,name,f"{name}_{int(i):04d}.jpg")
lines=[l.split() for l in open(os.path.join(os.path.dirname(lfw),'pairs.txt')).read().splitlines()[1:]]
g=[((im(p[0],p[1]),im(p[0],p[2]))) for p in lines if len(p)==3][:n]
x=[((im(p[0],p[1]),im(p[2],p[3]))) for p in lines if len(p)==4][:n]
def f(p):
    rgb=cv2.cvtColor(cv2.imread(p),cv2.COLOR_BGR2RGB); r=a.face_detection.process(rgb)
    return a._extract_face_features(rgb,r.detections[0]) if r.detections else None
def s(pairs):
    o=[]
    for p,q in pairs:
        u,v=f(p),f(q)
        if u is not None and v is not None: o.append(np.dot(u,v)/(np.linalg.norm(u)*np.linalg.norm(v)+1e-6))
    return np.array(o)
G,X=s(g),s(x)
print(f"legacy: genuine n={len(G)} accepted {np.mean(G>.7):.1%}; impostor n={len(X)} FALSE ACCEPTED {np.mean(X>.7):.1%}; impostor median sim {np.median(X):.3f}")
best=max(((G>t).mean()+(X<=t).mean())/2 for t in np.linspace(.3,1,200)); print(f"best possible balanced accuracy at ANY threshold: {best:.1%}")
