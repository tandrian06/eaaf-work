/* Rental records stay on the server; never store personal information in localStorage. */
(async () => {
  if (!['/applications/rentals', '/applications/it'].includes(location.pathname)) return;
  const section = document.createElement('section'); section.className = 'rentals-panel';
  const conversation = document.querySelector('.conversation-area');
  conversation.before(section);
  const tabs = document.querySelector('.application-tabs');
  const nav = document.createElement('div'); nav.className = 'rental-tabs';
  const rentalTab = document.createElement('button'); rentalTab.type = 'button'; rentalTab.textContent = 'Rentals & receipts';
  const chatTab = document.createElement('button'); chatTab.type = 'button'; chatTab.textContent = 'Conversations';
  nav.append(rentalTab, chatTab); tabs.replaceChildren(nav);
  function showRentals(visible) {
    section.hidden = !visible; conversation.hidden = visible;
    rentalTab.setAttribute('aria-selected', String(visible)); chatTab.setAttribute('aria-selected', String(!visible));
    document.querySelector('.settings-popover').hidden = visible;
    document.querySelector('#new-chat').hidden = visible;
    document.querySelector('#saved-conversations').hidden = visible;
  }
  rentalTab.addEventListener('click', () => showRentals(true));
  chatTab.addEventListener('click', () => showRentals(false));
  showRentals(!new URLSearchParams(location.search).has('conversation'));
  let token = '', data, editId = null, busy = false, workspaceId = '';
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
    return pdf ? response.blob() : response.status === 204 ? null : response.json();
  }
  async function action(run) {
    if (busy) return; busy = true;
    const buttons = [...section.querySelectorAll('button')]; const states = buttons.map(x => x.disabled);
    query('#rental-workspace').disabled = true;
    buttons.forEach(x => x.disabled = true); note('Working…');
    try { await run(); } catch (error) { note(error.message, true); }
    finally { buttons.forEach((x,i) => x.disabled = states[i]); query('#rental-workspace').disabled = false; busy = false; }
  }
  function element(tag, text, cls) { const e=document.createElement(tag); if(text !== undefined) e.textContent=text; if(cls) e.className=cls; return e; }
  function button(text, fn) { const e=element('button',text);e.type='button';e.addEventListener('click',fn);return e; }
  function saveBlob(blob, name) { const url=URL.createObjectURL(blob);const a=element('a');a.href=url;a.download=name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),60000); }
  function cents(value) { const normalized=value.trim().replace(',','.'); if(!/^\d{1,7}(\.\d{1,2})?$/.test(normalized)) throw new Error('Enter a positive amount with at most two decimal places.'); const [whole,fraction='']=normalized.split('.'); return Number(whole)*100+Number(fraction.padEnd(2,'0')); }
  function openEditor(property) {
    editId=property?.id || null;const form=query('#rental-property-form');form.reset();
    query('#rental-editor-title').textContent=property ? 'Edit rental' : 'Add a rental';
    if(property){for(const key of ['label','address','tenant_name']) form.elements[key].value=property[key];form.elements.rent.value=(property.rent_cents/100).toFixed(2);form.elements.charges.value=(property.charges_cents/100).toFixed(2);}
    query('#rental-editor').hidden=false;form.elements.label.focus();
  }
  async function refresh() {
    const spaces=await api('/workspaces');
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
  }
  try {
    const html=await fetch('/assets/rentals-panel.html',{cache:'no-store'});if(!html.ok)throw new Error('Rental workspace unavailable');section.innerHTML=await html.text();
    const auth=await fetch('/auth/me',{cache:'no-store'}).then(r=>r.json());
    if(auth.mode!=='oidc'){note('Sign in to manage your private rentals.',true);return;}
    token=auth.csrf_token;
    workspaceId=auth.user.id;
    if(!auth.departments.includes('it')){note('You do not have access to My Rentals.',true);return;}
    query('#rental-workspace').addEventListener('change',()=>action(async()=>{workspaceId=query('#rental-workspace').value;editId=null;query('#rental-editor').hidden=true;await refresh();note('Workspace changed.');}));
    query('#rental-workspace-form').addEventListener('submit',event=>{event.preventDefault();action(async()=>{await api('/sharing','PUT',{name:event.target.elements.name.value});await refresh();note('Workspace name saved.');});});
    query('#rental-invite-form').addEventListener('submit',event=>{event.preventDefault();action(async()=>{await api('/sharing/invitations','POST',{email:event.target.elements.email.value});event.target.reset();await refresh();query('#rental-sharing').open=true;note('Invitation created. The recipient can accept it in My Rentals after signing in.');});});
    query('#rental-add').addEventListener('click',()=>openEditor());
    query('#rental-cancel-edit').addEventListener('click',()=>{query('#rental-editor').hidden=true;});
    query('#landlord-form').addEventListener('submit',event=>{event.preventDefault();action(async()=>{const f=event.target;await api('/profile','PUT',Object.fromEntries(['landlord_name','landlord_address','receipt_template'].map(k=>[k,f.elements[k].value])));await refresh();note('Landlord and template saved.');});});
    query('#rental-property-form').addEventListener('submit',event=>{event.preventDefault();action(async()=>{const f=event.target;const value={label:f.elements.label.value,address:f.elements.address.value,tenant_name:f.elements.tenant_name.value,rent_cents:cents(f.elements.rent.value),charges_cents:cents(f.elements.charges.value)};await api('/properties'+(editId ? '/'+editId : ''),editId ? 'PUT' : 'POST',value);query('#rental-editor').hidden=true;await refresh();note('Rental saved.');});});
    query('#rental-example-upload').addEventListener('click',()=>action(async()=>{const file=query('#rental-example-file').files[0];if(!file||file.size>2*1024*1024)throw new Error('Choose a PDF or text file up to 2 MB.');const bytes=new Uint8Array(await file.arrayBuffer());let binary='';for(let i=0;i<bytes.length;i+=8192)binary+=String.fromCharCode(...bytes.subarray(i,i+8192));await api('/example','POST',{filename:file.name,content_base64:btoa(binary)});await refresh();query('#landlord-details').open=true;note('Example saved privately. You can now prepare its wording.');}));
    query('#rental-example-draft').addEventListener('click',()=>action(async()=>{const model=query('#rental-example-model').value;if(!model)throw new Error('No external assistant is available. You can edit the standard wording instead.');const result=await api('/template/draft','POST',{model});query('#landlord-form').elements.receipt_template.value=result.template;query('#landlord-form details').open=true;note('Draft prepared. Review every line, remove old personal details, then save the template.');}));
    await refresh();
    const options=await fetch('/applications/rentals/options',{cache:'no-store'}).then(r=>r.json());for(const item of options.models||[])if(item.external)query('#rental-example-model').add(new Option(item.id.includes('openai')?'OpenAI · Mini':item.id.includes('claude')?'Claude · Haiku':item.id,item.id));
    note('Only members of this workspace can access these rental details.');
  } catch(error) { if(query('#rental-error'))note(error.message,true);else section.textContent='Rental workspace unavailable. Please reload the page.'; }
})();
