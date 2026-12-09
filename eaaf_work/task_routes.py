"""Personal and shared task endpoints."""
from uuid import UUID
from fastapi import Request,HTTPException,Query
from fastapi.responses import Response,JSONResponse
from starlette.concurrency import run_in_threadpool
from .identity import NO_STORE
from .shared_workspaces import WorkspaceActor
from .tasks import TaskInput,TaskEdit,TaskState
from .rental_routes import WorkspaceName,InvitationInput

def install(app,identity,tasks):
    def actor(request):
        if not identity:raise HTTPException(404,'My Tasks requires sign-in')
        if tasks is None:raise HTTPException(503,'Task storage unavailable')
        selected=request.headers.get('X-Task-Workspace')
        try:workspace=str(UUID(selected)) if selected else None
        except ValueError:raise HTTPException(422,'Invalid task workspace') from None
        return WorkspaceActor(request.state.work_session['profile']['id'],workspace)
    def email(request):
        profile=request.state.work_session['profile'];value=profile.get('email')
        return value.strip().lower() if profile.get('email_verified') is True and isinstance(value,str) else None
    async def call(method,*args):return JSONResponse(await run_in_threadpool(method,*args),headers=NO_STORE)
    @app.get('/api/tasks')
    async def listing(request:Request):
        user=actor(request);return await call(tasks.listing,user)
    @app.get('/api/tasks/workspaces')
    async def workspaces(request:Request):user=actor(request);return await call(tasks.workspaces,user,email(request))
    @app.get('/api/tasks/sharing')
    async def sharing(request:Request):user=actor(request);return await call(tasks.sharing,user)
    @app.put('/api/tasks/sharing')
    async def rename(request:Request,body:WorkspaceName):
        user=actor(request);await run_in_threadpool(tasks.rename,user,body.name);return Response(status_code=204,headers=NO_STORE)
    @app.post('/api/tasks/sharing/invitations')
    async def invite(request:Request,body:InvitationInput):user=actor(request);return await call(tasks.invite,user,body.email.lower())
    @app.post('/api/tasks/invitations/{identifier}/accept')
    async def accept(request:Request,identifier:UUID):user=actor(request);return await call(tasks.accept,user,identifier,email(request))
    @app.delete('/api/tasks/sharing/members/{identifier}')
    async def remove_member(request:Request,identifier:UUID):
        user=actor(request);await run_in_threadpool(tasks.remove_member,user,identifier);return Response(status_code=204,headers=NO_STORE)
    @app.delete('/api/tasks/sharing/invitations/{identifier}')
    async def cancel_invite(request:Request,identifier:UUID):
        user=actor(request);await run_in_threadpool(tasks.cancel_invite,user,identifier);return Response(status_code=204,headers=NO_STORE)
    @app.post('/api/tasks/items')
    async def add(request:Request,body:TaskInput):
        user=actor(request)
        if body.application=='groceries':identity.authorize_department(request,'marketing')
        return await call(tasks.add,user,body)
    @app.put('/api/tasks/items/{identifier}/state')
    async def change(request:Request,identifier:UUID,body:TaskState):
        user=actor(request);return await call(tasks.change,user,identifier,body)
    @app.delete('/api/tasks/items/{identifier}')
    async def remove(request:Request,identifier:UUID,revision:int=Query(ge=0)):
        user=actor(request);await run_in_threadpool(tasks.remove,user,identifier,revision);return Response(status_code=204,headers=NO_STORE)
    @app.put('/api/tasks/items/{identifier}')
    async def edit(request:Request,identifier:UUID,body:TaskEdit):
        user=actor(request)
        if body.application=='groceries':identity.authorize_department(request,'marketing')
        return await call(tasks.edit,user,identifier,body)
