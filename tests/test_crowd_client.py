import importlib.util
from pathlib import Path
import pytest
import io
import json
import urllib.error
from test_crowd import sample

spec=importlib.util.spec_from_file_location('crowd_client',Path(__file__).resolve().parents[1]/'skills/geo-crowd/scripts/client.py')
client=importlib.util.module_from_spec(spec);spec.loader.exec_module(client)

@pytest.mark.skipif(client.os.name!='nt',reason='Windows DPAPI only')
def test_device_encryption():
    secret=b'test-device-token'
    encrypted=client.protect(secret)
    assert client.protect(encrypted,True)==secret

def test_masked_binding_paste_and_edit():
    keys=iter('Ab_9-\bX\xe0K\r')
    output=io.StringIO()
    assert client.masked_console_input(lambda:next(keys),output)=='Ab_9X'
    assert output.getvalue()=='*****\b \b*\n'

def test_masked_binding_clear_and_cancel():
    keys=iter('old\x15new\r');output=io.StringIO()
    assert client.masked_console_input(lambda:next(keys),output)=='new'
    assert 'old' not in output.getvalue() and 'new' not in output.getvalue()
    with pytest.raises(KeyboardInterrupt):
        client.masked_console_input(lambda:'\x03',io.StringIO())

def test_outbox_survives_network_failure(tmp_path,monkeypatch):
    monkeypatch.setattr(client,'HOME',tmp_path)
    path=tmp_path/'outbox'/'sample.json';client.save(path,{'assignment_id':'a'*32})
    def failed(*args,**kwargs):raise OSError('offline')
    monkeypatch.setattr(client,'request',failed)
    with pytest.raises(OSError):client.upload(path)
    assert path.exists()
    monkeypatch.setattr(client,'request',lambda *a,**k:{'data':{'id':'receipt'}})
    assert client.upload(path)['data']['id']=='receipt'
    assert not path.exists()
    assert client.read(tmp_path/'receipts'/'sample.json')['data']['id']=='receipt'
    archived=list((tmp_path/'archive'/'sample').glob('*.json'))
    assert len(archived)==1 and client.read(archived[0])=={'assignment_id':'a'*32}

def valid_sample():
    return sample({'assignments':[{'id':'a'*32,'prompt':'q1'}]})

def test_preflight_contract(tmp_path):
    body=valid_sample()
    assert client.validate_sample(body)['valid']
    body['citations']=[{'kind':'citation','url':None}]
    with pytest.raises(ValueError,match=r'citations\[0\].url'):client.validate_sample(body)
    body=valid_sample();body['evidence']['screenshots']=[]
    assert client.validate_sample(body)['screenshots']==0
    body['evidence'].pop('screenshots')
    assert client.validate_sample(body)['valid']
    body['screenshot_paths']=[]
    client.save(tmp_path/'text.json',body)
    assert client.validate_sample(client.prepare_sample(tmp_path/'text.json'))['screenshots']==0
    body['evidence']['screenshots']=[{}]
    with pytest.raises(ValueError):client.validate_sample(body)
    body=valid_sample();body['conditions']['collected_at']='2026-09-25T14:00:00'
    with pytest.raises(ValueError,match='collected_at'):client.validate_sample(body)

def test_prepare_relative_files_dry_run_keeps_source(tmp_path,monkeypatch):
    body=valid_sample();body['screenshot_paths']=['answer.png'];body['evidence'].pop('screenshots')
    (tmp_path/'answer.png').write_bytes(b'\x89PNG\r\n\x1a\nfixture')
    source=tmp_path/'sample.json';client.save(source,body);before=source.read_bytes()
    monkeypatch.setattr(client,'HOME',tmp_path/'unbound')
    monkeypatch.setattr(client.sys,'argv',['client.py','submit','--dry-run','--file',str(source)])
    assert client.main()['screenshots']==1
    assert not (tmp_path/'unbound').exists()
    assert source.read_bytes()==before

def test_public_http_error_redaction(monkeypatch):
    exc=urllib.error.HTTPError('https://zhun.ai',400,'Bad Request',{},io.BytesIO(json.dumps({'error':{'message':'缺少截图 secret-code','field':'evidence.screenshots'},'credential':'do-not-print'}).encode()))
    class Opener:
        def open(self,*a,**kw):raise exc
    monkeypatch.setattr(client.urllib.request,'build_opener',lambda *a:Opener())
    with pytest.raises(client.ServiceError) as caught:client.request('bind',{'code':'secret-code'},anonymous=True,base_url='https://zhun.ai')
    assert '缺少截图' in str(caught.value)
    assert 'secret-code' not in str(caught.value) and 'do-not-print' not in str(caught.value)
    assert caught.value.status==400

def test_missing_binding_message(tmp_path,monkeypatch):
    monkeypatch.setattr(client,'HOME',tmp_path)
    with pytest.raises(ValueError,match='尚未绑定'):client.request('projects')

def test_rejected_upload_retained_for_correction(tmp_path,monkeypatch):
    monkeypatch.setattr(client,'HOME',tmp_path)
    path=tmp_path/'outbox'/('a'*32+'.json');client.save(path,valid_sample())
    def rejected(*a,**kw):raise client.ServiceError(400,'引用链接必须为字符串')
    monkeypatch.setattr(client,'request',rejected)
    with pytest.raises(client.ServiceError,match='引用链接'):client.upload(path)
    assert not path.exists()
    assert len(list((tmp_path/'failed').rglob('*.json')))==1
    assert len(list((tmp_path/'archive').rglob('*.json')))==1

