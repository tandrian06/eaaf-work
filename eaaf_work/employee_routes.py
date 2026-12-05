"""Signed-in employee APIs. Actor and workspace authorization never come from the body."""
from uuid import UUID
from fastapi import Request,HTTPException,Query
from fastapi.responses import JSONResponse,Response
from pydantic import Field,StrictInt
from starlette.concurrency import run_in_threadpool
from .identity import NO_STORE
from .employees import EmployeeActor,EmployeeInput,RateInput,RateCorrectionInput,EntryInput,AllowanceInput,PaymentInput,Input,ScheduleInput,CalendarInput,WeekdayDefaultsInput
from .rental_routes import WorkspaceName,InvitationInput

class EmployeeEdit(EmployeeInput):
    revision: StrictInt=Field(ge=0)


def install(app,identity,employees):
    def actor(request):
        if not identity:raise HTTPException(404,'Employee management requires sign-in')
        identity.authorize_department(request,'hr')
        if employees is None:raise HTTPException(503,'Employee storage unavailable')
        selected=request.headers.get('X-Employee-Workspace')
        try:workspace=str(UUID(selected)) if selected else None
        except ValueError:raise HTTPException(422,'Invalid employee workspace') from None
        return EmployeeActor(request.state.work_session['profile']['id'],workspace)
    def email(request):
        p=request.state.work_session['profile'];value=p.get('email')
        return value.strip().lower() if p.get('email_verified') is True and isinstance(value,str) else None
    async def call(method,*args):return JSONResponse(await run_in_threadpool(method,*args),headers=NO_STORE)
    @app.get('/api/employees')
    async def listing(request:Request):
        user=actor(request);return await call(employees.listing,user)
    @app.get('/api/employees/workspaces')
    async def spaces(request:Request):
        user=actor(request);return await call(employees.workspaces,user,email(request))
    @app.get('/api/employees/sharing')
    async def sharing(request:Request):
        user=actor(request);return await call(employees.sharing,user)
    @app.put('/api/employees/sharing')
    async def rename(body:WorkspaceName,request:Request):
        user=actor(request);await run_in_threadpool(employees.rename,user,body.name);return Response(status_code=204,headers=NO_STORE)
    @app.post('/api/employees/sharing/invitations')
    async def invite(body:InvitationInput,request:Request):
        user=actor(request);return await call(employees.invite,user,body.email.lower())
    @app.post('/api/employees/invitations/{identifier}/accept')
    async def accept(identifier:UUID,request:Request):
        user=actor(request);return await call(employees.accept,user,identifier,email(request))
    @app.delete('/api/employees/sharing/members/{identifier}')
    async def remove_member(identifier:UUID,request:Request):
        user=actor(request);await run_in_threadpool(employees.remove_member,user,identifier);return Response(status_code=204,headers=NO_STORE)
    @app.delete('/api/employees/sharing/invitations/{identifier}')
    async def cancel_invite(identifier:UUID,request:Request):
        user=actor(request);await run_in_threadpool(employees.cancel_invite,user,identifier);return Response(status_code=204,headers=NO_STORE)
    @app.post('/api/employees/records')
    async def create(body:EmployeeInput,request:Request):
        user=actor(request);return await call(employees.save_employee,user,body)
    @app.put('/api/employees/records/{identifier}')
    async def edit(identifier:UUID,body:EmployeeEdit,request:Request):
        user=actor(request);value=EmployeeInput(**body.model_dump(exclude={'revision'},exclude_unset=True));return await call(employees.save_employee,user,value,identifier,body.revision)
    @app.delete('/api/employees/records/{identifier}')
    async def archive(identifier:UUID,request:Request,revision:int=Query(ge=0)):
        user=actor(request);await run_in_threadpool(employees.archive,user,identifier,revision);return Response(status_code=204,headers=NO_STORE)
    @app.post('/api/employees/records/{identifier}/rates')
    async def rate(identifier:UUID,body:RateInput,request:Request):
        user=actor(request);await run_in_threadpool(employees.rate,user,identifier,body);return Response(status_code=204,headers=NO_STORE)
    @app.put('/api/employees/records/{identifier}/rates/{rate_id}')
    async def correct_rate(identifier:UUID,rate_id:UUID,body:RateCorrectionInput,request:Request):
        user=actor(request);await run_in_threadpool(employees.correct_rate,user,identifier,rate_id,body);return Response(status_code=204,headers=NO_STORE)
    @app.put('/api/employees/records/{identifier}/schedule')
    async def schedule(identifier:UUID,body:ScheduleInput,request:Request):
        user=actor(request);await run_in_threadpool(employees.schedule,user,identifier,body);return Response(status_code=204,headers=NO_STORE)
    @app.put('/api/employees/records/{identifier}/calendar')
    async def calendar(identifier:UUID,body:CalendarInput,request:Request):
        user=actor(request);await run_in_threadpool(employees.calendar,user,identifier,body);return Response(status_code=204,headers=NO_STORE)
    @app.put('/api/employees/records/{identifier}/weekday-defaults')
    async def weekdays(identifier:UUID,body:WeekdayDefaultsInput,request:Request):
        user=actor(request);await run_in_threadpool(employees.weekday_defaults,user,identifier,body);return Response(status_code=204,headers=NO_STORE)
    @app.put('/api/employees/records/{identifier}/calendar/day')
    async def day(identifier:UUID,body:CalendarInput,request:Request):
        user=actor(request)
        if body.scope_day is None:raise HTTPException(422,'Choose the date to save')
        return await call(employees.calendar,user,identifier,body)
    @app.post('/api/employees/records/{identifier}/time')
    async def time_add(identifier:UUID,body:EntryInput,request:Request):
        user=actor(request);return await call(employees.save_record,user,identifier,body,'time')
    @app.put('/api/employees/records/{identifier}/time/{entry_id}')
    async def time_edit(identifier:UUID,entry_id:UUID,body:EntryInput,request:Request):
        user=actor(request);return await call(employees.save_record,user,identifier,body,'time',entry_id)
    @app.post('/api/employees/records/{identifier}/allowances')
    async def allowance_add(identifier:UUID,body:AllowanceInput,request:Request):
        user=actor(request);return await call(employees.save_record,user,identifier,body,'allowance')
    @app.put('/api/employees/records/{identifier}/allowances/{entry_id}')
    async def allowance_edit(identifier:UUID,entry_id:UUID,body:AllowanceInput,request:Request):
        user=actor(request);return await call(employees.save_record,user,identifier,body,'allowance',entry_id)
    @app.delete('/api/employees/records/{identifier}/entries/{entry_id}')
    async def remove_entry(identifier:UUID,entry_id:UUID,request:Request,revision:int=Query(ge=0)):
        user=actor(request);await run_in_threadpool(employees.remove_record,user,identifier,entry_id,revision);return Response(status_code=204,headers=NO_STORE)
    @app.get('/api/employees/records/{identifier}/summary')
    async def summary(identifier:UUID,request:Request,month:str=Query(pattern=r'^(20[0-9]{2})-(0[1-9]|1[0-2])$')):
        user=actor(request);return await call(employees.monthly,user,identifier,month)
    @app.post('/api/employees/records/{identifier}/payment')
    async def payment(identifier:UUID,body:PaymentInput,request:Request,month:str=Query(pattern=r'^(20[0-9]{2})-(0[1-9]|1[0-2])$')):
        user=actor(request);await run_in_threadpool(employees.payment,user,identifier,month,body);return Response(status_code=204,headers=NO_STORE)
