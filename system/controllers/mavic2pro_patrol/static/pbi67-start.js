(function(root){
    'use strict';
    class StartClient {
        constructor(fetcher){this.fetcher=fetcher;this.busy=false;this.pending=false;this.message='';this.timer=null;}
        async request(url,options={}){
            const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),2500);
            try {
                const response=await this.fetcher(url,{...options,cache:'no-store',signal:controller.signal});
                const data=await response.json();
                if(!response.ok){const error=new Error((data.errors||[]).map(e=>e.message).join('\n')||data.error||`HTTP ${response.status}`);error.definite=response.status<500;throw error;}
                return data;
            } finally {clearTimeout(timer);}
        }
        async start(app){
            if(this.busy||this.pending||app.missionState!=='ready')return false;
            this.busy=true;this.message='';
            try {
                const data=await this.request('/mission/start',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
                if(data.status!=='accepted'||data.start_pending!==true)throw new Error('Invalid Start acknowledgment.');
                this.pending=true;this.message='Start queued. Waiting for controller acknowledgment.';return true;
            } catch(error){
                this.pending=!error.definite;
                this.message=error.definite?error.message:'Start outcome is unknown. Check status before retrying.';return false;
            } finally {this.busy=false;}
        }
        observe(state){if(state==='searching'&&this.pending){this.pending=false;this.message='Controller reports searching.';}}
        async check(app){
            try {const data=await this.request('/mission');if (!app.telemetry) app.missionState=data.mission_state;this.pending=!!data.start_pending;
                this.message=data.start_error||(data.mission_state==='searching'?'Controller reports searching.':this.pending?'Start queued. Waiting for controller acknowledgment.':'Mission status refreshed.');
                return true;
            }catch(error){this.message='Could not refresh mission status.';return false;}
        }
        stop(){clearTimeout(this.timer);}
    }
    if(typeof module!=='undefined')module.exports={StartClient};
    if(typeof document==='undefined')return;
    document.addEventListener('alpine:init',()=>root.Alpine.store('pbi67Start',new StartClient(root.fetch.bind(root))));
    root.DroneXStart={
        async start(app){const client=root.Alpine.store('pbi67Start');if(!await client.start(app))return;
            let attempts=0;const poll=async()=>{if(!client.pending||attempts++>=50)return;await client.check(app);if(client.pending)client.timer=setTimeout(poll,100);};client.timer=setTimeout(poll,100);},
        check(app){return root.Alpine.store('pbi67Start').check(app);},
        observe(state){root.Alpine.store('pbi67Start').observe(state);}
    };
    root.addEventListener('pagehide',()=>root.Alpine.store('pbi67Start')?.stop());
})(globalThis);
