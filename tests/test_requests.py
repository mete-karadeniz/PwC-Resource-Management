from app import app,db,Workspace,User,Person,PersonDepartment,Title,Unit,Engagement,Booking,DailyAllocation,AppSettings,StaffingDemand,BookingAudit
from werkzeug.security import generate_password_hash
from bs4 import BeautifulSoup
from datetime import date,timedelta
# Run with DATABASE_URL=sqlite:// from the project root.
app.testing=True
today=date.today();W=[today-timedelta(days=today.weekday())+timedelta(weeks=i) for i in range(1,14)];iso=[w.isoformat() for w in W]
with app.app_context():
 db.create_all()
 db.session.add_all([Workspace(id=1,name='Test',code='TEST'),Workspace(id=2,name='Other',code='OTHER'),Unit(workspace_id=1,short_name='FS',long_name='FS'),Title(workspace_id=1,name='Senior'),
  Engagement(id=1,workspace_id=1,name='Audit',category='FS'),Engagement(id=2,workspace_id=1,name='GizliIs',category='FS'),Engagement(id=9,workspace_id=2,name='Foreign',category='FS')])
 for uid,role in enumerate(['admin','resourcer','planner','planner','user'],1): db.session.add(User(id=uid,username=f'u{uid}',password=generate_password_hash('test-only'),display_name=f'U{uid}',role=role,workspace_id=1))
 for pid,name in enumerate(['Ada','Bora','Can','Derya'],1): db.session.add(Person(id=pid,workspace_id=1,name=name,title='Senior'))
 db.session.add(Person(id=90,workspace_id=2,name='Outsider',title='Senior'))
 for w in W[:4]: db.session.add(Booking(person_id=1,engagement_id=1,week_start=w,hours=24,booking_type='ghost',note='saha',daily_allocations=[DailyAllocation(day=w,hours=8),DailyAllocation(day=w+timedelta(days=1),hours=8)]))
 db.session.add(Booking(person_id=2,engagement_id=2,week_start=W[0],hours=30));db.session.commit()
 AppSettings.set(1,'week_start',W[0].isoformat());AppSettings.set(1,'week_end',W[-1].isoformat())
def client(i): c=app.test_client();assert c.post('/login',data={'username':f'u{i}','password':'test-only'}).status_code==302;return c
admin,res,plan,plan2,user=map(client,range(1,6))
def ok(c,path,args): r=c.post(path,json=args);assert r.status_code==200,(path,r.status_code,r.json);return r.json
def bad(c,path,args,code): r=c.post(path,json=args);assert r.status_code==code,(path,r.status_code,r.json);return r.json
def doc(c,path): r=c.get(path);assert r.status_code==200,(path,r.status_code);return BeautifulSoup(r.data,'html.parser')
def hours(pid,eid=1):
 with app.app_context(): return {b.week_start:b.hours for b in Booking.query.filter_by(person_id=pid,engagement_id=eid)}
def weeks(a,b,h): return [dict(week=iso[i],hours=h) for i in range(a,b)]
def review(did,q=''): r=res.get(f'/api/demand/{did}/review{q}');assert r.status_code==200,r.json;return r.json
def give(did,change=None,**extra):
 d=review(did,extra.pop('q',''));items=[dict(week=r['week'],hours=(change or {}).get(i,r['give']),current=r['current'],source=r['source']) for i,r in enumerate(d['rows'])]
 return dict(dict(person_id=d['person'] and d['person']['id'],weeks=items),**extra)
def mine(c,did): return doc(c,'/requests').select_one(f'tr[data-demand="{did}"]').get_text(' ',strip=True)

book=dict(person_id=3,engagement_id=1,week_start=iso[0],hours=8)
for c in (plan,user): bad(c,'/api/booking',book,403);bad(c,'/api/staffing/assign',{},403);assert c.get('/demands').status_code==302 and c.get('/history').status_code==302
tok=ok(res,'/api/booking',book)['undo_token'];ok(res,'/api/booking/undo',{'token':tok})
bad(res,'/api/unit',{},403);bad(res,'/api/user/3/role',{'role':'admin'},403);bad(res,'/api/person',{},403);assert res.get('/admin/settings').status_code==302 and res.delete('/api/person/3').status_code==403
assert user.get('/requests').status_code==302;bad(user,'/api/demand',{},403);assert user.get('/api/staffing/people').status_code==403
labels=lambda c:[a.get_text(strip=True) for a in doc(c,'/merge').select('.sidebar-nav .nav-item > span')]
assert 'Talep Oluştur' in labels(plan) and 'Gelen Talepler' not in labels(plan) and 'Talep Oluştur' not in labels(user) and 'Gelen Talepler' in labels(res) and 'Ayarlar' not in labels(res) and 'Ayarlar' in labels(admin)
assert not doc(plan,'/merge').select('.assign-trigger') and not doc(plan,'/merge').select('[onclick="openCellEdit(this)"]') and doc(res,'/merge').select('[onclick="openCellEdit(this)"]')
print('PASS: planners request, resourcers edit the plan, users only view, settings stay with admins.')

