"""ELENQ HTTP boundary: typed requests, database ownership, quotas and safe errors."""
import hmac
import json
import logging
import os
import re
import secrets
import sqlite3
import time
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, g, jsonify, render_template, request
from werkzeug.exceptions import HTTPException
from werkzeug.security import check_password_hash, generate_password_hash
from ai_models import ask_model
from conversation import sanitize_history, failed_response_retry
from history_compression import validate_extractive_summary
from council import start_council, continue_council
from agreement_engine import LOCAL_ANALYSIS_MESSAGES
from credentials import CredentialVault, PROVIDERS
from entitlements import LocalEntitlements
from gatekeeper import classify_query, ROUTES
from provider_manager import provider_status
from model_registry import cached_model_health
from request_controller import create_request_context
from review_engine import run_review
from runtime_context import provider_context
from storage import Store, StoreError, QuotaExceeded, digest
from product_routes import register_product_routes, seo_context
from search_settings import web_search_enabled

COOKIE = "elenq_session"
ROOT = Path(__file__).resolve().parent


def create_app(test_config=None):
    app = Flask(__name__)
    production = os.getenv("ELENQ_ENV", "development") == "production"
    app.config.update(MAX_CONTENT_LENGTH=262144, PRODUCTION=production,
        DATABASE=os.getenv("ELENQ_DATABASE_PATH",str(ROOT / "instance" / "elenq.sqlite3")),
        REQUIRE_LOGIN=os.getenv("ELENQ_REQUIRE_LOGIN", "true" if production else "false").strip().lower() in ("1", "true", "yes", "on"),
        CREDENTIAL_KEY=os.getenv("ELENQ_CREDENTIAL_KEY", ""),
        ALLOW_SHARED_PROVIDERS=os.getenv("ELENQ_ALLOW_SHARED_PROVIDERS", "false" if production else "true").lower() in ("1","true","yes","on"),
        ALLOWED_HOSTS=os.getenv("ELENQ_ALLOWED_HOSTS","localhost,127.0.0.1,[::1]").split(","))
    if test_config:
        app.config.update(test_config)
    if app.config["PRODUCTION"] and not app.config["CREDENTIAL_KEY"]:
        raise RuntimeError("Production requires ELENQ_CREDENTIAL_KEY for encrypted provider connections.")
    store = Store(app.config["DATABASE"])
    if not app.config["CREDENTIAL_KEY"] and not app.config["PRODUCTION"]:
        # Local development works without asking for another secret; never modify .env.
        # Production must supply an independently managed encryption key.
        from cryptography.fernet import Fernet
        key_path = Path(app.config["DATABASE"]).resolve().parent / "credential.key"
        try:
            descriptor = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            pass
        else:
            with os.fdopen(descriptor,"wb") as key_file:
                key_file.write(Fernet.generate_key())
        app.config["CREDENTIAL_KEY"] = key_path.read_text(encoding="ascii").strip()
    vault = CredentialVault(app.config["CREDENTIAL_KEY"])
    plans = LocalEntitlements()
    app.extensions.update(elenq_store=store,elenq_vault=vault,elenq_entitlements=plans)
    logging.basicConfig(level=logging.INFO,format="%(message)s")

    def error(message, status=400):
        return jsonify(success=False,message=message,request_id=getattr(g,"trace_id",None)),status

    def body():
        if not request.is_json:
            raise StoreError("Content-Type must be application/json.")
        value = request.get_json(silent=True)
        if not isinstance(value,dict):
            raise StoreError("Request body must be a JSON object.")
        try:
            json.dumps(value,allow_nan=False)
        except (ValueError,TypeError,RecursionError):
            raise StoreError("Request body contains invalid JSON values.") from None
        return value

    def account_required():
        if g.user["plan"] == "guest":
            raise StoreError("Sign in to manage account connections and API tokens.")

    def context_for(request_id=None):
        entitlement = plans.for_user(g.user)
        user_id = g.user["id"]
        keys = vault.decrypt_all(store.encrypted_connections(user_id))
        callback = (lambda *args,**kwargs: store.count_call(request_id,user_id,entitlement.calls_per_day)) if request_id else None
        return provider_context(credentials=keys,scope=user_id,before_call=callback,allow_shared=entitlement.shared_providers and app.config["ALLOW_SHARED_PROVIDERS"])

    @app.before_request
    def boundary():
        g.started = time.monotonic()
        g.csp_nonce = secrets.token_urlsafe(18)
        if request.path in ('/api/v1/media/analyze','/api/v1/media/generate'):
            request.max_content_length = 6*1024*1024
        g.trace_id = secrets.token_hex(8)
        g.session_token = request.cookies.get(COOKIE,"")
        g.new_cookie = None
        # Host allowlist protects this local server against DNS rebinding.
        host = request.host.split(":",1)[0].lower() if not request.host.startswith("[") else request.host.split("]",1)[0]+"]"
        if host not in [x.strip().lower() for x in app.config["ALLOWED_HOSTS"]]:
            return error("Host is not allowed.",400)
        if request.path in ("/health", "/robots.txt", "/sitemap.xml") or request.path.startswith("/static/"):
            return None
        auth = request.headers.get("Authorization","")
        g.bearer = auth.startswith("Bearer ")
        if auth and not g.bearer:
            return error("Unsupported authorization method.",401)
        g.user = store.api_user(auth[7:]) if g.bearer else store.session(g.session_token)
        if g.bearer and not g.user:
            return error("API token is invalid or expired.",401)
        if not g.user:
            if request.method != "GET" or request.path not in ("/","/api/session","/api/v1/session"):
                return error("Session expired. Reload ELENQ or sign in again.",401)
            store.rate_limit("session:"+digest(request.remote_addr or "unknown"),60,3600)
            g.new_cookie,g.user = store.new_session()
            g.session_token = g.new_cookie
        if request.method in ("POST","PUT","PATCH","DELETE") and not g.bearer:
            csrf = request.headers.get("X-ELENQ-CSRF","")
            if not hmac.compare_digest(csrf,g.user.get("csrf","")):
                return error("CSRF token is missing or invalid. Reload ELENQ.",403)
            origin = request.headers.get("Origin")
            if origin:
                parsed = urlsplit(origin)
                scheme_ok = (parsed.scheme == request.scheme) or (app.config["PRODUCTION"] and parsed.scheme == "https")
                if not scheme_ok or parsed.netloc.lower() != request.host.lower():
                    return error("Cross-origin writes are not allowed.",403)
            if request.headers.get("Sec-Fetch-Site") == "cross-site":
                return error("Cross-site writes are not allowed.",403)

    @app.after_request
    def headers(response):
        if getattr(g,"new_cookie",None):
            response.set_cookie(COOKIE,g.new_cookie,max_age=7*86400,httponly=True,
                secure=app.config["PRODUCTION"],samesite="Lax",path="/")
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; base-uri 'none'; object-src 'none'; frame-ancestors 'none'; "
            f"form-action 'self'; script-src 'self' 'nonce-{getattr(g,'csp_nonce','')}' 'wasm-unsafe-eval' https://cdn.jsdelivr.net https://esm.run; "
            "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; "
            "frame-src 'self'; worker-src 'self' blob:; connect-src 'self' https://cdn.jsdelivr.net https://esm.run "
            "https://huggingface.co https://*.huggingface.co https://*.hf.co https://raw.githubusercontent.com;")
        if app.config["PRODUCTION"]:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        if not request.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-store"
        if request.path != "/" or not seo_context()["indexable"] or getattr(g,"user",{}).get("plan") != "guest":
            response.headers["X-Robots-Tag"] = "noindex, nofollow"
        response.headers["X-Request-ID"] = getattr(g,"trace_id","")
        if not request.path.startswith("/static/"):
            app.logger.info(json.dumps({"event":"http","method":request.method,"path":request.url_rule.rule if request.url_rule else "unmatched",
                "status":response.status_code,"request_id":getattr(g,"trace_id",None),
                "elapsed_ms":round((time.monotonic()-g.started)*1000)}))
        return response

    @app.errorhandler(Exception)
    def safe_error(exc):
        if isinstance(exc,QuotaExceeded):
            message,status = str(exc),429
        elif isinstance(exc,StoreError):
            message,status = str(exc),400
        elif isinstance(exc,HTTPException):
            message,status = ("Request body too large." if exc.code == 413 else "Invalid HTTP request."),exc.code
        else:
            message,status = "ELENQ could not complete this request. See the request ID in server diagnostics.",500
            app.logger.error(json.dumps({"event":"request_failed","type":type(exc).__name__,"request_id":getattr(g,"trace_id",None)}))
        saved = None
        request_id = getattr(g,"active_request",None)
        if request_id and getattr(g,"user",None):
            try:
                state = getattr(g,"active_state",None)
                failure = final_payload({"success":False,"answer":message},state) if state else None
                saved = store.fail(request_id,g.user["id"],failure)
            except Exception as persistence_error:
                # A database failure must not expose the original exception or recurse.
                app.logger.error(json.dumps({"event":"failure_persistence_failed","type":type(persistence_error).__name__,"request_id":getattr(g,"trace_id",None)}))
        response = jsonify(**dict(saved or {"request_id":getattr(g,"trace_id",None)},success=False,message=message,trace_id=getattr(g,"trace_id",None)))
        if status == 429:
            response.headers["Retry-After"] = "60"
        return response,status

    register_product_routes(app,store,plans,context_for,body,error)

    @app.get("/")
    def home():
        metadata=seo_context()
        metadata["indexable"]=metadata["indexable"] and g.user.get("plan")=="guest"
        return render_template("index.html",csrf_token=g.user.get("csrf",""),seo=metadata,csp_nonce=g.csp_nonce)

    @app.get("/health")
    def health():
        with store.db() as db:
            db.execute("SELECT 1")
        return jsonify(status="ok",service="ELENQ",api_version=1)

    @app.get("/api/session")
    @app.get("/api/v1/session")
    def session_info():
        entitlement = plans.for_user(g.user)
        return jsonify(success=True,csrf_token=g.user.get("csrf"),user={"id":g.user["id"],"email":g.user["email"],"plan":g.user["plan"]},
            usage=store.usage(g.user["id"]),limits={"requests_per_day":entitlement.requests_per_day,"calls_per_day":entitlement.calls_per_day},
            byok_available=vault.available,require_login=app.config["REQUIRE_LOGIN"],oauth_available=False)

    def login_fields(data):
        email,password = data.get("email"),data.get("password")
        if not isinstance(email,str) or len(email)>254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",email):
            raise StoreError("Enter a valid email address.")
        if not isinstance(password,str) or not 12<=len(password)<=128:
            raise StoreError("Password must contain 12 to 128 characters.")
        return email.strip().lower(),password

    @app.post("/api/auth/register")
    def register():
        store.rate_limit("register:"+digest(request.remote_addr or "unknown"),5,3600)
        email,password = login_fields(body())
        try:
            user_id = store.register(g.user,email,generate_password_hash(password))
        except sqlite3.IntegrityError:
            return error("That account cannot be registered. Try signing in.",409)
        store.revoke_session(g.session_token)
        g.new_cookie,g.user = store.new_session(user_id)
        return session_info()

    @app.post("/api/auth/login")
    def login():
        store.rate_limit("login:"+digest(request.remote_addr or "unknown"),10,300)
        email,password = login_fields(body())
        user = store.find_user(email)
        # Fixed dummy hash work avoids a fast nonexistent-account path.
        valid = check_password_hash(user["password_hash"] if user else app.config["DUMMY_PASSWORD_HASH"],password)
        if not user or not valid:
            return error("Email or password is incorrect.",401)
        store.revoke_session(g.session_token)
        g.new_cookie,g.user = store.new_session(user["id"])
        return session_info()

    @app.post("/api/auth/logout")
    def logout():
        store.revoke_session(g.session_token)
        g.new_cookie,g.user = store.new_session()
        return session_info()

    @app.get("/api/chats")
    def list_chats():
        return jsonify(success=True,chats=store.chats(g.user["id"]))

    @app.get("/api/chats/<chat_id>")
    def get_chat(chat_id):
        return jsonify(success=True,chat_id=chat_id,messages=store.history(g.user["id"],chat_id))

    @app.delete("/api/chats/<chat_id>")
    def delete_chat(chat_id):
        store.delete_chat(g.user["id"],chat_id)
        return jsonify(success=True)

    @app.post("/api/chats/import")
    def import_chat():
        store.rate_limit("import:"+g.user["id"],5,60)
        history = body().get("history")
        if not isinstance(history,list) or len(history)>12:
            raise StoreError("Import accepts at most 12 local messages.")
        return jsonify(success=True,chat_id=store.import_history(g.user["id"],sanitize_history(history)))

    @app.get("/api/settings/providers")
    def get_providers():
        account_required()
        with context_for():
            status = provider_status()
        return jsonify(success=True,connections=store.connections(g.user["id"]),providers=status,byok_available=vault.available,oauth_available=False)

    @app.put("/api/settings/providers/<provider>")
    def put_provider(provider):
        account_required()
        if provider not in PROVIDERS:
            raise StoreError("Unknown provider.")
        value = body().get("api_key")
        if not isinstance(value,str) or not 8<=len(value)<=512 or any(c.isspace() for c in value):
            raise StoreError("Provider key must be a single value of 8 to 512 characters.")
        try:
            encrypted = vault.encrypt(value)
        except ValueError as exc:
            raise StoreError(str(exc)) from None
        store.put_connection(g.user["id"],provider,encrypted)
        return jsonify(success=True,message="Connection saved encrypted. It is checked on the next model request.")

    @app.delete("/api/settings/providers/<provider>")
    def delete_provider(provider):
        account_required()
        if provider not in PROVIDERS:
            raise StoreError("Unknown provider.")
        store.remove_connection(g.user["id"],provider)
        return jsonify(success=True)

    @app.post("/api/settings/providers/<provider>/oauth")
    def provider_oauth(provider):
        account_required()
        return error("OAuth adapter is not configured. Use an encrypted API-key connection.",501)

    @app.route("/api/settings/tokens",methods=["GET","POST"])
    def tokens():
        account_required()
        if request.method == "GET":
            return jsonify(success=True,tokens=store.api_tokens(g.user["id"]))
        label = body().get("label","Client")
        if not isinstance(label,str) or not 1<=len(label)<=60:
            raise StoreError("Token label must be 1 to 60 characters.")
        return jsonify(success=True,**store.create_api_token(g.user["id"],label))

    @app.delete("/api/settings/tokens/<token_id>")
    def delete_token(token_id):
        account_required()
        store.revoke_api_token(g.user["id"],token_id)
        return jsonify(success=True)

    @app.get("/api/diagnostics")
    def diagnostics():
        with context_for():
            status = provider_status()
            models = cached_model_health()
        return jsonify(success=True,database="ok",providers=status,models=models,usage=store.usage(g.user["id"]),web_search_enabled=web_search_enabled())

    def final_payload(result,state,trail=None):
        required = state.get("evidence_required",False)
        report = result.get("evidence_report")
        checked = required and isinstance(report,dict) and report.get("success") is True and report.get("status") == "Checked"
        status = "Checked" if checked else "Unavailable" if required else "Not required"
        confidence = report.get("confidence") if checked else None
        if not required:
            report = None
        if required and not report:
            report = {"success":False,"status":"Unavailable","confidence":None,"error":"External evidence could not run for this request."}
        return {"success":True,"pending_council":False,"route":state["route"],
            "final_answer":result.get("answer") or "ELENQ could not produce a complete answer within the available budget.",
            "agreement_target":state["agreement_target"],"agreement":result.get("agreement"),
            "agreement_gap":result.get("agreement_gap"),"target_gap":result.get("target_gap"),
            "evidence_status":status,"evidence_confidence":confidence,"evidence_report":report,
            "evidence_required":required,
            "models_used":result.get("models_used",[]),"decision_trail":(trail or state.get("outer_trail",[]))+result.get("trail",[]),
            "council_analysis":result.get("council_analysis"),"gatekeeper":state.get("gatekeeper",{}),
            "time":round(time.time()-state["started_at"],2),"incomplete":bool(result.get("incomplete") or result.get("truncated") or result.get("completion_status")=="partial" or result.get("success") is False),
            "status":"unavailable" if result.get("success") is False else "degraded" if result.get("degraded") or result.get("truncated") or result.get("incomplete") or (required and not checked) else "complete"}

    def council_response(result,state,request_id,chat_id):
        if result.get("pending"):
            next_state = result["state"]
            for key in ("route","gatekeeper","outer_trail"):
                next_state[key] = state[key]
            token = store.save_state(request_id,g.user["id"],next_state)
            return jsonify(success=True,pending_council=True,stage="local_analysis",council_token=token,
                route=state["route"],agreement_target=state["agreement_target"],local_task=result["local_task"],
                decision_trail=state["outer_trail"]+next_state.get("trail",[]),chat_id=chat_id,request_id=request_id)
        return jsonify(store.finish(request_id,g.user["id"],final_payload(result,state)))

    @app.post("/ask")
    @app.post("/api/v1/ask")
    def ask():
        if app.config["REQUIRE_LOGIN"] and g.user["plan"] == "guest":
            return error("Sign in before using ELENQ.",401)
        data = body()
        question = data.get("question")
        if not isinstance(question,str) or not question.strip() or len(question)>12000:
            raise StoreError("Question must be a nonempty string of at most 12000 characters.")
        question = question.strip()
        route = data.get("route_override","Auto")
        target = data.get("agreement_target",85)
        if not isinstance(route,str) or route not in ROUTES or type(target) is not int or target not in (80,85,90,95):
            raise StoreError("Select a valid route and an agreement target of 80, 85, 90 or 95.")
        raw_history = data.get("history",[])
        if not isinstance(raw_history,list) or len(raw_history)>12 or any(not isinstance(x,dict) or not isinstance(x.get("content"),str) or x.get("role") not in ("user","assistant") or len(x["content"])>7000 for x in raw_history):
            raise StoreError("History must contain at most 12 user/assistant messages, each at most 7000 characters.")
        chat_id = data.get("chat_id")
        if chat_id is not None and (not isinstance(chat_id,str) or len(chat_id)>80):
            raise StoreError("Invalid chat identifier.")
        summary = data.get("history_summary")
        if summary is not None and (not isinstance(summary,str) or len(summary)>1800):
            raise StoreError("Invalid history summary.")
        stored_turns = store.history(g.user["id"],chat_id,12) if chat_id else []
        retry = failed_response_retry(question,stored_turns) if chat_id else None
        if retry:
            question = retry["question"]
            # Auto repeats the failed route; an explicit route selection still wins.
            if route == "Auto" and retry["route"] in ROUTES:
                route = retry["route"]
            if "agreement_target" not in data and retry["agreement_target"] in (80,85,90,95):
                target = retry["agreement_target"]
            stored_turns = retry["history"]
            summary = None  # It described the failed exchange, which was removed.
        history = sanitize_history(stored_turns if chat_id else raw_history)
        new_chat = not chat_id
        if new_chat:
            chat_id = store.create_chat(g.user["id"],question)
            if history:
                with store.db(True) as db:
                    for item in history:
                        db.execute("INSERT INTO messages(chat_id,role,content,created) VALUES(?,?,?,?)",(chat_id,item["role"],item["content"],time.time()))
        ctx = create_request_context(target)
        gate = classify_query(question,history,route)
        compressed = validate_extractive_summary(summary,history) if summary else None
        model_history = compressed or history
        state = {"route":gate["route"],"agreement_target":target,"started_at":ctx["started_at"],
                 "gatekeeper":{k:v for k,v in gate.items() if k != "neutrality_response"},
                 "evidence_required":gate["evidence_required"],
                 "outer_trail":["Query received",f"Gatekeeper selected {gate['route']}",gate["reason"]]}
        if retry:
            state["outer_trail"].append("Retrying the original request after an incomplete or failed response")
        if summary:
            state["outer_trail"].append("Validated local history excerpts used" if compressed else "Local history excerpts rejected; original history retained")
        entitlement = plans.for_user(g.user)
        # Extra reserves are a Council budget; Direct and Review keep their caps.
        max_calls = (ctx["policy"]["max_remote_calls"] if gate["route"] in ("Council", "Deep Verify")
                     else {80:10,85:14,90:20,95:24}[target])
        try:
            request_id = store.begin_request(g.user["id"],chat_id,question,ctx["deadline"],entitlement,max_calls)
        except StoreError:
            if new_chat:
                store.delete_chat(g.user["id"],chat_id)
            raise
        g.active_request = request_id
        g.active_state = state
        with context_for(request_id):
            if gate.get("neutrality_response"):
                result = {"answer":gate["neutrality_response"],"trail":["Political neutrality response; no model calls made."]}
            elif gate["route"] in ("Council","Deep Verify"):
                result = start_council(question,model_history,target,ctx["deadline"],gate["evidence_required"],gate["route"])
                return council_response(result,state,request_id,chat_id)
            elif gate["route"]=="Direct" and gate["evidence_required"]:
                from evidence_engine import verify_with_web
                report=verify_with_web(question,model_history,min(ctx["deadline"],time.time()+24),prefer_public=True)
                checked=report.get("success") and report.get("status")=="Checked"
                parts=[report.get("summary","")] if checked else []
                if checked:
                    parts.extend("- "+claim["claim"]+": "+claim.get("note",claim.get("status","")) for claim in report.get("claims",[]) if isinstance(claim,dict) and claim.get("claim"))
                result={"success":bool(checked),"answer":"\n\n".join(p for p in parts if p) if checked else "I couldn't verify this current fact. "+report.get("error","Web evidence is unavailable."),
                        "evidence_report":report,"evidence_status":report.get("status","Unavailable"),
                        "models_used":[{"role":"Web evidence answer","provider":report.get("provider"),"model":report.get("model")}] if checked and report.get("model") else [],
                        "trail":["Direct web lookup; no Council or agreement analyzer requested", "Public source retrieval confirmed" if checked else "Search unavailable; no current fact was invented"]}
            elif gate["route"] == "Review":
                result = run_review(question,model_history,ctx["deadline"])
                result.setdefault("trail",[]).append("Independent review completed" if result.get("review_completed") else "Review unavailable; complete draft retained when available")
            else:
                from local_runtime import answer_direct, configuration
                if all(configuration()):
                    result=answer_direct(question,model_history,min(ctx["deadline"]-12,time.time()+12))
                    state["outer_trail"].append("Server local model completed Direct" if result.get("success") else "Server local model unavailable or incomplete; using provider fallback")
                else:
                    result={"success":False}
                if not result.get("success"):
                    result = ask_model(question,model_history,ctx["deadline"])
                result["models_used"] = [{"role":"Direct response","model":result.get("actual_model"),"provider":result.get("provider")}] if result.get("success") else []
                result.setdefault("trail",[]).append("Direct response returned" if result.get("success") else "Direct provider chain unavailable")
            if result.get("continuation_count"):
                result.setdefault("trail",[]).append(f"Completion recovered with {result['continuation_count']} continuation call(s)")
            if result.get("incomplete") or result.get("completion_warning") or result.get("truncated"):
                result.setdefault("trail",[]).append("A labelled complete-prefix fallback was returned because continuation could not finish.")
        return jsonify(store.finish(request_id,g.user["id"],final_payload(result,state)))

    @app.post("/council/continue")
    @app.post("/api/v1/council/continue")
    def council_continue():
        data = body()
        token = data.get("council_token")
        if "council_state" in data or not isinstance(token,str) or not 20<=len(token)<=80:
            raise StoreError("A valid server-issued Council token is required; client state is not accepted.")
        local = data.get("local_analysis")
        if local is not None and (not isinstance(local,dict) or len(json.dumps(local))>64000):
            raise StoreError("Invalid local analyzer payload.")
        local_error = data.get("local_error","")
        if not isinstance(local_error,str) or len(local_error)>500:
            raise StoreError("Invalid local analyzer status.")
        local_status = data.get('local_status', '')
        if not isinstance(local_status, str) or len(local_status)>40:
            raise StoreError('Invalid local analyzer status.')
        # Only fixed server-authored diagnostic messages may reach logs/trails.
        local_status = local_status if local_status in LOCAL_ANALYSIS_MESSAGES else ''
        request_id,chat_id,state = store.claim_state(g.user["id"],token)
        g.active_request = request_id
        g.active_state = state
        with context_for(request_id):
            # Client error text is not copied into logs/prompts; it could contain secrets.
            result = continue_council(state,local,local_status)
        return council_response(result,state,request_id,chat_id)

    app.config["DUMMY_PASSWORD_HASH"] = generate_password_hash("elenq-dummy-password-never-used")
    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="127.0.0.1",port=int(os.getenv("PORT","5000")),debug=False)