def test_heartbeat_error_visible_and_bounded(tmp_path,monkeypatch):
    monkeypatch.setattr(client,'HOME',tmp_path)
    client.save(tmp_path/'lease.json',{'id':'a'*32,'expires':123})
    def offline(*a,**kw):raise ValueError('网络连接失败')
    monkeypatch.setattr(client,'request',offline);monkeypatch.setattr(client.time,'sleep',lambda _:None)
    client.heartbeat_loop('a'*32)
    state=client.read(tmp_path/'heartbeat.json')
    assert state['state']=='failed' and state['remaining_attempts']==2877
    assert state['last_error']=='网络连接失败'

def test_heartbeat_success_reports_expiry(tmp_path,monkeypatch):
    monkeypatch.setattr(client,'HOME',tmp_path)
    client.save(tmp_path/'lease.json',{'id':'a'*32,'expires':123})
    monkeypatch.setattr(client,'request',lambda *a,**kw:{'data':{'expires':9999999999}})
    monkeypatch.setattr(client.time,'sleep',lambda _:client.save(tmp_path/'lease.json',None))
    client.heartbeat_loop('a'*32)
    state=client.read(tmp_path/'heartbeat.json')
    assert state['state']=='stopped' and state['last_success'] and state['expires']==9999999999


@pytest.mark.skipif(client.sys.platform!='darwin',reason='requires a real Mac login keychain')
def test_native_macos_keychain():
    import secrets
    name='geo-test-'+secrets.token_hex(16)
    client.keychain('add',name,b'first')
    try:
        assert client.keychain('get',name)==b'first'
        client.keychain('update',name,b'updated')
        assert client.keychain('get',name)==b'updated'
    finally:
        client.keychain('delete',name)


def test_mac_cli_full_flow(tmp_path,monkeypatch):
    monkeypatch.setattr(client,'HOME',tmp_path)
    monkeypatch.setattr(client.sys,'platform','darwin')
    vault={}
    def fake(action,key,data=None):
        if action=='get':return vault[key]
        if action=='delete':return vault.pop(key,None)
        if action=='update':assert key in vault
        vault[key]=data
    monkeypatch.setattr(client,'keychain',fake)
    monkeypatch.setattr(client,'tls_handlers',lambda:[])
    class FakeOpener:
        def open(self,req,**kw):
            if isinstance(req,str):
                result=io.BytesIO(b'{}')
                result.status=200
                return result
            action=req.full_url.rsplit('/',1)[1]
            if action=='bind':
                assert json.loads(req.data)['code']=='fixture-code'
                return io.BytesIO(b'{"token":"fixture-device","expires":4000000000}')
            assert req.headers['Authorization']=='Bearer fixture-device'
            if action=='claim':
                return io.BytesIO(b'{"data":{"id":"1234","assignments":[]}}')
            return io.BytesIO(b'{"data":true}')
    monkeypatch.setattr(client.urllib.request,'build_opener',lambda *a:FakeOpener())
    def command(*args):
        monkeypatch.setattr(client.sys,'argv',['client.py',*args])
        monkeypatch.setattr(client.sys,'stdin',io.StringIO('fixture-code\n'))
        return client.main()
    url='https://geo.example.org'
    info=command('doctor','--url',url)
    assert info['macos_binding_supported'] and info['service_accessible']
    for _ in range(2):
        assert command('bind','--url',url,'--code-stdin')['bound']
        assert len(vault)==1
        assert set(client.read(tmp_path/'config.json'))=={'url','expires','keychain_ref'}
        assert command('projects')['data']
    assert command('claim','--project','demo')['data']['id']=='1234'
    assert command('start','--assignment','demo')['data']
    body=valid_sample()
    body['evidence'].pop('screenshots')
    client.save(tmp_path/'sample.json',body)
    assert command('submit','--file',str(tmp_path/'sample.json'))['data']
    assert command('status')['pending_uploads']==0
    assert command('release')['data']
    assert command('revoke')['data']
    assert not vault and not (tmp_path/'config.json').exists()


def test_mac_keychain_failure_does_not_consume_invite(tmp_path,monkeypatch):
    monkeypatch.setattr(client,'HOME',tmp_path)
    monkeypatch.setattr(client.sys,'platform','darwin')
    monkeypatch.setattr(client,'request',lambda *a,**kw:pytest.fail('should not exchange code'))
    def locked(*args):raise OSError('locked')
    monkeypatch.setattr(client,'keychain',locked)
    with pytest.raises(OSError,match='locked'):
        client.bind_device('https://geo.example.org','fixture-code')
    assert not (tmp_path/'config.json').exists()


def test_keychain_scope(tmp_path,monkeypatch):
    monkeypatch.setattr(client,'HOME',tmp_path/'one')
    ref='a'*32
    key=client.mac_account('https://geo.example.org',ref)
    assert key!=client.mac_account('https://other.example.org',ref)
    monkeypatch.setattr(client,'HOME',tmp_path/'two')
    assert key!=client.mac_account('https://geo.example.org',ref)
