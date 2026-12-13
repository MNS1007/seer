"""Visual tracker check: tracked end poses drawn on 8 random oblique clips.  python3 -m pan_judge.overlay_check <seed> <out.png>"""
import json,cv2,numpy as np,glob,random,os,sys
random.seed(int(sys.argv[1]))
R='/Users/mns/developer/pan2-setup/runs/pan_judge_oblique'; C='/Users/mns/developer/pan2-setup/data/cases_oblique'
ds=sorted(glob.glob(R+'/*/S1/*/ending.json')); random.shuffle(ds)
tiles=[]
for e in ds[:8]:
  p=e.split('/')[-4]; j=json.load(open(e))['ending']; t=json.load(open(C+'/'+p+'_tx/truth.json'))
  Hi=np.linalg.inv(np.array(t['pixel_to_ground']))
  cap=cv2.VideoCapture(e.replace('ending.json','output.mp4')); f=None
  while True:
    ok,g=cap.read()
    if not ok: break
    f=g
  if f is None: continue
  for k,col in (('A',(255,255,0)),('B',(0,255,255))):
    if not j.get(k): continue
    q=Hi@np.array([j[k]['x'],j[k]['y'],1]); q=(q[:2]/q[2]).astype(int)
    cv2.circle(f,(int(q[0]),int(q[1])),16,col,3); cv2.putText(f,k,(int(q[0])+18,int(q[1])),0,1.2,col,3)
  cv2.putText(f,p[-14:]+' '+e.split('/')[-2]+(' valid' if j.get('valid') else ' INVALID'),(10,40),0,1.1,(255,255,255),3)
  tiles.append(cv2.resize(f,(624,352)))
g=np.vstack([np.hstack(tiles[i:i+2]) for i in range(0,len(tiles)-1,2)])
cv2.imwrite(sys.argv[2],g)