rows=plan.get(f'/api/staffing/weeks?person=2&engagement=1&start={iso[0]}&weeks=2').json['rows'];assert rows[0]['load']==30 and rows[0]['current']==0 and 'GizliIs' not in str(rows)
new=dict(kind='new',engagement_id=1,person_id=2,weeks=[dict(week=iso[0],hours=24),dict(week=iso[1],hours=16)],note='Tercihen o')
did=ok(plan,'/api/demand',new)['id'];assert not hours(2) and 'Bekliyor' in mine(plan,did) and '16–24 sa/hafta' in mine(plan,did)
assert not doc(plan2,'/requests').select('tr[data-demand]');bad(plan2,f'/api/demand/{did}/withdraw',{},403)
for c in (plan,user): bad(c,f'/api/demand/{did}/approve',{},403);bad(c,f'/api/demand/{did}/reject',{'reason':'olmaz'},403)
for change in [dict(engagement_id=9),dict(person_id=90),dict(kind='x'),dict(weeks=[]),dict(weeks=weeks(0,2,0)),dict(weeks=[weeks(0,1,8)[0],weeks(2,3,8)[0]]),dict(weeks=[dict(week='x',hours=1)]),dict(person_id=1)]: bad(plan,'/api/demand',dict(new,**change),400)
assert doc(res,'/merge').select_one('.nav-count').text=='1'
assert bad(res,f'/api/demand/{did}/approve',give(did),409)['over']==1 and not hours(2)
got=ok(res,f'/api/demand/{did}/approve',give(did,allow_over=True,booking_type='final',decision_note='Tamam'));assert hours(2)=={W[0]:24,W[1]:16}
assert 'Onaylandı' in mine(plan,did) and 'İstendiği gibi verildi' in mine(plan,did) and 'Tamam' in mine(plan,did)
bad(res,f'/api/demand/{did}/approve',give(did),409)
ok(res,'/api/booking/undo',{'token':got['undo_token']});assert not hours(2) and 'Bekliyor' in mine(plan,did)
stale=give(did,q='?person=3');ok(res,'/api/booking',dict(book,hours=4));assert bad(res,f'/api/demand/{did}/approve',stale,409)['stale']
bad(res,f'/api/demand/{did}/approve',give(did,q='?person=3'),400)
ok(res,f'/api/demand/{did}/approve',give(did,{0:0,1:10},q='?person=3'));assert hours(3)=={W[0]:4,W[1]:10}
assert 'Verilen: Can · 1 hafta · 10 sa/hafta' in mine(plan,did)
print('PASS: a named request books nothing until approved; person, weeks and hours can be changed; undo reopens it.')

change=dict(kind='hours',engagement_id=1,person_id=1,weeks=[dict(week=iso[0],hours=24),dict(week=iso[1],hours=12),dict(week=iso[2],hours=0),dict(week=iso[3],hours=40),dict(week=iso[4],hours=20)])
bad(plan,'/api/demand',dict(change,person_id=4),400);bad(plan,'/api/demand',dict(change,weeks=weeks(0,2,24)),400)
did=ok(plan,'/api/demand',change)['id'];got=ok(res,f'/api/demand/{did}/approve',give(did))
assert hours(1)=={W[0]:24,W[1]:12,W[3]:40,W[4]:20}
with app.app_context():
 at=lambda w:Booking.query.filter_by(person_id=1,engagement_id=1,week_start=w).one()
 assert not at(W[1]).daily_allocations and len(at(W[3]).daily_allocations)==2 and at(W[3]).note=='saha' and at(W[4]).booking_type=='ghost'
ok(res,'/api/booking/undo',{'token':got['undo_token']});assert hours(1)=={w:24 for w in W[:4]}
with app.app_context(): assert all(len(b.daily_allocations)==2 for b in Booking.query.filter_by(person_id=1,engagement_id=1))
ok(plan,f'/api/demand/{did}/withdraw',{});bad(res,f'/api/demand/{did}/approve',give(did),409)
print('PASS: an hours request extends, shortens and removes weeks, keeps type and notes, and undo restores daily splits.')

