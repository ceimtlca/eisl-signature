"""Maintenance hors HTTP, reservee a l'operateur Docker."""
import argparse
import uuid
import app

def bind_admin(oid,user_id="admin-demo"):
    if app.AUTH_MODE!="entra":raise ValueError("Configurer AUTH_MODE=entra avant cette association.")
    oid=str(uuid.UUID(oid))
    with app.tx() as state:
        user=next((u for u in state["users"] if u["id"]==user_id),None)
        if user is None:
            user=next((u for u in state["users"] if u.get("oid")==oid and u["role"]=="admin"),None)
        if user is None or user["role"]!="admin":raise ValueError("Administrateur a associer introuvable ; preciser --user-id.")
        if user.get("oid") not in ("",oid):raise ValueError("Ce compte est deja lie a une autre identite Entra.")
        if any(u is not user and u.get("oid")==oid for u in state["users"]):raise ValueError("Cet OID appartient deja a un autre compte.")
        user["oid"]=oid;user["active"]=True
        # Les comptes crees dans un pilote public ne valent pas autorisation Entra.
        for other in state["users"]:
            if other is not user:other["active"]=False
        state["sessions"]={};state["flows"]={}
        app.event(state,None,"Maintenance Docker","Association Entra",user["id"]+" ; autres comptes desactives et sessions revoquees")
        return user["id"]

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="command",required=True)
    bind=sub.add_parser("bind-admin",help="Associer le compte pilote a Entra, sans perdre ses dossiers")
    bind.add_argument("--oid",required=True);bind.add_argument("--user-id",default="admin-demo")
    args=parser.parse_args()
    try:identity=bind_admin(args.oid,args.user_id)
    except (ValueError,KeyError) as exc:parser.exit(2,str(exc)+"\n")
    print("Association terminee pour "+identity+". Autres comptes desactives ; sessions revoquees.")
if __name__=="__main__":main()
