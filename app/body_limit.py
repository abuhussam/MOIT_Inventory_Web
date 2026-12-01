"""Bound attachment request bodies before JSON parsing (including chunked requests)."""
import re
from collections import deque
from starlette.responses import JSONResponse


class AttachmentBodyLimit:
    def __init__(self, app, archive_limit=36*1024*1024, transaction_limit=21*1024*1024):
        self.app, self.archive_limit, self.transaction_limit = app, archive_limit, transaction_limit

    async def __call__(self, scope, receive, send):
        path=scope.get('path','').rstrip('/')
        limit=None
        if scope['type']=='http' and scope.get('method')=='POST':
            if path=='/api/archive/documents':
                limit=self.archive_limit
            elif re.fullmatch(r'/api/ops/transactions/\d+/attachments',path):
                limit=self.transaction_limit
        if limit is None:
            return await self.app(scope,receive,send)
        async def reject(code):
            await JSONResponse({'detail':'حجم طلب المرفق غير مقبول.'},status_code=code,headers={'Cache-Control':'no-store'})(scope,receive,send)
        lengths=[v for k,v in scope.get('headers',[]) if k.lower()==b'content-length']
        if lengths:
            try:
                if len(lengths)!=1 or not lengths[0].isdigit():
                    raise ValueError()
                declared=int(lengths[0])
            except ValueError:
                return await reject(400)
            if declared>limit:
                return await reject(413)
        messages=deque()
        total=0
        while True:
            msg=await receive()
            if msg['type']=='http.disconnect':
                return
            total+=len(msg.get('body',b''))
            if total>limit:
                return await reject(413)
            messages.append(msg)
            if not msg.get('more_body',False):
                break
        if lengths and total!=declared:
            return await reject(400)
        async def replay():
            return messages.popleft() if messages else await receive()
        return await self.app(scope,replay,send)
