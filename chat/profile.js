(async()=>{
  const q=id=>document.querySelector(id);let csrf='',busy=false;
  function notice(text,error=false){q('#profile-error').hidden=!error;q('#profile-error').textContent=error?text:'';q('#profile-status').textContent=error?'':text;}
  async function api(path,method='GET',body){const r=await fetch(path,{method,cache:'no-store',headers:{'X-CSRF-Token':csrf,...(body?{'Content-Type':'application/json'}:{})},...(body?{body:JSON.stringify(body)}:{})});if(!r.ok){const e=await r.json().catch(()=>({}));throw new Error(typeof e.detail==='string'?e.detail:'Please check the image and try again.');}return r.status===204?null:r.json();}
  async function action(run){if(busy)return;busy=true;const buttons=[...document.querySelectorAll('button')];buttons.forEach(b=>b.disabled=true);try{await run();}catch(e){notice(e.message,true);}finally{buttons.forEach(b=>b.disabled=false);busy=false;}}
  async function refresh(){const profile=await api('/api/profile');q('#profile-name').textContent=profile.display_name;q('#profile-email').textContent=profile.email || '';q('#profile-saved-signature').hidden=!profile.signature.saved;q('#profile-use-signature').checked=profile.signature.use_for_receipts;if(profile.signature.saved)q('#profile-signature-image').src='/api/profile/signature?v='+Date.now();}
  async function save(base64){await api('/api/profile/signature','POST',{content_base64:base64,use_for_receipts:q('#profile-use-signature').checked});await refresh();notice('Signature saved privately for your account.');}
  const canvas=q('#profile-signature-canvas'),ctx=canvas.getContext('2d');let drawing=false;
  function clear(){ctx.fillStyle='white';ctx.fillRect(0,0,canvas.width,canvas.height);ctx.strokeStyle='#183c62';ctx.lineWidth=4;ctx.lineCap='round';ctx.lineJoin='round';}
  function point(event){const r=canvas.getBoundingClientRect();return[(event.clientX-r.left)*canvas.width/r.width,(event.clientY-r.top)*canvas.height/r.height];}
  canvas.addEventListener('pointerdown',event=>{event.preventDefault();drawing=true;canvas.setPointerCapture(event.pointerId);ctx.beginPath();ctx.moveTo(...point(event));});
  canvas.addEventListener('pointermove',event=>{if(drawing){event.preventDefault();ctx.lineTo(...point(event));ctx.stroke();}});
  for(const name of ['pointerup','pointercancel','lostpointercapture'])canvas.addEventListener(name,()=>{drawing=false;});clear();
  q('#profile-clear-drawing').addEventListener('click',clear);
  q('#profile-save-drawing').addEventListener('click',()=>action(()=>save(canvas.toDataURL('image/png').split(',')[1])));
  q('#profile-upload-signature').addEventListener('click',()=>action(async()=>{const file=q('#profile-signature-file').files[0];if(!file||file.size>512000)throw new Error('Choose a PNG or JPEG up to 500 KB.');const bytes=new Uint8Array(await file.arrayBuffer());let binary='';for(let i=0;i<bytes.length;i+=8192)binary+=String.fromCharCode(...bytes.subarray(i,i+8192));await save(btoa(binary));}));
  q('#profile-save-settings').addEventListener('click',()=>action(async()=>{await api('/api/profile/signature/settings','PUT',{use_for_receipts:q('#profile-use-signature').checked});await refresh();notice('Signature preference saved.');}));
  q('#profile-delete-signature').addEventListener('click',()=>{if(confirm('Delete your saved signature? Already issued PDFs remain unchanged.'))action(async()=>{await api('/api/profile/signature','DELETE');await refresh();notice('Saved signature deleted.');});});
  q('#profile-sign-out').addEventListener('click',()=>action(async()=>{const result=await api('/auth/logout','POST');location.assign(result.logout_url);}));
  try{const response=await fetch('/auth/me',{cache:'no-store'});if(response.status===401){location.assign('/auth/login?return_to=%2Fprofile');return;}const identity=await response.json();if(identity.mode!=='oidc')throw new Error('Sign in to open My profile.');csrf=identity.csrf_token;await refresh();}catch(e){notice(e.message,true);}
})();
