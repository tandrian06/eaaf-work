/* Calendar dates are calendar dates, never converted through the browser timezone. */
((root)=>{
  function monthDays(month,timeEntries=[],allowances=[]){
    if(!/^20\d{2}-(0[1-9]|1[0-2])$/.test(month))throw Error('Choose a month between 2000 and 2099.');
    const [year,number]=month.split('-').map(Number);
    const count=new Date(Date.UTC(year,number,0)).getUTCDate();
    const offset=(new Date(Date.UTC(year,number-1,1)).getUTCDay()+6)%7;
    const days=Array.from({length:count},(_,index)=>{
      const date=month+'-'+String(index+1).padStart(2,'0');
      const entries=timeEntries.filter(row=>row.day===date);
      return {date,number:index+1,minutes:entries.reduce((sum,row)=>sum+row.minutes,0),
        entries,allowances:allowances.filter(row=>row.day===date),
        kind:entries.some(row=>row.kind==='work')?'work':entries[0]?.kind||'empty'};
    });
    return {offset,days};
  }
  function adjacentMonth(month,step){
    monthDays(month);const [year,number]=month.split('-').map(Number);
    const date=new Date(Date.UTC(year,number-1+step,1));
    if(date.getUTCFullYear()<2000||date.getUTCFullYear()>2099)return null;
    return date.toISOString().slice(0,7);
  }
  function duration(minutes){return Math.floor(minutes/60)+'h '+String(minutes%60).padStart(2,'0');}
  function hoursToMinutes(value){
    const text=String(value).trim().replace(',','.');
    if(!/^\d{1,2}(\.\d+)?$/.test(text))throw Error('Enter hours, for example 8 or 7.5.');
    const result=Number(text)*60;
    if(result<1||result>1440||Math.abs(result-Math.round(result))>0.000001)throw Error('Use whole minutes, between 1 minute and 24 hours.');
    return Math.round(result);
  }
  function presence(month,entries){return Object.fromEntries(monthDays(month,entries).days.filter(d=>d.kind==='work').map(d=>[d.date,d.minutes]));}
  function samePresence(a,b){const keys=Object.keys(a);return keys.length===Object.keys(b).length&&keys.every(key=>a[key]===b[key]);}
  function applyUsualHours(days,hours){const minutes=hoursToMinutes(hours);return Object.fromEntries(Object.keys(days).map(day=>[day,minutes]));}
  function dateValue(value){const parsed=new Date(value+'T12:00:00Z');if(!/^\d{4}-\d{2}-\d{2}$/.test(value)||!Number.isFinite(parsed.getTime())||parsed.toISOString().slice(0,10)!==value)throw Error('Choose a valid date.');return parsed;}
  function shiftDay(value,step){const date=dateValue(value);date.setUTCDate(date.getUTCDate()+step);const result=date.toISOString().slice(0,10);return result>='2000-01-01'&&result<='2099-12-31'?result:null;}
  function period(month,view,anchor){
    const model=monthDays(month);if(!['day','week','month'].includes(view))throw Error('Choose Day, Week or Month.');
    if(!anchor||anchor.slice(0,7)!==month)anchor=month+'-01';dateValue(anchor);
    if(view==='month')return {offset:model.offset,dates:model.days.map(d=>d.date)};
    if(view==='day')return {offset:0,dates:[anchor]};
    const date=dateValue(anchor),offset=(date.getUTCDay()+6)%7;date.setUTCDate(date.getUTCDate()-offset);
    return {offset:0,dates:Array.from({length:7},(_,i)=>{const d=new Date(date);d.setUTCDate(d.getUTCDate()+i);return d.toISOString().slice(0,10);})};
  }
  function mileage(allowances,day){const rows=allowances.filter(row=>row.kind==='kilometres'&&row.day===day),rates=[...new Set(rows.map(row=>row.unit_cents))];return {quantity:Math.round(rows.reduce((n,row)=>n+Number(row.quantity),0)*100)/100,unit_cents:rates.length===1?rates[0]:0,mixed:rates.length>1};}
  function kilometres(value){const text=String(value).trim().replace(',','.');if(!/^\d{1,6}(\.\d{1,2})?$/.test(text)||Number(text)>100000)throw Error('Enter kilometres from 0 to 100000 with at most two decimal places.');return Number(text);}
  function weekdayDefaults(employee,day){const weekday=(dateValue(day).getUTCDay()+6)%7,rule=employee.weekday_defaults?.find(row=>row.weekday===weekday);return {minutes:rule?rule.minutes:employee.default_daily_minutes??480,kilometres:Number(rule?rule.kilometres:employee.default_daily_kilometres||0)};}
  function rebaseAfterDay(state,snapshot,day){
    const original=presence(snapshot.month,snapshot.time_entries),days={...original};
    for(const key of new Set([...Object.keys(state.original),...Object.keys(state.days)])){
      if(key===day||state.original[key]===state.days[key])continue;
      if(Object.hasOwn(state.days,key))days[key]=state.days[key];else delete days[key];
    }
    return {...state,original,days,fingerprint:snapshot.fingerprint,mileageUpdates:Object.fromEntries(Object.entries(state.mileageUpdates).filter(([key])=>key!==day)),autoMileage:Object.fromEntries(Object.entries(state.autoMileage).filter(([key])=>key!==day))};
  }
  const api={monthDays,adjacentMonth,duration,hoursToMinutes,presence,samePresence,applyUsualHours,shiftDay,period,mileage,kilometres,weekdayDefaults,rebaseAfterDay};
  if(typeof module!=='undefined'&&module.exports)module.exports=api;
  else root.EmployeeCalendar=api;
})(globalThis);
