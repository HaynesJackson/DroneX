const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const dir = path.join(__dirname, '../system/controllers/mavic2pro_patrol');
const src = p => fs.readFileSync(path.join(dir,p),'utf8');

// A Leaflet-compatible style-merging stub. No Webots/browser dependency.
function element() {
    const listeners = new Map();
    return {style:{}, children:[], hidden:false, attributes:{}, classList:{toggle(){}},
        appendChild(el){this.children.push(el);}, remove(){},
        setAttribute(k,v){this.attributes[k]=v;},
        addEventListener(k,f){listeners.set(k,f);}, removeEventListener(k){listeners.delete(k);},
        click(){listeners.get('click')?.();}};
}
function layer(options={}) {
    return {options:{...options}, children:new Set(), addTo(parent){parent.children.add(this); return this;},
        clearLayers(){this.children.clear();}, removeLayer(l){this.children.delete(l);}, remove(){},
        setStyle(s){Object.assign(this.options,s);}, on(){}, bringToFront(){}, bindTooltip(){return this;}};
}
async function gridFixture() {
    const map=layer(), controls=[], polygons=[], handlers=new Map();
    Object.assign(map,{createPane:element,getContainer:element,on(){},off(){}});
    const geometry={num_rows:1,num_cols:3,cell_size:10,cells:Array.from({length:3},(_,col)=>({
        row:0,col,center_local:[5+10*col,5],center_wgs84:[0.5,col+0.5],
        corners_wgs84:[[0,col],[0,col+1],[1,col+1],[1,col]]}))};
    const context=vm.createContext({console, AbortController,setTimeout,clearTimeout,document:{createElement:element},
        fetch:async()=>({ok:true,json:async()=>geometry}),
        addEventListener(k,f){handlers.set(k,f);},removeEventListener(k){handlers.delete(k);},dispatchEvent(){},
        CustomEvent:class {constructor(type,options={}){this.type=type;this.detail=options.detail;}},
        L:{layerGroup:()=>layer(),canvas:()=>({}),polygon(points,options){const p=layer(options);polygons.push(p);return p;},
            polyline:(_,opts)=>layer(opts),circle:(_,opts)=>layer(opts),circleMarker:(_,opts)=>layer(opts),
            Control:{extend(spec){return class {addTo(){controls.push(spec.onAdd());return this;}remove(){}};}},
            DomUtil:{create:element},DomEvent:{disableClickPropagation(){},disableScrollPropagation(){}}}});
    vm.runInContext(src('static/grid-overlay.js'),context);
    const overlay=context.DroneXGrid.mount(map);
    await new Promise(resolve=>setImmediate(resolve));
    const [grid,heat]=controls[0].children;
    function emit(type,detail){handlers.get(type)({detail});}
    emit('dronex-search-area',{probabilities:[[1,2,0]]});
    return {overlay,grid,heat,polygons,emit,geometry,map};
}

