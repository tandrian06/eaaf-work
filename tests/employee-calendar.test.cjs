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
