"""Expense endpoints: signed-in actor, workspace membership, CSRF and private downloads."""
from uuid import UUID
from fastapi import Request,HTTPException,Query
from fastapi.responses import Response,JSONResponse
from starlette.concurrency import run_in_threadpool
from .identity import NO_STORE
from .expenses import ExpenseActor,ExpenseInput
from .rental_routes import WorkspaceName,InvitationInput

def install(app,identity,expenses):
    def actor(request):
        if not identity:raise HTTPException(404,'My Expenses requires sign-in')
        if expenses is None:raise HTTPException(503,'Expense storage unavailable')
        selected=request.headers.get('X-Expense-Workspace')
        try:workspace=str(UUID(selected)) if selected else None
        except ValueError:raise HTTPException(422,'Invalid expense workspace') from None
        return ExpenseActor(request.state.work_session['profile']['id'],workspace)
    def email(request):
        profile=request.state.work_session['profile'];value=profile.get('email')
        return value.strip().lower() if profile.get('email_verified') is True and isinstance(value,str) else None
    async def call(method,*args):return JSONResponse(await run_in_threadpool(method,*args),headers=NO_STORE)
    @app.get('/api/expenses')
    async def listing(request:Request,month:str=Query(pattern=r'^20\d{2}-(0[1-9]|1[0-2])$')):
        user=actor(request);return await call(expenses.listing,user,month)
    @app.get('/api/expenses/workspaces')
    async def workspaces(request:Request):user=actor(request);return await call(expenses.workspaces,user,email(request))
    @app.get('/api/expenses/sharing')
    async def sharing(request:Request):user=actor(request);return await call(expenses.sharing,user)
    @app.put('/api/expenses/sharing')
    async def rename(request:Request,body:WorkspaceName):
        user=actor(request);await run_in_threadpool(expenses.rename,user,body.name);return Response(status_code=204,headers=NO_STORE)
    @app.post('/api/expenses/sharing/invitations')
    async def invite(request:Request,body:InvitationInput):user=actor(request);return await call(expenses.invite,user,body.email.lower())
    @app.post('/api/expenses/invitations/{identifier}/accept')
    async def accept(request:Request,identifier:UUID):user=actor(request);return await call(expenses.accept,user,identifier,email(request))
    @app.delete('/api/expenses/sharing/members/{identifier}')
    async def remove_member(request:Request,identifier:UUID):
        user=actor(request);await run_in_threadpool(expenses.remove_member,user,identifier);return Response(status_code=204,headers=NO_STORE)
    @app.delete('/api/expenses/sharing/invitations/{identifier}')
    async def cancel_invite(request:Request,identifier:UUID):
        user=actor(request);await run_in_threadpool(expenses.cancel_invite,user,identifier);return Response(status_code=204,headers=NO_STORE)
    @app.post('/api/expenses/records')
    async def create(request:Request,body:ExpenseInput):user=actor(request);return await call(expenses.save,user,body)
    @app.put('/api/expenses/records/{identifier}')
    async def edit(request:Request,identifier:UUID,body:ExpenseInput):user=actor(request);return await call(expenses.save,user,body,identifier)
    @app.delete('/api/expenses/records/{identifier}')
    async def remove(request:Request,identifier:UUID,revision:int=Query(ge=0)):
        user=actor(request);await run_in_threadpool(expenses.remove,user,identifier,revision);return Response(status_code=204,headers=NO_STORE)
    @app.get('/api/expenses/records/{identifier}/document')
    async def document(request:Request,identifier:UUID):
        user=actor(request);content,name=await run_in_threadpool(expenses.document,user,identifier)
        return Response(content,media_type='application/octet-stream',headers={**NO_STORE,'Content-Disposition':'attachment; filename="'+name+'"','X-Content-Type-Options':'nosniff'})
    @app.get('/api/expenses/export')
    async def export(request:Request,month:str=Query(pattern=r'^20\d{2}-(0[1-9]|1[0-2])$')):
        user=actor(request);content=await run_in_threadpool(expenses.export,user,month)
        return Response(content,media_type='text/csv',headers={**NO_STORE,'Content-Disposition':'attachment; filename="expenses-'+month+'.csv"','X-Content-Type-Options':'nosniff'})
