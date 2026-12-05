"""Personal profile assets, independent of application or workspace membership."""
import base64
from io import BytesIO
import time

from fastapi import HTTPException,Request
from fastapi.responses import FileResponse,JSONResponse,Response
from pydantic import BaseModel,ConfigDict,Field,StrictBool
from starlette.concurrency import run_in_threadpool

from .identity import NO_STORE
from .conversations import ConversationError
from .web_assets import page as asset_page


def normalize_signature(content):
    from PIL import Image,ImageChops,ImageOps
    if not content or len(content)>512000:raise ConversationError(422,'Choose a PNG or JPEG signature image up to 500 KB')
    try:
        image=Image.open(BytesIO(content))
        if image.format not in ('PNG','JPEG') or image.width*image.height>2000000 or image.width>4000 or image.height>4000:raise ValueError()
        image=ImageOps.exif_transpose(image).convert('RGBA')
        background=Image.new('RGBA',image.size,'white');background.alpha_composite(image)
        flattened=background.convert('RGB')
        bounds=ImageChops.difference(flattened,Image.new('RGB',image.size,'white')).getbbox()
        if not bounds:raise ValueError()
        flattened=flattened.crop(bounds);flattened.thumbnail((1600,600))
        output=BytesIO();flattened.save(output,format='PNG',optimize=True)
        if len(output.getvalue())>512000:raise ValueError()
        return output.getvalue()
    except Exception:
        raise ConversationError(422,'Could not read the signature. Use a non-empty PNG/JPEG image up to 2 million pixels; metadata is removed on save') from None


class SignatureInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    content_base64: str=Field(min_length=1,max_length=700000)
    use_for_receipts: StrictBool=False


class SignatureSettings(BaseModel):
    model_config=ConfigDict(extra='forbid')
    use_for_receipts: StrictBool


class Profiles:
    def __init__(self,sessions):self.sessions=sessions
    def initialize(self):
        with self.sessions.connect() as db:
            db.execute('SELECT pg_advisory_xact_lock(1161904454,8)')
            db.execute('''CREATE TABLE IF NOT EXISTS work_user_signatures (
                user_id UUID PRIMARY KEY REFERENCES work_users(id) ON DELETE CASCADE,
                image_png BYTEA NOT NULL,use_for_receipts BOOLEAN NOT NULL DEFAULT false,updated_at BIGINT NOT NULL)''')
    def metadata(self,user):
        with self.sessions.connect() as db:
            row=db.execute('SELECT use_for_receipts,updated_at FROM work_user_signatures WHERE user_id=%s',(user,)).fetchone()
            return dict(saved=bool(row),use_for_receipts=row['use_for_receipts'] if row else False,updated_at=row['updated_at'] if row else None)
    def save(self,user,content,enabled):
        image=normalize_signature(content)
        with self.sessions.connect() as db:
            db.execute('''INSERT INTO work_user_signatures VALUES (%s,%s,%s,%s) ON CONFLICT(user_id) DO UPDATE
                SET image_png=EXCLUDED.image_png,use_for_receipts=EXCLUDED.use_for_receipts,updated_at=EXCLUDED.updated_at''',
                (user,image,enabled,int(time.time()*1000)))
        return self.metadata(user)
    def settings(self,user,enabled):
        with self.sessions.connect() as db:
            result=db.execute('UPDATE work_user_signatures SET use_for_receipts=%s,updated_at=%s WHERE user_id=%s',(enabled,int(time.time()*1000),user))
            if not result.rowcount:raise ConversationError(409,'Save a signature image first')
        return self.metadata(user)
    def image(self,user):
        with self.sessions.connect() as db:
            row=db.execute('SELECT image_png FROM work_user_signatures WHERE user_id=%s',(user,)).fetchone()
            if not row:raise ConversationError(404,'No saved signature')
            return bytes(row['image_png'])
    def delete(self,user):
        with self.sessions.connect() as db:db.execute('DELETE FROM work_user_signatures WHERE user_id=%s',(user,))


def install(app,identity,profiles,assets,page_headers):
    def user(request):
        if not identity:raise HTTPException(404,'My profile requires sign-in')
        if not profiles:raise HTTPException(503,'Profile storage unavailable')
        return request.state.work_session['profile']['id']
    @app.get('/profile',include_in_schema=False)
    async def page(request: Request):
        user(request)
        return asset_page(assets,'profile.html',page_headers)
    @app.get('/api/profile')
    async def metadata(request: Request):
        owner=user(request);profile=request.state.work_session['profile']
        return JSONResponse(dict(display_name=profile['display_name'],email=profile.get('email',''),signature=await run_in_threadpool(profiles.metadata,owner)),headers=NO_STORE)
    @app.post('/api/profile/signature')
    async def save(body: SignatureInput,request: Request):
        owner=user(request)
        try:content=base64.b64decode(body.content_base64,validate=True)
        except ValueError:raise HTTPException(422,'Invalid signature file') from None
        return JSONResponse(await run_in_threadpool(profiles.save,owner,content,body.use_for_receipts),headers=NO_STORE)
    @app.put('/api/profile/signature/settings')
    async def settings(body: SignatureSettings,request: Request):
        owner=user(request)
        return JSONResponse(await run_in_threadpool(profiles.settings,owner,body.use_for_receipts),headers=NO_STORE)
    @app.get('/api/profile/signature')
    async def image(request: Request):
        owner=user(request)
        return Response(await run_in_threadpool(profiles.image,owner),media_type='image/png',headers=NO_STORE)
    @app.delete('/api/profile/signature')
    async def delete(request: Request):
        owner=user(request)
        await run_in_threadpool(profiles.delete,owner)
        return Response(status_code=204,headers=NO_STORE)
