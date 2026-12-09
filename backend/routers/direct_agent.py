"""Task-scoped device access. Never grant an agent an admin session."""
import hashlib
import secrets
import time
import uuid
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from routers.crowd import admin, store, invoke

router = APIRouter()
TTL = 144 * 3600

def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()

def access():
    s = store()
    with s.connect() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS agent_access(
            project TEXT PRIMARY KEY, invite TEXT UNIQUE, device TEXT UNIQUE, expires INTEGER NOT NULL, invite_until INTEGER NOT NULL)""")
    return s

@router.post('/api/crowd/admin/projects/{project}/agent/{op}')
def issue(project: str, op: str, response: Response, user=Depends(admin)):
    response.headers['Cache-Control'] = 'no-store'
    s = access()
    with s.connect() as c:
        c.execute('BEGIN IMMEDIATE')
        row = c.execute('SELECT active FROM projects WHERE id=?', (project,)).fetchone()
        if not row or op not in ('issue','revoke'):
            raise HTTPException(404, '无此项目或操作')
        now = int(time.time())
        if op == 'issue':
            if not row[0]:
                raise HTTPException(409, '请先恢复分配')
            code = secrets.token_urlsafe(32)
            # Re-copying rotates only the invite. A successful bind replaces the previous device.
            c.execute("""INSERT INTO agent_access VALUES(?,?,NULL,0,?)
                ON CONFLICT(project) DO UPDATE SET invite=excluded.invite,invite_until=excluded.invite_until""", (project,digest(code),now+TTL))
            result = {'code':code, 'expires':now+TTL}
        else:
            c.execute('DELETE FROM agent_access WHERE project=?',(project,))
            c.execute('UPDATE leases SET released=1 WHERE worker=? AND project=?',('agent:'+project,project))
            result = {'revoked':True}
        c.execute('INSERT INTO project_audit VALUES(?,?,?,?,?)',
                  (uuid.uuid4().hex,project,'agent_'+op,user['username'],now))
        return result

@router.api_route('/api/geo/{action}', methods=['GET','POST'])
def dispatch(action: str, request: Request, response: Response, body: dict | None = None):
    response.headers['Cache-Control'] = 'no-store'
    body = body or {}
    if request.method == 'GET' and action not in ('projects','samples'):
        raise HTTPException(405,'需要 POST')
    s = access()
    now = int(time.time())
    with s.connect() as c:
        if action == 'bind':
            c.execute('BEGIN IMMEDIATE')
            code = str(body.get('code',''))
            token = secrets.token_urlsafe(32)
            r = c.execute("""UPDATE agent_access SET device=?,invite=NULL,expires=?
                WHERE invite=? AND invite_until>? AND project IN (SELECT id FROM projects WHERE active=1)
                RETURNING project""",(digest(token),now+TTL,digest(code),now)).fetchone()
            if not r:
                raise HTTPException(401,'指令过期、已使用或任务已暂停，请重新复制')
            return {'token':token,'expires':now+TTL,'project':r[0]}
        auth = request.headers.get('authorization','')
        if not auth.startswith('Bearer '):
            raise HTTPException(401,'请先绑定')
        key = digest(auth[7:])
        r = c.execute('SELECT project FROM agent_access WHERE device=? AND expires>?',(key,now)).fetchone()
        if not r:
            raise HTTPException(401,'设备授权无效，请重新复制指令')
        project = r[0]
        worker = 'agent:' + project
        if action == 'revoke':
            c.execute('DELETE FROM agent_access WHERE device=?',(key,))
            return {'revoked':True}
    if body.get('project',project) != project:
        raise HTTPException(403,'仅可访问指定子任务')
    if action == 'projects':
        data = [{k:p[k] for k in ('id','title','platform','entry_url','active')} |
                {'question_count':len(p['questions'])} for p in s.projects() if p['id']==project]
    elif action == 'claim':
        data = invoke(s.claim,worker,project)
        if not data:
            raise HTTPException(409,'暂无待采集题目，请查看已提交记录')
    elif action in ('heartbeat','release'):
        data = invoke(s.heartbeat,worker,body.get('lease'),action=='release')
    elif action == 'start':
        data = invoke(s.start,worker,body.get('assignment'))
    elif action == 'submit':
        data = invoke(s.submit,worker,body.get('sample',{}))
    elif action == 'samples':
        data = s.samples(worker,summary=True)
    else:
        raise HTTPException(404,'不支持的操作')
    return {'data':data}
