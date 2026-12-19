"""Local review sheet with optional, versioned teacher changes. No web requests."""
from pathlib import Path
from materials import write
import json

def render(out,manifest,plan,records,summary):
    from policy7 import recap
    s=manifest['scope']
    items={}
    for k,rule in plan['items'].items():
        items[k]={'title':rule['title'],'max':s['items'][k][1],
                  'questions':{q['id']:[[c['id'],c['max'],c['condition']] for c in q['answer']['criteria']]
                               for q in rule['questions']}}
        if rule.get('teacher'):
            items[k]['teacher']=rule['teacher']
            items[k]['recap']=recap(rule,[r for r in records if r['k']==k])
    compact=[]
    for r,a in zip(records,manifest['rows']):
        t=a['time'];stamp=t[:4]+'-'+t[4:6]+'-'+t[6:8]+' '+t[8:10]+':'+t[10:12]+(':'+t[12:14] if len(t)>=14 else '')+'  第'+str(a['attempt'])+'次'
        fields=['code','k','score','raw','maximum','details','flags','late','penalty','feedback','feedback_issue',
                'feedback_mode','limit','hold','confirmed','requires_review','blocked','omit','allow_omit']
        row=dict(time=stamp,**{k:r[k] for k in fields if k in r})
        row['details']={q:{k:v for k,v in mark.items() if k!='student'} if mark else mark for q,mark in r['details'].items()}
        compact.append(row)
    title=s['course'] if s['term'] in s['course'] or s['term'].startswith('course-') else s['course']+' · '+s['term']
    data=json.dumps(dict(title=title,items=items,rows=compact,summary=summary),ensure_ascii=False,separators=(',',':'))
    data=data.replace('<',r'\u003c').replace('>',r'\u003e').replace('&',r'\u0026')
    page=(Path(__file__).resolve().parent.parent/'assets/review.html').read_text(encoding='utf8')
    write(out/'v4-review.html',page.replace('__DATA__',data))
