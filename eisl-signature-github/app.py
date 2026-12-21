"""EISL Signature - application pilote, centralisée. Démarrer avec DEMO=1 localement."""
import os, html, json, sqlite3, base64, uuid, secrets, hashlib, hmac, re, time, calendar, threading, io, copy, contextlib
from pathlib import Path
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from urllib.parse import quote, urlencode, urlparse
from urllib.request import Request as URLRequest, urlopen
from urllib.error import HTTPError
import pymupdf as fitz
from PIL import Image
from cryptography.fernet import Fernet
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, Response, RedirectResponse, FileResponse
from fastapi.staticfiles import StaticFiles
import openpyxl
ROOT=Path(__file__).resolve().parent
DATA=Path(os.getenv("DATA_DIR",str(ROOT/"data"))).resolve(); DATA.mkdir(parents=True,exist_ok=True)
FILES=DATA/"files"; FILES.mkdir(exist_ok=True)
APP_VERSION="2.1.0-hostinger"
AUTH_MODE=(os.getenv("AUTH_MODE") or ("pilot" if os.getenv("DEMO","1")=="1" else "entra")).strip().lower()
if AUTH_MODE not in ("pilot","entra"): raise RuntimeError("AUTH_MODE doit etre pilot ou entra.")
DEMO=AUTH_MODE=="pilot"  # Compatibilite des essais fournis ; identite distincte de l'envoi.
BASE=os.getenv("PUBLIC_URL","http://127.0.0.1:8765").rstrip("/")
parsed_base=urlparse(BASE)
if parsed_base.scheme not in ("http","https") or not parsed_base.hostname or parsed_base.path or parsed_base.query or parsed_base.fragment or parsed_base.username or parsed_base.password:
    raise RuntimeError("PUBLIC_URL doit etre une origine HTTP(S), sans chemin ni identifiants.")
if parsed_base.scheme!="https" and parsed_base.hostname not in ("127.0.0.1","localhost","::1"):
    raise RuntimeError("HTTPS est obligatoire hors essai local.")
TENANT=os.getenv("MS_TENANT_ID","").strip().lower(); CLIENT=os.getenv("MS_CLIENT_ID","").strip(); SECRET=os.getenv("MS_CLIENT_SECRET","")
GRAPH_ENABLED=os.getenv("GRAPH_ENABLED","0")=="1"
PILOT_MAX_DOSSIERS=max(1,int(os.getenv("PILOT_MAX_DOSSIERS","30")))
PILOT_MAX_STORAGE=max(1,int(os.getenv("PILOT_MAX_STORAGE_MB","250")))*1024*1024
PILOT_MAX_STATE=max(1,int(os.getenv("PILOT_MAX_STATE_MB","20")))*1024*1024
if GRAPH_ENABLED and DEMO: raise RuntimeError("Graph exige AUTH_MODE=entra ; aucun envoi reel depuis le pilote ouvert.")
if not DEMO:
    if not BASE.startswith("https://") or not all([TENANT,CLIENT,SECRET,os.getenv("BOOTSTRAP_ADMIN_OID")]):
        raise RuntimeError("Entra : HTTPS, tenant/client/secret et BOOTSTRAP_ADMIN_OID obligatoires.")
    for value in (TENANT,CLIENT,os.environ["BOOTSTRAP_ADMIN_OID"]):
        try: uuid.UUID(value)
        except ValueError: raise RuntimeError("Les identifiants Microsoft doivent etre des UUID valides.") from None
KEY=DATA/"secret.key"
if not KEY.exists():
    with KEY.open("xb") as f: f.write(Fernet.generate_key())
    try: KEY.chmod(0o600)
    except OSError: pass
FERNET=Fernet(KEY.read_bytes())
LOCK=threading.RLock()
DB=DATA/"eisl.sqlite3"
TYPES=["Signature","Initiales","Date","Texte","Case à cocher"]
ACTIVE={"Envoyé","Partiellement signé","En attente de réponse"}
FINAL={"Terminé","Refusé","Expiré","Annulé","Signé hors plateforme","Fermé sans signature"}
EVENTS=["Invitation","Rappel","Confirmation","Refus","Question","Réponse","Annulation","Expiration","Signature hors plateforme"]
TZ=ZoneInfo("America/Toronto")
def now(): return datetime.now(timezone.utc).isoformat()
def uid(): return uuid.uuid4().hex
def digest(b): return hashlib.sha256(b).hexdigest()
def err(msg,code=400): raise HTTPException(code,msg)
def check(ok,msg,code=400):
    if not ok: err(msg,code)
