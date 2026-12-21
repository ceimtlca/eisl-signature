"""Regressions : pilote HTTPS, transition Entra et reseau hors verrou. Aucun appel Microsoft."""
import os,tempfile,sys,threading,concurrent.futures,uuid,subprocess,json
from pathlib import Path
storage=tempfile.TemporaryDirectory()
os.environ.update(AUTH_MODE="pilot",GRAPH_ENABLED="0",PUBLIC_URL="https://signature-test.apps-ceimtl.cloud",DATA_DIR=storage.name)
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import app
from fastapi.testclient import TestClient
from manage import bind_admin
headers={"X-EISL-Request":"1"}
client=TestClient(app.app,base_url=app.BASE)
def post(op,**data):
    r=client.post("/api/action",json={"op":op,**data},headers=headers)
    assert r.status_code==200,r.text
    return r.json()
# Ecritures, liens et PDF fonctionnent sans aucune integration.
with client:
    info=client.get("/api/info").json()
    assert info["auth_mode"]=="pilot" and info["mail_mode"]=="simulated"
    assert client.get("/healthz").status_code==200
    r=client.post("/api/login",json={"user":"admin-demo"},headers=headers)
    assert r.status_code==200 and "secure" in r.headers["set-cookie"].lower()
    dossier=post("new")["id"];post("example",id=dossier);post("send",id=dossier)
    links=post("links",id=dossier)["links"];assert len(links)==1
    assert client.get("/api/client/"+links[0]["url"].split("/")[-1]).status_code==200
    state=client.get("/api/state").json()
    assert state["jobs"] and all(j["status"]=="Simulé" for j in state["jobs"])
    limit=app.PILOT_MAX_DOSSIERS
    app.PILOT_MAX_DOSSIERS=1
    assert client.post("/api/action",json={"op":"new"},headers=headers).status_code==413
    app.PILOT_MAX_DOSSIERS=limit
    # Eviter que le scheduler concurrence le test deterministe ci-dessous.
    app.STOP_EVENT.set();app.SCHEDULER_THREAD.join(timeout=3)
    # Mode Entra seul : aucune reinitialisation des dossiers, sessions publiques revoquees.
    oid=str(uuid.uuid4());app.AUTH_MODE="entra";app.DEMO=False
    assert bind_admin(oid)=="admin-demo"
    with app.tx() as s:
        assert app.getdoc(s,dossier)["owner"]=="admin-demo"
        assert next(u for u in s["users"] if u["id"]=="admin-demo")["oid"]==oid
        assert not next(u for u in s["users"] if u["id"]=="employe-demo")["active"]
        assert not s["sessions"]
    assert client.get("/api/state").status_code==401
    assert client.post("/api/login",json={"user":"admin-demo"},headers=headers).status_code==403
    # Simuler uniquement la session deja validee par Entra, sans appeler le fournisseur.
    with app.tx() as s:
        user=next(u for u in s["users"] if u["id"]=="admin-demo")
        from fastapi.responses import JSONResponse
        response=app.new_session(s,user,JSONResponse({"ok":True}))
        token=response.headers["set-cookie"].split(";",1)[0].split("=",1)[1]
    client.cookies.set("eisl",token)
    assert client.get("/api/state").status_code==200
    second=post("new")["id"];post("example",id=second);post("send",id=second)
    assert post("links",id=second)["links"]  # Entra n'impose pas Graph.
    # Activer Graph ne transforme pas les anciens envois simules en vrais mails.
    app.GRAPH_ENABLED=True
    with app.tx() as s:
        x=app.getdoc(s,dossier);count=len(s["jobs"])
        app.queue(s,x,"Question","test@example.invalid","test",tag="old-pilot-remains-simulated")
        assert len(s["jobs"])==count+1 and s["jobs"][-1]["status"]=="Simulé"
        s["jobs"].append({"id":"network-job","key":"network-job","dossier":dossier,"kind":"mail","event":"Question","status":"En attente","tries":0})
    started=threading.Event();release=threading.Event()
    def fake_graph(snapshot,job):
        started.set();assert release.wait(5);return {"kind":"mail"}
    app.graphjob=fake_graph
    worker=threading.Thread(target=app.process_one_job);worker.start()
    assert started.wait(3)
    try:
        with concurrent.futures.ThreadPoolExecutor() as pool:
            request=pool.submit(client.get,"/api/state")
            try:assert request.result(timeout=2).status_code==200
            finally:release.set()
    finally:release.set();worker.join(timeout=5)
    assert not worker.is_alive()
    with app.tx() as s:assert next(j for j in s["jobs"] if j["id"]=="network-job")["status"]=="Traité"
# Le garde-fou de configuration refuse les mails reels dans un pilote anonyme.
env=dict(os.environ,AUTH_MODE="pilot",GRAPH_ENABLED="1",DATA_DIR=str(Path(storage.name)/"refusal"))
r=subprocess.run([sys.executable,"-B","-c","import app"],cwd=str(Path(app.__file__).parent),env=env,capture_output=True,text=True)
assert r.returncode!=0 and "Graph exige AUTH_MODE=entra" in r.stderr
print("Modes pilote/Entra sans Graph, cookies HTTPS, donnees conservees, aucune reprise des simulations, reseau hors verrou : OK")
