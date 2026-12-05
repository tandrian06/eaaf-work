const test=require('node:test');const assert=require('node:assert/strict');
const {monthDays,adjacentMonth,duration}=require('../chat/employee-calendar.js');
test('Monday-first weeks, leap February and Sunday month start',()=>{
  const leap=monthDays('2024-02');assert.equal(leap.offset,3);assert.equal(leap.days.length,29);assert.equal(leap.days.at(-1).date,'2024-02-29');
  assert.equal(monthDays('2026-02').days.length,28);assert.equal(monthDays('2026-11').offset,6);
  assert.equal(monthDays('2026-06').offset,0);
});
test('Day totals include split shifts while absence and allowance remain distinct',()=>{
  const time=[{day:'2026-11-03',kind:'work',minutes:180},{day:'2026-11-03',kind:'work',minutes:90},{day:'2026-11-04',kind:'absence',minutes:0},{day:'2026-11-05',kind:'leave',minutes:0},{day:'2026-10-03',kind:'work',minutes:60}];
  const {days}=monthDays('2026-11',time,[{day:'2026-11-03',amount_cents:500},{day:'2026-11-06',amount_cents:1000}]);
  assert.equal(days[2].minutes,270);assert.equal(days[2].entries.length,2);assert.equal(days[2].allowances.length,1);
  assert.equal(days[3].kind,'absence');assert.equal(days[4].kind,'leave');assert.equal(days[5].kind,'empty');assert.equal(days[5].allowances.length,1);
  assert.equal(days.reduce((n,d)=>n+d.minutes,0),270);assert.equal(duration(270),'4h 30');
});
test('Year navigation and bounds match the supported month selector',()=>{
  assert.equal(adjacentMonth('2026-12',1),'2027-01');assert.equal(adjacentMonth('2026-01',-1),'2025-12');
  assert.equal(adjacentMonth('2000-01',-1),null);assert.equal(adjacentMonth('2099-12',1),null);
  for(const month of ['2026-13','2026-00','1999-12','2026-1',''])assert.throws(()=>monthDays(month));
});
test('Calendar dates do not shift when the browser timezone changes',()=>{
  for(const zone of ['Pacific/Honolulu','Europe/Paris','Pacific/Kiritimati']){
    process.env.TZ=zone;assert.equal(monthDays('2026-03').days[28].date,'2026-03-29');assert.equal(monthDays('2026-03').offset,6);
  }
});
test('Usual daily hours, specific-day overrides and deselection do not recalculate other days',()=>{
  const {hoursToMinutes,presence,samePresence}=require('../chat/employee-calendar.js');
  assert.equal(hoursToMinutes('8'),480);assert.equal(hoursToMinutes('7,5'),450);assert.equal(hoursToMinutes('24'),1440);
  for(const value of ['0','25','-1','abc','7.333'])assert.throws(()=>hoursToMinutes(value));
  const original=presence('2026-11',[{day:'2026-11-02',kind:'work',minutes:300}]);
  const days={...original,'2026-11-03':hoursToMinutes('8')};
  days['2026-11-03']=hoursToMinutes('6.5');assert.equal(days['2026-11-02'],300);assert.equal(days['2026-11-03'],390);
  assert.equal(samePresence(original,days),false);delete days['2026-11-03'];assert.equal(samePresence(original,days),true);
});
test('Applying usual hours replaces selected-day exceptions without selecting new dates or mutating saved values',()=>{
  const {applyUsualHours}=require('../chat/employee-calendar.js');
  const saved={'2026-11-02':480,'2026-11-03':300};
  const draft=applyUsualHours(saved,'7.5');
  assert.deepEqual(draft,{'2026-11-02':450,'2026-11-03':450});
  assert.equal(Object.values(draft).reduce((a,b)=>a+b,0),900);
  assert.deepEqual(saved,{'2026-11-02':480,'2026-11-03':300});
  assert.deepEqual(applyUsualHours({},'8'),{});assert.throws(()=>applyUsualHours(saved,'25'));
});
test('Day and week periods navigate across month/year boundaries with Monday-first weeks',()=>{
  const {period,shiftDay}=require('../chat/employee-calendar.js');
  assert.deepEqual(period('2026-12','day','2026-12-05').dates,['2026-12-05']);
  assert.deepEqual(period('2026-12','week','2026-12-01').dates,['2026-11-30','2026-12-01','2026-12-02','2026-12-03','2026-12-04','2026-12-05','2026-12-06']);
  assert.equal(period('2027-01','week','2027-01-01').dates[0],'2026-12-28');
  assert.equal(shiftDay('2024-02-28',1),'2024-02-29');assert.equal(shiftDay('2024-02-29',1),'2024-03-01');
  assert.equal(shiftDay('2000-01-01',-1),null);assert.equal(shiftDay('2099-12-31',1),null);
  assert.throws(()=>period('2026-02','day','2026-02-30'));
});
test('Changing the visible period never filters the monthly attendance draft or global expenses into a day',()=>{
  const {period,mileage}=require('../chat/employee-calendar.js');const days={'2026-12-01':480,'2026-12-17':450};
  for(const view of ['day','week','month']){period('2026-12',view,'2026-12-01');assert.equal(Object.values(days).reduce((a,b)=>a+b,0),930);}
  const rows=[{kind:'kilometres',day:'2026-12-01',quantity:'5.25',unit_cents:40},{kind:'kilometres',day:'2026-12-01',quantity:'2.25',unit_cents:40},{kind:'kilometres',month:'2026-12',quantity:'100',unit_cents:40}];
  assert.deepEqual(mileage(rows,'2026-12-01'),{quantity:7.5,unit_cents:40,mixed:false});
  assert.equal(mileage([...rows,{kind:'kilometres',day:'2026-12-01',quantity:'1',unit_cents:50}],'2026-12-01').mixed,true);
});
test('Weekday rules prefill Monday and Tuesday independently without recording presence',()=>{
  const {weekdayDefaults}=require('../chat/employee-calendar.js');
  const employee={default_daily_minutes:480,default_daily_kilometres:'10',weekday_defaults:[{weekday:0,minutes:240,kilometres:'12'},{weekday:1,minutes:120,kilometres:'4'},{weekday:6,minutes:0,kilometres:'0'}]};
  assert.deepEqual(weekdayDefaults(employee,'2026-12-07'),{minutes:240,kilometres:12});
  assert.deepEqual(weekdayDefaults(employee,'2026-12-08'),{minutes:120,kilometres:4});
  assert.deepEqual(weekdayDefaults(employee,'2026-12-06'),{minutes:0,kilometres:0});
});
test('Daily save rebases the month while keeping other pending dates and journeys unsaved',()=>{
  const {rebaseAfterDay}=require('../chat/employee-calendar.js');
  const state={original:{'2026-12-01':60},days:{'2026-12-01':60,'2026-12-02':120},mileageUpdates:{'2026-12-01':{quantity:'5'},'2026-12-02':{quantity:'8'}},autoMileage:{'2026-12-02':true}};
  const rebased=rebaseAfterDay(state,{month:'2026-12',fingerprint:'new',time_entries:[{day:'2026-12-01',kind:'work',minutes:90}]},'2026-12-01');
  assert.deepEqual(rebased.original,{'2026-12-01':90});assert.deepEqual(rebased.days,{'2026-12-01':90,'2026-12-02':120});
  assert.deepEqual(Object.keys(rebased.mileageUpdates),['2026-12-02']);assert.equal(rebased.fingerprint,'new');
});
