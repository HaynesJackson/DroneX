const {test}=require('node:test');const assert=require('node:assert/strict');
const {StartClient}=require('../system/controllers/mavic2pro_patrol/static/pbi67-start.js');
const reply=(data,status=200)=>({ok:status<400,status,json:async()=>data});
test('ready Start does not require review proof or fabricate searching',async()=>{
    const app={missionState:'ready'};let calls=0;
    const client=new StartClient(async(url,options)=>{calls++;assert.equal(url,'/mission/start');assert.equal(options.body,'{}');return reply({status:'accepted',start_pending:true},202);});
    assert.equal(await client.start(app),true);assert.equal(app.missionState,'ready');assert.equal(client.pending,true);
    assert.equal(await client.start(app),false);assert.equal(calls,1);
    client.observe('searching');assert.equal(client.pending,false);assert.match(client.message,/searching/);
});
test('all nonready states block Start client-side',async()=>{
    const client=new StartClient(async()=>{throw new Error('must not send');});
    for(const missionState of ['idle','searching','investigating','confirming','found'])assert.equal(await client.start({missionState}),false);
});
test('duplicate click while request is in flight sends once',async()=>{
    let resolve,calls=0;const client=new StartClient(()=>{calls++;return new Promise(yes=>resolve=yes);});
    const first=client.start({missionState:'ready'});assert.equal(await client.start({missionState:'ready'}),false);
    resolve(reply({status:'accepted',start_pending:true},202));await first;assert.equal(calls,1);
});
test('server rejection reason remains visible and allows corrected retry',async()=>{
    const client=new StartClient(async()=>reply({errors:[{message:'Wait for pending command'}]},409));
    assert.equal(await client.start({missionState:'ready'}),false);assert.match(client.message,/pending command/);assert.equal(client.pending,false);
});
test('unknown outcome is not replayed until status is checked',async()=>{
    const app={missionState:'ready'},client=new StartClient(async()=>{throw new Error('lost');});
    await client.start(app);assert.equal(client.pending,true);assert.equal(await client.start(app),false);
    client.fetcher=async()=>reply({mission_state:'ready',start_pending:false});await client.check(app);assert.equal(client.pending,false);
});
test('person placement failure is shown and allows another start',async()=>{
    const app={missionState:'ready'};
    const client=new StartClient(async()=>reply({mission_state:'ready',start_pending:false,start_error:'Person placement timed out.'}));
    client.pending=true;
    assert.equal(await client.check(app),true);
    assert.equal(client.pending,false);
    assert.equal(client.message,'Person placement timed out.');
});
