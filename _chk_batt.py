"""核验电量三卡：白体/透明圆角/三张差异。"""
import numpy as np
from PIL import Image
import os
CARDS=r"D:\代码\phone-remote\web-src\public\cards"
def rounded_mask(size,radius,ss=4):
    from PIL import ImageDraw
    m=Image.new("L",(size*ss,size*ss),0); ImageDraw.Draw(m).rounded_rectangle([0,0,size*ss-1,size*ss-1],radius=radius*ss,fill=255)
    return m.resize((size,size),Image.LANCZOS)
mask=np.asarray(rounded_mask(512,76))
imgs={}
for lang in ("zh","en","ar"):
    p=os.path.join(CARDS,f"battery_{lang}.png")
    a=np.asarray(Image.open(p).convert("RGBA")).astype(np.int32)
    h,w,_=a.shape; rgb=a[:,:,:3]; al=a[:,:,3]
    white=((rgb.mean(axis=2)>200)&(al>200)).sum()
    dark=((rgb.mean(axis=2)<100)&(al>200)).sum()
    # 四角透明
    corners=[al[:24,:24],al[:24,-24:],al[-24:,:24],al[-24:,-24:]]
    corner_opaque=sum(int((c>40).sum()) for c in corners)
    # 圆角外残留（mask=0 但 alpha>0）
    out_res=int(((mask<10)&(al>0)).sum())
    imgs[lang]=rgb.astype(np.uint8)
    print(f"{lang}: {os.path.getsize(p)}B 白体={white} 暗字={dark} 四角不透明={corner_opaque} 圆角外残留={out_res}")
# 两两差异
import itertools
for a,b in itertools.combinations(("zh","en","ar"),2):
    diff=np.abs(imgs[a].astype(int)-imgs[b].astype(int)).mean()
    print(f"  {a}vs{b} 平均差异={diff:.1f}")