swap=dict(kind='swap',engagement_id=1,person_id=1,new_person_id=4,weeks=weeks(1,4,0))
bad(plan,'/api/demand',dict(swap,new_person_id=1),400);bad(plan,'/api/demand',dict(swap,weeks=weeks(6,8,0)),400)
did=ok(plan,'/api/demand',swap)['id'];assert 'Ada → Derya' in mine(plan,did)
got=ok(res,f'/api/demand/{did}/approve',give(did));assert hours(1)=={W[0]:24} and hours(4)=={w:24 for w in W[1:4]}
with app.app_context():
 b=Booking.query.filter_by(person_id=4,engagement_id=1,week_start=W[1]).one();assert b.note=='saha' and b.booking_type=='ghost' and [a.hours for a in b.daily_allocations]==[8,8]
assert 'İstendiği gibi verildi' in mine(plan,did);ok(res,'/api/booking/undo',{'token':got['undo_token']});assert hours(1)=={w:24 for w in W[:4]} and not hours(4)
ok(res,f'/api/demand/{did}/reject',{'reason':'Derya izinde'});assert 'Neden: Derya izinde' in mine(plan,did)
did=ok(plan,'/api/demand',dict(swap,new_person_id=''))['id'];assert 'resourcer seçsin' in mine(plan,did)
bad(res,f'/api/demand/{did}/approve',give(did),400)
bad(res,f'/api/demand/{did}/approve',give(did,q='?person=3'),400)
ok(res,f'/api/demand/{did}/approve',give(did,{0:0},q='?person=3'));assert hours(1)=={W[0]:24,W[1]:24} and hours(3)=={W[0]:4,W[1]:10,W[2]:24,W[3]:24}
assert admin.post('/api/person/1/toggle-active').status_code==200
free=dict(kind='release',engagement_id=1,person_id=1,weeks=weeks(0,2,0));did=ok(plan,'/api/demand',free)['id']
got=ok(res,f'/api/demand/{did}/approve',give(did));assert got['undo_token'] is None and not hours(1) and 'İstendiği gibi verildi' in mine(plan,did)
print('PASS: swaps move notes, type and daily hours; a resourcer can pick the replacement; release works for people who left.')

did=ok(plan,'/api/demand',dict(new,person_id=4,note='<script>x</script>'))['id'];assert admin.delete('/api/person/4').status_code==200
page=doc(res,'/demands');card=page.select_one(f'.req-card[data-demand="{did}"]');assert 'Derya' in card.text and not card.select('script')
ok(res,f'/api/demand/{did}/approve',give(did,{0:0},q='?person=3&start='+iso[5]+'&weeks=2'));bad(plan,f'/api/demand/{did}/delete',{},403);bad(res,f'/api/demand/{did}/delete',{},403);ok(admin,f'/api/demand/{did}/delete',{})
assert 'Talep onayı' in doc(res,'/history').text and doc(plan,'/search?tab=find').select_one('.staff-form')
for c in (admin,res,plan,user):
 for path in ['/merge','/unit/FS','/availability','/dashboard','/search/person/2','/search/engagement/1','/search?tab=find&start='+iso[0]+'&weeks=2&hours=8']: doc(c,path)
first=AppSettings.__table__
with app.app_context(): expect=sum(b.hours for b in Booking.query.join(Person,Booking.person_id==Person.id).filter(Person.is_active.is_(True),Person.workspace_id==1,Booking.week_start.in_(W[:4])))
page=doc(user,'/dashboard?range=4&unit=');import json as j
weekly=j.loads(page.select_one('#exec-data').text)['weekly'];assert len(weekly)==4 and sum(w['final']+w['ghost']+w['stock'] for w in weekly)==expect>0
assert doc(user,'/dashboard?range=x&unit=yok').select_one('.exec-hero') and 'Bu seçim için' in doc(user,'/dashboard?unit=FS').text
doc(plan,f'/requests?engagement=1&person=2&start={iso[0]}&weeks=3&hours=16')
q=lambda c,t:c.get('/api/quick-search',query_string={'q':t}).json
assert [r['name'] for r in q(user,'BORA sen')['people']]==['Bora'] and q(user,'gizliis')['engagements'][0]['name']=='GizliIs' and not q(user,'Foreign')['engagements'] and not q(user,'Outsider')['people'] and q(user,' ')=={'success':True,'people':[],'engagements':[]}
from app import fold_text
assert fold_text('Ayşe IŞIK İğdır')==fold_text('ayse isik igdir')=='ayse isik igdir'
for c in (admin,user): assert 'https://' not in c.get('/merge').text.replace('https://www.w3.org','')
print('PASS: requests outlive deleted people, are escaped, appear in history, and every page renders for every role.')
