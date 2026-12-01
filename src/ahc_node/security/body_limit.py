"""Bound incoming API bodies before JSON parsing, including chunked requests."""
from starlette.responses import JSONResponse

class BodyLimit:
    def __init__(self, app, limit=2*1024*1024):
        self.app, self.limit = app, limit

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or scope['method'] not in ('POST','PUT','PATCH','DELETE'):
            return await self.app(scope, receive, send)
        lengths = [v for k,v in scope['headers'] if k.lower()==b'content-length']
        if lengths and (len(lengths)!=1 or not lengths[0].isdigit() or len(lengths[0])>12):
            return await JSONResponse({'error':'invalid_length'},400)(scope,receive,send)
        if lengths and int(lengths[0])>self.limit:
            return await JSONResponse({'error':'body_too_large'},413)(scope,receive,send)
        data=bytearray()
        while True:
            msg=await receive()
            if msg['type']=='http.disconnect': return
            chunk=msg.get('body',b'')
            if len(data)+len(chunk)>self.limit:
                return await JSONResponse({'error':'body_too_large'},413)(scope,receive,send)
            data.extend(chunk)
            if not msg.get('more_body',False): break
        delivered=False
        async def replay():
            nonlocal delivered
            if delivered: return await receive()
            delivered=True
            return {'type':'http.request','body':bytes(data),'more_body':False}
        return await self.app(scope,replay,send)
