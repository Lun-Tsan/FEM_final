"""Render scientific plots from COMSOL grid samples, without synthesizing wave motion."""
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw,ImageFont
import functools,subprocess,sys
ROOT=Path(__file__).resolve().parent
def load(key):
    with np.load(ROOT/key/'velocity.npz') as z:
        return z['field'],z['sig']
A,sa=load('Pristine')
B,sb=load('Notched')
C,sc=load('Plate3D')
D=B-A
bg='#091829'; ink='#f4f8ff'; text='#bbccdf'; muted='#92acc5'; grid='#2a425c'
gold='#ffc56f'; mint='#53e4d2'; white='#f5f7f5'
stops=np.array([[18,62,171],[33,140,226],[148,208,243],[242,245,244],[252,195,148],[243,108,60],[171,25,49]])
palette=np.stack([np.interp(np.linspace(0,6,2049),range(7),ch) for ch in stops.T],axis=1).astype('uint8')
@functools.lru_cache(None)
def font(size,bold):
    return ImageFont.truetype('C:/Windows/Fonts/'+('msjhbd.ttc' if bold else 'msjh.ttc'),size)
def label(d,x,y,s,size=27,c=ink,bold=False,anchor='lm'):
    d.text((x,y),s,font=font(size,bold),fill=c,anchor=anchor)
def fieldplot(f,arr,x,y,w,h,limit):
    # Interpolate the scalar field on a regular physical grid; apply the palette after interpolation.
    vals=Image.fromarray(np.nan_to_num(arr[::-1])).resize((w,h),Image.Resampling.BILINEAR)
    idx=(np.clip(np.asarray(vals)/limit,-1,1)*1024+1024).astype(np.int32)
    f.paste(Image.fromarray(palette[idx]),(x,y))
def header(t,dim):
    f=Image.new('RGB',(1920,1080),bg);d=ImageDraw.Draw(f)
    label(d,74,51,'COMSOL  6.4      /      LAMB WAVES      /      '+('2D   PLANE STRAIN' if dim==2 else '3D   TOP VIEW'),23,mint,True)
    label(d,72,119,'缺口如何改變鋼板中的 Lamb 波？' if dim==2 else 'Lamb 波在鋼板表面的傳播',54,ink,True)
    label(d,1846,84,f'{t:.2f} μs',56,ink,True,'rm')
    d.line((1440,141,1845,141),grid,7)
    d.line((1440,141,1440+405*t/(100 if dim==2 else 50),141),mint,7)
    return f,d
def legend(d,x,y,lab,color):
    d.line((x,y,x+39,y),color,5)
    label(d,x+52,y,lab,24,color,True)
def scale(f,d,x,y,w,limit):
    fieldplot(f,np.linspace(-limit,limit,513,dtype=np.float32)[None,:],x,y,w,18,limit)
    for j,v in enumerate((f'-{limit}','0','+'+str(limit))):
        label(d,x+w*j/2,y+39,v,20,text,False,'mm')
def plot(d,x,y,w,h,samples,i):
    for val in (-30,0,30):
        yp=y+(30-val)*h/60
        d.line((x,yp,x+w,yp),grid,2)
        label(d,x-15,yp,('%+d'%val if val else '0'),20,muted,False,'rm')
    n=len(samples[0][0])-1
    for j in range(6):
        xp=x+w*j/5
        d.line((xp,y,xp,y+h),grid,1)
        label(d,xp,y+h+22,str(int(j*n/20)),20,muted,False,'mm')
    xp=x+w*i/n
    d.line((xp,y-5,xp,y+h+5),text,2)
    for s,color in samples:
        pts=[(round(x+w*j/n),round(y+h*(.5-v/60))) for j,v in enumerate(s[:i+1])]
        if len(pts)>1:d.line(pts,fill=color,width=4,joint='curve')
        x0,y0=pts[-1];d.ellipse((x0-6,y0-6,x0+6,y0+6),color)
