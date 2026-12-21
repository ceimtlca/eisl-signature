"""Tests fonctionnels : python tests/test_workflow.py (httpx requis)."""
import tempfile, os, sys, base64, json, uuid
from pathlib import Path
os.environ["DEMO"]="1"; temp=tempfile.TemporaryDirectory();os.environ["DATA_DIR"]=temp.name
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import app
from fastapi.testclient import TestClient
import fitz
admin=TestClient(app.app);emp=TestClient(app.app);client=TestClient(app.app)
H={"X-EISL-Request":"1"}
def post(c,url,b,expected=200):
    r=c.post(url,json=b,headers=H)
    assert r.status_code==expected,(url,b.get("op"),r.status_code,r.text[:1000])
    return r.json()
def action(c,op,expected=200,**b):return post(c,"/api/action",{"op":op,**b},expected)
def state(c):return c.get("/api/state").json()
def doc(c,id):return next(x for x in state(c)["dossiers"] if x["id"]==id)
def new(c):
    id=action(c,"new")["id"]; action(c,"example",id=id);return id
def fields(x):return {d["id"]:d["fields"] for d in x["docs"]}
def save(c,x):return action(c,"draft",**{k:x[k] for k in ["id","title","client","service","mode","validity","message","signers"]},fields=fields(x))
def getlink(c,id,i=0):return action(c,"links",id=id)["links"][i]["url"].split("/")[-1]
def cs(tok):return client.get("/api/client/"+tok)
def ca(tok,op,expected=200,**kw):return post(client,"/api/client/"+tok+"/action",{"op":op,**kw},expected)
def values(d):
    return {f["id"]: {"method":"type","value":"Client Fictif"} if f["type"] in ("Signature","Initiales") else "2026-12-18" if f["type"]=="Date" else True if f["type"]=="Case à cocher" else "Texte" for f in d["fields"]}
post(admin,"/api/login",{"user":"admin-demo"});post(emp,"/api/login",{"user":"employe-demo"})
assert len(state(admin)["services"])==4 and len(state(emp)["services"])==2
assert len(state(emp)["stats"])==0
id=new(admin);x=doc(admin,id);assert len(x["docs"])==1
print("Détection PDF :",[(f["type"],f.get("suggestion")) for f in x["docs"][0]["fields"]])
assert any(f["type"]=="Signature" and f["detected"] for f in x["docs"][0]["fields"])
issues=action(admin,"validate",id=id)["issues"];assert not issues,issues
assert admin.get("/api/pdf/"+id+"/"+x["docs"][0]["id"]+"/1").status_code==200
assert emp.get("/api/file/"+id+"/"+x["docs"][0]["id"]).status_code==403
action(admin,"template_save",id=id,name="Modèle test",scope="Officiel");assert len(state(admin)["templates"])==1
action(admin,"send",id=id);assert doc(admin,id)["status"]=="Envoyé"
assert action(admin,"send",expected=409,id=id)["detail"]
tok=getlink(admin,id);r=cs(tok);assert r.status_code==200,r.text
cd=r.json()["docs"][0]
down=client.get(f"/api/client/{tok}/download/{cd['id']}");assert down.status_code==200
assert "DOCUMENT NON SIGN" in fitz.open(stream=down.content,filetype="pdf")[0].get_text()
vals=values(cd);ca(tok,"save",doc=cd["id"],values=vals);assert cs(tok).json()["docs"][0]["values"]==vals
ca(tok,"question",message="Question test");assert doc(admin,id)["status"]=="En attente de réponse"
action(admin,"reply",id=id,signer=x["signers"][0]["id"],message="Réponse test");assert "Réponse test" in json.dumps(cs(tok).json(),ensure_ascii=False)
ca(tok,"confirm",expected=400,doc=cd["id"],values=vals,consent=False)
ca(tok,"confirm",doc=cd["id"],values=vals,consent=True)
assert cs(tok).status_code==410;final=doc(admin,id);assert final["status"]=="Terminé"
assert len(final["final_files"])==2
verified=action(admin,"verify_hash",id=id);assert verified["journal"] and all(v["valid"] for v in verified["files"])
f=final["final_files"][0]; pdf=admin.get("/api/file/"+id+"/"+f["id"])
assert pdf.status_code==200
text=fitz.open(stream=pdf.content,filetype="pdf")[0].get_text()
assert "Client Fictif" in text,text
assert len([j for j in state(admin)["jobs"] if j["event"]=="Confirmation" and j["to"]=="admin@example.invalid"])==1
assert emp.get("/api/file/"+id+"/"+f["id"]).status_code==403
assert any(s["id"]==id for s in state(emp)["stats"]) and not any(x["id"]==id for x in state(emp)["dossiers"])
for fmt in ["xlsx","pdf"]:assert admin.get("/api/export?fmt="+fmt).status_code==200
print("PDF signé, preuve, reprise, droits, notification finale, exports : OK")
# Sequential signing with two PDFs and 3 people.
id2=new(emp);action(emp,"example",id=id2);x=doc(emp,id2)
x["signers"]=[{"id":uuid.uuid4().hex,"name":f"Personne {i+1}","email":f"p{i+1}@example.invalid"} for i in range(3)]
x["mode"]="Séquentiel";x["validity"]="1 mois"
for j,d in enumerate(x["docs"]):
    for f in d["fields"]:f.update(signer=j,ambiguous=False,suggestion=False)
    if j==1:d["fields"].append({"id":uuid.uuid4().hex,"page":1,"x":.2,"y":.8,"w":.4,"h":.04,"type":"Signature","signer":2,"required":True})
