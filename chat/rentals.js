/* Rental records stay on the server; never store personal information in localStorage. */
(async () => {
  if (!['/applications/rentals', '/applications/it'].includes(location.pathname)) return;
  const section = document.createElement('section'); section.className = 'rentals-panel';
  const conversation = document.querySelector('.conversation-area');
  conversation.before(section);
  const tabs = document.querySelector('.application-tabs');
  const nav = document.createElement('div'); nav.className = 'rental-tabs';
  const rentalTab = document.createElement('button'); rentalTab.type = 'button'; rentalTab.textContent = window.WorkLanguage.t('Rentals & receipts');
  const dashboardTab = document.createElement('button'); dashboardTab.type='button';dashboardTab.textContent=window.WorkLanguage.t('Dashboard');
  const taxTab = document.createElement('button');taxTab.type='button';taxTab.textContent=window.WorkLanguage.t('Tax preparation');
  const chatTab = document.createElement('button'); chatTab.type = 'button'; chatTab.textContent = 'Conversations';
  nav.append(dashboardTab,rentalTab,taxTab,chatTab); tabs.replaceChildren(nav);
  let activeView=new URLSearchParams(location.search).get('view') || (new URLSearchParams(location.search).has('conversation')?'conversation':'dashboard');
  function showView(view) {
    activeView=view;const visible=view!=='conversation';
    section.hidden = !visible; conversation.hidden = visible;
    for(const [button,name] of [[dashboardTab,'dashboard'],[rentalTab,'records'],[taxTab,'tax'],[chatTab,'conversation']])button.setAttribute('aria-selected',String(name===view));
    document.querySelector('.settings-popover').hidden = visible;
    document.querySelector('#new-chat').hidden = visible;
    document.querySelector('#saved-conversations').hidden = visible;
    if(section.querySelector('#rental-records')){
      section.querySelector('#rental-records').hidden=view!=='records';
      section.querySelector('#rental-finance').hidden=!['dashboard','tax'].includes(view);
      section.querySelector('#income-tax-notes').hidden=view!=='tax';
      section.querySelector('#rental-add').hidden=view!=='records';
      renderIncomeChart();
    }
  }
  rentalTab.addEventListener('click', () => showView('records'));
  chatTab.addEventListener('click', () => showView('conversation'));
  dashboardTab.addEventListener('click',()=>showView('dashboard'));taxTab.addEventListener('click',()=>showView('tax'));
  showView(activeView);
  let token = '', data, editId = null, busy = false, workspaceId = '', financeYear=null,paymentEdit=null,currentIncomeSummary=null,chartGrouping='received';
  let requestedWorkspace=new URLSearchParams(location.search).get('workspace');
  const query = id => section.querySelector(id);
  const money = cents => (cents / 100).toLocaleString('fr-FR', {style:'currency',currency:'EUR'});
  function note(text, error = false) {
    query('#rental-error').hidden = !error; query('#rental-error').textContent = error ? text : '';
    query('#rental-status').textContent = error ? '' : text;
  }
  async function api(path, method = 'GET', body, pdf = false) {
    const response = await fetch('/api/rentals' + path, {method,cache:'no-store',headers: {
      'X-CSRF-Token':token, ...(workspaceId ? {'X-Rental-Workspace':workspaceId} : {}), ...(body ? {'Content-Type':'application/json'} : {})}, ...(body ? {body:JSON.stringify(body)} : {})});
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw new Error(typeof error.detail === 'string' ? error.detail : 'Please check the entered information and try again.');
    }
    if(pdf){const blob=await response.blob();const name=response.headers.get('content-disposition')?.match(/filename="([^"]+)"/);if(name)blob.downloadName=name[1];return blob;}
    return response.status === 204 ? null : response.json();
  }
  async function action(run) {
    if (busy) return; busy = true;
    const buttons = [...section.querySelectorAll('button')]; const states = buttons.map(x => x.disabled);
    query('#rental-workspace').disabled = true;
    query('#income-year').disabled = true;
    query('#income-month-basis').disabled = true;
    buttons.forEach(x => x.disabled = true); note('Working…');
    try { await run(); } catch (error) { note(error.message, true); }
    finally { buttons.forEach((x,i) => x.disabled = states[i]); query('#rental-workspace').disabled = false;query('#income-year').disabled=false; busy = false;renderIncomeChart(); }
  }
  function element(tag, text, cls) { const e=document.createElement(tag); if(text !== undefined) e.textContent=text; if(cls) e.className=cls; return e; }
  function button(text, fn) { const e=element('button',text);e.type='button';e.addEventListener('click',fn);return e; }
  function saveBlob(blob, name) { const url=URL.createObjectURL(blob);const a=element('a');a.href=url;a.download=blob.downloadName || name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),60000); }
  function cents(value) { const normalized=value.trim().replace(',','.'); if(!/^\d{1,7}(\.\d{1,2})?$/.test(normalized)) throw new Error('Enter a positive amount with at most two decimal places.'); const [whole,fraction='']=normalized.split('.'); return Number(whole)*100+Number(fraction.padEnd(2,'0')); }
  function openEditor(property) {
    editId=property?.id || null;const form=query('#rental-property-form');form.reset();
    query('#rental-editor-title').textContent=property ? 'Edit rental' : 'Add a rental';
    if(property){for(const key of ['label','address','tenant_name']) form.elements[key].value=property[key];form.elements.rent.value=(property.rent_cents/100).toFixed(2);form.elements.charges.value=(property.charges_cents/100).toFixed(2);}
    form.elements.country_code.value=property?.country_code || '';form.elements.rental_type.value=property?.rental_type || 'unspecified';form.elements.tax_regime.value=property?.tax_regime || 'unspecified';
    query('#rental-editor').hidden=false;form.elements.label.focus();
  }
  async function refreshLibrary(){
    const library=await api('/template-library');const list=query('#receipt-template-list');list.replaceChildren();
    for(const template of library.templates){const card=element('article',undefined,'rental-card');card.append(element('h3',template.title),element('p',template.description,'muted'));
      const details=element('details');details.append(element('summary','Preview wording'),element('pre',template.content,'receipt-template-text'));card.append(details);
      card.append(button('Use this template',()=>{const form=query('#landlord-form');form.elements.receipt_template.value=template.content;form.elements.signature_enabled.checked=template.signature_enabled;query('#landlord-details').open=true;form.querySelector('details').open=true;note('Template copied for review. Save landlord & template to apply it to future receipts.');form.scrollIntoView({block:'center',behavior:'smooth'});}));list.append(card);
    }
    query('#receipt-proposal-controls').hidden=!library.can_propose;
    const own=query('#receipt-own-proposals');own.replaceChildren();for(const proposal of library.proposals)own.append(element('p',proposal.title+' · '+proposal.status,'muted'));
    query('#receipt-review-controls').hidden=!library.can_review;
    const queue=query('#receipt-review-list');queue.replaceChildren();
    for(const proposal of library.review_queue){const card=element('article',undefined,'rental-card');card.append(element('h3',proposal.title+' · '+proposal.status),element('p',proposal.description),element('pre',proposal.content,'receipt-template-text'),element('p',proposal.signature_enabled?'Includes blank signature area':'No signature area','muted'));
      const controls=element('div',undefined,'rental-actions');
      if(proposal.status==='pending'){const checked=element('input');checked.type='checkbox';const label=element('label',undefined,'rental-check');label.append(checked,element('span','I reviewed all text and confirm it contains no personal data or signature.'));card.append(label);
        controls.append(button('Publish generic template',()=>{if(!checked.checked){note('Review and confirm the full proposal before publishing.',true);return;}action(async()=>{await api('/template-library/proposals/'+proposal.id+'/review','POST',{decision:'publish',no_personal_data_confirmed:true});await refreshLibrary();note('Generic template published in the library.');});}),button('Reject',()=>action(async()=>{await api('/template-library/proposals/'+proposal.id+'/review','POST',{decision:'reject'});await refreshLibrary();note('Proposal rejected.');})));
      }else controls.append(button('Withdraw from library',()=>{if(confirm('Withdraw this template? Previously saved workspace copies and issued receipts remain unchanged.'))action(async()=>{await api('/template-library/proposals/'+proposal.id+'/review','POST',{decision:'withdraw'});await refreshLibrary();note('Template withdrawn.');});}));
      card.append(controls);queue.append(card);
    }
  }
  function openIncome(entry) {
    paymentEdit=entry || null;const form=query('#income-form');form.reset();
    const selector=form.elements.property_id;selector.replaceChildren();
    for(const property of data.properties)selector.add(new Option(property.label,property.id));
    if(!selector.options.length){note('Add a rental in Rentals & receipts first.',true);return;}
    if(entry)selector.value=entry.property_id;
    selector.disabled=!!entry;form.elements.month.disabled=!!entry;
    form.elements.month.value=entry?.month || data.current_month;form.elements.paid_on.max=data.today;
    form.elements.paid_on.value=entry?.paid_on || '';
    const property=data.properties.find(x=>x.id===selector.value);
    form.elements.rent.value=((entry?.rent_cents ?? property.rent_cents)/100).toFixed(2);
    form.elements.charges.value=((entry?.charges_cents ?? property.charges_cents)/100).toFixed(2);
    form.elements.note.value=entry?.note || '';form.elements.reason.required=!!entry;
    query('#income-correction-label').hidden=!entry;query('#income-editor-title').textContent=entry?'Correct recorded payment':'Record a monthly payment';
    query('#income-editor').hidden=false;form.scrollIntoView({block:'center',behavior:'smooth'});
  }
  function renderIncomeChart() {
    if(!currentIncomeSummary)return;
    const selector=query('#income-month-basis');const supportsRental=Array.isArray(currentIncomeSummary.rental_months);
    const grouping=activeView==='tax'||!supportsRental?'received':chartGrouping;
    selector.options[1].disabled=!supportsRental;
    selector.value=grouping;selector.disabled=activeView==='tax'||busy;
    const chartYear=currentIncomeSummary.year;
    const rental=grouping==='rental';
    query('#income-chart-title').textContent=rental?'Gross by rental month':'Gross by month received';
    query('#income-chart-note').textContent=rental
      ? 'Payments received in '+chartYear+', grouped by the rental period they cover. Periods outside '+chartYear+' are included when applicable. Annual totals and exports still use the date received.'
      : (activeView==='tax'?'Tax preparation always uses the actual date received. ':'')+'Payments received in '+chartYear+', grouped by the month money was received, even when the rent relates to another month.';
    const months=rental?currentIncomeSummary.rental_months:currentIncomeSummary.months;
    const chart=query('#income-chart');chart.replaceChildren();const max=Math.max(1,...months.map(x=>x.gross_cents));
    for(const month of months){const row=element('div',undefined,'income-month');const meter=element('meter');meter.min=0;meter.max=max;meter.value=month.gross_cents;meter.setAttribute('aria-label',month.month+': '+money(month.gross_cents));row.append(element('span',month.month),meter,element('span',money(month.gross_cents)));chart.append(row);}
  }
  async function refreshIncome() {
    if(financeYear===null)financeYear=Number(data.today.slice(0,4));
    query('#income-year').value=financeYear;
    const summary=await api('/income?year='+financeYear);
    currentIncomeSummary=summary;
    const totals=query('#income-totals');totals.replaceChildren();
    for(const [label,value] of [['Rent received',money(summary.totals.rent_cents)],['Charges received',money(summary.totals.charges_cents)],['Gross received',money(summary.totals.gross_cents)],['Recorded payments',String(summary.entries.length)]]){
      const card=element('div',undefined,'rental-card');card.append(element('p',label,'muted'),element('h3',value));totals.append(card);
    }
    const warning=query('#income-warning');warning.hidden=!summary.unlinked_receipts;
    warning.textContent=summary.unlinked_receipts+' receipt(s) could not be matched to the register. Reconcile them before using this total.';
    renderIncomeChart();
    const table=element('table',undefined,'income-table');const head=element('thead');const header=element('tr');for(const label of ['Rental','Country','Type / regime','Rent','Charges','Gross']){const th=element('th',label);th.scope='col';header.append(th);}head.append(header);table.append(head);const body=element('tbody');
    for(const property of summary.properties){if(!property.active&&!property.payments)continue;const row=element('tr');for(const text of [property.label,property.country_code || 'Not specified',property.rental_type+' / '+property.tax_regime,money(property.rent_cents),money(property.charges_cents),money(property.gross_cents)])row.append(element('td',text));body.append(row);}table.append(body);query('#income-by-property').replaceChildren(table);
    const micro=summary.properties.filter(x=>x.country_code==='FR'&&x.rental_type==='furnished'&&x.tax_regime==='micro_bic');
    query('#income-tax-summary').textContent=micro.length ? 'France · furnished · micro-BIC: '+money(micro.reduce((sum,x)=>sum+x.gross_cents,0))+' recorded gross receipts (rent + charges) for '+financeYear+'. Other rental classifications remain listed separately below.' : 'Set each rental’s country, type and optional regime in Rentals & receipts. No tax regime is assumed.';
    query('#income-evidence').textContent=summary.receipt_backed+' linked to saved receipts · '+summary.manual+' manually confirmed. These totals cover only what has been recorded.';
    const entries=query('#income-entries');entries.replaceChildren();if(!summary.entries.length)entries.append(element('p','No payments recorded for this year. Add historical payments without issuing old receipts.','muted'));
    for(const entry of summary.entries){const row=element('div',undefined,'rental-receipt-row');const text=element('div');text.append(element('p',entry.property_name+' · '+money(entry.total_cents)),element('small','Rental month '+entry.month+' · Received '+entry.paid_on+' · '+(entry.receipt_id?'Saved receipt':'Manual confirmation')));row.append(text);if(!entry.receipt_id){const controls=element('div',undefined,'rental-actions');controls.append(button(window.WorkLanguage.t('Generate receipt'),()=>{
      const address=entry.rental_address || data.properties.find(x=>x.id===entry.property_id)?.address;
      const details=entry.property_name+' · '+entry.tenant_name+'\nRental month: '+entry.month+'\nPayment received: '+entry.paid_on+'\nRent: '+money(entry.rent_cents)+' · Charges: '+money(entry.charges_cents)+'\nTotal: '+money(entry.total_cents)+(address?'\nAddress: '+address:'\nThe current stored rental address will be used.');
      if(confirm('Generate the receipt from this confirmed payment?\n\n'+details+'\n\nPlease review these details. Landlord details and wording come from the workspace template.'))action(async()=>{
        const result=await api('/income/'+entry.id+'/receipt','POST',{revision:entry.revision,payment_confirmed:true});
        saveBlob(await api('/receipts/'+result.id+'/pdf','GET',null,true),'quittance-'+entry.month+'.pdf');
        await refresh();note(result.existing?'Original receipt downloaded. No duplicate was created.':'Receipt generated from the recorded payment. Income totals are unchanged.');
      });
    }));if(data.properties.some(x=>x.id===entry.property_id))controls.append(button(window.WorkLanguage.t('Edit'),()=>openIncome(entry)));controls.append(button(window.WorkLanguage.t('Remove'),()=>{const reason=prompt('Reason for removing this payment (the audit record will be kept):');if(reason?.trim())action(async()=>{await api('/income/'+entry.id+'/void','POST',{revision:entry.revision,reason:reason.trim()});await refreshIncome();note('Payment removed from the totals; audit retained.');});}));row.append(controls);}else{row.append(button('Download receipt',()=>action(async()=>{saveBlob(await api('/receipts/'+entry.receipt_id+'/pdf','GET',null,true),'quittance-'+entry.month+'.pdf');note('Original receipt downloaded.');})));}entries.append(row);}
  }
  async function refresh() {
    const spaces=await api('/workspaces');if(requestedWorkspace){if(!spaces.workspaces.some(x=>x.id===requestedWorkspace))throw Error('This workspace is no longer accessible.');workspaceId=requestedWorkspace;requestedWorkspace=null;}
    if(!spaces.workspaces.some(x=>x.id===workspaceId))workspaceId=spaces.workspaces[0]?.id || '';
    const selector=query('#rental-workspace');selector.replaceChildren();
    for(const entry of spaces.workspaces)selector.add(new Option(entry.name+(entry.role==='owner'?' · Owner':''),entry.id));
    selector.value=workspaceId;
    const invitations=query('#rental-invitations');invitations.replaceChildren();
    for(const invitation of spaces.invitations){const row=element('div',undefined,'rental-receipt-row');row.append(element('p','You are invited to '+invitation.name),button('Accept invitation',()=>action(async()=>{const result=await api('/invitations/'+invitation.id+'/accept','POST');workspaceId=result.workspace_id;await refresh();note('Invitation accepted. You are viewing the shared workspace.');})));invitations.append(row);}
    const sharing=await api('/sharing');query('#rental-workspace-name').textContent=sharing.name;
    query('#rental-owner-controls').hidden=sharing.role!=='owner';query('#rental-workspace-form').elements.name.value=sharing.name;
    const members=query('#rental-members');members.replaceChildren();
    for(const member of sharing.members){const row=element('div',undefined,'rental-receipt-row');row.append(element('p',member.name+' · '+member.role));if(sharing.role==='owner'&&member.role!=='owner')row.append(button('Remove access',()=>{if(confirm('Remove this member’s access to this workspace?'))action(async()=>{await api('/sharing/members/'+member.id,'DELETE');await refresh();note('Access removed.');});}));members.append(row);}
    const pending=query('#rental-pending-invites');pending.replaceChildren();
    for(const invitation of sharing.invitations){const row=element('div',undefined,'rental-receipt-row');row.append(element('p',invitation.email+' · Pending'),button('Cancel invitation',()=>action(async()=>{await api('/sharing/invitations/'+invitation.id,'DELETE');await refresh();note('Invitation cancelled.');})));pending.append(row);}
    data=await api('');const f=query('#landlord-form');
    for(const key of ['landlord_name','landlord_address','receipt_template']) f.elements[key].value=data.profile[key];
    f.elements.signature_enabled.checked=data.profile.signature_enabled!==false;
    query('#landlord-details').open=!data.profile.landlord_name;
    query('#rental-fields').textContent='Available fields: '+data.template_fields.map(x=>'{'+x+'}').join(' ');
    query('#rental-example-name').textContent=data.profile.example_name ? 'Saved example: '+data.profile.example_name : 'No example saved. The standard template is ready to use.';
    const grid=query('#rental-properties');grid.replaceChildren();
    if(!data.properties.length){const empty=element('div',undefined,'rental-empty');empty.append(element('h3','Your first rental starts here'),element('p','Save the landlord details, then add each apartment and its tenant.','muted'));grid.append(empty);}
    for(const property of data.properties){
      const card=element('article',undefined,'rental-card');card.append(element('h3',property.label),element('p',property.address,'muted'),element('p',property.tenant_name));
      card.append(element('p',money(property.rent_cents+property.charges_cents),'rental-amount'),element('p',`${money(property.rent_cents)} rent + ${money(property.charges_cents)} charges / month`,'muted'));
      const actions=element('div',undefined,'rental-actions');actions.append(button('Edit details',()=>openEditor(property)),button('Archive',()=>{if(confirm('Archive this rental? Existing receipts will be kept.')) action(async()=>{await api('/properties/'+property.id,'DELETE');await refresh();note('Rental archived.');});}));card.append(actions);
      const form=element('form',undefined,'rental-payment');
      const month=element('input');month.type='month';month.required=true;month.value=data.current_month;
      const paid=element('input');paid.type='date';paid.required=true;paid.max=data.today;
      for(const [text,input] of [['Rental month',month],['Actual payment date',paid]]){const label=element('label',text);label.append(input);form.append(label);}
      const check=element('input');check.type='checkbox';check.required=true;
      const confirmation=element('label',undefined,'rental-check');confirmation.append(check,element('span',`I confirm full payment of the rent and charges (${money(property.rent_cents+property.charges_cents)}) for this month.`));form.append(confirmation);
      const payload=()=>({month:month.value,paid_on:paid.value,payment_confirmed:check.checked});
      const row=element('div',undefined,'rental-actions');
      row.append(button('Preview PDF',()=>{if(form.reportValidity())action(async()=>{const blob=await api('/properties/'+property.id+'/preview','POST',payload(),true);saveBlob(blob,'apercu-quittance.pdf');note('Preview downloaded. Nothing has been issued or saved.');});}));
      const issue=element('button','Generate receipt','primary');issue.type='submit';row.append(issue);form.append(row);
      form.addEventListener('submit',event=>{event.preventDefault();action(async()=>{const result=await api('/properties/'+property.id+'/receipts','POST',payload());const blob=await api('/receipts/'+result.id+'/pdf','GET',null,true);saveBlob(blob,'quittance-'+month.value+'.pdf');await refresh();note(result.existing ? 'Original saved receipt downloaded. No duplicate was created.' : 'Receipt saved privately and downloaded.');});});card.append(form);grid.append(card);
    }
    const history=query('#rental-receipts');history.replaceChildren();
    if(!data.receipts.length)history.append(element('p','Your generated receipts will appear here.','muted'));
    for(const receipt of data.receipts){const row=element('div',undefined,'rental-receipt-row');const title=element('div');title.append(element('p',receipt.property_name+' · '+receipt.month),element('small',money(receipt.total_cents)+' · Paid '+receipt.paid_on+' · Generated by '+receipt.issued_by));row.append(title,button('Download PDF',()=>action(async()=>{saveBlob(await api('/receipts/'+receipt.id+'/pdf','GET',null,true),'quittance-'+receipt.month+'.pdf');note('Saved receipt downloaded.');})));history.append(row);}
    await refreshIncome();await refreshLibrary();showView(activeView);
  }
  try {
    const html=await fetch('/assets/rentals-panel.html',{cache:'no-store'});if(!html.ok)throw new Error('Rental workspace unavailable');section.innerHTML=await html.text();
    const auth=await fetch('/auth/me',{cache:'no-store'}).then(r=>r.json());
    if(auth.mode!=='oidc'){note('Sign in to manage your private rentals.',true);return;}
    token=auth.csrf_token;
    workspaceId=auth.user.id;
    if(!auth.departments.includes('it')){note('You do not have access to My Rentals.',true);return;}
    query('#rental-workspace').addEventListener('change',()=>action(async()=>{workspaceId=query('#rental-workspace').value;editId=null;paymentEdit=null;query('#rental-editor').hidden=true;query('#income-editor').hidden=true;await refresh();note('Workspace changed.');}));
    query('#income-year').addEventListener('change',()=>{if(query('#income-year').reportValidity())action(async()=>{financeYear=Number(query('#income-year').value);await refreshIncome();note('Annual summary updated.');});});
    query('#income-month-basis').addEventListener('change',()=>{chartGrouping=query('#income-month-basis').value;renderIncomeChart();});
    query('#income-add').addEventListener('click',()=>openIncome());query('#income-cancel').addEventListener('click',()=>{query('#income-editor').hidden=true;paymentEdit=null;});
    query('#income-export').addEventListener('click',()=>action(async()=>{saveBlob(await api('/income.csv?year='+financeYear,'GET',null,true),'rental-income-'+financeYear+'.csv');note('Recorded income exported. Reconcile it before preparing your return.');}));
    query('#income-form').elements.property_id.addEventListener('change',()=>{const form=query('#income-form');const property=data.properties.find(x=>x.id===form.elements.property_id.value);if(property){form.elements.rent.value=(property.rent_cents/100).toFixed(2);form.elements.charges.value=(property.charges_cents/100).toFixed(2);}});
    query('#income-form').addEventListener('submit',event=>{event.preventDefault();action(async()=>{const form=event.target;const value={month:form.elements.month.value,paid_on:form.elements.paid_on.value,rent_cents:cents(form.elements.rent.value),charges_cents:cents(form.elements.charges.value),payment_confirmed:form.elements.payment_confirmed.checked,note:form.elements.note.value,revision:paymentEdit?.revision || 0};if(paymentEdit)value.reason=form.elements.reason.value;await api('/properties/'+form.elements.property_id.value+'/income'+(paymentEdit?'/'+paymentEdit.id:''),paymentEdit?'PUT':'POST',value);financeYear=Number(value.paid_on.slice(0,4));paymentEdit=null;query('#income-editor').hidden=true;await refreshIncome();note('Confirmed payment saved. No receipt was generated.');});});
    query('#rental-workspace-form').addEventListener('submit',event=>{event.preventDefault();action(async()=>{await api('/sharing','PUT',{name:event.target.elements.name.value});await refresh();note('Workspace name saved.');});});
    query('#rental-invite-form').addEventListener('submit',event=>{event.preventDefault();action(async()=>{await api('/sharing/invitations','POST',{email:event.target.elements.email.value});event.target.reset();await refresh();query('#rental-sharing').open=true;note('Invitation created. The recipient can accept it in My Rentals after signing in.');});});
    query('#rental-add').addEventListener('click',()=>openEditor());
    query('#rental-cancel-edit').addEventListener('click',()=>{query('#rental-editor').hidden=true;});
    query('#receipt-copy-draft').addEventListener('click',()=>{const proposal=query('#receipt-proposal-form');const current=query('#landlord-form');proposal.elements.content.value=current.elements.receipt_template.value;proposal.elements.signature_enabled.checked=current.elements.signature_enabled.checked;proposal.elements.no_personal_data_confirmed.checked=false;note('Review this proposal and replace every remaining personal detail with placeholders before submitting.');});
    query('#receipt-proposal-form').addEventListener('submit',event=>{event.preventDefault();action(async()=>{const f=event.target;await api('/template-library/proposals','POST',{title:f.elements.title.value,description:f.elements.description.value,content:f.elements.content.value,signature_enabled:f.elements.signature_enabled.checked,no_personal_data_confirmed:f.elements.no_personal_data_confirmed.checked});f.reset();await refreshLibrary();query('#receipt-library').open=true;note('Proposal saved for Work administrator review. It is not published yet.');});});
    query('#landlord-form').addEventListener('submit',event=>{event.preventDefault();action(async()=>{const f=event.target;await api('/profile','PUT',Object.fromEntries(['landlord_name','landlord_address','receipt_template'].map(k=>[k,f.elements[k].value]).concat([['signature_enabled',f.elements.signature_enabled.checked]])));await refresh();note('Landlord and template saved.');});});
    query('#rental-property-form').addEventListener('submit',event=>{event.preventDefault();action(async()=>{const f=event.target;const value={label:f.elements.label.value,address:f.elements.address.value,tenant_name:f.elements.tenant_name.value,rent_cents:cents(f.elements.rent.value),charges_cents:cents(f.elements.charges.value),country_code:f.elements.country_code.value,rental_type:f.elements.rental_type.value,tax_regime:f.elements.tax_regime.value};await api('/properties'+(editId ? '/'+editId : ''),editId ? 'PUT' : 'POST',value);query('#rental-editor').hidden=true;await refresh();note('Rental saved.');});});
    query('#rental-example-upload').addEventListener('click',()=>action(async()=>{const file=query('#rental-example-file').files[0];if(!file||file.size>2*1024*1024)throw new Error('Choose a PDF or text file up to 2 MB.');const bytes=new Uint8Array(await file.arrayBuffer());let binary='';for(let i=0;i<bytes.length;i+=8192)binary+=String.fromCharCode(...bytes.subarray(i,i+8192));await api('/example','POST',{filename:file.name,content_base64:btoa(binary)});await refresh();query('#landlord-details').open=true;note('Example saved privately. You can now prepare its wording.');}));
    query('#rental-example-draft').addEventListener('click',()=>action(async()=>{const model=query('#rental-example-model').value;if(!model)throw new Error('No external assistant is available. You can edit the standard wording instead.');const result=await api('/template/draft','POST',{model});query('#landlord-form').elements.receipt_template.value=result.template;query('#landlord-form details').open=true;note('Draft prepared. Review every line, remove old personal details, then save the template.');}));
    await refresh();
    const options=await fetch('/applications/rentals/options',{cache:'no-store'}).then(r=>r.json());for(const item of options.models||[])if(item.external)query('#rental-example-model').add(new Option(item.id.includes('openai')?'OpenAI · Mini':item.id.includes('claude')?'Claude · Haiku':item.id,item.id));
    note('Only members of this workspace can access these rental details.');
  } catch(error) { if(query('#rental-error'))note(error.message,true);else section.textContent='Rental workspace unavailable. Please reload the page.'; }
})();
