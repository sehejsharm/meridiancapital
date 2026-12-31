"""what one request costs when every call opens a new connection (as Angel's library does) against one kept open: same machine, so this is the machine's own work, without the trip to Angel"""
import ssl,threading,time,http.server,subprocess,requests,statistics as st,sys
subprocess.run("openssl req -x509 -newkey rsa:2048 -nodes -keyout k.pem -out c.pem -days 2 -subj /CN=localhost -addext subjectAltName=DNS:localhost".split(),check=True,capture_output=True)
class H(http.server.BaseHTTPRequestHandler):
    protocol_version="HTTP/1.1"
    def do_POST(s): s.rfile.read(int(s.headers["Content-Length"])); b=b'{"status":true}'; s.wfile.write(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n"%len(b)+b)
    def log_message(s,*a): pass
v=http.server.ThreadingHTTPServer(("localhost",8443),H); c=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); c.load_cert_chain("c.pem","k.pem"); v.socket=c.wrap_socket(v.socket,server_side=True); threading.Thread(target=v.serve_forever,daemon=True).start()
u="https://localhost:8443/x"; import certifi; open("ca.pem","w").write(open(certifi.where()).read()+open("c.pem").read())
def t(f,n=60):
    r=[]
    for _ in range(n): a=time.perf_counter(); f(); r.append((time.perf_counter()-a)*1e3)
    return f"median {st.median(r):.1f} ms, worst {max(r):.1f}"
kw=dict(data="{}",verify="ca.pem",proxies={"https":None,"http":None}); s=requests.Session(); s.trust_env=False
print("new connection each time:",t(lambda:requests.request("POST",u,**kw))); print("kept open:",t(lambda:s.request("POST",u,**kw)))
