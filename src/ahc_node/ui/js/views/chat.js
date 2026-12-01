import { h, mount } from '../dom.js';
import { api } from '../api.js';
import { t } from '../i18n.js';
import { errorBox } from '../widgets.js';
import { newConversationId } from './links.js';
export function chatView(root) {
  let history = [];
  let generation=0;
  let conversationId=newConversationId();
  const semantic = h("input",{type:"checkbox"});
  const provider = h('select', {}, ...['ollama','llamacpp','openai','deepseek'].map(x=>h('option',{value:x},x)));
  const model = h('input',{value:'qwen2.5:1.5b',maxlength:120,required:true});
  const prompt = h('textarea',{rows:5,maxlength:8000,required:true});
  const memory = h('input',{type:'checkbox'});
  const consent = h('input',{type:'checkbox'});
  const consentLabel = h('label',{hidden:true},consent,t('chat.external'));
  const output = h('div',{'aria-live':'polite',class:'stack'});
  const send = h('button',{type:'submit'},t('chat.send'));
  provider.addEventListener('change',()=>{const ext=['openai','deepseek'].includes(provider.value); generation++; history=[]; mount(output); semantic.checked=false; semantic.disabled=ext; memory.checked=false; memory.disabled=ext; consent.checked=false; consentLabel.hidden=!ext; model.value=({ollama:'qwen2.5:1.5b',llamacpp:'local',openai:'gpt-4o-mini',deepseek:'deepseek-chat'})[provider.value];});
  model.addEventListener("change",()=>{generation++;history=[];mount(output);});
  const form = h('form',{class:'card stack',onsubmit:async e=>{e.preventDefault(); send.disabled=true; const epoch=generation; const question=prompt.value; const ext=["openai","deepseek"].includes(provider.value); mount(output,t('common.loading')); try {const result=await api.post('/v1/ai/chat',{provider:provider.value,model:model.value,prompt:prompt.value,use_memory:memory.checked,allow_external:consent.checked,history:ext?[]:history,semantic_search:memory.checked&&semantic.checked}); if(epoch!==generation||!root.isConnected)return; if(!ext){history.push({role:"user",content:question},{role:"assistant",content:result.answer.slice(0,8000)}); while(history.length>12||history.reduce((n,x)=>n+x.content.length,0)>24000) history.splice(0,2);} if(root.isConnected) mount(output,h('p',{class:'notice'},t('chat.warning')),h('pre',{class:'wrap'},result.answer),...['memory','decision'].map(kind=>h('button',{type:'button',onclick:async e=>{const button=e.currentTarget;button.disabled=true;try{const rec=await api.post('/v1/ai/proposals',{kind,title:question.slice(0,120),content:result.answer}); let linked=true; try{await api.createLink({src_kind:kind,src_id:rec.id,dst_kind:'conversation',dst_id:conversationId,relation:'source'});}catch{linked=false;} button.textContent=linked?'Saved / Mentve':'Saved / Mentve – link NOT recorded / kapcsolat nem jött létre';}catch(err){mount(output,errorBox(err));}}},kind==='memory'?'Save memory proposal / Memóriajavaslat':'Save decision proposal / Döntésjavaslat')),h('h3',{},t('chat.sources')),...result.sources.map(x=>h('p',{},h('a',{href:'#/memories/'+encodeURIComponent(x.id)},x.id),' · v'+x.version)));} catch(e){if(epoch===generation&&root.isConnected) mount(output,errorBox(e));} finally {send.disabled=false;consent.checked=false;}}},h('label',{},'AI',provider),h('label',{},t('chat.model'),model),h('label',{},t('chat.prompt'),prompt),h('label',{},memory,t('chat.memory')),h("label",{},semantic,"Semantic / Szemantikus (Ollama)"),consentLabel,send,h("button",{type:"button",onclick:()=>{generation++;history=[];conversationId=newConversationId();prompt.value="";mount(output);}},"Clear conversation / Beszélgetés törlése"));
  const task = h('textarea',{required:true,maxlength:8000,rows:4});
  const roles = ['solver','reviewer','synthesizer'];
  const specs = roles.map((role,i)=>({role,provider:h('select',{},...['ollama','llamacpp'].map(x=>h('option',{value:x},x))),model:h('input',{required:true,maxlength:120,value:i===1?'llama3.2:1b':'qwen2.5:1.5b'})}));
  const resultBox=h('div',{'aria-live':'polite',class:'stack'});
  const run=h('button',{type:'submit'},'Run locally / Helyi futtatás');
  const orchestration=h('form',{class:'card stack',onsubmit:async e=>{e.preventDefault();run.disabled=true;mount(resultBox,t('common.loading'));try{const result=await api.post('/v1/ai/orchestrate',{task:task.value,agents:Object.fromEntries(specs.map(x=>[x.role,{provider:x.provider.value,model:x.model.value}]))});if(root.isConnected)mount(resultBox,...result.results.map(x=>h('section',{class:'card'},h('h3',{},x.role+' · '+x.model),h('p',{},'AI_PROPOSED'),h('pre',{class:'wrap'},x.content))));}catch(err){if(root.isConnected)mount(resultBox,errorBox(err));}finally{run.disabled=false;}}},h('h2',{},'Multi-AI orchestration / AI-együttműködés'),h('p',{},'Local only, advisory results / Csak helyi, felülvizsgálandó eredmények'),h('label',{},'Task / Feladat',task),...specs.map(x=>h('div',{class:'stack'},h('label',{},x.role+' provider',x.provider),h('label',{},x.role+' model',x.model))),run);
  mount(root,h('h1',{},t('nav.chat')),form,output,orchestration,resultBox);
}
