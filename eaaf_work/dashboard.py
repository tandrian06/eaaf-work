"""Read-only Home overview across explicitly authorized application memberships."""
from datetime import timedelta
from uuid import UUID
from typing import Literal
from fastapi import Request,HTTPException,Query
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from .identity import NO_STORE
from .conversations import ConversationError
from .rentals import today

class Dashboard:
    def __init__(self,sessions):self.sessions=sessions
    def spaces(self,db,user,kind):
        if kind not in ('task','grocery','expense','rental','employee'):raise ValueError('Unknown application')
        rows=db.execute(f"SELECT w.id,w.name FROM work_{kind}_workspaces w JOIN work_{kind}_members m ON m.workspace_id=w.id WHERE m.user_id=%s ORDER BY w.name,w.id",(user,)).fetchall()
        return [dict(id=str(row['id']),name=row['name']) for row in rows]
    def snapshot(self,user,departments,period='today',task_workspace=None):
        day=today();week_start=day-timedelta(days=day.weekday());week_end=week_start+timedelta(days=6);month=day.strftime('%Y-%m')
        with self.sessions.connect() as db:
            # No workspace creation, synchronization, uploads or other writes on Home.
            db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
            spaces=self.spaces(db,user,'task');ids=[x['id'] for x in spaces];names={x['id']:x['name'] for x in spaces}
            if task_workspace:
                if task_workspace not in ids:raise ConversationError(404,'Task workspace not found or access has been removed')
                ids=[task_workspace]
            counts=db.execute("""SELECT count(*) AS open,
                count(*) FILTER(WHERE data->>'due_on'=%s) AS today,
                count(*) FILTER(WHERE data->>'due_on'>=%s AND data->>'due_on'<=%s) AS week,
                count(*) FILTER(WHERE data->>'due_on'<%s) AS overdue,
                count(*) FILTER(WHERE data->>'due_on' IS NULL) AS undated
                FROM work_tasks WHERE workspace_id=ANY(%s::uuid[]) AND active AND NOT done""",(day.isoformat(),week_start.isoformat(),week_end.isoformat(),day.isoformat(),ids)).fetchone()
            end=day if period=='today' else week_end
            rows=db.execute("""SELECT id,workspace_id,data,revision FROM work_tasks WHERE workspace_id=ANY(%s::uuid[]) AND active AND NOT done AND data->>'due_on'<=%s
                ORDER BY CASE WHEN data->>'due_on'>=%s THEN 0 ELSE 1 END,
                    CASE WHEN data->>'due_on'>=%s THEN data->>'due_on' END,
                    CASE WHEN data->>'due_on'<%s THEN data->>'due_on' END DESC,id LIMIT 8""",(ids,end.isoformat(),day.isoformat(),day.isoformat(),day.isoformat())).fetchall()
            undated=db.execute("SELECT id,workspace_id,data,revision FROM work_tasks WHERE workspace_id=ANY(%s::uuid[]) AND active AND NOT done AND data->>'due_on' IS NULL ORDER BY updated_at DESC,id LIMIT 3",(ids,)).fetchall()
            def task(row):return dict(id=str(row['id']),workspace_id=str(row['workspace_id']),workspace_name=names[str(row['workspace_id'])],title=row['data']['title'],due_on=row['data'].get('due_on'),revision=row['revision'])
            result=dict(today=day.isoformat(),month=month,week_start=week_start.isoformat(),week_end=week_end.isoformat(),period=period,
                tasks=dict(spaces=spaces,selected=task_workspace,counts=dict(counts),items=[task(x) for x in rows],undated=[task(x) for x in undated],limit=8),apps={})
            for app,kind,permission in [('groceries','grocery','marketing'),('expenses','expense','global'),('rentals','rental','it'),('employees','employee','hr')]:
                if permission not in departments:continue
                app_spaces=self.spaces(db,user,kind);app_ids=[x['id'] for x in app_spaces]
                if app=='groceries':
                    stats=db.execute('SELECT workspace_id,count(*) AS pending FROM work_grocery_items WHERE workspace_id=ANY(%s::uuid[]) AND active AND NOT bought GROUP BY workspace_id',(app_ids,)).fetchall();fields=['pending']
                elif app=='expenses':
                    stats=db.execute("SELECT workspace_id,count(*) AS count,sum((data->>'amount_cents')::bigint) AS amount_cents FROM work_expenses WHERE workspace_id=ANY(%s::uuid[]) AND active AND left(data->>'day',7)=%s GROUP BY workspace_id",(app_ids,month)).fetchall();fields=['count','amount_cents']
                elif app=='rentals':
                    stats=db.execute('SELECT user_id AS workspace_id,count(*) AS properties FROM work_rental_properties WHERE user_id=ANY(%s::uuid[]) AND active GROUP BY user_id',(app_ids,)).fetchall();fields=['properties','without_receipt']
                    pending=db.execute("""SELECT i.user_id AS workspace_id,count(*) AS pending FROM work_rental_income i JOIN work_rental_properties p ON p.id=i.property_id
                        WHERE i.user_id=ANY(%s::uuid[]) AND i.active AND p.active AND i.receipt_id IS NULL
                        AND NOT EXISTS(SELECT 1 FROM work_rental_receipts r WHERE r.property_id=i.property_id AND r.month=i.month) GROUP BY i.user_id""",(app_ids,)).fetchall()
                    pending={str(x['workspace_id']):x['pending'] for x in pending}
                    for row in stats:row['without_receipt']=pending.get(str(row['workspace_id']),0)
                else:
                    stats=db.execute('SELECT workspace_id,count(*) FILTER(WHERE active) AS employees FROM work_employees WHERE workspace_id=ANY(%s::uuid[]) GROUP BY workspace_id',(app_ids,)).fetchall();fields=['employees','minutes']
                    time=db.execute("""SELECT e.workspace_id,coalesce(sum((r.data->>'minutes')::bigint),0) AS minutes FROM work_employees e JOIN work_employee_records r ON r.employee_id=e.id
                        WHERE e.workspace_id=ANY(%s::uuid[]) AND r.active AND r.category='time' AND r.data->>'kind'='work' AND left(r.data->>'day',7)=%s GROUP BY e.workspace_id""",(app_ids,month)).fetchall()
                    time={str(x['workspace_id']):x['minutes'] for x in time}
                    for row in stats:row['minutes']=time.get(str(row['workspace_id']),0)
                by_id={str(row['workspace_id']):row for row in stats}
                breakdown=[dict(**space,**{field:int(by_id.get(space['id'],{}).get(field,0) or 0) for field in fields}) for space in app_spaces]
                result['apps'][app]=dict(spaces=breakdown,**{field:sum(x[field] for x in breakdown) for field in fields})
            return result

def install(app,identity,dashboard):
    @app.get('/api/dashboard')
    async def overview(request:Request,period:Literal['today','week']='today',task_workspace:UUID|None=Query(default=None)):
        if not identity:raise HTTPException(404,'Home dashboard requires sign-in')
        if not dashboard:raise HTTPException(503,'Home overview is temporarily unavailable')
        profile=request.state.work_session['profile']
        data=await run_in_threadpool(dashboard.snapshot,profile['id'],identity.departments(profile),period,str(task_workspace) if task_workspace else None)
        return JSONResponse(data,headers=NO_STORE)
