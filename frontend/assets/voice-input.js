const mic='<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="9" y="3" width="6" height="12" rx="3"/><path d="M6 10v2a6 6 0 0 0 12 0v-2M12 18v3m-3 0h6"/></svg>';
export function mountVoice({button,input,token,busy,toast,status,onChange=()=>{}}){
  let recorder=null,stream=null,chunks=[],timer=null,controller=null,serial=0,recording=false,recognizing=false,requesting=false;
  button.innerHTML=mic;button.setAttribute('aria-label','语音输入');
  const show=text=>{if(status){status.textContent=text;status.hidden=!text;}};
  function tracks(){stream?.getTracks().forEach(t=>t.stop());stream=null;clearInterval(timer);}
  function visual(){button.classList.toggle('recording',recording);button.disabled=requesting;button.setAttribute('aria-label',recording?'结束录音':recognizing?'取消识别':'语音输入');button.innerHTML=recording?'<svg viewBox="0 0 24 24"><rect x="7" y="7" width="10" height="10" rx="2"/></svg>':mic;window.dispatchEvent(new CustomEvent('zhi-voice-state',{detail:{active:recording||recognizing||requesting}}));}
  function cancel(){serial++;controller?.abort();controller=null;if(recorder?.state==='recording')recorder.stop();recorder=null;tracks();recording=false;recognizing=false;requesting=false;visual();show('');}
  async function start(){
    if(busy())return toast('请等待当前回答完成。');if(!token())return toast('请先登录。');
    if(!window.isSecureContext||!navigator.mediaDevices?.getUserMedia)return toast('网页录音需要 HTTPS，请通过电脑生成的安全地址打开，并信任局域网证书。');
    if(!window.MediaRecorder)return toast('当前浏览器不支持录音，请换用新版 Safari 或 Chrome。');
    const ticket=++serial,snapshot=token();
    requesting=true;visual();
    try{
      const acquired=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true,noiseSuppression:true}});
      if(ticket!==serial){acquired.getTracks().forEach(t=>t.stop());return;}
      stream=acquired;requesting=false;
      const type=['audio/webm;codecs=opus','audio/mp4','audio/webm'].find(t=>MediaRecorder.isTypeSupported(t));
      recorder=new MediaRecorder(stream,type?{mimeType:type}:{});chunks=[];
      recorder.ondataavailable=e=>{if(e.data.size)chunks.push(e.data);};
      recorder.onerror=()=>{cancel();toast('录音中断，请重试。');};
      recorder.onstop=async()=>{
        tracks();if(ticket!==serial)return;recording=false;recognizing=true;visual();show('正在识别… 可取消');controller=new AbortController();const timeout=setTimeout(()=>controller?.abort(),100000);
        try{const data=new FormData();data.append('file',new Blob(chunks,{type:recorder.mimeType}),type?.includes('mp4')?'recording.m4a':'recording.webm');const response=await fetch('/api/speech/transcribe',{method:'POST',headers:{Authorization:`Bearer ${snapshot}`},body:data,signal:controller.signal});const result=await response.json();if(ticket!==serial||snapshot!==token())return;if(!response.ok)throw new Error(typeof result.detail==='string'?result.detail:'识别失败，请重试');if(result.text){input.value+=(input.value.trim()?'\n':'')+result.text;input.dispatchEvent(new Event('input',{bubbles:true}));onChange();show('已转为文字，可修改后发送');input.focus();}}
        catch(error){if(ticket===serial){toast(error.name==='AbortError'?'识别已取消或超时':error.message);show('');}}
        finally{clearTimeout(timeout);if(ticket===serial){recognizing=false;controller=null;recorder=null;visual();}}
      };
      recording=true;recognizing=false;recorder.start(250);const began=Date.now();visual();show('正在录音 · 0秒 / 20秒');timer=setInterval(()=>{const seconds=Math.ceil((Date.now()-began)/1000);show(`正在录音 · ${seconds}秒 / 20秒`);if(seconds>=20&&recorder?.state==='recording')recorder.stop();},200);
    }catch(error){cancel();toast(error.name==='NotAllowedError'?'麦克风权限被拒绝，请在浏览器设置中允许。':error.name==='NotFoundError'?'没有找到麦克风。':'无法启动录音，请检查麦克风和浏览器权限。');}
  }
  button.onclick=()=>recognizing?cancel():recording?recorder.stop():start();
  document.addEventListener('visibilitychange',()=>{if(document.hidden)cancel();});window.addEventListener('pagehide',cancel);window.addEventListener('zhi-voice-cancel',cancel);window.addEventListener('workspace-user',cancel);
  return {cancel,get active(){return recording||recognizing;}};
}
