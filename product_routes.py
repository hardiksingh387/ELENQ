"""Small client-neutral boundaries for public SEO metadata and private media tools."""
import io
import ipaddress
import os
import time
from urllib.parse import urlsplit
from xml.sax.saxutils import escape
from flask import Response, g, jsonify, request, send_file
from storage import StoreError
from media_store import MediaAssets
import media_engine

DESCRIPTION = 'ELENQ compares independent AI answers, examines disagreements and checks web evidence. Intelligence, examined.'

def public_site_url():
    raw = os.getenv('ELENQ_PUBLIC_URL','').strip().rstrip('/')
    try:
        parts = urlsplit(raw)
        host = (parts.hostname or '').lower().rstrip('.')
        internal = host == 'localhost' or host.endswith(('.localhost','.local','.internal','.test','.invalid','.example'))
        try:
            internal = internal or not ipaddress.ip_address(host).is_global
        except ValueError:
            pass
        if (not internal and parts.scheme == 'https' and parts.hostname and '.' in parts.hostname
                and not parts.username and not parts.password and not parts.query
                and not parts.fragment and not parts.path and parts.port in (None,443)):
            return raw
    except ValueError:
        pass
    return ''

def seo_context():
    base = public_site_url()
    return {'description':DESCRIPTION,'canonical':base+'/' if base else '',
            'indexable':bool(base), 'schema':{'@context':'https://schema.org','@type':'WebApplication',
                'name':'ELENQ','description':DESCRIPTION,'applicationCategory':'ProductivityApplication',
                'operatingSystem':'Web','url':base+'/' if base else None}}

def register_product_routes(app, store, plans, context_for, body, error):
    assets = MediaAssets(store)
    app.extensions['elenq_media_assets'] = assets

    @app.get('/robots.txt')
    def robots():
        base=public_site_url()
        rules='User-agent: *\nDisallow: /api/\nDisallow: /ask\nDisallow: /council/\nDisallow: /health\n'
        rules += 'Allow: /\nSitemap: '+base+'/sitemap.xml\n' if base else 'Disallow: /\n'
        return Response(rules,mimetype='text/plain')

    @app.get('/sitemap.xml')
    def sitemap():
        base=public_site_url()
        item='<url><loc>'+escape(base+'/')+'</loc></url>' if base else ''
        return Response('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'+item+'</urlset>',mimetype='application/xml')

    @app.get('/api/v1/capabilities')
    def capabilities():
        from local_runtime import status as local_status
        from search_settings import web_search_status
        with context_for():
            media=media_engine.media_capabilities()
            search=web_search_status()
        return jsonify(success=True,media=media,web_search=search,local_ai={'optional':True,'requires':'WebGPU'},
                       seo={'configured':bool(public_site_url()),'private_chats_indexed':False},server_ai=local_status(),
                       usage=store.usage(g.user['id']),limits={'requests_per_day':plans.for_user(g.user).requests_per_day,'calls_per_day':plans.for_user(g.user).calls_per_day})

    @app.get('/api/v1/media/assets/<asset_id>')
    def image_asset(asset_id):
        row=assets.get(g.user['id'],asset_id)
        if not row:return error('Image unavailable, expired or owned by another account.',404)
        extension={'image/png':'png','image/jpeg':'jpg','image/webp':'webp'}[row['mime_type']]
        return send_file(io.BytesIO(row['content']),mimetype=row['mime_type'],
                         download_name='elenq-'+asset_id+'.'+extension,
                         as_attachment=request.args.get('download')=='1',max_age=0)

    @app.post('/api/v1/media/<action>')
    def media_request(action):
        if action not in ('analyze','generate'):return error('Unknown image action.',404)
        if app.config['REQUIRE_LOGIN'] and g.user['plan']=='guest':return error('Sign in before using image tools.',401)
        data=body();prompt=data.get('prompt')
        if not isinstance(prompt,str) or not 1<=len(prompt.strip())<=4000:
            raise StoreError('Image prompt must contain 1 to 4000 characters.')
        prompt=prompt.strip()
        if action=='generate' and data.get('confirmed') is not True:
            raise StoreError('Confirm that image generation may use provider credits before submitting.')
        if action=='generate':assets.ensure_capacity(g.user['id'])
        if action=='analyze':
            try:media_engine.validate_image(data.get('image'))
            except (ValueError,TypeError):raise StoreError('Use a valid PNG, JPEG or WebP image, at most 4 MB.') from None
        chat_id=data.get('chat_id')
        if chat_id is not None and (not isinstance(chat_id,str) or len(chat_id)>80):raise StoreError('Invalid chat identifier.')
        if chat_id:store.history(g.user['id'],chat_id,1)
        store.ensure_remote_allowance(g.user['id'],plans.for_user(g.user).calls_per_day)
        new_chat=not chat_id
        if new_chat:chat_id=store.create_chat(g.user['id'],prompt)
        route='Image analysis' if action=='analyze' else 'Image generation'
        started=time.time();deadline=started+(45 if action=='analyze' else 90)
        try:request_id=store.begin_request(g.user['id'],chat_id,route+': '+prompt,deadline,plans.for_user(g.user),3 if action=='analyze' else 1)
        except StoreError:
            if new_chat:store.delete_chat(g.user['id'],chat_id)
            raise
        g.active_request=request_id
        g.active_state={'route':route,'agreement_target':85,'started_at':started,'evidence_required':False}
        with context_for(request_id):
            result=(media_engine.analyze_image(prompt,data['image'],deadline) if action=='analyze'
                    else media_engine.generate_image(prompt,deadline,confirmed=True))
        images=[]
        if result.get('success'):
            for image in result.get('images',[])[:1]:images.append(assets.save(g.user['id'],chat_id,image))
        complete=bool(result.get('success') and result.get('complete',True))
        answer=result.get('answer') or result.get('error') or result.get('message') or 'The image provider could not complete this request.'
        if images and not result.get('answer'):answer='Generated image. Saved privately for 30 days; download a copy to keep it.'
        payload={'success':True,'pending_council':False,'route':route,'final_answer':answer,'images':images,
                 'agreement':None,'evidence_status':'Not required','evidence_required':False,'evidence_confidence':None,
                 'status':'complete' if complete else 'unavailable','incomplete':not complete,
                 'error_kind':result.get('error_kind'), 'budget_reason':result.get('budget_reason'),
                 'models_used':[{'role':route,'model':result.get('model'),'provider':result.get('provider')}],
                 'decision_trail':[route+' requested','Input validated; credentials retained on server',
                    *["Image analysis: "+attempt['provider']+" / "+attempt['model']+" — "+attempt['status'] for attempt in result.get('attempts',[])],
                    'Provider completed the image task' if complete else 'Image task unavailable or incomplete; attempts stopped'],
                 'time':round(time.time()-started,2)}
        return jsonify(store.finish(request_id,g.user['id'],payload))
