"""Single-user configuration relay. Run behind HTTPS reverse proxy."""
import os, json, hmac, sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from bridge import validate
DB=os.getenv('STAYSEA_CLOUD_DB','cloud.sqlite3')
def init():
    with sqlite3.connect(DB) as c:
        c.execute('create table if not exists feed (id integer primary key, body text not null)')
class Handler(BaseHTTPRequestHandler):
    def reply(self,status,data):
        b=json.dumps(data).encode(); self.send_response(status); self.send_header('Content-Type','application/json'); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(b))); self.end_headers(); self.wfile.write(b)
    def auth(self,key):
        return hmac.compare_digest(self.headers.get('Authorization','').encode(),('Bearer '+os.environ[key]).encode())
    def do_GET(self):
        if self.path=='/health': return self.reply(200,{'status':'ok'})
        if self.path!='/feed': return self.reply(404,{'error':'not found'})
        if not self.auth('STAYSEA_READ_TOKEN'): return self.reply(401,{'error':'unauthorized'})
        with sqlite3.connect(DB) as c: row=c.execute('select body from feed where id=1').fetchone()
        self.reply(200,json.loads(row[0]) if row else {'schema':1,'revision':1,'settings':{},'memory':[]})
    def do_POST(self):
        if self.path!='/publish': return self.reply(404,{'error':'not found'})
        if not self.auth('STAYSEA_WRITE_TOKEN'): return self.reply(401,{'error':'unauthorized'})
        try:
            n=int(self.headers.get('Content-Length','0'))
            if not 0<n<=2000000: raise ValueError('invalid size')
            data=json.loads(self.rfile.read(n)); rev,settings,memory=validate(data)
            with sqlite3.connect(DB) as c:
                c.execute('begin immediate'); row=c.execute('select body from feed where id=1').fetchone(); old=json.loads(row[0]) if row else {'revision':1,'settings':{},'memory':[]}
                if rev<=old['revision']: return self.reply(409,{'error':'revision must increase'})
                merged={'schema':1,'revision':rev,'settings':{**old['settings'],**settings},'memory':list(dict.fromkeys(old['memory']+memory))}; validate(merged)
                body=json.dumps(merged)
                if len(body.encode())>2000000: raise ValueError('feed too large')
                c.execute('insert or replace into feed values (1,?)',(body,))
            self.reply(200,{'revision':rev})
        except (ValueError,TypeError,KeyError) as e: self.reply(400,{'error':str(e)})
if __name__=='__main__':
    tokens=[os.environ.get(k,'') for k in ('STAYSEA_READ_TOKEN','STAYSEA_WRITE_TOKEN')]
    if min(map(len,tokens))<32 or tokens[0]==tokens[1]: raise SystemExit('Set distinct random read/write tokens of at least 32 characters')
    init(); ThreadingHTTPServer(('0.0.0.0',int(os.environ.get('PORT','8765'))),Handler).serve_forever()
