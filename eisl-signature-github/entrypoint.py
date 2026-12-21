"""Demarrage EISL Signature, avec le seul gateway Docker comme proxy de confiance."""
import os
import socket
import struct
from pathlib import Path

def gateway_from_routes(text):
    for line in text.splitlines()[1:]:
        parts=line.split()
        if len(parts)<4 or parts[1]!="00000000":continue
        try:
            if int(parts[3],16)&2 and int(parts[2],16):
                return socket.inet_ntoa(struct.pack("<I",int(parts[2],16)))
        except (ValueError,struct.error,OSError):continue
    return None

def trusted_proxy_ips():
    configured=os.getenv("FORWARDED_ALLOW_IPS","").strip()
    if configured:return configured
    trusted=["127.0.0.1","::1"]
    try:gateway=gateway_from_routes(Path("/proc/net/route").read_text())
    except OSError:gateway=None
    if gateway and gateway not in trusted:trusted.append(gateway)
    return ",".join(trusted)

def main():
    import uvicorn
    uvicorn.run("app:app",host="0.0.0.0",port=8765,workers=1,access_log=False,
                proxy_headers=True,forwarded_allow_ips=trusted_proxy_ips())
if __name__=="__main__":main()
