"""Shared grocery list endpoints."""
from uuid import UUID
from fastapi import Request,HTTPException,Query
from fastapi.responses import Response,JSONResponse
from starlette.concurrency import run_in_threadpool
from .identity import NO_STORE
from .shared_workspaces import WorkspaceActor
from .groceries import GroceryInput,GroceryState
from .rental_routes import WorkspaceName,InvitationInput

def install(app,identity,groceries):
    def actor(request):
        if not identity:raise HTTPException(404,'My Groceries requires sign-in')
        identity.authorize_department(request,'marketing')
        if groceries is None:raise HTTPException(503,'Shopping list storage unavailable')
        selected=request.headers.get('X-Grocery-Workspace')
        try:workspace=str(UUID(selected)) if selected else None
        except ValueError:raise HTTPException(422,'Invalid grocery workspace') from None
        return WorkspaceActor(request.state.work_session['profile']['id'],workspace)
    def email(request):
        profile=request.state.work_session['profile'];value=profile.get('email')
        return value.strip().lower() if profile.get('email_verified') is True and isinstance(value,str) else None
    async def call(method,*args):return JSONResponse(await run_in_threadpool(method,*args),headers=NO_STORE)
    @app.get('/api/groceries')
    async def listing(request:Request):
        user=actor(request);return await call(groceries.listing,user)
    @app.get('/api/groceries/workspaces')
    async def workspaces(request:Request):user=actor(request);return await call(groceries.workspaces,user,email(request))
    @app.get('/api/groceries/sharing')
    async def sharing(request:Request):user=actor(request);return await call(groceries.sharing,user)
    @app.put('/api/groceries/sharing')
    async def rename(request:Request,body:WorkspaceName):
        user=actor(request);await run_in_threadpool(groceries.rename,user,body.name);return Response(status_code=204,headers=NO_STORE)
    @app.post('/api/groceries/sharing/invitations')
    async def invite(request:Request,body:InvitationInput):user=actor(request);return await call(groceries.invite,user,body.email.lower())
    @app.post('/api/groceries/invitations/{identifier}/accept')
    async def accept(request:Request,identifier:UUID):user=actor(request);return await call(groceries.accept,user,identifier,email(request))
    @app.delete('/api/groceries/sharing/members/{identifier}')
    async def remove_member(request:Request,identifier:UUID):
        user=actor(request);await run_in_threadpool(groceries.remove_member,user,identifier);return Response(status_code=204,headers=NO_STORE)
    @app.delete('/api/groceries/sharing/invitations/{identifier}')
    async def cancel_invite(request:Request,identifier:UUID):
        user=actor(request);await run_in_threadpool(groceries.cancel_invite,user,identifier);return Response(status_code=204,headers=NO_STORE)
    @app.post('/api/groceries/items')
    async def add(request:Request,body:GroceryInput):
        user=actor(request);return await call(groceries.add,user,body)
    @app.put('/api/groceries/items/{identifier}')
    async def change(request:Request,identifier:UUID,body:GroceryState):
        user=actor(request);return await call(groceries.change,user,identifier,body)
    @app.delete('/api/groceries/items/{identifier}')
    async def remove(request:Request,identifier:UUID,revision:int=Query(ge=0)):
        user=actor(request);await run_in_threadpool(groceries.remove,user,identifier,revision);return Response(status_code=204,headers=NO_STORE)
