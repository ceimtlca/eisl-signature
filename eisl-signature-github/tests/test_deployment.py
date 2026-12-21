"""Contrat de mise a jour de l'application existante et proxy Docker automatique."""
from pathlib import Path
import sys,os,unittest.mock
import yaml
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import entrypoint
c=yaml.safe_load((ROOT/"docker-compose.yml").read_text(encoding="utf-8"))
assert c["name"]=="eisl-signature-demo"
assert set(c["services"])=={"eisl-signature-web"}
s=c["services"]["eisl-signature-web"]
assert s["image"]=="eisl-signature:local"
assert "ports" not in s and s.get("network_mode")!="host"
assert s["volumes"]==["data:/data"] and s["read_only"] and s["healthcheck"]
assert c["networks"]["proxy"]["name"]=="eisl-signature-demo_proxy"
assert s["labels"]["traefik.docker.network"]=="eisl-signature-demo_proxy"
assert s["labels"]["traefik.http.routers.eisl-signature-demo.rule"]=='Host(`${EISL_DOMAIN:-signature-test.apps-ceimtl.cloud}`)'
assert s["labels"]["traefik.http.services.eisl-signature-demo.loadbalancer.server.port"]=="8765"
assert c["volumes"]["data"]["name"]=='${EISL_DATA_VOLUME:-eisl-signature_data}'
assert "docker.sock" not in (ROOT/"docker-compose.yml").read_text()
# Si les deux copies locales sont disponibles, comparer les identites de Compose.
baseline=ROOT.parents[1]/"V1/eisl-signature-github/docker-compose.yml"
if baseline.is_file():
    previous=yaml.safe_load(baseline.read_text(encoding="utf-8"))
    assert previous["name"]==c["name"] and set(previous["services"])==set(c["services"])
    old_labels=previous["services"]["eisl-signature-web"]["labels"]
    assert old_labels["traefik.docker.network"]==s["labels"]["traefik.docker.network"]
    assert old_labels["traefik.http.routers.eisl-signature-demo.rule"]==s["labels"]["traefik.http.routers.eisl-signature-demo.rule"]
header="Iface Destination Gateway Flags RefCnt Use Metric Mask MTU Window IRTT\n"
routes=header+"eth0 00000000 010012AC 0003 0 0 0 00000000 0 0 0\n"
assert entrypoint.gateway_from_routes(routes)=="172.18.0.1"
assert entrypoint.gateway_from_routes(header+"eth0 00000000 ZZZZ 0003\n") is None
assert entrypoint.gateway_from_routes(header+"eth0 000012AC 00000000 0001\n") is None
with unittest.mock.patch.dict(os.environ,{"FORWARDED_ALLOW_IPS":""},clear=True):
    with unittest.mock.patch.object(entrypoint.Path,"read_text",return_value=routes):
        assert entrypoint.trusted_proxy_ips()=="127.0.0.1,::1,172.18.0.1"
    with unittest.mock.patch.object(entrypoint.Path,"read_text",side_effect=OSError):
        assert entrypoint.trusted_proxy_ips()=="127.0.0.1,::1"
with unittest.mock.patch.dict(os.environ,{"FORWARDED_ALLOW_IPS":"127.0.0.1,192.0.2.1"}):
    assert entrypoint.trusted_proxy_ips()=="127.0.0.1,192.0.2.1"
print("Identites Docker conservees, unique service, volume persistant, routage stable et proxy automatique : OK")