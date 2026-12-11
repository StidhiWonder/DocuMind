"""Απομονωμένη δοκιμή πραγματικού HTTP server μέσω localhost."""
import base64
import json
import os
import secrets
import socket
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener


class ApiSmoke:
    def run(self):
        with TemporaryDirectory(prefix="documind-api-") as temp:
            with socket.socket() as sock:
                sock.bind(("127.0.0.1",0))
                port=sock.getsockname()[1]
            key=secrets.token_urlsafe(32)
            env={**os.environ,"DOCUMIND_HOME":temp,"DOCUMIND_API_KEY":key}
            root=Path(__file__).resolve().parent.parent
            process=subprocess.Popen([sys.executable,"-m","documind","--db",str(Path(temp)/"lab.db"),"serve","--port",str(port)],cwd=root,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            opener=build_opener(ProxyHandler({}))
            def call(path,method="GET",payload=None,auth=True):
                headers={"Content-Type":"application/json"}
                if auth:
                    headers["x-api-key"]=key
                req=Request(f"http://127.0.0.1:{port}{path}",data=json.dumps(payload).encode() if payload is not None else None,headers=headers,method=method)
                try:
                    with opener.open(req,timeout=5) as res:
                        return res.status,json.load(res)
                except HTTPError as exc:
                    return exc.code,json.load(exc)
            try:
                for _ in range(100):
                    if process.poll() is not None:
                        raise RuntimeError("API process exited during startup.")
                    try:
                        code,health=call("/health",auth=False)
                        if code==200 and health["status"]=="ok":
                            break
                    except (URLError,TimeoutError):
                        pass
                    time.sleep(.1)
                else:
                    raise RuntimeError("API startup timeout.")
                assert call("/documents",auth=False)[0]==401
                payload={"filename":"lab.txt","content_base64":base64.b64encode(b"Backup retention is 30 days.").decode()}
                code,doc=call("/documents","POST",payload)
                assert code==201
                code,result=call("/ask","POST",{"question":"backup retention"})
                assert code==200 and result["mode"]=="extractive" and "30 days" in result["answer"]
                assert call("/documents/"+doc["id"],"DELETE")[0]==200
                assert call("/documents")[1]==[]
                print("HTTP smoke PASS: health, auth rejection, import, ask, delete, list")
            finally:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


if __name__=="__main__":
    ApiSmoke().run()
