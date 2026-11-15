import {mountVoice} from './voice-input.js';
const app=window.ZhiApp;
const input=document.querySelector('#message-input');
let draftContext=null;
function draftKey(context=draftContext){return context?`zhi:chat-draft:${context.user}:${context.id??'new'}`:null;}
function saveDraft(){const key=draftKey();if(key)try{localStorage.setItem(key,input.value);}catch{}}
function selectDraft(event){saveDraft();draftContext=event.detail;input.value=localStorage.getItem(draftKey())||'';input.dispatchEvent(new Event('input',{bubbles:true}));}
window.addEventListener('zhi-chat-selected',selectDraft);
input.addEventListener('input',saveDraft);
window.addEventListener('zhi-chat-sent',e=>{const key=draftKey();if(key)localStorage.removeItem(key);if(e.detail?.wasNew&&draftContext)localStorage.removeItem(`zhi:chat-draft:${draftContext.user}:new`);});
window.addEventListener('workspace-user',e=>{saveDraft();draftContext=e.detail?.userid?{user:e.detail.userid,id:null}:null;input.value=draftContext?(localStorage.getItem(draftKey())||''):'';});
const voice=mountVoice({button:document.querySelector('#voice-input-button'),input,token:app.token,busy:()=>app.sending,toast:app.toast,status:document.querySelector('#voice-input-status')});
window.addEventListener('zhi-chat-selected',()=>voice.cancel());
window.addEventListener('zhi-voice-state',e=>{document.querySelector('.send-button').disabled=e.detail.active||app.sending;});
for(const key of Object.keys(localStorage))if(/^agent_|^digital_persona|^persona_/.test(key))localStorage.removeItem(key);
document.addEventListener('toggle',e=>{if(e.target.matches?.('.conversation-more')&&e.target.open)document.querySelectorAll('.conversation-more[open]').forEach(other=>{if(other!==e.target)other.open=false;});},true);
document.addEventListener('click',e=>{if(!e.target.closest('.conversation-more'))document.querySelectorAll('.conversation-more[open]').forEach(d=>d.open=false);});
