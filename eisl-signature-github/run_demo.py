"""Essai local uniquement, sur 127.0.0.1."""
import os
os.environ["AUTH_MODE"]="pilot"
os.environ["GRAPH_ENABLED"]="0"
os.environ["PUBLIC_URL"]="http://127.0.0.1:8765"
if __name__=="__main__":
    import uvicorn
    uvicorn.run("app:app",host="127.0.0.1",port=8765,access_log=False)