def clean(s,n=500): return str(s or "").strip()[:n]
def validemail(s): return bool(re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",s or ""))
def expiry(validity):
    d=datetime.now(TZ)
    if validity=="15 jours": d+=timedelta(days=15)
    else:
        y,m=(d.year+1,1) if d.month==12 else (d.year,d.month+1)
        d=d.replace(year=y,month=m,day=min(d.day,calendar.monthrange(y,m)[1]))
    return d.astimezone(timezone.utc).isoformat()
def expired(x): return x.get("expires") and x["expires"]<=now()
def isactive(x): return x["status"] in ACTIVE and not expired(x)
def active_service(s,id): return next((x for x in s["services"] if x["id"]==id and x["active"]),None)
def svc(s,id): return next((x for x in s["services"] if x["id"]==id),{"name":"Service archivé","color":"#245a71","logo":"","mail":{},"sender":"","drive":"","folder":""})
def dbopen():
    c=sqlite3.connect(DB,timeout=30); c.execute("PRAGMA journal_mode=WAL"); c.execute("CREATE TABLE IF NOT EXISTS state (id INTEGER PRIMARY KEY, payload TEXT NOT NULL)"); return c
def blank_service(name):
    return {"id":uid(),"name":name,"active":True,"color":"#245a71","accent":"#27a58a","logo":"","contact":"","sender":"","drive":"","folder":"","mail":{e:{"subject":e+" — {{titre}}","body":("Bonjour {{client}},\n\nVeuillez consulter votre dossier « {{titre}} ».\n{{lien}}\nDate limite : {{echeance}}\n\n{{signature}}" if e in ("Invitation","Rappel") else "Bonjour,\n\n{{message}}\n\n{{lien}}\n\n{{signature}}"),"enabled":True} for e in EVENTS}}
def seed():
    sv=[blank_service(n) for n in ["CEI-MTL","MOBA","EXMO","Développement durable"]]
    users=[]
    if DEMO:
        users=[{"id":"admin-demo","name":"Administrateur pilote","email":"admin@example.invalid","role":"admin","services":[x["id"] for x in sv],"active":True,"title":"Administration","phone":"","oid":""},{"id":"employe-demo","name":"Employé CEI pilote","email":"employe@example.invalid","role":"employee","services":[sv[0]["id"],sv[2]["id"]],"active":True,"title":"Conseiller","phone":"","oid":""}]
    else: users=[{"id":uid(),"name":"Administrateur","email":"","role":"admin","services":[x["id"] for x in sv],"active":True,"title":"","phone":"","oid":str(uuid.UUID(os.environ["BOOTSTRAP_ADMIN_OID"]))}]
    return {"services":sv,"users":users,"dossiers":[],"templates":[],"jobs":[],"audit":[],"sessions":{},"flows":{},"settings":{"reminder_days":3,"reminders":True,"sender_mode":"partagée","fallback_sender":"","retention":"","guide":{}}}
@contextlib.contextmanager
def tx():
    with LOCK:
        c=dbopen()
        try:
            c.execute("BEGIN IMMEDIATE")
            r=c.execute("SELECT payload FROM state WHERE id=1").fetchone()
            s=json.loads(FERNET.decrypt(r[0].encode()).decode()) if r and r[0].startswith("gAAAA") else json.loads(r[0]) if r else seed()
            yield s
            payload=json.dumps(s,ensure_ascii=False).encode()
            check(not DEMO or len(payload)<=PILOT_MAX_STATE,"Limite de donnees du pilote atteinte.",413)
            c.execute("INSERT OR REPLACE INTO state VALUES(1,?)",(FERNET.encrypt(payload).decode(),)); c.commit()
        except BaseException: c.rollback(); raise
        finally:c.close()
def event(s,x,actor,action,info=""):
    hist=x.setdefault("history",[]) if x is not None else s["audit"]
    e={"date":now(),"actor":clean(actor,180),"action":action,"info":clean(info,2000),"previous":hist[-1]["hash"] if hist else ""}
    e["hash"]=hmac.new(KEY.read_bytes(),json.dumps(e,sort_keys=True,ensure_ascii=False).encode(),hashlib.sha256).hexdigest()
    hist.append(e)
def logok(history):
    prev=""
    for item in history:
        e=dict(item); sig=e.pop("hash","")
        if e.get("previous")!=prev or not hmac.compare_digest(sig,hmac.new(KEY.read_bytes(),json.dumps(e,sort_keys=True,ensure_ascii=False).encode(),hashlib.sha256).hexdigest()): return False
        prev=sig
    return True
def owner(s,x): return next((u for u in s["users"] if u["id"]==x["owner"]),{"id":x["owner"],"name":"Ancien employé","email":""})
def can_service(u,id): return u["role"]=="admin" or id in u["services"]
def can_doc(u,x): return u["role"]=="admin" or (x["owner"]==u["id"] and can_service(u,x["service"]))
def getdoc(s,id,u=None):
    x=next((x for x in s["dossiers"] if x["id"]==id),None); check(x is not None,"Dossier introuvable",404)
    if u: check(can_doc(u,x),"Accès refusé",403)
    return x
def getuser(s,r,admin=False):
    token=r.cookies.get("eisl",""); sess=s["sessions"].get(digest(token.encode()))
    check(sess and sess["expires"]>now(),"Connectez-vous",401)
    u=next((u for u in s["users"] if u["id"]==sess["user"] and u["active"]),None)
    check(u,"Compte inactif",401)
    if admin:check(u["role"]=="admin","Administration requise",403)
    return u
def new_session(s,u,response):
    token=secrets.token_urlsafe(32); s["sessions"][digest(token.encode())]={"user":u["id"],"expires":(datetime.now(timezone.utc)+timedelta(hours=12)).isoformat()}
    response.set_cookie("eisl",token,httponly=True,secure=BASE.startswith("https://"),samesite="lax",max_age=43200,path="/")
    return response
def storefile(raw):
    encrypted=FERNET.encrypt(raw)
    if DEMO:
        used=sum(p.stat().st_size for p in FILES.iterdir() if p.is_file())
        check(used+len(encrypted)<=PILOT_MAX_STORAGE,"Stockage du pilote plein : contacter le responsable.",413)
    id=uid(); (FILES/id).write_bytes(encrypted); return id
def getfile(id):
    check(bool(re.fullmatch("[a-f0-9]{32}",id or "")),"Fichier invalide")
    p=FILES/id; check(p.exists(),"Fichier introuvable",404); return FERNET.decrypt(p.read_bytes())
def data_bytes(data,maxlen=25_000_000):
    try:
        raw=base64.b64decode(data.split(",",1)[-1],validate=True)
        check(len(raw)<=maxlen,"Fichier trop volumineux")
        return raw
    except (ValueError,AttributeError): err("Fichier invalide")
def pdf_info(raw,name):
    check(raw[:5]==b"%PDF-","Seuls les PDF sont acceptés.")
    check(b"/ByteRange" not in raw,"PDF contenant une signature numérique existante : import refusé pour ne pas l'altérer.")
    try: doc=fitz.open(stream=raw,filetype="pdf")
    except Exception: err("PDF illisible.")
    check(not doc.needs_pass and 0<len(doc)<=150,"PDF protégé ou plus de 150 pages.")
    fields=[]; sizes=[]
    for i,page in enumerate(doc):
        r=page.rect; sizes.append([r.width,r.height])
        for w in list(page.widgets() or []):
            namew=w.field_name or ""; lower=namew.lower(); typ=w.field_type_string
            t="Signature" if typ=="Signature" or "signature" in lower else "Initiales" if "initial" in lower else "Date" if "date" in lower else "Case à cocher" if typ=="CheckBox" else "Texte"
            if typ not in ("Signature","Text","CheckBox","ComboBox","ListBox"): continue
            # Select explicit indexed names; otherwise flag for confirmation once more signers added.
            m=re.search(r"(?:signataire|signer|signature|client)[ _.-]*([123])(?:\D|$)",lower)
            rect=w.rect*page.rotation_matrix
            x,y,a,b=rect.x0/r.width,rect.y0/r.height,rect.width/r.width,rect.height/r.height
            if min(x,y,a,b)<0 or x+a>1.01 or y+b>1.01: continue
            fields.append({"id":uid(),"page":i+1,"x":x,"y":y,"w":min(a,1-x),"h":min(b,1-y),"type":t,"signer":int(m[1])-1 if m else 0,"required":True,"detected":True,"ambiguous":not bool(m),"label":namew})
        # Visually prepared lines are suggestions, never auto-added to required fields.
        for row in page.get_text("blocks"):
            text=clean(row[4],200)
            if len(text)<100 and re.fullmatch(r"(?:signature|initiales|date)(?: du client| du signataire| du représentant)?\s*[:_\- ]*",text,re.I):
                rect=fitz.Rect(row[:4])*page.rotation_matrix
                x=max(0,min(.7,rect.x1/r.width+.02)); y=max(0,min(.93,rect.y0/r.height)); w=min(.25,1-x); h=.045
                if not any(f["page"]==i+1 and abs(f["y"]-y)<.055 for f in fields):
                    fields.append({"id":uid(),"page":i+1,"x":x,"y":y,"w":w,"h":h,"type":"Signature" if text.lower().startswith("signature") else "Initiales" if text.lower().startswith("initiales") else "Date","signer":0,"required":True,"suggestion":True,"label":text})
    return {"id":uid(),"name":clean(Path(name).name,120) or "document.pdf","file":storefile(raw),"sha":digest(raw),"pages":sizes,"fields":fields}
def render_page(doc,page):
    pdf=fitz.open(stream=getfile(doc["file"]),filetype="pdf"); check(1<=page<=len(pdf),"Page invalide"); p=pdf[page-1]; pix=p.get_pixmap(matrix=fitz.Matrix(min(1.6,1600/max(p.rect.width,p.rect.height)),min(1.6,1600/max(p.rect.width,p.rect.height))),alpha=False,annots=True);return pix.tobytes("png")
def signed_image(value):
    raw=data_bytes(value,1_500_000)
    try:
        im=Image.open(io.BytesIO(raw)); check(im.width*im.height<=4_000_000,"Image trop grande"); im.load(); im=im.convert("RGBA"); im.thumbnail((900,400)); b=io.BytesIO(); im.save(b,format="PNG"); return b.getvalue()
    except HTTPException: raise
    except Exception: err("Image de signature invalide")
def final_pdf(doc,values,mark=None):
    raw=getfile(doc["file"]); check(digest(raw)==doc["sha"],"Original altéré",409)
    pdf=fitz.open(stream=raw,filetype="pdf")
    if mark:
        for p in pdf: p.insert_text((24,24),mark,fontsize=10,color=(.75,.15,.15))
    else:
        # Bake pre-existing widgets into visual appearance, preserve original separately.
        pdf.bake(annots=False,widgets=True)
        for f in doc["fields"]:
            val=values.get(f["id"]); 
            if val in (None,"",False) or f.get("suggestion"): continue
            p=pdf[f["page"]-1]; r=p.rect
            box=fitz.Rect(f["x"]*r.width,f["y"]*r.height,(f["x"]+f["w"])*r.width,(f["y"]+f["h"])*r.height)*p.derotation_matrix
            if isinstance(val,dict) and val.get("method") in ("draw","image"):
                p.insert_image(box,stream=signed_image(val["value"]),keep_proportion=True,overlay=True)
            else:
                txt=val.get("value","") if isinstance(val,dict) else "X" if val is True else str(val)
                txt=clean(txt,200); size=max(5,min(14,box.height*.65,box.width/max(1,len(txt)) * 1.65))
                result=p.insert_textbox(box,txt,fontsize=size,fontname="heit" if f["type"]=="Signature" else "helv",color=(.08,.19,.34),overlay=True,rotate=p.rotation)
                if result<0: p.insert_textbox(box,txt,fontsize=5,color=(.08,.19,.34),overlay=True,rotate=p.rotation)
    return pdf.tobytes(garbage=4,deflate=True)
def remove_doc_secrets(x):
    y=copy.deepcopy(x)
    for p in y["signers"]:
        p.pop("token",None);p.pop("token_hash",None);p.pop("draft",None)
    for d in y["docs"]:d.pop("file",None)
    for a in y.get("final_files",[])+y.get("partial_files",[]):a.pop("file",None)
    y.pop("values",None)
    return y
def draft(s,u,service=None):
    check(not DEMO or len(s["dossiers"])<PILOT_MAX_DOSSIERS,"Nombre maximal de dossiers pilotes atteint.",413)
    valid=[x for x in s["services"] if x["active"] and can_service(u,x["id"])];check(valid,"Aucun service actif")
    x={"id":uid(),"title":"","client":"","service":service or valid[0]["id"],"owner":u["id"],"status":"Brouillon","docs":[],"signers":[{"id":uid(),"name":"","email":""}],"mode":"Simultané","validity":"15 jours","message":"","created":now(),"history":[],"values":{},"final_files":[],"partial_files":[],"messages":[],"sent":None,"expires":None}
    check(active_service(s,x["service"]) and can_service(u,x["service"]),"Service non autorisé");s["dossiers"].append(x);return x
def validate_draft(s,x):
    issues=[]
    if not x["title"] or not x["client"]:issues.append("Titre et client obligatoires.")
    if not active_service(s,x["service"]):issues.append("Service archivé ou inconnu.")
    if not x["docs"]:issues.append("Ajoutez au moins un PDF.")
    if not 1<=len(x["signers"])<=3 or any(not y["name"] or not validemail(y["email"]) for y in x["signers"]):issues.append("Vérifiez les noms et courriels des 1 à 3 signataires.")
    if len(set(y["email"].lower() for y in x["signers"]))!=len(x["signers"]):issues.append("Les courriels des signataires doivent être distincts.")
    for d in x["docs"]:
        for f in d["fields"]:
            if f.get("suggestion"):issues.append("Acceptez ou supprimez les suggestions de champs.")
            if not 0<=f["signer"]<len(x["signers"]) or f.get("ambiguous") and len(x["signers"])>1:issues.append("Confirmez le signataire des champs ambigus.")
        if not any(f["type"]=="Signature" and f["required"] for f in d["fields"]):issues.append("Chaque PDF doit avoir au moins une signature obligatoire.")
    for i,p in enumerate(x["signers"]):
        if not any(f["type"]=="Signature" and f["required"] and f["signer"]==i for d in x["docs"] for f in d["fields"]):issues.append("Chaque signataire doit avoir au moins une signature obligatoire.")
    return list(dict.fromkeys(issues))
def eligible(x,i):
    return x["mode"]!="Séquentiel" or all(completed_person(x,j) for j in range(i))
def assigned_docs(x,i): return [d for d in x["docs"] if any(f["signer"]==i for f in d["fields"])]
def completed_person(x,i):return all(d["id"] in x["signers"][i].get("confirmed",{}) for d in assigned_docs(x,i))
def link(p):return BASE+"/s/"+FERNET.decrypt(p["token"].encode()).decode()
def signature(u):return "\n".join(filter(None,[u["name"],u.get("title"),u.get("phone"),u.get("email")]))
def queue(s,x,kind,to,message="",person=None,tag=None,files=None):
    if not validemail(to):return
    srv=svc(s,x["service"]);u=owner(s,x); tpl=srv["mail"].get(kind,{"subject":kind+" — {{titre}}","body":"{{message}}\n{{lien}}","enabled":True})
    if kind=="Rappel" and not tpl.get("enabled",True):return
    key=tag or uid()
    if any(j["key"]==key for j in s["jobs"]):return
    variables={"titre":x["title"],"client":person.get("name",x["client"]) if person else x["client"],"service":srv["name"],"echeance":x["expires"][:10] if x.get("expires") else "","lien":link(person) if person and kind in ("Invitation","Rappel","Réponse") else BASE+"/#dossier="+x["id"] if to==u.get("email") else "","signature":signature(u),"message":message}
    def substitute(t):return re.sub(r"\{\{(\w+)\}\}",lambda m:variables.get(m[1],""),t)
    sender=u["email"] if s["settings"]["sender_mode"] in ("individuelle","hybride") and validemail(u["email"]) else srv.get("sender") or s["settings"].get("fallback_sender")
    reply_to=u["email"] if validemail(u.get("email")) else ""
    # Sender is chosen from authorized configuration; Graph mailboxes need admin authorization.
    body=substitute(tpl["body"]); subj=substitute(tpl["subject"])
    if kind=="Invitation" and x.get("message"):body=x["message"]+"\n\n"+body
    if kind in ("Invitation","Rappel","Réponse") and variables["lien"] not in body:body+="\n"+variables["lien"]
    if message and message not in body:body+="\n"+message
    s["jobs"].append({"id":uid(),"key":key,"dossier":x["id"],"kind":"mail","event":kind,"to":to,"sender":sender,"subject":subj,"body":body,"reply_to":reply_to,"files":files or [],"status":"En attente" if GRAPH_ENABLED and x.get("delivery_mode")=="graph" else "Simulé","tries":0,"created":now(),"error":"","service":srv["id"]})
def queue_invite(s,x,i):
    p=x["signers"][i];queue(s,x,"Invitation",p["email"],person=p,tag=x["id"]+"invite"+p["id"])
def process_expiry(s):
    for x in s["dossiers"]:
        if x["status"] not in ACTIVE:continue
        if expired(x):
            x["status"]="Expiré";event(s,x,"Système","Expiration")
            queue(s,x,"Expiration",owner(s,x)["email"],"Dossier expiré.",tag=x["id"]+"expired")
        elif s["settings"]["reminders"] and datetime.fromisoformat(x["expires"])-datetime.now(timezone.utc)<=timedelta(days=s["settings"]["reminder_days"]):
            for i,p in enumerate(x["signers"]):
                if eligible(x,i) and not completed_person(x,i):queue(s,x,"Rappel",p["email"],person=p,tag=x["id"]+"reminder"+p["id"])
def audit_pdf(x):
    pdf=fitz.open();p=pdf.new_page();y=55
    def line(text):
        nonlocal p,y
        for part in [text[i:i+95] for i in range(0,len(text),95)] or [""]:
            if y>780:p=pdf.new_page();y=55
            p.insert_text((45,y),part,fontsize=9);y+=14
    line("EISL SIGNATURE - RAPPORT DE TRAÇABILITÉ")
    line("Dossier : "+x["id"]);line("Titre : "+x["title"]);line("Statut : "+x["status"]);line("Mode : signature graphique par lien; identité non vérifiée par code.")
    for f in x.get("final_files",[])+x.get("partial_files",[]):line("SHA-256 "+f["name"]+" : "+f["sha"])
    for e in x["history"]:line(e["date"]+" | "+e["actor"]+" | "+e["action"]+" | "+e["info"]);line("Trace : "+e["hash"])
    return pdf.tobytes()
def collect_confirmed_docs(s,x):
    for d in x["docs"]:
        people={f["signer"] for f in d["fields"]}
        if people and all(d["id"] in x["signers"][i]["confirmed"] for i in people) and not any(f.get("doc")==d["id"] for f in x.get("partial_files",[])):
            raw=final_pdf(d,x["values"]);x.setdefault("partial_files",[]).append({"id":uid(),"name":"Signe_"+d["name"],"file":storefile(raw),"sha":digest(raw),"doc":d["id"]})
            event(s,x,"Système","Document entièrement signé",d["name"])
def finalise(s,x):
    x["status"]="Terminé";x["completed"]=now()
    collect_confirmed_docs(s,x)
    x["final_files"]=x.get("partial_files",[]);x["partial_files"]=[]
    event(s,x,"Système","Dossier entièrement signé","PDF finaux et empreintes générés")
    raw=audit_pdf(x);x["final_files"].append({"id":uid(),"name":"Rapport_preuve.pdf","file":storefile(raw),"sha":digest(raw),"audit":True})
    # Confidentiality: each participant receives only PDFs with their assigned fields; proofs kept internal.
    for i,p in enumerate(x["signers"]):
        ids={d["id"] for d in assigned_docs(x,i)}
        queue(s,x,"Confirmation",p["email"],"Vos documents signés sont joints.",tag=x["id"]+"complete"+p["id"],files=[f for f in x["final_files"] if f.get("doc") in ids])
    queue(s,x,"Confirmation",owner(s,x)["email"],"Le dossier est entièrement signé.",tag=x["id"]+"ownercomplete")
    archive(s,x)
def archive(s,x):
    s["jobs"].append({"id":uid(),"key":x["id"]+"archive"+uid(),"dossier":x["id"],"kind":"archive","event":"Archivage","status":"En attente" if GRAPH_ENABLED and x.get("delivery_mode")=="graph" else "Simulé","tries":0,"created":now(),"error":"","service":x["service"]})
def create_links(s,x):
    for p in x["signers"]:
        tok=secrets.token_urlsafe(36);p["token"]=FERNET.encrypt(tok.encode()).decode();p["token_hash"]=digest(tok.encode());p["confirmed"]={};p["draft"]={}
def client_access(s,token,allow_complete=False):
    h=digest(token.encode())
    for x in s["dossiers"]:
        for i,p in enumerate(x["signers"]):
            if p.get("token_hash") and hmac.compare_digest(p["token_hash"],h):
                check(isactive(x) or allow_complete and x["status"]=="Terminé","Ce lien est expiré, fermé ou révoqué.",410)
                check(eligible(x,i),"Votre tour de signature n'est pas encore arrivé.",403)
                return x,i,p
    err("Lien invalide",404)
def validate_values(d,i,vals,required=True):
    cleanvals={}
    for f in d["fields"]:
        if f["signer"]!=i:continue
        v=vals.get(f["id"])
        if f["type"]=="Case à cocher":
            v=v is True;check(not(required and f["required"]) or v,"Cochez les cases obligatoires.")
        elif f["type"]=="Signature" or f["type"]=="Initiales":
            if not v:check(not(required and f["required"]),"Signature ou initiales obligatoire.");continue
            check(isinstance(v,dict) and v.get("method") in ("type","draw","image"),"Signature invalide")
            if v["method"]=="type":v={"method":"type","value":clean(v.get("value"),100)};check(v["value"],"Nom requis")
            else:v={"method":v["method"],"value":"data:image/png;base64,"+base64.b64encode(signed_image(v.get("value",""))).decode()}
        else:
            v=clean(v,300);check(not(required and f["required"]) or v,"Champ obligatoire manquant.")
            if f["type"]=="Date" and v:
                try: datetime.strptime(v,"%Y-%m-%d")
                except ValueError:err("Date invalide")
        cleanvals[f["id"]]=v
    return cleanvals
# Microsoft Graph adapter: production only, admin must configure authorized tenant resources.
def graph_token():
    import msal
    a=msal.ConfidentialClientApplication(CLIENT,authority="https://login.microsoftonline.com/"+TENANT,client_credential=SECRET)
    t=a.acquire_token_for_client(scopes=["https://graph.microsoft.com/.default"])
    if "access_token" not in t:raise RuntimeError("Autorisation Graph indisponible")
    return t["access_token"]
def graph(token,method,path,data=None,ctype="application/json"):
    headers={"Authorization":"Bearer "+token,"Content-Type":ctype}
    if isinstance(data,dict):data=json.dumps(data).encode()
    req=URLRequest("https://graph.microsoft.com/v1.0"+path,data=data,headers=headers,method=method)
    with urlopen(req,timeout=25) as r:
        raw=r.read();return json.loads(raw) if raw else {}
def graphjob(s,j):
    if not GRAPH_ENABLED:raise RuntimeError("Intégration Graph non activée.")
    token=graph_token()
    if j["kind"]=="mail":
        if not validemail(j.get("sender")):raise RuntimeError("Adresse d'expédition non configurée.")
        srv=svc(s,j["service"])
        logo='<img src="cid:eisl-logo" alt="" width="140" style="max-height:60px;object-fit:contain">' if srv.get("logo") else ""
        color=srv.get("color","#21596d")
        body_html=html.escape(j["body"]).replace("\n","<br>")
        body_html=re.sub(r"https://[^\s<]+",lambda m:'<a href="'+m[0]+'">'+m[0]+'</a>',body_html)
        content='<div style="font-family:Arial,sans-serif;color:#243247"><div style="border-top:5px solid '+html.escape(color)+';padding:12px 0">'+logo+'<p><strong>'+html.escape(srv["name"])+'</strong></p></div><p>'+body_html+'</p><p>'+html.escape(srv.get("contact","")).replace("\n","<br>")+'</p></div>'
        msg={"subject":j["subject"],"body":{"contentType":"HTML","content":content},"toRecipients":[{"emailAddress":{"address":j["to"]}}]}
        if j.get("reply_to"):msg["replyTo"]=[{"emailAddress":{"address":j["reply_to"]}}]
        if srv.get("logo"):msg["attachments"]=[{"@odata.type":"#microsoft.graph.fileAttachment","name":"logo.png","contentType":"image/png","contentId":"eisl-logo","isInline":True,"contentBytes":srv["logo"].split(",",1)[-1]}]
        if j.get("files"):
            # Graph inline attachment size conservative; large dossiers remain accessible to owner in app.
            total=sum(len(getfile(f["file"])) for f in j["files"])
            if total>2_200_000:raise RuntimeError("Pièces jointes > 2,2 Mo : stratégie de remise sécurisée à définir.")
            msg.setdefault("attachments",[]).extend([{"@odata.type":"#microsoft.graph.fileAttachment","name":f["name"],"contentType":"application/pdf","contentBytes":base64.b64encode(getfile(f["file"])).decode()} for f in j["files"]])
        graph(token,"POST","/users/"+quote(j["sender"],safe="")+"/sendMail",{"message":msg,"saveToSentItems":True})
        return {"kind":"mail"}
    else:
        x=getdoc(s,j["dossier"]);srv=svc(s,x["service"]);check(srv.get("drive") and srv.get("folder"),"Bibliothèque / dossier SharePoint non configurés.")
        drive="/drives/"+quote(srv["drive"],safe="")
        # deterministic directory IDs/names, use conflict fail then resolve existing.
        def ensure(parent,name):
            name=re.sub(r'["*:<>?/\\|#%]','_',name).strip(". ")[:90] or "Dossiers"
            try:return graph(token,"POST",drive+"/items/"+quote(parent,safe="")+"/children",{"name":name,"folder":{},"@microsoft.graph.conflictBehavior":"fail"})["id"]
            except HTTPError as e:
                if e.code!=409:raise
                return graph(token,"GET",drive+"/items/"+quote(parent,safe="")+":/"+quote(name,safe=""))["id"]
        u=owner(s,x); folder=ensure(srv["folder"],u["name"]+"_"+u["id"][:8]);folder=ensure(folder,x["id"])
        for f in x["final_files"]:
            raw=getfile(f["file"]);check(digest(raw)==f["sha"],"Empreinte fichier invalide.")
            fn=quote(f["id"][:8]+"_"+re.sub(r'["*:<>?/\\|#%]','_',f["name"]),safe="")
            item=graph(token,"PUT",drive+"/items/"+quote(folder,safe="")+":/"+fn+":/content",raw,"application/pdf")
            f["sharepoint"]=item.get("webUrl","")
        return {"kind":"archive","owner":x["owner"],"service":x["service"],"files":{f["id"]:f.get("sharepoint","") for f in x["final_files"]}}
def process_one_job():
    if not GRAPH_ENABLED: return False
    with tx() as s:
        job=next((j for j in s["jobs"] if j["status"]=="En attente" or (j["kind"]=="archive" and j["status"]=="Échec" and j["tries"]<5 and j.get("retry_after","")<=now())),None)
        if job is None: return False
        x=getdoc(s,job["dossier"])
        if job["kind"]=="mail" and job["event"] in ("Invitation","Rappel","Réponse") and not isactive(x):
            job["status"]="Annulé";job["error"]="Dossier fermé.";return True
        job["status"]="En cours";job["tries"]+=1
        work=copy.deepcopy(job)
        snapshot={"services":[copy.deepcopy(svc(s,x["service"]))],"users":[copy.deepcopy(owner(s,x))],"dossiers":[copy.deepcopy(x)],"settings":copy.deepcopy(s["settings"])}
    try:
        result=graphjob(snapshot,work)  # Aucun verrou SQLite/Python pendant le reseau.
    except Exception as exc:
        with tx() as s:
            live=next(j for j in s["jobs"] if j["id"]==work["id"])
            live["status"]="À vérifier" if live["kind"]=="mail" else "Échec"
            live["retry_after"]=(datetime.now(timezone.utc)+timedelta(minutes=2**min(live["tries"],5))).isoformat()
            live["error"]="Graph HTTP "+str(exc.code) if isinstance(exc,HTTPError) else "Opération non confirmée; vérifier configuration et destination."
        return True
    with tx() as s:
        live=next(j for j in s["jobs"] if j["id"]==work["id"])
        if work["kind"]=="archive":
            current=getdoc(s,work["dossier"])
            if current["owner"]!=result["owner"] or current["service"]!=result["service"]:
                live["status"]="À vérifier";live["error"]="Responsable modifié pendant l'archivage ; contrôler les deux destinations."
                return True
            for f in current["final_files"]:
                if f["id"] in result["files"]: f["sharepoint"]=result["files"][f["id"]]
            event(s,current,"Système","Archivage SharePoint","Dossier archivé dans la bibliothèque configurée.")
        live["status"]="Traité";live["error"]=""
    return True

STOP_EVENT=threading.Event()
SCHEDULER_THREAD=None
def scheduler():
    while not STOP_EVENT.is_set():
        try:
            with tx() as s:
                process_expiry(s)
                for bucket in ("sessions","flows"):
                    for key,value in list(s[bucket].items()):
                        if value["expires"]<=now():s[bucket].pop(key,None)
            process_one_job()
        except Exception as exc:print("Scheduler:",type(exc).__name__,flush=True)
        STOP_EVENT.wait(10)
RATE_LOCK=threading.Lock(); RATES={}
app=FastAPI(title="EISL Signature",version=APP_VERSION,docs_url=None,redoc_url=None,openapi_url=None)
@app.on_event("startup")
def startup():
    global SCHEDULER_THREAD
    with tx() as s:
        for job in s["jobs"]:
            if job["status"]=="En cours":job["status"]="À vérifier" if job["kind"]=="mail" else "Échec"
    STOP_EVENT.clear()
    SCHEDULER_THREAD=threading.Thread(target=scheduler,daemon=True);SCHEDULER_THREAD.start()
@app.on_event("shutdown")
def shutdown():
    STOP_EVENT.set()
    if SCHEDULER_THREAD is not None:SCHEDULER_THREAD.join(timeout=3)
@app.middleware("http")
async def guards(r:Request,call_next):
    if r.method in ("POST","PUT","DELETE"):
        if int(r.headers.get("content-length","0") or 0)>38_000_000:return JSONResponse({"detail":"Requête trop volumineuse."},413)
        if r.headers.get("x-eisl-request")!="1":return JSONResponse({"detail":"Requête non autorisée."},403)
        origin=r.headers.get("origin")
        if origin and origin.rstrip("/")!=BASE and not(DEMO and urlparse(origin).hostname in ("localhost","127.0.0.1")):return JSONResponse({"detail":"Origine non autorisée."},403)
    # Per-IP, in-process throttling for anonymous links and development logins.
    if r.url.path.startswith("/api/client/") or r.url.path=="/api/login":
        k=(r.client.host if r.client else "unknown",int(time.time()//60))
        with RATE_LOCK:
            for old in list(RATES):
                if old[1]<k[1]-1:RATES.pop(old,None)
            RATES[k]=RATES.get(k,0)+1
            if RATES[k]>180:return JSONResponse({"detail":"Trop de demandes. Réessayez dans une minute."},429)
    response=await call_next(r)
    response.headers.update({"X-EISL-App":"signature","X-EISL-Version":APP_VERSION,"X-Content-Type-Options":"nosniff","Referrer-Policy":"no-referrer","X-Frame-Options":"DENY","Cache-Control":"no-store","Content-Security-Policy":"default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"})
    if BASE.startswith("https://"):response.headers["Strict-Transport-Security"]="max-age=31536000"
    return response
app.mount("/static",StaticFiles(directory=ROOT/"static"),name="static")
@app.get("/")
@app.get("/s/{token}")
def index(token:str=""):return FileResponse(ROOT/"static"/"index.html")
@app.get("/api/info")
def info():return {"version":APP_VERSION,"auth_mode":AUTH_MODE,"mail_mode":"graph" if GRAPH_ENABLED else "simulated","demo":DEMO,"microsoft":not DEMO,"graph":GRAPH_ENABLED}
@app.get("/healthz")
def health():
    try:
        with contextlib.closing(sqlite3.connect(DB,timeout=2)) as c:
            if c.execute("SELECT id FROM state WHERE id=1").fetchone() is None: raise RuntimeError("not initialized")
        if not KEY.is_file(): raise RuntimeError("missing key")
    except Exception: return JSONResponse({"status":"not-ready"},503)
    return {"status":"ok","version":APP_VERSION}
@app.post("/api/login")
async def login(r:Request):
    check(DEMO,"Utilisez Microsoft 365",403); b=await r.json()
    with tx() as s:
        u=next((u for u in s["users"] if u["id"]==b.get("user") and u["active"]),None);check(u,"Utilisateur inconnu",401)
        return new_session(s,u,JSONResponse({"ok":True}))
@app.get("/auth/login")
def auth_login():
    check(not DEMO,"Mode démonstration",403)
    import msal
    a=msal.ConfidentialClientApplication(CLIENT,authority="https://login.microsoftonline.com/"+TENANT,client_credential=SECRET)
    flow=a.initiate_auth_code_flow([],redirect_uri=BASE+"/auth/callback")
    st=flow["state"]
    with tx() as s:s["flows"][st]={"flow":flow,"expires":(datetime.now(timezone.utc)+timedelta(minutes=10)).isoformat()}
    resp=RedirectResponse(flow["auth_uri"]);resp.set_cookie("eisl_flow",st,httponly=True,secure=True,samesite="lax",max_age=600);return resp
@app.get("/auth/callback")
def auth_callback(r:Request):
    check(not DEMO,"Mode démonstration",403)
    st=r.cookies.get("eisl_flow","")
    with tx() as s:
        entry=s["flows"].pop(st,None);check(entry and entry["expires"]>now(),"Session de connexion expirée",401)
    import msal
    a=msal.ConfidentialClientApplication(CLIENT,authority="https://login.microsoftonline.com/"+TENANT,client_credential=SECRET)
    try:result=a.acquire_token_by_auth_code_flow(entry["flow"],dict(r.query_params))
    except ValueError:err("Connexion non validée",401)
    claims=result.get("id_token_claims",{});check(str(claims.get("tid","")).lower()==TENANT and claims.get("oid"),"Identité non autorisée",403)
    with tx() as s:
        u=next((u for u in s["users"] if u["oid"]==claims["oid"] and u["active"]),None);check(u,"Compte non inscrit par un administrateur",403)
        u["name"]=clean(claims.get("name") or u["name"]);u["email"]=clean(claims.get("preferred_username") or u["email"])
        resp=new_session(s,u,RedirectResponse("/"));resp.delete_cookie("eisl_flow");return resp
@app.post("/api/logout")
def logout(r:Request):
    with tx() as s:s["sessions"].pop(digest(r.cookies.get("eisl","").encode()),None)
    resp=JSONResponse({"ok":True});resp.delete_cookie("eisl");return resp
def summary(s,u):
    visible=[x for x in s["services"] if can_service(u,x["id"])]
    docs=[remove_doc_secrets(x) for x in s["dossiers"] if can_doc(u,x)]
    stats=[]
    for x in s["dossiers"]:
        if can_service(u,x["service"]):
            stats.append({"id":x["id"],"service":x["service"],"owner":x["owner"],"status":x["status"],"sent":x.get("sent"),"created":x["created"],"completed":x.get("completed"),"docs":len(x["docs"]),"signatures":sum(len(p.get("confirmed",{})) for p in x["signers"]),"signers":len(x["signers"]),"refused":x.get("status")=="Refusé","reminders":sum(j["event"]=="Rappel" and j["dossier"]==x["id"] for j in s["jobs"])})
    templates=[{k:v for k,v in t.items() if k!="docs"} for t in s["templates"] if can_service(u,t["service"]) and (t["scope"]!="Personnel" or t["owner"]==u["id"] or u["role"]=="admin")]
    users=[{k:v for k,v in p.items() if k!="oid"} for p in s["users"] if u["role"]=="admin" or p["id"]==u["id"] or set(u["services"])&set(p["services"])]
    out={"user":u,"services":visible,"dossiers":docs,"stats":stats,"templates":templates,"users":users,"demo":DEMO,"graph":GRAPH_ENABLED,"settings":s["settings"] if u["role"]=="admin" else {"guide":s["settings"]["guide"]}}
    if u["role"]=="admin":
        out["jobs"]=[{k:v for k,v in j.items() if k not in ("body","files")} for j in s["jobs"]];out["audit"]=s["audit"]
        out["users"]=s["users"]
    return out
@app.get("/api/state")
def state(r:Request):
    with tx() as s:
        u=getuser(s,r);process_expiry(s);return summary(s,u)
def checked_fields(fields,pages,n):
    out=[]
    for f in fields:
        check(isinstance(f,dict),"Champ invalide")
        try:
            x,y,w,h=(float(f[k]) for k in ("x","y","w","h"));page=int(f["page"]);si=int(f["signer"])
        except Exception:err("Champ invalide")
        check(all(v==v and 0<=v<=1 for v in (x,y,w,h)) and w>0 and h>0 and x+w<=1.0001 and y+h<=1.0001 and 1<=page<=len(pages) and -1<=si<3 and f["type"] in TYPES,"Position ou attribution invalide")
        fid=clean(f.get("id"),64); check(bool(re.fullmatch("[a-f0-9]{32}",fid)),"Identifiant du champ invalide")
        out.append({"id":fid,"page":page,"x":x,"y":y,"w":w,"h":h,"type":f["type"],"signer":si,"required":bool(f.get("required")),"detected":bool(f.get("detected")),"ambiguous":bool(f.get("ambiguous")),"suggestion":bool(f.get("suggestion")),"label":clean(f.get("label"),150)})
    check(len(out)<=500 and len({f["id"] for f in out})==len(out),"Champs dupliqués ou trop nombreux.")
    return out
@app.post("/api/action")
async def action(r:Request):
    b=await r.json();op=b.get("op")
    with tx() as s:
        u=getuser(s,r);process_expiry(s);x=getdoc(s,b["id"],u) if b.get("id") and op not in ("admin_service","admin_user","template_delete","template_use") else None
        admin=u["role"]=="admin"; actor=u["name"]+" ["+u["id"][:8]+"]"
        if op=="new":x=draft(s,u,b.get("service"));event(s,x,actor,"Création brouillon")
        elif op=="draft":
            check(x and x["status"]=="Brouillon","Demande verrouillée",409)
            check(active_service(s,b["service"]) and can_service(u,b["service"]),"Service non autorisé",403)
            x.update(title=clean(b.get("title")),client=clean(b.get("client")),service=b["service"],mode=b["mode"],validity=b["validity"],message=clean(b.get("message"),10000))
            check(x["mode"] in ("Simultané","Séquentiel") and x["validity"] in ("15 jours","1 mois"),"Paramètres invalides")
            signers=b.get("signers",[]);check(1<=len(signers)<=3,"1 à 3 signataires")
            x["signers"]=[{"id":v["id"] if re.fullmatch("[a-f0-9]{32}",v.get("id","")) else uid(),"name":clean(v.get("name"),150),"email":clean(v.get("email"),200)} for v in signers]
            for d in x["docs"]:
                f=b.get("fields",{}).get(d["id"])
                if f is not None:d["fields"]=checked_fields(f,d["pages"],len(signers))
            check(len({f["id"] for d in x["docs"] for f in d["fields"]})==sum(len(d["fields"]) for d in x["docs"]),"Identifiants de champs dupliqués")
        elif op=="import":
            check(x["status"]=="Brouillon","Demande verrouillée")
            check(len(x["docs"])<12,"Maximum 12 PDF par dossier pilote.")
            raw=data_bytes(b["data"]);d=pdf_info(raw,b["name"]);x["docs"].append(d);event(s,x,actor,"Import PDF",d["name"]+" "+d["sha"])
        elif op=="example":
            check(x["status"]=="Brouillon","Demande verrouillée")
            pdf=fitz.open();p=pdf.new_page();p.insert_text((55,70),"PROPOSITION DE SERVICES — DOCUMENT FICTIF",fontsize=16);p.insert_text((55,105),"Exercice de formation EISL Signature",fontsize=12);p.insert_text((55,155),"Mandat : diagnostic et accompagnement technologique",fontsize=11);p.insert_text((55,195),"Ce document sert uniquement à tester le parcours de signature.",fontsize=11);p.draw_line((55,260),(540,260));p.insert_text((55,350),"Signature du client :",fontsize=12);p.insert_text((55,420),"Date :",fontsize=12)
            for name,typ,rect in [("signature_client1",fitz.PDF_WIDGET_TYPE_SIGNATURE,fitz.Rect(220,320,500,357)),("date_client1",fitz.PDF_WIDGET_TYPE_TEXT,fitz.Rect(220,400,390,430))]:
                w=fitz.Widget();w.field_name=name;w.field_type=typ;w.rect=rect;p.add_widget(w)
            d=pdf_info(pdf.tobytes(),"Exercice_proposition.pdf");x["docs"].append(d);x["title"]=x["title"] or "Proposition de services — exercice";x["client"]=x["client"] or "Entreprise fictive";x["signers"][0].update(name="Client démo",email="client@example.invalid");event(s,x,actor,"Ajout PDF de formation")
        elif op=="remove_pdf":
            check(x["status"]=="Brouillon","Demande verrouillée");x["docs"]=[d for d in x["docs"] if d["id"]!=b["doc"]]
        elif op=="validate":return {"issues":validate_draft(s,x)}
        elif op=="send":
            check(x["status"]=="Brouillon","Demande déjà envoyée",409);issues=validate_draft(s,x);check(not issues,"\n".join(issues))
            x["delivery_mode"]="graph" if GRAPH_ENABLED else "simulated";x["status"]="Envoyé";x["sent"]=now();x["expires"]=expiry(x["validity"]);create_links(s,x);event(s,x,actor,"Envoi verrouillé","Validité : "+x["validity"])
            for i,p in enumerate(x["signers"]):
                if eligible(x,i):queue_invite(s,x,i)
        elif op=="links":
            check(not GRAPH_ENABLED or x.get("delivery_mode")!="graph","Les liens sont envoyés aux signataires lorsque Graph est actif.",403);check(isactive(x),"Dossier non actif")
            return {"links":[{"name":p["name"],"url":link(p),"active":eligible(x,i),"complete":completed_person(x,i)} for i,p in enumerate(x["signers"])]}
        elif op=="close":
            check(isactive(x),"Dossier non actif");check(b["status"] in ("Annulé","Fermé sans signature"),"Statut invalide");x["status"]=b["status"];event(s,x,actor,x["status"],clean(b.get("reason"),1000))
            for p in x["signers"]:queue(s,x,"Annulation",p["email"],"Demande clôturée.",tag=x["id"]+"cancel"+p["id"])
        elif op=="external":
            check(isactive(x),"Dossier non actif");check(b.get("channel") and b.get("received"),"Canal et date obligatoires")
            raw=data_bytes(b["data"]);check(raw.startswith(b"%PDF-"),"PDF requis");pdf=fitz.open(stream=raw,filetype="pdf");check(not pdf.needs_pass and len(pdf)>0,"PDF non lisible")
            x["status"]="Signé hors plateforme";x["completed"]=now();x["final_files"]=[{"id":uid(),"file":storefile(raw),"name":clean(Path(b["name"]).name,120),"sha":digest(raw),"external":True}]
            event(s,x,actor,"Signature hors plateforme",clean(b["channel"])+" | "+clean(b["received"])+" | "+clean(b.get("comment"))+" ; identité non vérifiée par l’application")
            raw=audit_pdf(x);x["final_files"].append({"id":uid(),"name":"Rapport_preuve.pdf","file":storefile(raw),"sha":digest(raw),"audit":True});archive(s,x)
            for p in x["signers"]:queue(s,x,"Signature hors plateforme",p["email"],"Dossier clôturé : document reçu hors plateforme.",tag=x["id"]+"external"+p["id"])
        elif op=="duplicate":
            check(x["status"] in FINAL,"Seuls les dossiers clos peuvent être repris.")
            old=x;x=draft(s,u,old["service"]);x.update(title=old["title"],client=old["client"],docs=copy.deepcopy(old["docs"]),signers=[{"id":uid(),"name":p["name"],"email":p["email"]} for p in old["signers"]],mode=old["mode"],validity=old["validity"],message=old["message"],parent=old["id"]);event(s,x,actor,"Nouvelle demande liée",old["id"])
        elif op=="reply":
            check(isactive(x),"Dossier fermé");msg=clean(b.get("message"),4000);check(msg,"Message requis")
            p=next((q for q in x["signers"] if q["id"]==b.get("signer")),None);check(p,"Destinataire inconnu")
            x["messages"].append({"date":now(),"from":actor,"signer":p["id"],"text":msg,"type":"Réponse"});event(s,x,actor,"Réponse client",msg)
            x["status"]="Partiellement signé" if x["values"] else "Envoyé";queue(s,x,"Réponse",p["email"],msg,person=p)
        elif op=="template_save":
            check(x["status"]=="Brouillon" and x["docs"],"Préparez un PDF");scope=b.get("scope","Personnel");check(scope in ("Personnel","Équipe","Officiel") and (scope!="Officiel" or admin),"Modèle officiel réservé aux administrateurs")
            name=clean(b["name"]);check(name,"Nom requis");s["templates"].append({"id":uid(),"name":name,"scope":scope,"owner":u["id"],"service":x["service"],"docs":copy.deepcopy(x["docs"]),"signers":len(x["signers"]),"created":now()});event(s,x,actor,"Modèle créé",name)
        elif op=="template_use":
            t=next((t for t in s["templates"] if t["id"]==b["id"]),None);check(t and can_service(u,t["service"]) and (t["scope"]!="Personnel" or t["owner"]==u["id"] or admin),"Modèle inaccessible",403);x=draft(s,u,t["service"]);x["docs"]=copy.deepcopy(t["docs"]);x["signers"]=[{"id":uid(),"name":"","email":""} for i in range(t["signers"])];x["title"]=t["name"];event(s,x,actor,"Modèle utilisé",t["name"])
        elif op=="template_delete":
            t=next((t for t in s["templates"] if t["id"]==b["id"]),None);check(t and (admin or t["owner"]==u["id"] and t["scope"]!="Officiel"),"Accès refusé",403);s["templates"].remove(t)
        elif op=="profile":
            for k in ("name","title","phone"):u[k]=clean(b.get(k),150)
            if DEMO:u["email"]=clean(b.get("email"),200)
        elif op=="verify_hash":
            items=[{"name":f["name"],"sha":f["sha"],"valid":digest(getfile(f["file"]))==f["sha"]} for f in x["final_files"]+x.get("partial_files",[])]
            return {"files":items,"journal":logok(x["history"])}
        else:
            check(admin,"Administration requise",403)
            if op=="admin_service":
                v=next((v for v in s["services"] if v["id"]==b.get("id")),None)
                if not v:v=blank_service(clean(b["name"]));s["services"].append(v)
                before=v["name"]
                for k in ("name","contact","sender","drive","folder"):v[k]=clean(b.get(k),500)
                for k in ("color","accent"):
                    check(re.fullmatch("#[a-fA-F0-9]{6}",b[k]),"Couleur invalide");v[k]=b[k]
                if b.get("logo"):
                    v["logo"]="data:image/png;base64,"+base64.b64encode(signed_image(b["logo"])).decode()
                elif b.get("clear_logo"):v["logo"]=""
                v["active"]=bool(b.get("active",True));check(v["name"],"Nom requis");event(s,None,actor,"Service modifié",before+" → "+v["name"])
            elif op=="admin_mail":
                v=svc(s,b["service"]);check(b["event"] in EVENTS and v in s["services"],"Service ou événement invalide")
                v["mail"][b["event"]]={"subject":clean(b["subject"],500),"body":clean(b["body"],10000),"enabled":bool(b.get("enabled",True))};event(s,None,actor,"Courriel modifié",v["name"]+" / "+b["event"])
            elif op=="admin_user":
                v=next((v for v in s["users"] if v["id"]==b.get("id")),None)
                if not v:v={"id":uid(),"oid":"","name":"","email":"","role":"employee","services":[],"active":True,"title":"","phone":""};s["users"].append(v)
                check(b["role"] in ("admin","employee"),"Rôle invalide");check(v["id"]!=u["id"] or b["active"] and b["role"]=="admin","Vous ne pouvez pas retirer vos propres droits.")
                if not DEMO:check(re.fullmatch(r"[0-9a-fA-F-]{36}",b.get("oid","")) and not any(z is not v and z["oid"]==b["oid"] for z in s["users"]),"Identifiant Entra unique requis.")
                for k in ("name","email","title","phone","oid"):v[k]=clean(b.get(k),200)
                check(v["name"] and validemail(v["email"]),"Nom et courriel valides requis")
                v.update(role=b["role"],services=[q["id"] for q in s["services"] if q["id"] in b["services"]],active=bool(b["active"]));event(s,None,actor,"Utilisateur modifié",v["name"])
            elif op=="transfer":
                ids=b.get("ids",[]);dest=next((v for v in s["users"] if v["id"]==b.get("owner") and v["active"]),None);check(dest and ids,"Sélection et responsable requis")
                dossiers=[getdoc(s,i) for i in ids];check(all(can_service(dest,x["service"]) for x in dossiers),"Le destinataire doit avoir accès à tous les services concernés.")
                for y in dossiers:
                    old=owner(s,y)["name"];y["owner"]=dest["id"];event(s,y,actor,"Transfert de responsabilité",old+" → "+dest["name"]+" | "+clean(b.get("reason")))
                    if y["final_files"]:archive(s,y)
            elif op=="settings":
                check(b["sender_mode"] in ("individuelle","partagée","hybride"),"Mode invalide")
                s["settings"].update(sender_mode=b["sender_mode"],fallback_sender=clean(b.get("fallback_sender"),200),reminders=bool(b.get("reminders")),reminder_days=max(1,min(14,int(b.get("reminder_days",3)))),retention=clean(b.get("retention"),1000));event(s,None,actor,"Paramètres modifiés")
            elif op=="guide":
                s["settings"]["guide"][clean(b["key"],80)]=clean(b["text"],3000);event(s,None,actor,"Aide modifiée",b["key"])
            elif op=="retry":
                j=next((j for j in s["jobs"] if j["id"]==b["job"]),None);check(j and j["status"] in ("Échec","À vérifier"),"Tâche non relançable");j["status"]="En attente";event(s,None,actor,"Relance après vérification",j["id"])
            else:err("Action inconnue",404)
        return {"id":x["id"] if x else None,"state":summary(s,u)}
def get_pdf(x,id): 
    d=next((z for z in x["docs"] if z["id"]==id),None);check(d,"PDF introuvable",404);return d
def attachment(raw,name,media="application/pdf"):
    return Response(raw,media_type=media,headers={"Content-Disposition":"attachment; filename*=UTF-8''"+quote(name,safe="")})
@app.get("/api/pdf/{id}/{doc}/{page}")
def employee_page(r:Request,id:str,doc:str,page:int):
    with tx() as s:x=getdoc(s,id,getuser(s,r));return Response(render_page(get_pdf(x,doc),page),media_type="image/png")
@app.get("/api/file/{id}/{fileid}")
def employee_file(r:Request,id:str,fileid:str):
    with tx() as s:
        x=getdoc(s,id,getuser(s,r));f=next((f for f in x["docs"]+x["final_files"]+x.get("partial_files",[]) if f["id"]==fileid),None);check(f,"Fichier inconnu",404);raw=getfile(f["file"]);check(digest(raw)==f["sha"],"Empreinte invalide",409);return attachment(raw,f["name"])
@app.get("/api/report/{id}")
def report(r:Request,id:str):
    with tx() as s:x=getdoc(s,id,getuser(s,r));return attachment(audit_pdf(x),"Journal_"+id[:8]+".pdf")
@app.get("/api/export")
def export(r:Request,service:str="",start:str="",end:str="",employee:str="",fmt:str="xlsx"):
    with tx() as s:
        u=getuser(s,r);rows=summary(s,u)["stats"];rows=[x for x in rows if (not service or x["service"]==service) and (not employee or x["owner"]==employee) and (not start or (x["sent"] or x["created"])[:10]>=start) and (not end or (x["sent"] or x["created"])[:10]<=end)]
        data=[["Dossier (ID)","Service","Employé","Statut","Créé","Envoyé","Terminé","PDF","Actes de signature","Rappels"]]+[[x["id"],svc(s,x["service"])["name"],next((p["name"] for p in s["users"] if p["id"]==x["owner"]),""),x["status"],x["created"][:10],(x["sent"] or "")[:10],(x["completed"] or "")[:10],x["docs"],x["signatures"],x["reminders"]] for x in rows]
        if fmt=="pdf":
            p=fitz.open();pg=p.new_page();y=50
            def line(t):
                nonlocal pg,y
                if y>780:pg=p.new_page();y=50
                pg.insert_text((40,y),t[:120],fontsize=10);y+=16
            line("EISL - Tableau de bord des signatures");line("Période : "+(start or "Toutes dates")+" — "+(end or "Aujourd’hui"));line("Envois : "+str(sum(bool(x["sent"]) for x in rows))+" | Signatures : "+str(sum(x["signatures"] for x in rows))+" | Terminés : "+str(sum(x["status"]=="Terminé" for x in rows)))
            for row in data[1:]:line(" | ".join(map(str,[row[1],row[2],row[3],row[5],row[8]])))
            return attachment(p.tobytes(),"EISL_Tableau_de_bord.pdf")
        wb=openpyxl.Workbook();ws=wb.active;ws.title="Activité"; 
        for row in data:ws.append([("'"+v if isinstance(v,str) and v.startswith(("=","+","-","@")) else v) for v in row])
        ws.freeze_panes="A2";ws.auto_filter.ref=ws.dimensions
        for c in ws[1]:c.font=openpyxl.styles.Font(bold=True,color="FFFFFF");c.fill=openpyxl.styles.PatternFill("solid",fgColor="245A71")
        for col,width in zip("ABCDEFGHIJ",[36,24,28,28,14,14,14,10,22,12]):ws.column_dimensions[col].width=width
        out=io.BytesIO();wb.save(out);return attachment(out.getvalue(),"EISL_Tableau_de_bord.xlsx","application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
@app.get("/api/client/{token}")
def client_state(token:str):
    with tx() as s:
        x,i,p=client_access(s,token)
        srv=svc(s,x["service"]);docs=[]
        if not p.get("opened"):p["opened"]=now();event(s,x,p["name"],"Consultation du lien")
        for d in assigned_docs(x,i):
            docs.append({"id":d["id"],"name":d["name"],"pages":d["pages"],"fields":[f for f in d["fields"] if f["signer"]==i],"confirmed":d["id"] in p["confirmed"],"values":p["draft"].get(d["id"],{}) if d["id"] not in p["confirmed"] else {f["id"]:x["values"].get(f["id"]) for f in d["fields"] if f["signer"]==i}})
        return {"mail_mode":x.get("delivery_mode","simulated"),"title":x["title"],"name":p["name"],"expires":x["expires"],"service":{k:srv[k] for k in ("name","logo","color","accent","contact")},"docs":docs,"messages":[m for m in x["messages"] if m["signer"]==p["id"]],"completed":completed_person(x,i)}
@app.get("/api/client/{token}/page/{doc}/{page}")
def client_page(token:str,doc:str,page:int):
    with tx() as s:
        x,i,p=client_access(s,token);d=get_pdf(x,doc);check(d in assigned_docs(x,i),"Document non attribué",403);return Response(render_page(d,page),media_type="image/png")
@app.get("/api/client/{token}/download/{doc}")
def client_download(token:str,doc:str):
    with tx() as s:
        x,i,p=client_access(s,token);d=get_pdf(x,doc);check(d in assigned_docs(x,i),"Document non attribué",403);event(s,x,p["name"],"Téléchargement avant signature",d["name"]);return attachment(final_pdf(d,{},"DOCUMENT NON SIGNÉ"),"Non_signe_"+d["name"])
@app.post("/api/client/{token}/action")
async def client_action(token:str,r:Request):
    b=await r.json()
    with tx() as s:
        x,i,p=client_access(s,token);op=b.get("op")
        if op in ("save","confirm"):
            d=get_pdf(x,b["doc"]);check(d in assigned_docs(x,i) and d["id"] not in p["confirmed"],"Document verrouillé",409)
            vals=validate_values(d,i,b.get("values",{}),op=="confirm")
            if op=="save":p["draft"][d["id"]]=vals
            else:
                check(b.get("consent") is True,"Consentement explicite requis.");p["confirmed"][d["id"]]=now();p["draft"].pop(d["id"],None);x["values"].update(vals)
                event(s,x,p["name"],"Consentement et signature confirmés",d["name"]+" | courriel déclaré : "+p["email"]+" | "+d["sha"]+" | consentement v1")
                collect_confirmed_docs(s,x)
                if all(completed_person(x,j) for j in range(len(x["signers"]))):finalise(s,x)
                else:
                    x["status"]="Partiellement signé"
                    if x["mode"]=="Séquentiel" and completed_person(x,i) and i+1<len(x["signers"]):queue_invite(s,x,i+1)
                return {"ok":True,"complete":x["status"]=="Terminé","person_complete":completed_person(x,i)}
        elif op=="question":
            msg=clean(b.get("message"),4000);check(msg,"Question requise");x["messages"].append({"date":now(),"from":p["name"],"signer":p["id"],"text":msg,"type":"Question"});x["status"]="En attente de réponse";event(s,x,p["name"],"Question",msg);queue(s,x,"Question",owner(s,x)["email"],msg)
        elif op=="refuse":
            check(not completed_person(x,i),"Vos signatures sont déjà confirmées.")
            x["status"]="Refusé";event(s,x,p["name"],"Refus",clean(b.get("message"),4000));queue(s,x,"Refus",owner(s,x)["email"],clean(b.get("message"),4000),tag=x["id"]+"refused")
            return {"ok":True,"closed":True}
        else:err("Action inconnue")
        return {"ok":True}