test('F01: all four grid/heatmap combinations and stroke restoration',async()=>{
    const {overlay,grid,heat,polygons}=await gridFixture();
    const [low,high,lake]=polygons.map(p=>p.options);
    assert.equal(low.fillColor,'hsl(60, 85%, 45%)');assert.equal(high.fillColor,'hsl(0, 85%, 45%)');
    assert.equal(low.stroke,true);assert.equal(lake.stroke,true);
    grid.click();assert.equal(low.stroke,false);assert.equal(low.fillOpacity,.35);assert.equal(high.stroke,false);assert.equal(lake.fillOpacity,0);
    heat.click();assert.equal(low.fillOpacity,0);assert.equal(low.stroke,false);
    grid.click();assert.equal(low.stroke,true);assert.equal(low.fillOpacity,.006);assert.equal(lake.stroke,true);
    heat.click();assert.equal(low.stroke,true);assert.equal(low.opacity,.7);assert.equal(low.fillOpacity,.35);
    overlay.destroy();
});
test('F01: telemetry and live/report/archive changes retain toggle semantics',async()=>{
    const {overlay,grid,heat,polygons,emit,geometry}=await gridFixture();
    grid.click();
    emit('dronex-search-area',{probabilities:[[2,1,0]]});
    assert.equal(polygons[0].options.stroke,false);assert.equal(polygons[0].options.fillColor,'hsl(0, 85%, 45%)');
    emit('dronex-telemetry',{connected:true,telemetry:{run_id:'r',mission_state:'searching',excluded_cells:[[0,1]]}});
    assert.equal(polygons[0].options.stroke,false);assert.equal(polygons[1].options.fillOpacity,0);
    overlay.showResults(true,{probabilities:[[1,2,0]],excluded_cells:[[0,1]]});
    assert.equal(polygons[0].options.fillOpacity,0);heat.click();assert.equal(polygons[0].options.stroke,false);
    overlay.showResults(true,{grid:geometry,probabilities:[[2,1,0]]},'archive-a');
    const archived=polygons.slice(-3);heat.click();assert.equal(archived[0].options.stroke,false);assert.equal(archived[0].options.fillOpacity,.35);
    grid.click();assert.equal(archived[0].options.stroke,true);
    overlay.showResults(false);const live=polygons.slice(-3);assert.equal(live[0].options.stroke,true);assert.equal(live[0].options.fillOpacity,.35);
    overlay.destroy();
});
function guidedFixture(){
    const storage=new Map();
    const c=vm.createContext({console,Intl,Date,clearTimeout,setTimeout,sessionStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)}});
    vm.runInContext(src('static/mission-guided.js'),c);
    const app=c.DroneXGuided({missionDefaults:{},missionState:'ended',controllerStatus:'connected',selectedScenario:'May Lake',savedScenarioNames:['May Lake'],cameraFps:30});
    let refreshed=0;app.clearResults=()=>{};app.refreshScenarios=()=>{refreshed++;};
    const dirty=()=>Object.assign(app,{scenarioMessage:'Scenario loaded into form.',scenarioError:false,scenarioDraft:{a:1},loadedScenario:'May Lake'});
    dirty();return {app,dirty,refreshed:()=>refreshed};
}
test('F02: previous run cleanup, same-run preservation, saved scenario retained',()=>{
    const {app,dirty,refreshed}=guidedFixture();app.setRun('run-a');dirty();app.setRun('run-a');assert.ok(app.scenarioMessage);
    app.setRun(null);assert.equal(app.scenarioMessage,'');assert.equal(app.loadedScenario,'');assert.equal(app.scenarioDraft,null);
    assert.equal(app.selectedScenario,'May Lake');assert.equal(app.cameraFps,30);assert.equal(refreshed(),1);
});
test('F02: only verified fresh Idle clears reload feedback; storage errors retained',()=>{
    const {app}=guidedFixture();app.reloadPreparedFor='old';
    app.acknowledgeFreshIdle({mission_state:'idle',controller_instance_id:'old'},true);assert.ok(app.scenarioMessage);
    app.acknowledgeFreshIdle({mission_state:'idle',controller_instance_id:'new'},false);assert.ok(app.scenarioMessage);
    app.refreshScenarios=()=>{app.scenarioError=true;app.scenarioMessage='Storage unavailable';};
    app.acknowledgeFreshIdle({mission_state:'idle',controller_instance_id:'new'},true);
    assert.equal(app.reloadPreparedFor,null);assert.equal(app.scenarioMessage,'Storage unavailable');assert.equal(app.scenarioError,true);
    assert.equal(app.selectedScenario,'May Lake');
});
test('F03/F04: scoped flight settings alignment and shared slower wheel zoom configuration',()=>{
    const css=src('static/fieldstone.css'),html=src('templates/index.html');
    assert.match(css,/"x-label y-label time-label"\s+"x-input y-input time-input"/);
    assert.match(html,/class="fs-flight-inputs mb-3"/);
    for (const id of ['flight-launch-x','flight-launch-y','flight-time']) {
        assert.match(html,new RegExp(`for="${id}"`));
        assert.match(html,new RegExp(`id="${id}"`));
    }
    assert.match(html,/L\.map\(this\.\$refs\.mapContainer, \{zoomAnimation:false, wheelPxPerZoomLevel:90, zoomSnap:0\.5\}\)/);
});

test('F05: rounded active card is separated from the animated drone rail',()=>{
    const css=src('static/fieldstone.css');
    assert.match(css,/\.fs-steps li > span\[aria-current="step"\]::before\s*\{[^}]*inset: 0 0 0 2\.85rem;[^}]*border-radius: \.5rem;/);
    assert.doesNotMatch(css,/background: linear-gradient\(to right, transparent 2\.7rem/);
});
