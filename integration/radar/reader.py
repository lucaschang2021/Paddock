"""Loopback-only HTTPS edition of the public signed-source batch.
The three API rows are captured public projections, not social posts. No scheduling,
database, outbound network, API credentials or simulator enrollment.
"""
import json
import ssl
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs


ITEMS=json.loads(Path(__file__).with_name("reader-replay.json").read_text(encoding="utf8"))["items"]
assert [e["id"] for e in ITEMS] == [
    "4fe16460-38eb-85ed-a6e4-0293e082fd3e", "6c646648-1312-8028-a66e-449172cdd43d",
    "90ae0b87-455d-4d0b-9bfa-391b5707c75a"]
assert [e["booking_url"] for e in ITEMS]==["https://www.universe.com/events/w50-live-tickets-SRLPTM", None, None]
assert all(e["revision"]==1 and e["lifecycle"]=="scheduled" for e in ITEMS)
clock=lambda:time.time_ns()//1_000_000
CHANGE=threading.Condition()
ATTACHED=threading.Event()
COMMITTED=0
EVIDENCE=set()


class Reader(BaseHTTPRequestHandler):
    protocol_version="HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def reply(self,obj,code=200,**headers):
        data=json.dumps(obj,ensure_ascii=False,separators=(",",":")).encode("utf8")
        self.send_response(code)
        self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Length",str(len(data)))
        for k,v in headers.items():
            self.send_header(k,str(v))
        self.end_headers()
        self.wfile.write(data)

    def stream(self):
        self.send_response(200)
        self.send_header("Content-Type","text/event-stream")
        self.send_header("Cache-Control","no-store")
        self.send_header("Connection","close")
        self.end_headers()
        self.close_connection=True
        last=0
        try:
            for _ in range(65):
                head=3 if COMMITTED else 1
                self.wfile.write((("data: "+str(head) if head!=last else ": keepalive")+"\n\n").encode("ascii"))
                self.wfile.flush()
                ATTACHED.set()
                if head!=last:
                    EVIDENCE.add("sse"+str(head))
                    print("RADAR_HINT",head,clock(),flush=True)
                last=head
                with CHANGE:
                    CHANGE.wait_for(lambda:last!=(3 if COMMITTED else 1),timeout=3)
        except OSError:
            pass

    def do_POST(self):
        global COMMITTED
        if self.path!="/test/publish" or self.headers.get("Content-Length","0")!="0":
            return self.reply({},404)
        if not ATTACHED.wait(25):
            return self.reply({},503)
        with CHANGE:
            if not COMMITTED:
                COMMITTED=clock()
                print("RADAR_COMMIT",COMMITTED,flush=True)
                CHANGE.notify_all()
        self.reply({"committed":COMMITTED,"seq":3})

    def do_GET(self):
        url=urlsplit(self.path)
        current=ITEMS if COMMITTED else ITEMS[-1:]
        head=len(current)
        if url.path=="/health/ready":
            return self.reply({"ready":True})
        if url.path=="/test/evidence":
            return self.reply(sorted(EVIDENCE))
        if url.path=="/v1/live/events":
            return self.stream()
        if url.path=="/v1/events":
            EVIDENCE.add("index"+str(head))
            return self.reply({"items":current,"next_cursor":None},
                              **{"X-Paddock-Live":"events-v1","X-Paddock-Base-Seq":head})
        if url.path=="/v1/events/changes":
            params=parse_qs(url.query)
            since=int(params.get("since_seq",["0"])[0])
            if not 0<=since<=head:
                return self.reply({},409)
            changes=[{"event":event,"seq":i} for i,event in enumerate(reversed(current),1) if i>since]
            if since==1 and head==3:
                EVIDENCE.add("batch")
            return self.reply({"items":changes,"next_seq":head,"has_more":False,"head_seq":head,
                               "removed_event_ids":[]})
        for event in current:
            if url.path=="/v1/events/"+event["id"]:
                EVIDENCE.add("detail-"+event["id"])
                return self.reply(event)
        self.reply({},404)


if __name__=="__main__":
    server=ThreadingHTTPServer(("127.0.0.1",19443),Reader)
    context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(*sys.argv[1:3])
    server.socket=context.wrap_socket(server.socket,server_side=True)
    server.serve_forever()
