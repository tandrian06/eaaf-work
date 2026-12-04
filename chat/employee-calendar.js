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
  const api={monthDays,adjacentMonth,duration,hoursToMinutes,presence,samePresence,applyUsualHours};
  if(typeof module!=='undefined'&&module.exports)module.exports=api;
  else root.EmployeeCalendar=api;
})(globalThis);