def render2(i):
    f,d=header(i/4,2)
    x,w,h=320,1500,96
    label(d,76,195,'厚度放大 16 倍',24,muted)
    for pos,name,co,anchor in [(0,'激振區',mint,'lm'),(50,'R1   50 mm',ink,'mm'),(100,'缺口   100 mm',gold,'mm'),(150,'R2   150 mm',ink,'mm'),(250,'250 mm',text,'rm')]:
        xp=x+6*pos
        label(d,xp,195,name,25,co,True,anchor)
        d.line((xp,220,xp,233),co,2)
    for j,(title,desc,arr,col) in enumerate([('無缺口板','完整鋼板',A,mint),('有缺口板','缺口深 0.5 mm',B,gold),('速度差','有缺口減去無缺口',D,ink)]):
        y=241+137*j
        label(d,76,y+27,title,35,col,True)
        label(d,76,y+76,desc,22,text)
        fieldplot(f,arr[i],x,y,w,h,30)
        if j:
            d.rectangle((x+597,y,x+603,y+47),bg)
            d.line([(x+596,y-1),(x+596,y+48),(x+604,y+48),(x+604,y-1)],'#804811',2)
            d.polygon([(x+592,y-15),(x+608,y-15),(x+600,y-4)],gold)
        if j<2:
            d.line((x,y-3,x+30,y-3),mint,6)
            for xp in [x+300,x+900]:
                d.ellipse((xp-7,y-8,xp+7,y+6),bg,ink,3)
    label(d,76,661,'垂直速度  (mm/s)',25,text,True)
    scale(f,d,335,645,392,30)
    label(d,802,660,'藍色向下，紅色向上。色階固定，超出範圍以端點色顯示。',23,text)
    d.line((76,711,1844,711),grid,2)
    for x0,ch,lab in [(132,0,'R1   缺口前'),(1048,2,'R2   缺口後')]:
        label(d,x0-52,758,lab,30,ink,True)
        label(d,x0+154,760,'mm/s',21,muted)
        legend(d,x0+390,758,'無缺口',mint);legend(d,x0+582,758,'有缺口',gold)
        plot(d,x0,810,760,152,[(sa[:,ch],mint),(sb[:,ch],gold)],i)
    label(d,76,1035,'200 kHz    /    鋼板 250 × 1 mm    /    缺口寬 1 mm    /    MUMPS    /    h = 0.25 mm    /    Δt = 62.5 ns',23,text)
    label(d,1844,1035,'時間  (μs)',22,muted,False,'rm')
    return f
def render3(i):
    f,d=header(i/4,3)
    x,y,w,h=121,220,875,750
    # Mirror only for display about y=0, without duplicating the middle line.
    surf=np.concatenate((C[i,:0:-1],C[i]),axis=0)
    fieldplot(f,surf,x,y,w,h,30)
    for j in range(0,71,10):
        xp=x+w*j/70
        d.line((xp,y+h,xp,y+h+8),text,2)
        label(d,xp,y+h+31,str(j),22,text,False,'mm')
    for j in range(-30,31,10):
        yp=y+h*(30-j)/60
        label(d,x-18,yp,str(j),22,text,False,'rm')
    label(d,x,y-30,'y  (mm)',22,text)
    label(d,x+w,y-30,'鋼板上表面     70 × 60 mm',24,ink,True,'rm')
    label(d,x+w/2,1040,'x  (mm)',22,text,False,'mm')
    ym=y+h/2
    for xp in range(x,x+w,17):d.line((xp,ym,xp+8,ym),'#334761',2)
    for pos,txt in [(10,'激振區'),(25,'R1'),(55,'R2')]:
        xp=x+w*pos/70
        if pos==10:
            d.rectangle((xp-31,ym-31,xp+31,ym+31),outline=bg,width=4)
        else:d.ellipse((xp-8,ym-8,xp+8,ym+8),ink,bg,4)
        d.line((xp,ym-32 if pos==10 else ym-9,xp,ym-59),bg,3)
        d.rounded_rectangle((xp-52,ym-105,xp+52,ym-58),8,bg)
        label(d,xp,ym-82,txt,22,ink,True,'mm')
    label(d,1090,230,'垂直速度  (mm/s)',28,ink,True)
    scale(f,d,1400,217,385,30)
    label(d,1090,301,'藍色向下，紅色向上。色階在 ±30 mm/s 截止。',22,text)
    for y0,ch,txt,col in [(365,0,'R1   x = 25 mm',mint),(653,2,'R2   x = 55 mm',gold)]:
        label(d,1090,y0,txt,29,col,True)
        label(d,1806,y0,f'{sc[i,ch]:+.2f} mm/s',25,col,True,'rm')
        plot(d,1150,y0+50,650,165,[(sc[:,ch],col)],i)
    label(d,1806,922,'時間  (μs)',22,muted,False,'rm')
    d.line((1090,948,1810,948),grid,2)
    label(d,1090,983,'3D 無缺口半模型，沿 y = 0 虛線鏡射顯示。',24,text)
    label(d,1090,1031,'200 kHz    /    MUMPS    /    h = 1 mm    /    Δt = 250 ns',23,text)
    return f
def output(name,fn,n,fps,still):
    fn(still).save(ROOT/(name+'.png'))
    if '--stills' in sys.argv:return
    cmd=['ffmpeg','-hide_banner','-loglevel','error','-y','-f','rawvideo','-pix_fmt','rgb24','-s','1920x1080','-r',str(fps),'-i','-','-an','-c:v','libx264','-preset','fast','-threads','4','-crf','15','-pix_fmt','yuv420p','-movflags','+faststart',str(ROOT/(name+'.mp4'))]
    with subprocess.Popen(cmd,stdin=subprocess.PIPE) as proc:
        for frame in range(n):
            raw=fn(frame).tobytes()
            proc.stdin.write(raw)
        for _ in range(fps):proc.stdin.write(raw)
        proc.stdin.close()
        if proc.wait():raise RuntimeError('video encoder failed')
if __name__=='__main__':
    output('Lamb_2D',render2,len(A),20,308)
    output('Lamb_3D',render3,len(C),15,96)
