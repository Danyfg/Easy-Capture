"""Propuestas de icono de Easy Capture: la A es la que usa la aplicación.

render(k, n) dibuja la opción a, b, c o d a n píxeles. tools/make_assets.py lo usa para crear assets/icon.*
Uso:  python design/logo/draw.py   (regenera los PNG y comparativa.png)
"""
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
from PySide6.QtGui import QPainter,QPainterPath,QImage,QColor,QPen,QLinearGradient,QBrush
from PySide6.QtCore import Qt,QRectF
root=Path(__file__).parent
current=Image.open(root/'anterior.png').convert('RGBA')
def render(k,n):
    if k=='old':return current.resize((n,n),Image.Resampling.LANCZOS)
    s=max(512,n*2)
    im=QImage(s,s,QImage.Format_RGBA8888);im.fill(0)
    p=QPainter(im);p.setRenderHint(QPainter.Antialiasing);p.scale(s/100,s/100)
    def brush(c):
        if isinstance(c,str):return QBrush(QColor(c))
        g=QLinearGradient(22,4,74,96)
        for i,v in enumerate(c):g.setColorAt(i/(len(c)-1),QColor(v))
        return QBrush(g)
    def paint(q,c,w=0):
        if w:p.strokePath(q,QPen(brush(c),w,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
        else:p.fillPath(q,brush(c))
    def box(x,y,a,b,r,c,w=0):
        q=QPainterPath();q.addRoundedRect(QRectF(x,y,a,b),r,r);paint(q,c,w)
    def path(c,w,start,*args):
        q=QPainterPath();q.moveTo(*start)
        for z in args:
            if len(z)==2:q.lineTo(*z)
            else:q.quadTo(*z)
        paint(q,c,w);return q
    def solid(c,pts,w=2,edge=None):
        q=path(c,0,*pts);q.closeSubpath();paint(q,edge or c,w);paint(q,c)
    tiny=n<=24
    white='#ffffff';ink='#092539'
    if k=='a':
        box(1,1,98,98,25,('#5d89ff','#525bf3','#8b50ed'))
        for i in [-1,1]:
            for j in [-1,1]:
                p.save();p.translate(50,50);p.scale(i,j)
                path(white,9 if tiny else 7,(15,30),(24,30),(30,30,30,24),(30,15));p.restore()
        if tiny:p.translate(5,5);p.scale(.9,.9)
        solid('#ffffff',[(55,25),(33,53),(48,53),(44,75),(67,45),(52,45)],3)
    if k=='b':
        box(2,9,88,70,17,ink)
        box(9,16,74,56,10,('#52f7ce','#00b9b6'))
        if not tiny:
            path(ink,5,(20,37),(20,27),(30,27))
        solid(white,[(41,38),(91,58),(77,64),(92,84),(82,94),(62,74),(55,91)],10,ink)
    if k=='c':
        box(1,1,98,98,49,('#ffb238','#fc5024','#dc313c'))
        p.translate(50,50);p.rotate(-11)
        box(-32,-26,64,52,9,'#351c30')
        box(-26,-20,52,40,4,'#fff5dc')
        solid('#351c30',[(-28,12),(-11,-5),(2,8),(12,0),(28,15),(28,22),(-28,22)],1)
        box(6,-15,12,12,6,'#fa5725')
    if k=='d':
        box(22,6,75,63,14,('#ff81b4','#d33392'))
        box(3,29,76,64,14,'#24204c')
        box(10,36,62,50,8,('#827aff','#4933cf'))
        q=QPainterPath();q.addRoundedRect(QRectF(10,36,62,50),8,8)
        p.save();p.setClipPath(q)
        solid('#f5f2ff',[(5,25),(80,25),(80,47),(5,76)])
        p.restore()
        path('#24204c',14,(6,76),(76,49))
        path('#ff75ac',9 if tiny else 7,(6,76),(76,49))
    p.end()
    return Image.frombytes('RGBA',(s,s),bytes(im.bits())).resize((n,n),Image.Resampling.LANCZOS)
def main():
    keys=['old','a','b','c','d']
    board=Image.new('RGB',(1350,880));draw=ImageDraw.Draw(board)
    for row,(bg,fg) in enumerate([('#0e1117','#f7f8ff'),('#f4f6fb','#17213a')]):
        y=row*440;draw.rectangle((0,y,1350,y+440),fill=bg)
        for i,k in enumerate(keys):
            x=135+i*270
            def label(x,y,t,z):
                draw.text((x,y),t,font=ImageFont.truetype('C:/Windows/Fonts/seguisb.ttf',z),fill=fg,anchor='mm')
            label(x,y+39,['Anterior','A   Destello','B   Clic','C   Instantánea','D   Barrido'][i],21)
            for size,dx in [(184,0),(16,-94),(24,-41),(32,19),(48,89)]:
                icon=render(k,size)
                board.paste(icon,(x+dx-size//2,y+(167 if size==184 else 336)-size//2),icon)
                if size!=184:
                    label(x+dx,y+389,str(size),14)
                    if i and not row:icon.save(root/f'{k}_{size}.png')
            if i and not row:render(k,1024).save(root/f'{k}.png')
    board.save(root/'comparativa.png')

if __name__=='__main__':
    main()
