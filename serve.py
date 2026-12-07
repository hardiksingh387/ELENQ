"""Waitress entry point for a single-host deployment behind a trusted TLS proxy."""
import os
from waitress import serve
from werkzeug.middleware.proxy_fix import ProxyFix
from app import app

if __name__ == "__main__":
    application = app
    if os.getenv("ELENQ_TRUST_PROXY", "0") == "1":
        # Enable only behind ONE reverse proxy that overwrites forwarded headers.
        application = ProxyFix(application,x_for=1,x_proto=1,x_host=1)
    serve(application,listen=os.getenv("ELENQ_LISTEN","127.0.0.1:8080"),
          threads=8,connection_limit=100,channel_timeout=130,
          max_request_body_size=6*1024*1024,ident="ELENQ")
