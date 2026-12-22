"""The two Imperial Elegy cards the official Vassal module has no picture of, made from its
own cards (scripts/ie/ie_cards.py lists them as "missing" from the module, and as "recreated" here):

  IE-082 Wilhelm II (mandatory, 2 CP, from turn 4, removed): the layout of Nicholas II (IE-093,
         the same kind of card), the decade of Hydraulic Recoil (IE-091, turn 4), the text of the
         catalogue, and a public domain portrait of Wilhelm II from the Library of Congress
         (Prints and Photographs, ppmsca 78921: "Kaiser Wilhelm II of Germany in World War I
         uniform", https://www.loc.gov/pictures/item/2022649215/, no known restrictions).
         Fonts: Sorts Mill Goudy (SIL Open Font License, github.com/google/fonts ofl/sortsmillgoudy).
  IE-222 Peace in Our Time, France: the five other powers' Peace in Our Time are the same card but
         for the footer, so Germany's (IE-206) with the footer of a French Objective (IE-221) and
         its number 22 made of the printed 2.

  python -I scripts/ie/recreate_missing.py PORTRAIT.jpg FONTS_DIR
"""
import sys
from PIL import Image, ImageDraw, ImageFont, ImageFilter
F=sys.argv[2].rstrip('/')+'/'
IMG=__import__('os').path.join(__import__('os').path.dirname(__file__),'..','..','frontend','castle','static','img','ie-cards')+'/'
card=Image.open(IMG+'IE-093.webp').convert('RGB')
ref91=Image.open(IMG+'IE-091.webp').convert('RGB')
W,H=card.size
# 1. the portrait, inside the photo's frame
por=Image.open(sys.argv[1]).convert('RGB')
por=por.crop((38,70,292,70+154))
x0,y0,x1,y1=37,0,247,128
por=por.resize((x1-x0,y1-y0),Image.LANCZOS)
# warm it a little towards the card's sepia photos
from PIL import ImageEnhance
por=ImageEnhance.Color(por).enhance(0.7); por=ImageEnhance.Brightness(por).enhance(0.86); por=ImageEnhance.Contrast(por).enhance(1.12)
layer=card.copy(); layer.paste(por,(x0,y0))
mask=Image.new('L',(W,H),0); md=ImageDraw.Draw(mask)
md.polygon([(36,0),(247,0),(247,103),(43,126)],fill=255)
for r in [(9,9,26,27),(13,12,65,64),(25,70,54,99)]:
    md.rectangle(r,fill=0)
card=Image.composite(layer,card,mask)
# 2. the title band: clean teal over the old title, then the new one
band=card.crop((122,142,247,166))
card.paste(band,(4,142)); card.paste(band.crop((0,0,10,24)),(0,142))
# 3. the decade: 1880s as printed on Hydraulic Recoil (turn 4)
card.paste(ref91.crop((198,128,240,141)),(198,128))
# 4. the text box: clean paper, then the new text
paper=card.crop((0,250,W,330))
card.paste(paper,(0,171))
# the card number: clean paper over 93
card.paste(card.crop((150,355,200,375)),(200,355))
S=4
big=card.resize((W*S,H*S),Image.LANCZOS)
d=ImageDraw.Draw(big)
tf=ImageFont.truetype(F+'SortsMillGoudy-Regular.ttf',21*S)
tc=(33,60,55)
d.text((16*S,141*S),'Wilhelm II',font=tf,fill=tc,stroke_width=3,stroke_fill=tc)
bf=ImageFont.truetype(F+'SortsMillGoudy-Regular.ttf',int(12.6*S))
text=("At the end of this turn remove the German home card Otto von Bismarck from the game. "
      "Place this card in front of the German player as a reminder.")
words=text.split(); lines=[]; cur=''
for w in words:
    t=(cur+' '+w).strip()
    if d.textlength(t,font=bf)>(W-34)*S: lines.append(cur); cur=w
    else: cur=t
lines.append(cur)
y=173.5
for ln in lines:
    d.text((18*S,y*S),ln,font=bf,fill=(28,25,22),stroke_width=1,stroke_fill=(28,25,22)); y+=15.3
nf=ImageFont.truetype(F+'SortsMillGoudy-Italic.ttf',12*S)
d.text((224*S,359*S),'82',font=nf,fill=(70,66,60))
out=big.resize((W,H),Image.LANCZOS)
out.save(IMG+'IE-082.webp','WEBP',quality=85,method=6)

# ── IE-222 ──
from PIL import ImageChops
ge=Image.open(IMG+'IE-206.webp').convert('RGB')     # Germany's Peace in Our Time: the same art and text
fr=Image.open(IMG+'IE-221.webp').convert('RGB')     # a French Objective: its flag, "FR Objective" and number
card=ge.copy()
card.paste(fr.crop((0,326,247,385)),(0,326))
bg=fr.getpixel((240,378))
# "21" -> "22": the 1 cleared, the 2 laid again to its right
from PIL import ImageDraw
ImageDraw.Draw(card).rectangle((229,357,240,374),fill=bg)
two=fr.crop((219,357,229,374))
reg=card.crop((227,357,237,374))
card.paste(ImageChops.lighter(reg,two),(227,357))
card.save(IMG+'IE-222.webp','WEBP',quality=85,method=6)