save(emp,x);action(emp,"send",id=id2)
tokens=[getlink(emp,id2,i) for i in range(3)]
assert cs(tokens[1]).status_code==403
for i,t in enumerate(tokens):
    r=cs(t);assert r.status_code==200,r.text
    z=r.json()["docs"][0];ca(t,"confirm",doc=z["id"],values=values(z),consent=True)
    assert doc(emp,id2)["status"]==("Terminé" if i==2 else "Partiellement signé")
assert len(doc(emp,id2)["final_files"])==3
print("3 signataires séquentiels, 2 PDF, expiration mensuelle : OK")
id3=new(emp);action(emp,"send",id=id3);t=getlink(emp,id3);ca(t,"refuse",message="Refus test");assert cs(t).status_code==410;assert doc(emp,id3)["status"]=="Refusé"
id4=action(emp,"duplicate",id=id3)["id"];action(emp,"send",id=id4);t2=getlink(emp,id4);assert t2!=t;action(emp,"close",id=id4,status="Fermé sans signature",reason="Test");assert cs(t2).status_code==410
id5=action(emp,"duplicate",id=id4)["id"];action(emp,"send",id=id5);raw=fitz.open();raw.new_page();data=base64.b64encode(raw.tobytes()).decode();action(emp,"external",id=id5,channel="Courriel",received="2026-12-18",comment="test",name="Retour.pdf",data=data);assert doc(emp,id5)["status"]=="Signé hors plateforme"
action(admin,"transfer",ids=[id5],owner="admin-demo",reason="test");assert not any(x["id"]==id5 for x in state(emp)["dossiers"])
print("Refus, fermeture, réouverture, signature externe, transfert : OK")
# administrative service creation, model configuration, security restriction
action(admin,"admin_service",id="",name="Nouveau service",color="#123456",accent="#123abc",contact="test",sender="",drive="",folder="",active=True)
s=next(x for x in state(admin)["services"] if x["name"]=="Nouveau service")
action(admin,"admin_mail",service=s["id"],event="Invitation",subject="Invitation spéciale",body="{{lien}}",enabled=True)
assert next(x for x in state(admin)["services"] if x["id"]==s["id"])["mail"]["Invitation"]["subject"]=="Invitation spéciale"
action(emp,"settings",expected=403,sender_mode="partagée")
print("Administration multiservice, courriels, permissions : OK")
print("Tous les scénarios automatisés sont réussis.")
# Check image and hand-drawn payloads plus expiry.
from PIL import Image, ImageDraw
import io
im=Image.new("RGBA",(300,90),(255,255,255,0));ImageDraw.Draw(im).line([(5,70),(60,8),(100,75),(180,20),(280,42)],fill=(20,30,40,255),width=5)
buf=io.BytesIO();im.save(buf,format="PNG");image="data:image/png;base64,"+base64.b64encode(buf.getvalue()).decode()
for method in ["draw","image"]:
    aid=new(emp);action(emp,"send",id=aid);t=getlink(emp,aid);z=cs(t).json()["docs"][0];vals=values(z)
    for f in z["fields"]:
        if f["type"]=="Signature":vals[f["id"]]={"method":method,"value":image}
    ca(t,"confirm",doc=z["id"],values=vals,consent=True)
    assert doc(emp,aid)["status"]=="Terminé"
    out=emp.get("/api/file/"+aid+"/"+doc(emp,aid)["final_files"][0]["id"])
    assert fitz.open(stream=out.content,filetype="pdf")[0].get_images()
print("Signatures dessinées / importées : OK")
aid=new(emp);action(emp,"send",id=aid);tok=getlink(emp,aid)
with app.tx() as s:app.getdoc(s,aid)["expires"]="2020-01-01T00:00:00+00:00"
assert cs(tok).status_code==410;assert doc(emp,aid)["status"]=="Expiré"
print("Expiration et révocation : OK")
