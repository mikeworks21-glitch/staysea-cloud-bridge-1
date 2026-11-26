"""Configuration bridge: explicit HTTPS feed, data only, no executable updates."""
import json, sqlite3, urllib.request, urllib.parse
from pathlib import Path
from datetime import datetime, timezone

def validate(data):
    if not isinstance(data,dict) or data.get('schema')!=1: raise ValueError('Expected schema 1')
    rev=data.get('revision')
    if type(rev)!=int or rev<1: raise ValueError('Invalid revision')
    settings=data.get('settings',{}); memory=data.get('memory',[])
    if not isinstance(settings,dict) or set(settings)-{'personality','model','voice_index','auto_voice'}: raise ValueError('Unsupported settings')
    if any(not isinstance(v,str) or len(v)>10000 for v in settings.values()): raise ValueError('Invalid settings values')
    if not isinstance(memory,list) or len(memory)>1000 or any(not isinstance(v,str) or len(v)>10000 for v in memory): raise ValueError('Invalid memory notes')
    return rev,settings,memory

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        raise ValueError("Redirects are not allowed")

def fetch(url,token=""):
    if urllib.parse.urlsplit(url).scheme!='https': raise ValueError('HTTPS required')
    parts=urllib.parse.urlsplit(url)
    if not parts.hostname or parts.username or parts.password or parts.fragment: raise ValueError('Invalid feed URL')
    req=urllib.request.Request(url,headers={'Authorization':'Bearer '+token} if token else {})
    with urllib.request.build_opener(NoRedirect()).open(req,timeout=15) as r:
        if urllib.parse.urlsplit(r.geturl()).scheme!='https': raise ValueError('Unsafe redirect')
        raw=r.read(2_000_001)
    if len(raw)>2_000_000: raise ValueError('Feed too large')
    data=json.loads(raw); validate(data); return data

def apply(store,data):
    rev,settings,memory=validate(data)
    if rev<=int(store.get('bridge_revision') or 0): return False
    path=Path(store.db.execute('pragma database_list').fetchone()[2]); backup=path.with_name('backup-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f')+'.sqlite3')
    with sqlite3.connect(backup) as dest: store.db.backup(dest)
    with store.db:
        for k,v in settings.items(): store.db.execute('insert or replace into settings values (?,?)',(k,v))
        for v in memory:
            if not store.db.execute('select 1 from records where kind=? and value=?',('memory',v)).fetchone(): store.db.execute('insert into records values (?,?)',('memory',v))
        store.db.execute('insert or replace into settings values (?,?)',('bridge_revision',str(rev)))
    return True
