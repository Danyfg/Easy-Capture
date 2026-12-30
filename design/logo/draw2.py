"""Propuestas de icono en amarillo de Easy Capture: la E es la que usa la aplicación.

render(k, n) dibuja la opción e, f o g a n píxeles. tools/make_assets.py lo usa para crear assets/icon.*
Uso:  python design/logo/draw2.py   (regenera los PNG, comparativa2.png y pixeles2.png)
"""
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
from PySide6.QtGui import QPainter,QPainterPath,QImage,QColor,QPen
from PySide6.QtCore import Qt,QRectF
root=Path(__file__).resolve().parent
Y='#FFCF24'
K='#161A18'
def render(k,n):
    s=max(384,n*2)
    im=QImage(s,s,QImage.Format_RGBA8888);im.fill(0)
    p=QPainter(im);p.setRenderHint(QPainter.Antialiasing);p.scale(s/100,s/100)
    tiny=n<=20
    w=6 if tiny else 4 if n<=32 else 3
    def paint(q,c,b=0):
        p.fillPath(q,QColor(c))
        if b:p.strokePath(q,QPen(QColor(K),b,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
    def box(x,y,a,h,r,c,b=0):
        q=QPainterPath();q.addRoundedRect(QRectF(x,y,a,h),r,r);paint(q,c,b)
    def poly(pts,c,b=0):
        q=QPainterPath();q.moveTo(*pts[0])
        for pt in pts[1:]:q.lineTo(*pt)
        q.closeSubpath();paint(q,c,b)
    if k=='e':
        box(3.125,3.125,93.75,93.75,21,Y,w)
        p.save()
        if n<=24:
            p.translate(-3,-3);p.scale(1.06,1.06)
        for i in range(4):
            q=QPainterPath();q.moveTo(37,21);q.lineTo(28,21);q.quadTo(21,21,21,28);q.lineTo(21,37)
            p.strokePath(q,QPen(QColor(K),8,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
            p.translate(100,0);p.rotate(90)
        p.restore()
        poly([(35,32),(69,49),(55,53),(64,65),(56,70),(47,57),(39,69)],K,2)
    elif k=='f':
        q=QPainterPath();q.moveTo(16,7);q.lineTo(84,7);q.quadTo(97,7,97,20);q.lineTo(97,43);q.lineTo(58,82);q.lineTo(16,82);q.quadTo(3,82,3,69);q.lineTo(3,20);q.quadTo(3,7,16,7)
        paint(q,Y,w)
        q=QPainterPath();q.moveTo(53,82);q.lineTo(53,54);q.quadTo(53,43,64,43);q.lineTo(97,43);q.lineTo(58,82);paint(q,K,w)
        edge=56 if n<=24 else 63
        q=QPainterPath();q.moveTo(edge,94);q.lineTo(97,edge-3);q.lineTo(97,85);q.quadTo(97,94,88,94);q.closeSubpath();paint(q,Y,4 if tiny else w)
        box(15,20,33 if tiny else 24,9,4,K)
        if not tiny:box(44,20,9,9,4.5,K)
    elif k=='g':
        box(3,8,94,84,13,Y,w)
        for j in range(-2 if tiny else -3,3 if tiny else 4):
            h=13 if j%2==0 else 8
            box(50+j*(15 if tiny else 11)-(3 if tiny else 2),8,6 if tiny else 4,h,2,K)
        box(14,32,72,49,6,K)
        if n<=16:poly([(18,75),(46,46),(82,75)],Y)
        else:poly([(18,77),(39,51),(54,67),(65,56),(82,77)],Y)
        if n>16:box(59,38,12,12,6,Y)
    else:
        p.end();raise ValueError(k)
    p.end()
    result=Image.frombytes('RGBA',(s,s),bytes(im.constBits())).resize((n,n),Image.Resampling.LANCZOS)
    result.putalpha(result.getchannel('A').point(lambda a: 0 if a<5 else a))
    return result
if __name__=='__main__':
    old=Image.open(root/'a.png').convert('RGBA')
    sizes=[16,20,24,32,48]
    icons={(k,n):render(k,n) for k in 'efg' for n in sizes+[192,1024]}
    for (k,n),img in icons.items():
        if n!=192:img.save(root/(k+('' if n==1024 else '_'+str(n))+'.png'))
    sheet=Image.new('RGB',(1320,864));d=ImageDraw.Draw(sheet)

    for row,(bg,fg) in enumerate([('#1B1E1C','#F5F6F4'),('#F5F6F4',K)]):
        y=row*432;d.rectangle((0,y,1320,y+432),bg)

        for i,(k,name) in enumerate(zip('oefg',['A   Destello','E   Selección','F   Recorte','G   Regla'])):
            x=i*330+165
            d.text((x,y+40),name,font=ImageFont.truetype('seguisb.ttf',22),fill=fg,anchor='mm')
            for n,dx in zip([192]+sizes,[0,-120,-67,-12,47,114]):
                im=old.resize((n,n),Image.Resampling.LANCZOS) if k=='o' else icons[k,n]
                sheet.paste(im,(x+dx-n//2,y+(173 if n==192 else 334)-n//2),im)
                if n!=192:d.text((x+dx,y+386),str(n),font=ImageFont.truetype('segoeui.ttf',15),fill=fg,anchor='mm')
    sheet.save(root/'comparativa2.png')
    zoom=Image.new('RGB',(1080,1080))
    for a,bg in enumerate(['#1B1E1C','#F5F6F4']):
        ImageDraw.Draw(zoom).rectangle((0,a*540,1080,a*540+540),bg)
        for i,k in enumerate('efg'):
            for j,n in enumerate(sizes):
                m=n*(160//n);z=icons[k,n].resize((m,m),Image.Resampling.NEAREST)
                zoom.paste(z,(108+j*216-m//2,90+a*540+i*180-m//2),z)
    zoom.save(root/'pixeles2.png')


