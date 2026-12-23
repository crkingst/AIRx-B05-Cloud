"""High-resolution AIRx launch artwork, generated at build time."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageFilter

def create_splash(src):
    w,h=1920,1080
    fp=Path('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf')
    if not fp.is_file():
        fp=src/'addons/skin.estuary/fonts/NotoSans-Regular.ttf'
    def font(size): return ImageFont.truetype(str(fp),size)
    bg=Image.new('RGB',(w,h)); d=ImageDraw.Draw(bg)
    for y in range(h):
        v=max(0,1-abs(y-h*.49)/(h*.7))
        d.line((0,y,w,y),fill=(int(5+6*v),int(13+22*v),int(27+33*v)))
    glow=Image.new('RGB',(w,h)); g=ImageDraw.Draw(glow)
    g.ellipse((200,150,1500,900),fill=(7,46,96))
    g.ellipse((1130,350,1870,870),fill=(50,25,8))
    bg=Image.blend(bg,glow.filter(ImageFilter.GaussianBlur(140)),.43)
    d=ImageDraw.Draw(bg)
    d.arc((320,200,1600,855),190,344,fill=(32,117,179),width=4)
    d.arc((320,200,1600,855),8,159,fill=(186,105,25),width=4)
    f=font(330)
    a=d.textlength('AIR',font=f); b=d.textlength('x',font=f)
    x=(w-a-b)/2
    for word,px,top,bottom in (('AIR',x,(235,250,255),(26,148,255)),('x',x+a,(255,241,147),(255,119,24))):
        mask=Image.new('L',(w,h)); m=ImageDraw.Draw(mask)
        m.text((int(px),350),word,font=f,fill=255,anchor='lt',stroke_width=2)
        gradient=Image.new('RGB',(w,h)); gd=ImageDraw.Draw(gradient)
        for y in range(h):
            t=max(0,min(1,(y-350)/280))
            gd.line((0,y,w,y),fill=tuple(round(u+(v-u)*t) for u,v in zip(top,bottom)))
        bg.paste(top,(0,0,w,h),mask.filter(ImageFilter.GaussianBlur(23)).point(lambda p:p//3))
        bg.paste(gradient,(0,0,w,h),mask)
    d=ImageDraw.Draw(bg)
    d.line((670,720,1250,720),fill=(210,149,53),width=3)
    d.text((w//2,765),'Powered by Kodi',font=font(72),fill=(235,245,255),anchor='mt')
    d.text((w//2,890),'UNIVERSAL ENTERTAINMENT HUB',font=font(30),fill=(132,191,235),anchor='mt')
    return bg

def apply_splash(src):
    image=create_splash(src)
    image.save(src/'media/applaunch_screen.png',optimize=True)
    image.save(src/'media/splash.jpg',quality=95,subsampling=0)
    print('AIRx Powered by Kodi: Android and native splash replaced at 1920x1080.')
