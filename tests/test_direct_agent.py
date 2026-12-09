from fastapi import FastAPI
from fastapi.testclient import TestClient
from routers import direct_agent as agent
from test_crowd import project, sample

def test_invite_and_device_have_separate_six_day_windows(tmp_path, monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setenv('GEO_CROWD_DB', str(tmp_path/'crowd.db'))
    app = FastAPI()
    app.include_router(agent.router)
    app.dependency_overrides[agent.admin] = lambda: {'username': 'test'}
    client = TestClient(app)
    pid = project(agent.access())['id']
    now = 1800000000
    monkeypatch.setattr(agent, 'time', SimpleNamespace(time=lambda: now))
    url = f'/api/crowd/admin/projects/{pid}/agent/issue'
    invite = client.post(url).json()
    assert invite['expires'] == now + 518400
    now = invite['expires']
    assert client.post('/api/geo/bind', json={'code': invite['code']}).status_code == 401
    invite = client.post(url).json()
    now = invite['expires'] - 1
    device = client.post('/api/geo/bind', json={'code': invite['code']}).json()
    assert device['expires'] == now + 518400
    client.headers['Authorization'] = 'Bearer ' + device['token']
    now = device['expires'] - 1
    assert client.get('/api/geo/projects').status_code == 200
    now += 1
    assert client.get('/api/geo/projects').status_code == 401

def test_direct(tmp_path,monkeypatch):
    monkeypatch.setenv('GEO_CROWD_DB',str(tmp_path/'crowd.db'))
    app=FastAPI()
    app.include_router(agent.router)
    client=TestClient(app)
    s=agent.access()
    a,b=project(s)['id'],project(s)['id']
    admin_url=f'/api/crowd/admin/projects/{a}/agent/'
    assert client.post(admin_url+'issue').status_code in (401,403)
    app.dependency_overrides[agent.admin]=lambda:{'username':'test'}
    def issue():
        return client.post(admin_url+'issue').json()['code']
    def bind(code):
        return client.post('/api/geo/bind',json={'code':code})
    old,code=issue(),issue()
    assert bind(old).status_code==401
    token=bind(code).json()['token']
    assert bind(code).status_code==401
    client.headers['Authorization']='Bearer '+token
    def call(action,**kw):
        return client.post('/api/geo/'+action,json=kw)
    assert call('claim',project=b).status_code==403
    assert [p['id'] for p in client.get('/api/geo/projects').json()['data']]==[a]
    lease=call('claim',project=a).json()['data']
    assert call('start',assignment=lease['assignments'][0]['id']).is_success
    body=sample(lease)
    body['evidence'].pop('screenshots')
    sid=call('submit',sample=body).json()['data']['id']
    assert call('submit',sample=body).json()['data']['id']==sid
    assert call('review',sample=sid).status_code==404
    assert client.get('/api/geo/samples').json()['data'][0]['status']=='pending'
    assert call('release',lease=lease['id']).is_success
    s.review(sid,'rejected','invalid','test')
    assert len(call('claim',project=a).json()['data']['assignments'])==2
    assert client.post(admin_url+'revoke').is_success
    assert call('claim',project=a).status_code==401


def test_compact_evidence_preserves_list_fields(tmp_path,monkeypatch):
    monkeypatch.setenv('GEO_CROWD_DB',str(tmp_path/'crowd.db'))
    s=agent.access()
    pid=project(s)['id']
    worker='agent:'+pid
    lease=s.claim(worker,pid)
    body=sample(lease)
    s.start(worker,body['assignment_id'])
    s.submit(worker,body)
    detail=s.samples()[0]
    expected={k:v for k,v in detail.items() if k!='body'}
    assert s.samples(summary=True)==[expected]
    with s.connect() as c:
        assert 'screenshots' not in c.execute('SELECT body FROM sample_summaries').fetchone()[0]
        c.execute('DELETE FROM sample_summaries')
    assert s.samples(summary=True)==[expected]
