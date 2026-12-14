"""Authored examples for exercising aggregation. No voice model scores here."""
import json
import math

SAMPLES=[
 ('chat','short','早上好！','早上好','早上好'),
 ('reminder','short','明天早上八点见。','明天早上八点见','明天早上八点见。'),
 ('learning','short','一两个苹果。','一个苹果','一两个苹果'),
 ('action','short','先不要关灯。','先不要关灯','先要关灯'),
 ('story','long','雨停了，小鹿打开窗户，看见云层后面有一道彩虹。','雨停了小鹿打开窗户看见云层后面有一道彩虹','雨停了小鹿打开窗户看见云层后面有彩虹'),
 ('news','long','今天上午有小雨，放学时雨会慢慢停下来，路上记得小心。','今天上午有小雨放学时雨会慢慢停下来路上记得小心','今天上午有小雨放学时雨会慢慢停下来路上记得小心'),
 ('comfort','long','没关系，慢慢说，我在这里听你讲。我们可以从第一件事说起。','没关系慢慢说我在这里听你讲我们可以从第一件事说起','没关系慢慢说我在这听你讲我们可以从第一件事说起'),
 ('science','long','月亮绕着地球转，地球绕着太阳转，我们每天看到的月亮形状会变化。','月亮绕着地球转地球绕着太阳转我们每天看到的月亮形状会变化','月亮绕着地球转地球绕着太阳转我们每天看到的月亮形状会变化')]


def example():
    pairs=[]
    for i,(scene,segment,text,x,y) in enumerate(SAMPLES):
        common=dict(spoken=text,condition_id='demo-voice',eval_ref_id='demo-ref')
        p=dict(id=f't{i+1:02}',scene=scene,slice=segment,original=text,reference=text,**common,
               speaker_ref=[1,0])
        for name,hyp,sim in [('base',x,.75),('trial',y,[.82,.78,.74,.83,.69,.71,.68,.76][i])]:
            p[name]=dict(**common,status='ok',asr=hyp,embedding=[sim,math.sqrt(1-sim*sim)])
        pairs.append(p)
    return dict(schema=1,mode='fixture',base_id='demo-a',trial_id='demo-b',
                asr_version='fixture',speaker_version='fixture-2d',normalization='conservative-v1',pairs=pairs)


def dump(path,data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf8',newline='\n')
