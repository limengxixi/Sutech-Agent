"""Mask recognizable labels on extracted text and PDF renderings; never modify originals."""
import re
from evidence import mask
FIELD=re.compile(r'(?i)(?:姓名|学生学号|学号|学生姓名|student\s*(?:name|id|no\.?|number)|full\s*name)\s*[:：=]?\s*$')
ADDRESS=re.compile(r'[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}|(?<![\d.])1[012]\d{6,7}(?![\d.])')
LABEL=re.compile(r'(?i)(?:学生姓名|姓\s*名|学生学号|学\s*号|学生编号|student\s*(?:name|id|no\.?|number)|full\s*name|(?:行政|专业)班级)\s*[:：=]?[ \t]*')
def terms(row):
    name=str(row.get('name') or '').strip();uid=str(row.get('uid') or '').strip()
    vals=[uid] if len(uid)>=4 else []
    vals.extend(v.strip() for v in re.split('[（）()]',name) if len(v.strip())>=2)
    if any('\u3400'<=ch<='\u9fff' for ch in name):
        vals.extend(re.findall(r'[\u3400-\u9fff]{2,}',name))
    return tuple(dict.fromkeys(x for x in vals if len(x)>=2))
def cleaner(a):
    old=mask(a)
    identity=terms(a)
    names=re.compile('|'.join(re.escape(x) for x in identity),re.I) if identity else None
    def scrub(value):
        s=old(value)
        if names:s=names.sub('＊＊',s)
        s=ADDRESS.sub('＊＊',s)
        s=re.sub(r'(?im)^[ \t]*(?:学生姓名|姓[ \t]*名|学生学号|学[ \t]*号|学生编号|student[ \t]*(?:name|id|no\.?|number)|full[ \t]*name|班级)(?=[ \t:：=＊]|$)[^\n]{0,110}(?=\n|$)','＊＊',s)
        s=re.sub(r'(?im)^[ \t]*(?:[A-Z][a-z]+[ ,]+){0,2}[＊*]{2,}(?:[ \t,]+[A-Z][a-z]+){0,3}[ \t]*(?=\n|$)','＊＊',s)
        s=re.sub(r'(?im)^\s*(?:student\s*(?:name|id|no\.?|number)|full\s*name|姓名|学号|学生姓名)\s*[:：=]\s*[^\n,，;；]{1,45}','＊＊',s)
        s=re.sub(r'(?im)^[ \t]*(?:[\*＊]{2,})(?:\s*[,，][ \t]*[a-z][a-z -]{1,38})[ \t]*(?=\n|$)','＊＊',s)
        s=re.sub(r'(?i)(?:[A-Z]:\\Users\\|/(?:Users|home)/)[^\\/\s]+',r'…',s)
        return s
    return scrub
def cover_pdf(page,pic,clip,zoom,identity):
    from PIL import ImageDraw
    pen=ImageDraw.Draw(pic)
    # Only cover exact, identifiable text spans. Do not guess the location of handwriting.
    for block in page.get_text('dict',flags=0).get('blocks',[]):
        for line in block.get('lines',[]):
            prior=False
            combined=''.join(span.get('text','') for span in line.get('spans',[])).strip()
            joined=re.sub(r'\s+','',combined)
            label=bool(len(combined)<110 and (LABEL.search(combined) or ADDRESS.search(joined) or
                       any(re.sub(r'\s+','',term).casefold() in joined.casefold() for term in identity)))
            for span in line.get('spans',[]):
                orig=span.get('text','').strip()
                if not orig:continue
                hit=any(s.casefold()==orig.casefold() or (len(s)>=4 and s.casefold() in orig.casefold())
                        or (len(s)>=2 and not s.isascii() and s in orig) for s in identity)
                if label or (len(orig)<95 and (hit or ADDRESS.search(orig) or prior or
                     re.search(r'(?i)(?:student\s*(?:id|name)|学号|姓名)\s*[:：=]\s*\S+',orig))):
                    import fitz
                    b=fitz.Rect(span['bbox'])*page.rotation_matrix
                    pen.rectangle([int((b.x0-clip.x0)*zoom)-1,int((b.y0-clip.y0)*zoom)-1,
                       int((b.x1-clip.x0)*zoom)+1,int((b.y1-clip.y0)*zoom)+1],fill='#d6dade')
                prior=bool(FIELD.search(orig))
    return pic
