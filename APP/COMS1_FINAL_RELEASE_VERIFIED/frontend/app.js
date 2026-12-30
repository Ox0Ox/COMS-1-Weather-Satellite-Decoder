const $=id=>document.getElementById(id);
let data=null;
const channelNames={IR1:"Infrared window · 10.8 μm",SWIR:"Shortwave infrared · 3.7 μm",WV:"Water vapour · 6.7 μm"};
function selected(){const ts=$("epoch").value,ch=$("channel").value;return data.images.find(x=>x.timestamp_utc===ts&&x.channel===ch)}
function fmt(x){return x===null||x===undefined?"—":Number(x).toLocaleString("en-US",{maximumFractionDigits:2})}
async function load(){
 data=await (await fetch("/api/observations")).json();
 const epochs=data.observations_utc;
 $("epoch").innerHTML=epochs.map(x=>`<option value="${x}">${x.replace("T"," ").replace("Z"," UTC")}</option>`).join("");
 $("epoch").value=epochs[0];
 $("epoch").addEventListener("change",render);$("channel").addEventListener("change",render);$("product").addEventListener("change",render);
 render();
 initOverviewTimeline();
}
let overviewTimer=null;
function initOverviewTimeline(){
 const range=$("overviewRange");if(!range)return;
 const sync=()=>{const i=Number(range.value),ts=data.observations_utc[i];$("epoch").value=ts;const d=new Date(ts);$("overviewTime").textContent=ts.slice(11,19)+" UTC";render();};
 const move=delta=>{range.value=(Number(range.value)+delta+data.observations_utc.length)%data.observations_utc.length;sync();};
 range.max=String(data.observations_utc.length-1);
 $("epoch").addEventListener("change",()=>{range.value=String(data.observations_utc.indexOf($("epoch").value));$("overviewTime").textContent=$("epoch").value.slice(11,19)+" UTC";});
 range.addEventListener("input",sync);
 $("overviewPrev").addEventListener("click",()=>move(-1));
 $("overviewNext").addEventListener("click",()=>move(1));
 $("overviewPlay").addEventListener("click",()=>{
  if(overviewTimer){clearInterval(overviewTimer);overviewTimer=null;$("overviewPlay").textContent="▶";return;}
  $("overviewPlay").textContent="Ⅱ";overviewTimer=setInterval(()=>move(1),1800);
 });
 $("overviewTime").textContent=data.observations_utc[0].slice(11,19)+" UTC";
}
async function render(){
 const item=selected(); if(!item)return;
 const timelineRange=$("overviewRange");if(timelineRange&&data){timelineRange.value=String(data.observations_utc.indexOf(item.timestamp_utc));$("overviewTime").textContent=item.timestamp_utc.slice(11,19)+" UTC";}
 const bt=$("product").value==="bt";
 $("imageTitle").textContent=channelNames[item.channel];
 $("imageTag").textContent=item.channel;
 $("imageTime").textContent=item.timestamp_utc.replace("T"," ").replace("Z"," UTC");
 $("imageMode").textContent=bt?"PROVISIONAL LUT MAPPING · °C":"ORIGINAL DIGITAL COUNTS · DN";
 $("resolution").textContent=`${item.width} × ${item.height}`;
 $("pixelInfo").textContent=`${item.width.toLocaleString()} × ${item.height.toLocaleString()} pixels`;
 const satelliteImage=$("satImage");
 // Preserve each LRIT composite's real pixel footprint. The final observation
 // contains fewer transmitted image lines, so its display frame must not be
 // forced into the earlier observations' aspect ratio.
 const imageStage=satelliteImage.closest(".image-stage");
 if(imageStage) imageStage.style.setProperty("--source-aspect",`${item.width} / ${item.height}`);
 satelliteImage.onload=()=>{satelliteImage.dataset.loadState="loaded";};
 satelliteImage.onerror=()=>{satelliteImage.dataset.loadState="error";$("coordinateReadout").textContent="Satellite image failed to load. Check that the application server is running and refresh the observation.";};
 const satelliteUrl=bt?`/api/product/${encodeURIComponent(item.id)}/brightness-temperature.png`:`/images/${encodeURIComponent(item.image)}`;
 satelliteImage.dataset.loadState="loading";
 satelliteImage.src=satelliteUrl+(satelliteUrl.includes("?")?"&":"?")+`v=${Date.now()}`;
 window.dispatchEvent(new CustomEvent("coms1-image-selected",{detail:{id:item.id,channel:item.channel,timestamp:item.timestamp_utc}}));
 $("metricLabel").textContent="MEAN LUT-MAPPED BRIGHTNESS TEMPERATURE";
 $("metricSub").textContent="PROVISIONAL: Type-3 LUT applied to reconstructed PNG values; Kelvin values converted to °C for display";
 const r=await fetch(`/api/metrics/${encodeURIComponent(item.id)}`);
 if(!r.ok){$("interpretation").textContent="Metrics unavailable.";return}
 const m=await r.json(),v=m.brightness_temperature_K;
 const toC=k=>k-273.15;
 $("mean").textContent=fmt(toC(v.mean));$("min").textContent=fmt(toC(v.minimum))+" °C";$("median").textContent=fmt(toC(v.median))+" °C";$("max").textContent=fmt(toC(v.maximum))+" °C";
 $("unit").textContent="°C";$("valid").textContent=fmt(m.valid_pixel_count);$("dn0").textContent=fmt(m.unclassified_dn0_count);$("invalid").textContent=fmt(m.invalid_dn238_255_count);
 $("interpretation").textContent=m.interpretation;
 if(item.channel==="IR1"){
  $("coldFraction").textContent=fmt(m.cold_pixel_fraction_percent);$("coldBar").style.width=`${Math.min(100,m.cold_pixel_fraction_percent)}%`;
 }else{$("coldFraction").textContent="—";$("coldBar").style.width="0%"}
}
load().catch(e=>{document.body.innerHTML=`<pre>Application failed to load: ${e}</pre>`});

$("satImage").addEventListener("click",async ev=>{
 const item=selected(); if(!item)return;
 const rect=ev.currentTarget.getBoundingClientRect();
 // Reverse the rectangular object-fit:contain layout so inspected pixels
 // map to the displayed source image, not to the surrounding letterbox area.
 const scale=Math.min(rect.width/item.width,rect.height/item.height);
 const renderedWidth=item.width*scale,renderedHeight=item.height*scale;
 const offsetX=(rect.width-renderedWidth)/2,offsetY=(rect.height-renderedHeight)/2;
 if(ev.clientX-rect.left<offsetX || ev.clientX-rect.left>offsetX+renderedWidth ||
    ev.clientY-rect.top<offsetY || ev.clientY-rect.top>offsetY+renderedHeight){
   $("coordinateReadout").textContent="Select a point inside the satellite image.";
   return;
 }
 const x=(ev.clientX-rect.left-offsetX)/renderedWidth*item.width;
 const y=(ev.clientY-rect.top-offsetY)/renderedHeight*item.height;
 const px=Math.max(0,Math.min(item.width-1,Math.floor(x)));
 const py=Math.max(0,Math.min(item.height-1,Math.floor(y)));
 const readout=$("coordinateReadout");
 readout.textContent=`Pixel (${px}, ${py}) · calculating coordinates…`;
 try{
  const r=await fetch(`/api/coordinate/${encodeURIComponent(item.id)}?x=${px}&y=${py}`);
  const d=await r.json();
  readout.textContent=d.visible
   ? `Pixel (${px}, ${py})  ·  ${d.latitude.toFixed(4)}° latitude, ${d.longitude.toFixed(4)}° longitude`
   : `Pixel (${px}, ${py})  ·  Outside visible Earth disk`;
 }catch(e){readout.textContent="Coordinate lookup failed. Check that the backend is running."}
});


// Geographic map workspace: source pixels are warped to Web Mercator server-side.
let leafletMap=null, satelliteOverlay=null, mapLoaded=false;
function activateWorkspace(which){
 const ids={analysis:"analysisWorkspace",compare:"compareWorkspace",map:"mapWorkspace",temporal:"temporalWorkspace",falsecolor:"falseColorWorkspace",cloud:"cloudWorkspace",tracking:"trackingWorkspace",stats:"statsWorkspace",animation:"animationWorkspace",trackmap:"trackMapWorkspace",report:"reportWorkspace",dataset:"datasetWorkspace",precip:"precipWorkspace",prediction:"predictionWorkspace",hotspot:"hotspotWorkspace",compass:"compassWorkspace"};
 Object.entries(ids).forEach(([k,id])=>{const el=$(id);if(el)el.hidden=k!==which;});
 const overviewTimeline=$("overviewTimeline");if(overviewTimeline)overviewTimeline.hidden=which!=="analysis";
 const navs={analysis:null,compare:"compareNav",map:"mapNav",temporal:"temporalNav",falsecolor:"falseColorNav",cloud:"cloudNav",tracking:"trackingNav",stats:"statsNav",animation:"animationNav",trackmap:"trackMapNav",report:"reportNav",dataset:"datasetNav",precip:"precipNav",prediction:"predictionNav",hotspot:"hotspotNav",compass:"compassNav"};
 document.querySelectorAll(".sidebar .nav").forEach(n=>n.classList.remove("active"));
 const nav=navs[which]?$(navs[which]):document.querySelector(".sidebar .nav");if(nav)nav.classList.add("active");
 if(which==="map"){if(!leafletMap){leafletMap=L.map("geographicMap",{worldCopyJump:true}).setView([0,128.2],2);L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",{maxZoom:8,attribution:"&copy; OpenStreetMap contributors"}).addTo(leafletMap);$("mapEpoch").innerHTML=$("epoch").innerHTML;$("mapEpoch").value=$("epoch").value;$("mapEpoch").addEventListener("change",renderMap);$("mapChannel").addEventListener("change",renderMap);$("mapProduct").addEventListener("change",renderMap);}setTimeout(()=>leafletMap.invalidateSize(),100);renderMap();}
 if(which==="compare"){initCompareWorkspace();setTimeout(()=>compareMaps.forEach(m=>m&&m.invalidateSize()),120);}
 if(which==="animation")renderAnimation();
 if(which==="dataset")renderDataset();
 if(which==="trackmap")setTimeout(()=>trackLeaflet&&trackLeaflet.invalidateSize(),100);
}
async function renderMap(){
 if(!leafletMap||!data)return;
 const ts=$("mapEpoch").value,ch=$("mapChannel").value,prod=$("mapProduct").value;
 const item=data.images.find(x=>x.timestamp_utc===ts&&x.channel===ch);
 if(!item)return;
 $("mapStatus").textContent="Reprojecting selected observation to Web Mercator…";
 try{
  const metaRes=await fetch(`/api/map/${encodeURIComponent(item.id)}?product=${prod}`);
  if(!metaRes.ok)throw new Error(await metaRes.text());
  const meta=await metaRes.json();
  const url=meta.image_url+`&v=${Date.now()}`;
  if(satelliteOverlay)leafletMap.removeLayer(satelliteOverlay);
  satelliteOverlay=L.imageOverlay(url,meta.bounds,{opacity:0.88,interactive:true}).addTo(leafletMap);
  leafletMap.fitBounds(meta.bounds,{padding:[12,12]});
  $("mapStatus").textContent=`${item.timestamp_utc.replace("T"," ").replace("Z"," UTC")} · ${ch} · ${meta.width} × ${meta.height} Web-Mercator pixels · ${meta.crs}. Click the map for coordinates.`;
  if(!mapLoaded){
   leafletMap.on("click",e=>{
    $("mapStatus").textContent=`Map location · ${e.latlng.lat.toFixed(4)}° latitude, ${e.latlng.lng.toFixed(4)}° longitude · Surface coordinate; cloud parallax not corrected.`;
   });
   mapLoaded=true;
  }
 }catch(err){$("mapStatus").textContent=`Map overlay failed: ${err.message}`;}
}
$("mapNav").addEventListener("click",()=>activateWorkspace("map"));
$("mapNav").addEventListener("keydown",e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();activateWorkspace("map")}});
document.querySelector(".sidebar .nav").addEventListener("click",()=>activateWorkspace("analysis"));


// False-colour RGB composite workspace.
let falseColorInitialized=false, falseColorRequest=0;
function initFalseColor(){
 if(!data)return;
 if(!falseColorInitialized){
  $("falseColorEpoch").innerHTML=$ ("epoch").innerHTML;
  $("falseColorEpoch").value=$ ("epoch").value;
  ["falseColorEpoch","falseColorRed","falseColorGreen","falseColorBlue"].forEach(id=>$(id).addEventListener("change",()=>renderFalseColor()));
  $("falseColorGenerate").addEventListener("click",renderFalseColor);
  falseColorInitialized=true;
 }
 renderFalseColor();
}
async function renderFalseColor(){
 if(!data)return;
 const token=++falseColorRequest,ts=$("falseColorEpoch").value;
 const ref=data.images.find(x=>x.timestamp_utc===ts&&x.channel==="IR1");
 const red=$("falseColorRed").value,green=$("falseColorGreen").value,blue=$("falseColorBlue").value;
 if(new Set([red,green,blue]).size!==3){$("falseColorStatus").textContent="Assign each of IR1, WV and SWIR to a different RGB channel.";return;}
 $("falseColorStatus").textContent="Sampling three channels onto a shared geographic grid and generating RGB composite…";
 $("falseColorStats").innerHTML="";
 try{
  const url=`/api/false-colour/${encodeURIComponent(ref.id)}?red=${red}&green=${green}&blue=${blue}`;
  const response=await fetch(url);if(!response.ok)throw new Error(await response.text());
  const meta=await response.json();if(token!==falseColorRequest)return;
  const imageUrl=meta.image_url+`&v=${Date.now()}`;
  $("falseColorImage").src=imageUrl;
  $("falseColorTitle").textContent=`${ts.replace("T"," ").replace("Z"," UTC")} · RGB composite`;
  $("falseColorDownload").href=imageUrl;$("falseColorDownload").hidden=false;
  const rows=[`Common grid: ${meta.width.toLocaleString()} × ${meta.height.toLocaleString()} px`,`Valid three-channel pixels: ${meta.valid_common_pixels.toLocaleString()} (${meta.valid_common_percent}%)`,`RGB mapping: R=${red} · G=${green} · B=${blue}`,`Display stretch: independent 2nd–98th percentile per channel`];
  $("falseColorStats").innerHTML=rows.map(x=>`<div class="falsecolor-stat">${x}</div>`).join("");
  $("falseColorStatus").textContent=`Generated from reconstructed grayscale DN · ${meta.crs} · nearest-neighbour geographic resampling. ${meta.interpretation}`;
 }catch(err){if(token===falseColorRequest)$("falseColorStatus").textContent=`Composite generation failed: ${err.message}`;}
}
$("falseColorNav").addEventListener("click",()=>{activateWorkspace("falsecolor");initFalseColor();});
$("falseColorNav").addEventListener("keydown",e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();activateWorkspace("falsecolor");initFalseColor();}});

let cloudInventoryRows=[];
function initCloudWorkspace(){if(!data)return;$("cloudEpoch").innerHTML=$("epoch").innerHTML;$("cloudEpoch").value=$("epoch").value;$("cloudChannel").value=$("channel").value;runCloudSegmentation();}
async function runCloudSegmentation(){
 const ts=$("cloudEpoch").value,ch=$("cloudChannel").value,item=data.images.find(x=>x.timestamp_utc===ts&&x.channel===ch);if(!item)return;
 const pct=Math.max(5,Math.min(95,Number($("cloudPercentile").value)||65)),pol=$("cloudPolarity").value,area=Math.max(10,Math.min(10000,Number($("cloudMinArea").value)||80));
 $("cloudStatus").textContent="Segmenting image and labelling connected regions…";$("cloudStats").innerHTML="";
 try{const url=`/api/segmentation/${encodeURIComponent(item.id)}?percentile=${pct}&polarity=${pol}&min_area=${area}`;const r=await fetch(url);if(!r.ok)throw new Error((await r.json()).detail||r.statusText);const d=await r.json();
  const source=`/images/${encodeURIComponent(item.image)}`;$("cloudSourceImage").src=source;$("cloudMaskImage").src=d.mask_url+`&v=${Date.now()}`;$("cloudMaskDownload").href=d.mask_url;$("cloudMaskDownload").hidden=false;$("cloudResultTitle").textContent=`${ts.replace("T"," ").replace("Z"," UTC")} · ${ch} · ${d.component_count} regions`;
  $("cloudStatus").textContent=`Threshold ${d.threshold_dn} DN · ${d.polarity} pixels · ${d.candidate_pixels.toLocaleString()} candidate pixels. ${d.method}`;
  const rows=[`Detected regions: ${d.component_count}`,`Valid source pixels: ${d.valid_source_pixels.toLocaleString()}`,`Candidate pixels: ${d.candidate_pixels.toLocaleString()}`,`Minimum region area: ${area} px`];$("cloudStats").innerHTML=rows.map(x=>`<div class="falsecolor-stat">${x}</div>`).join("");
  cloudInventoryRows=d.components;
  $("cloudInventory").innerHTML=d.components.length?d.components.map(x=>`<tr class="region-row" data-region-id="${x.id}" tabindex="0"><td>#${x.id}</td><td>${x.pixel_area.toLocaleString()}</td><td>${x.mean_dn}</td><td>${x.centroid_x}, ${x.centroid_y}</td><td>${x.latitude??"—"}</td><td>${x.longitude??"—"}</td></tr>`).join(""):'<tr><td colspan="6">No components met the selected minimum area.</td></tr>';
  $("cloudCsvExport").disabled=!d.components.length;
  $("regionExplorer").hidden=true;
  document.querySelectorAll(".region-row").forEach(row=>{
   const select=()=>{const region=cloudInventoryRows.find(x=>x.id===Number(row.dataset.regionId));if(region)selectCloudRegion(region,item);};
   row.addEventListener("click",select);row.addEventListener("keydown",e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();select();}});
  });
 }catch(e){$("cloudStatus").textContent=`Segmentation failed: ${e.message}`;}
}
async function selectCloudRegion(region, selectedItem){
 const panel=$("regionExplorer");panel.hidden=false;
 $("regionExplorerTitle").textContent=`Region #${region.id} · ${region.pixel_area.toLocaleString()} pixels`;
 const fields=[["Mean DN",region.mean_dn],["Centroid (x, y)",`${region.centroid_x}, ${region.centroid_y}`],["Latitude",region.latitude==null?"—":`${region.latitude}°`],["Longitude",region.longitude==null?"—":`${region.longitude}°`],["Bounding box",`${region.bbox.x_min}, ${region.bbox.y_min} → ${region.bbox.x_max}, ${region.bbox.y_max}`],["Observation",selectedItem.timestamp_utc.replace("T"," ").replace("Z"," UTC")]];
 $("regionDetailGrid").innerHTML=fields.map(([k,v])=>`<div class="region-detail"><small>${k}</small><b>${v}</b></div>`).join("");
 const grid=$("regionContextGrid");grid.innerHTML="";
 if(region.latitude==null||region.longitude==null){grid.textContent="Geographic coordinates are unavailable for this region.";return;}
 const epochs=data.observations_utc;
 for(const ts of epochs){
  for(const ch of ["IR1","WV","SWIR"]){
   const target=data.images.find(x=>x.timestamp_utc===ts&&x.channel===ch);
   const card=document.createElement("div");card.className="region-context-card";
   const title=document.createElement("b");title.textContent=`${ts.slice(11,19)} UTC · ${ch}`;
   const img=document.createElement("img");img.alt=`${ch} context at ${ts}`;img.loading="lazy";
   const caption=document.createElement("small");caption.textContent=target?"Loading geographic context…":"Observation unavailable";
   card.append(title,img,caption);grid.append(card);
   if(target){img.src=`/api/region-context/${encodeURIComponent(target.id)}.png?latitude=${region.latitude}&longitude=${region.longitude}&radius=128&source_id=${encodeURIComponent(selectedItem.id)}&region_id=${region.id}&percentile=${Number($("cloudPercentile").value)||65}&polarity=${encodeURIComponent($("cloudPolarity").value)}&min_area=${Number($("cloudMinArea").value)||80}`;img.onload=()=>caption.textContent="Region extent · independent 2nd–98th percentile stretch · red outline";img.onerror=()=>caption.textContent="Location outside this image footprint";}
  }
 }
 panel.scrollIntoView({behavior:"smooth",block:"start"});
}
$("cloudNav").addEventListener("click",()=>{activateWorkspace("cloud");initCloudWorkspace();});$("cloudNav").addEventListener("keydown",e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();activateWorkspace("cloud");initCloudWorkspace();}});$("cloudRun").addEventListener("click",runCloudSegmentation);
$("cloudCsvExport").addEventListener("click",()=>{const cols=["id","pixel_area","mean_dn","centroid_x","centroid_y","latitude","longitude"];const lines=[cols.join(","),...cloudInventoryRows.map(r=>cols.map(k=>r[k]??"").join(","))];const blob=new Blob([lines.join("\n")],{type:"text/csv"}),a=document.createElement("a");a.href=URL.createObjectURL(blob);a.download="COMS1_region_inventory.csv";a.click();URL.revokeObjectURL(a.href);});


// Temporal replay and navigation-based geographic DN differences.
let temporalIndex=0, temporalTimer=null, temporalRequest=0;
function temporalItems(channel){
 return data.images.filter(x=>x.channel===channel).sort((a,b)=>a.timestamp_utc.localeCompare(b.timestamp_utc));
}
function stopTemporal(){if(temporalTimer){clearInterval(temporalTimer);temporalTimer=null;} $("temporalPlay").textContent="▶ Play";}
function setTemporalIndex(index){
 const items=temporalItems($("temporalChannel").value);
 temporalIndex=Math.max(0,Math.min(items.length-1,index));
 $("temporalRange").max=String(items.length-1);$("temporalRange").value=String(temporalIndex);
 renderTemporal();
}
async function renderTemporal(){
 if(!data)return;
 const items=temporalItems($("temporalChannel").value), item=items[temporalIndex]; if(!item)return;
 const token=++temporalRequest, ts=item.timestamp_utc;
 $("temporalTimeLabel").textContent=ts.replace("T"," ").replace("Z"," UTC");
 $("temporalImageTitle").textContent=`${item.channel} · ${ts.slice(9,11)}:${ts.slice(11,13)}:${ts.slice(13,15)} UTC`;
 $("temporalImage").src=`/images/${encodeURIComponent(item.image)}?v=${Date.now()}`;
 $("temporalImageCaption").textContent=`${item.width.toLocaleString()} × ${item.height.toLocaleString()} source pixels · reconstructed grayscale DN · ${ts}`;
 if(temporalIndex===0){
  $("temporalDiffTitle").textContent="No previous observation";
  $("temporalDifference").removeAttribute("src");
  $("temporalDiffCaption").textContent="A difference requires two observations. Advance to the next time step.";
  $("temporalMotionTitle").textContent="Cloud-motion tracking requires two observations"; $("temporalMotionImage").removeAttribute("src"); $("temporalMotionCaption").textContent="Advance to the second or third timestamp to estimate apparent feature displacement."; ["motionVectorCount","motionMeanNcc","motionMedianShift","motionBlocksTested","motionCandidates","motionHigh","motionModerate","motionSpatialRejected"].forEach(id=>$(id).textContent="—");
  $("motionQcDetails").textContent="Rejection breakdown will appear when a pair is selected.";
  const exportButton=$("motionExportCsv"); if(exportButton){exportButton.disabled=true;delete exportButton.dataset.fromId;delete exportButton.dataset.toId;$("motionExportStatus").textContent="Select a channel and time pair to enable export.";}
  ["motionMedianSpeed","motionMedianDistance","motionMeanBearing"].forEach(id=>$(id).textContent="—");
  ["temporalValid","temporalCoverage","temporalMeanAbs","temporalMedian","temporalP95"].forEach(id=>$(id).textContent="—");
  return;
 }
 const previous=items[temporalIndex-1];
 $("temporalDiffTitle").textContent=`${previous.timestamp_utc.slice(9,11)}:${previous.timestamp_utc.slice(11,13)}:${previous.timestamp_utc.slice(13,15)} → ${ts.slice(9,11)}:${ts.slice(11,13)}:${ts.slice(13,15)} UTC`;
 $("temporalDiffCaption").textContent="Calculating geographically registered DN differences…";
 try{
  const pair=`${encodeURIComponent(previous.id)}/${encodeURIComponent(item.id)}`;
  const r=await fetch(`/api/temporal-difference/${pair}`); if(!r.ok)throw new Error(await r.text());
  const s=await r.json(); if(token!==temporalRequest)return;
  $("temporalDifference").src=`/api/temporal-difference-image/${pair}.png?v=${Date.now()}`;
  $("temporalValid").textContent=s.valid_overlap_pixel_count.toLocaleString();
  $("temporalCoverage").textContent=`${s.valid_overlap_percent_of_grid}%`;
  $("temporalMeanAbs").textContent=`${s.mean_absolute_dn_change} DN`;
  $("temporalMedian").textContent=`${s.median_signed_dn_change} DN`;
  $("temporalP95").textContent=`${s.p95_absolute_dn_change} DN`;
  $("temporalDiffCaption").textContent=`${s.common_grid_width} × ${s.common_grid_height} ${s.common_grid_crs} grid · ${s.grid_resolution_degrees.longitude}° lon × ${s.grid_resolution_degrees.latitude}° lat · ${s.units}. ${s.alignment}`;
  // Apparent cloud-feature displacement; deliberately not labelled as wind.
  $("temporalMotionTitle").textContent=`${previous.timestamp_utc.slice(9,19).replace("T"," ")} → ${ts.slice(9,19).replace("T"," ")} UTC`;
  $("temporalMotionCaption").textContent="Estimating sparse apparent feature displacement…";
  const mr=await fetch(`/api/cloud-motion/${pair}`); if(!mr.ok)throw new Error(await mr.text());
  const ms=await mr.json(); if(token!==temporalRequest)return;
  const exportButton=$("motionExportCsv"); if(exportButton){exportButton.disabled=false;exportButton.dataset.fromId=previous.id;exportButton.dataset.toId=item.id;$("motionExportStatus").textContent=`${ms.accepted_vectors} accepted vectors · ${ms.confidence_counts?.high||0} high · ${ms.confidence_counts?.moderate||0} moderate`; }
  $("temporalMotionImage").src=`/api/cloud-motion-image/${pair}.png?v=${Date.now()}`;
  $("motionVectorCount").textContent=`${ms.accepted_vectors} moving · ${ms.stationary_matches} stationary`;
  $("motionMeanNcc").textContent=ms.mean_ncc??"—";
  $("motionMedianShift").textContent=ms.median_displacement_grid_pixels==null?"—":`${ms.median_displacement_grid_pixels} grid px`;
  const qc=ms.rejected_by_qc||{}; const confidence=ms.confidence_counts||{};
  $("motionBlocksTested").textContent=Number(ms.candidate_blocks_tested||0).toLocaleString();
  $("motionCandidates").textContent=Number(ms.moving_candidates_before_spatial_qc||0).toLocaleString();
  $("motionHigh").textContent=Number(confidence.high||0).toLocaleString();
  $("motionModerate").textContent=Number(confidence.moderate||0).toLocaleString();
  $("motionSpatialRejected").textContent=Number(ms.spatially_rejected_vectors||0).toLocaleString();
  $("motionMedianSpeed").textContent=ms.median_apparent_speed_kmh==null?"—":`${ms.median_apparent_speed_kmh.toFixed(2)} km/h`;
  $("motionMedianDistance").textContent=ms.median_apparent_displacement_km==null?"—":`${ms.median_apparent_displacement_km.toFixed(2)} km`;
  $("motionMeanBearing").textContent=ms.mean_apparent_bearing_deg==null?"—":`${ms.mean_apparent_bearing_deg.toFixed(1)}°`;
  const summaryCount=Number(ms.summary_vector_count||0);
  $("motionSummaryNote").textContent=`Headline statistics use ${summaryCount} high-confidence vectors only. Moderate-confidence vectors remain plotted but are excluded from the headline speed, distance and bearing.`;
  const reasonLabels=[["insufficient_valid_area","insufficient valid area"],["low_texture","low texture"],["low_correlation","weak correlation"],["ambiguous_match","ambiguous match"],["spatial_inconsistency","spatial inconsistency"]];
  const reasonText=reasonLabels.map(([key,label])=>`${label}: ${Number(qc[key]||0)}`).join(" · ");
  $("motionQcDetails").textContent=`Block/match rejection breakdown: ${reasonText}. Stationary matches excluded from moving vectors: ${Number(ms.stationary_matches||0)}. High/moderate are correlation-quality classes, not probabilities.`;
  renderVectorAudit(previous.id,item.id,ms.vectors||[]);
  $("temporalMotionCaption").textContent=`${ms.algorithm}. ${ms.interpretation} ${ms.limitations.join(" ")}`;
 }catch(err){if(token===temporalRequest)$("temporalDiffCaption").textContent=`Difference unavailable: ${err.message}`;}
}
function renderVectorAudit(fromId,toId,vectors){
 const panel=$("vectorAuditPanel"),select=$("vectorAuditSelect"),img=$("vectorAuditPatches"),details=$("vectorAuditDetails");
 if(!panel||!select||!img||!details)return;
 panel.hidden=!vectors.length;
 if(!vectors.length){img.removeAttribute("src");details.textContent="No accepted vectors are available for this pair.";return;}
 select.innerHTML=vectors.map((v,i)=>`<option value="${i}">#${i+1} · ${v.confidence.toUpperCase()} · ${v.speed_kmh.toFixed(1)} km/h · NCC ${v.ncc.toFixed(3)}</option>`).join("");
 const update=()=>{
  const i=Number(select.value),v=vectors[i];
  img.src=`/api/cloud-motion-audit/${encodeURIComponent(fromId)}/${encodeURIComponent(toId)}/${i}.png?v=${Date.now()}`;
  details.textContent=`Vector #${i+1} · ${v.confidence.toUpperCase()} confidence · Start (${v.start_latitude_deg.toFixed(5)}°, ${v.start_longitude_deg.toFixed(5)}°) · End (${v.end_latitude_deg.toFixed(5)}°, ${v.end_longitude_deg.toFixed(5)}°) · Shift (${v.dx_grid_pixels}, ${v.dy_grid_pixels}) grid px · ${v.distance_km.toFixed(3)} km · ${v.speed_kmh.toFixed(2)} km/h · bearing ${v.bearing_deg.toFixed(1)}° · NCC ${v.ncc.toFixed(3)} · uniqueness ${v.uniqueness.toFixed(3)}`;
 };
 select.onchange=update;select.value="0";update();
}

function initTemporal(){
 const exportButton=$("motionExportCsv");
 if(exportButton)exportButton.addEventListener("click",()=>{
  const fromId=exportButton.dataset.fromId,toId=exportButton.dataset.toId;
  if(!fromId||!toId)return;
  window.location.href=`/api/cloud-motion-export/${encodeURIComponent(fromId)}/${encodeURIComponent(toId)}.csv`;
 });
 $("temporalRange").addEventListener("input",e=>{stopTemporal();setTemporalIndex(Number(e.target.value));});
 $("temporalChannel").addEventListener("change",()=>{stopTemporal();setTemporalIndex(0);});
 $("temporalSpeed").addEventListener("change",()=>{if(temporalTimer){stopTemporal();startTemporal();}});
 $("temporalPlay").addEventListener("click",()=>temporalTimer?stopTemporal():startTemporal());
 $("temporalPrev").addEventListener("click",()=>{stopTemporal();setTemporalIndex(temporalIndex-1);});
 $("temporalNext").addEventListener("click",()=>{stopTemporal();setTemporalIndex(temporalIndex+1);});
 setTemporalIndex(0);
}
function startTemporal(){
 const items=temporalItems($("temporalChannel").value); if(temporalIndex>=items.length-1)setTemporalIndex(0);
 $("temporalPlay").textContent="Ⅱ Pause";
 temporalTimer=setInterval(()=>{if(temporalIndex>=items.length-1){stopTemporal();return;}setTemporalIndex(temporalIndex+1);},Number($("temporalSpeed").value));
}
$("temporalNav").addEventListener("click",()=>{activateWorkspace("temporal");if(!$("temporalImage").getAttribute("src"))initTemporal();});
$("temporalNav").addEventListener("keydown",e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();activateWorkspace("temporal");if(!$("temporalImage").getAttribute("src"))initTemporal();}});

// Three-channel geographic comparison with synchronized Leaflet map extents.
const compareChannels=["IR1","WV","SWIR"];
const compareNames={IR1:"IR1 · 10.8 μm",WV:"WV · 6.7 μm",SWIR:"SWIR · 3.7 μm"};
let compareMaps=[null,null,null],compareOverlays=[null,null,null],compareCrosshairs=[null,null,null],compareInitialized=false,compareSyncing=false,compareRenderToken=0;
function initCompareWorkspace(){
 if(!data)return;
 if(!compareInitialized){
  $("compareEpoch").innerHTML=$("epoch").innerHTML;
  $("compareEpoch").value=$("epoch").value;
  [0,1,2].forEach(i=>{
   const sel=$("compareChannel"+i);
   sel.innerHTML=compareChannels.map(ch=>`<option value="${ch}">${compareNames[ch]}</option>`).join("");
   sel.value=compareChannels[i];
   sel.addEventListener("change",renderCompare);
   compareMaps[i]=L.map("compareMap"+i,{worldCopyJump:true,zoomControl:true}).setView([15,128],3);
   L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",{maxZoom:8,attribution:"&copy; OpenStreetMap contributors"}).addTo(compareMaps[i]);
   compareMaps[i].on("moveend",()=>syncCompareMap(i));
   compareCrosshairs[i]=L.circleMarker([0,128.2],{radius:7,color:"#ffdf6e",weight:2,fillColor:"#ffdf6e",fillOpacity:0,opacity:0,interactive:false}).addTo(compareMaps[i]);
   compareMaps[i].on("mousemove",e=>updateCompareCrosshair(e.latlng,false));
   compareMaps[i].on("click",e=>updateCompareCrosshair(e.latlng,true));
  });
  $("compareEpoch").addEventListener("change",renderCompare);
  $("compareProduct").addEventListener("change",renderCompare);
  $("compareOpacity").addEventListener("input",()=>{
   const v=Number($("compareOpacity").value)/100;
   $("compareOpacityValue").textContent=`${Math.round(v*100)}%`;
   compareOverlays.forEach(o=>o&&o.setOpacity(v));
  });
  $("compareFit").addEventListener("click",fitCompareMaps);
  compareInitialized=true;
 }
 renderCompare();
}
function updateCompareCrosshair(latlng,pinned){
 compareCrosshairs.forEach(marker=>{if(marker)marker.setLatLng(latlng).setStyle({opacity:1});});
 $("compareCoordinateReadout").textContent=`${pinned?"Pinned coordinate":"Cursor coordinate"} · ${latlng.lat.toFixed(4)}° latitude · ${latlng.lng.toFixed(4)}° longitude · Surface location; cloud parallax is not corrected.`;
}
function syncCompareMap(sourceIndex){
 if(compareSyncing)return;
 const source=compareMaps[sourceIndex];if(!source)return;
 compareSyncing=true;
 const center=source.getCenter(),zoom=source.getZoom();
 compareMaps.forEach((m,i)=>{if(m&&i!==sourceIndex)m.setView(center,zoom,{animate:false});});
 compareSyncing=false;
}
function fitCompareMaps(){
 const active=compareMaps.filter(Boolean);if(!active.length)return;
 const bounds=L.latLngBounds([]);
 compareOverlays.forEach((o,i)=>{if(o)bounds.extend(o.getBounds());});
 if(bounds.isValid())active[0].fitBounds(bounds,{padding:[12,12]});
}
async function renderCompare(){
 if(!compareInitialized||!data)return;
 const token=++compareRenderToken,ts=$("compareEpoch").value,product=$("compareProduct").value;
 const channels=[0,1,2].map(i=>$("compareChannel"+i).value);
 [0,1,2].forEach(i=>{$("compareCaption"+i).textContent=`Loading ${channels[i]} · ${ts.replace("T"," ").replace("Z"," UTC")}…`;});
 try{
  const results=await Promise.all(channels.map(async(ch,i)=>{
   const item=data.images.find(x=>x.timestamp_utc===ts&&x.channel===ch);
   if(!item)throw new Error(`No ${ch} image is available for ${ts}.`);
   const r=await fetch(`/api/map/${encodeURIComponent(item.id)}?product=${product}`);
   if(!r.ok)throw new Error(`${ch}: ${await r.text()}`);
   return {item,meta:await r.json(),channel:ch};
  }));
  if(token!==compareRenderToken)return;
  const union=L.latLngBounds([]);
  results.forEach(({item,meta,channel},i)=>{
   if(compareOverlays[i])compareMaps[i].removeLayer(compareOverlays[i]);
   const opacity=Number($("compareOpacity").value)/100;
   compareOverlays[i]=L.imageOverlay(meta.image_url+`&v=${Date.now()}`,meta.bounds,{opacity,interactive:true}).addTo(compareMaps[i]);
   union.extend(meta.bounds);
   $("compareCaption"+i).textContent=`${channel} · ${item.width} × ${item.height} source pixels · ${meta.width} × ${meta.height} map pixels · ${product.toUpperCase()}${product==="bt"?" · PROVISIONAL":""}`;
  });
  if(union.isValid()){
   compareSyncing=true;
   compareMaps.forEach(m=>m.fitBounds(union,{padding:[8,8],animate:false}));
   // The source footprint occupies only part of the rectangular map extent.
   // Add one zoom level while retaining a shared centre and scale.
   const targetZoom=Math.min(compareMaps[0].getZoom()+1,7);
   const targetCenter=compareMaps[0].getCenter();
   compareMaps.forEach(m=>m.setView(targetCenter,targetZoom,{animate:false}));
   compareSyncing=false;
  }
 }catch(err){if(token===compareRenderToken)[0,1,2].forEach(i=>$("compareCaption"+i).textContent=`Comparison unavailable: ${err.message}`);}
}
$("compareNav").addEventListener("click",()=>activateWorkspace("compare"));
$("compareNav").addEventListener("keydown",e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();activateWorkspace("compare");}});


// Candidate cloud-region association across the three historical observations.
let trackingResult=null;
async function runRegionTracking(){
 const status=$("trackingStatus"),body=$("trackingInventory"),stats=$("trackingStats"),pairs=$("trackingPairs");
 status.textContent="Segmenting observations and associating candidate regions…";
 body.innerHTML='<tr><td colspan="8">Processing…</td></tr>';stats.innerHTML="";pairs.innerHTML="";
 $("trackingRun").disabled=true;$("trackingCsvExport").disabled=true;
 const q=new URLSearchParams({
  channel:$("trackingChannel").value,
  percentile:$("trackingPercentile").value,
  polarity:$("trackingPolarity").value,
  min_area:$("trackingMinArea").value,
  max_distance_km:$("trackingMaxDistance").value
 });
 try{
  const r=await fetch(`/api/region-tracking?${q.toString()}`);
  const d=await r.json();if(!r.ok)throw new Error(d.detail||"Tracking failed");
  trackingResult=d;selectedTrackId=null;$("trackExplorer").hidden=true;$("trackHistoryExport").disabled=true;
  const sm=d.summary;
  const statItems=[
   ["OBSERVATIONS",sm.observation_count],
   ["REGION COUNTS",sm.region_counts.join(" / ")],
   ["CANDIDATE TRACKS",sm.track_count],
   ["MULTI-OBSERVATION",sm.multi_observation_tracks],
   ["PERSISTENT ×3",sm.persistent_tracks],
   ["SINGLE-OBSERVATION",sm.single_observation_tracks]
  ];
  stats.innerHTML=statItems.map(([k,v])=>`<div class="falsecolor-stat"><small>${k}</small><b>${v}</b></div>`).join("");
  pairs.innerHTML=d.pair_summaries.map(p=>`<article class="tracking-pair"><h4>${p.from_timestamp.slice(9,15)}Z → ${p.to_timestamp.slice(9,15)}Z</h4><div class="tracking-pair-grid">
   <div><small>PREVIOUS REGIONS</small><b>${p.previous_regions}</b></div>
   <div><small>CURRENT REGIONS</small><b>${p.current_regions}</b></div>
   <div><small>MATCHED</small><b>${p.matched_tracks}</b></div>
   <div><small>NEW / DISAPPEARED</small><b>${p.new_regions} / ${p.disappeared_regions}</b></div>
  </div></article>`).join("");
  const rows=d.tracks.map(t=>{
   const first=t.nodes[0],last=t.nodes[t.nodes.length-1],move=last.displacement_km;
   return `<tr class="tracking-row" data-track-id="${t.track_id}" tabindex="0" role="button" aria-label="Inspect candidate track ${t.track_id}"><td>#${t.track_id}</td><td>${t.status}</td><td>${t.observations_present}/3</td><td>#${first.region_id}</td><td>#${last.region_id}</td><td>${move==null?"—":fmt(move)}</td><td>${last.apparent_speed_kmh==null?"—":fmt(last.apparent_speed_kmh)}</td><td>${last.area_change_percent==null?"—":fmt(last.area_change_percent)+"%"}</td></tr>`;
  }).join("");
  body.innerHTML=rows||'<tr><td colspan="8">No candidate tracks met the selected settings.</td></tr>';
  populateTrackCompareSelectors(d.tracks);
  $("cloudClassRun").disabled=!d.tracks.length;$("cloudClassFilter").value="all";$("cloudClassSearch").value="";$("cloudClassOutput").innerHTML="<div class=\"track-compare-empty\">Select Classify regions to generate exploratory labels.</div>";$("cloudClassStats").innerHTML="";cloudClassRows=[];$("cloudClassExport").disabled=true;
  status.textContent=`Completed · ${d.channel} · ${d.percentile}th percentile · ${d.polarity} regions · maximum centroid distance ${d.maximum_match_distance_km} km. Candidate associations only.`;

  $("trackingCsvExport").disabled=!d.tracks.length;
 }catch(e){
  trackingResult=null;status.textContent=`Tracking unavailable: ${e.message}`;
  body.innerHTML='<tr><td colspan="8">No tracking results.</td></tr>';
 }finally{$("trackingRun").disabled=false;}
}

function populateTrackCompareSelectors(tracks){
 const a=$("trackCompareA"),b=$("trackCompareB"),run=$("trackCompareRun");
 const options=tracks.map(t=>`<option value="${t.track_id}">Track #${t.track_id} · ${t.status} · ${t.observations_present}/3 obs.</option>`).join("");
 a.innerHTML=options||'<option value="">No tracks available</option>';
 b.innerHTML=options||'<option value="">No tracks available</option>';
 a.disabled=b.disabled=run.disabled=tracks.length<2;
 if(tracks.length>1){a.value=String(tracks[0].track_id);b.value=String(tracks[1].track_id);}
 $("trackCompareOutput").innerHTML='<div class="track-compare-empty">Choose two tracks and select Compare tracks.</div>';
}
function trackComparePath(trackA,trackB){
 const all=[...trackA.nodes,...trackB.nodes].filter(n=>Number.isFinite(n.latitude)&&Number.isFinite(n.longitude));
 if(!all.length)return '<div class="track-compare-empty">No valid geographic centroids are available.</div>';
 let minLon=Math.min(...all.map(n=>n.longitude)),maxLon=Math.max(...all.map(n=>n.longitude)),minLat=Math.min(...all.map(n=>n.latitude)),maxLat=Math.max(...all.map(n=>n.latitude));
 if(maxLon-minLon<.03){minLon-=.015;maxLon+=.015;}if(maxLat-minLat<.03){minLat-=.015;maxLat+=.015;}
 const x=lon=>30+(lon-minLon)/(maxLon-minLon)*620,y=lat=>185-(lat-minLat)/(maxLat-minLat)*155;
 const draw=(track,color)=>{const pts=track.nodes.filter(n=>Number.isFinite(n.latitude)&&Number.isFinite(n.longitude));const poly=pts.map(n=>`${x(n.longitude).toFixed(1)},${y(n.latitude).toFixed(1)}`).join(' ');return `<polyline points="${poly}" fill="none" stroke="${color}" stroke-width="3" stroke-dasharray="7 4"/>${pts.map((n,i)=>`<circle cx="${x(n.longitude)}" cy="${y(n.latitude)}" r="6" fill="${color}" stroke="#fff" stroke-width="1.2"><title>Track #${track.track_id} · ${trackTimeLabel(n.timestamp_utc)} · ${n.latitude.toFixed(3)}, ${n.longitude.toFixed(3)}</title></circle>`).join('')}`;};
 return `<div class="track-compare-path"><div class="track-section-title">GEOGRAPHIC CENTROID PATH OVERLAY</div><svg viewBox="0 0 680 210" role="img" aria-label="Overlay comparison of candidate track centroid paths"><defs><pattern id="trackCompareGrid" width="40" height="35" patternUnits="userSpaceOnUse"><path d="M40 0H0V35" fill="none" stroke="#26384b" stroke-width="1"/></pattern></defs><rect width="680" height="210" fill="url(#trackCompareGrid)"/>${draw(trackA,'#ffb236')}${draw(trackB,'#43d7ca')}<text x="30" y="205" fill="#829bb4" font-size="9">${minLon.toFixed(2)}° to ${maxLon.toFixed(2)}° longitude</text><text x="530" y="205" fill="#829bb4" font-size="9">${minLat.toFixed(2)}° to ${maxLat.toFixed(2)}° latitude</text></svg><div class="track-compare-legend"><span style="color:#ffb236">● Track #${trackA.track_id}</span><span style="color:#43d7ca">● Track #${trackB.track_id}</span></div></div>`;
}
function compareTrackMetrics(track){
 const ns=track.nodes,first=ns[0],last=ns[ns.length-1];
 const areaDelta=first.pixel_area?((last.pixel_area-first.pixel_area)/first.pixel_area*100):null;
 const dnDelta=last.mean_dn-first.mean_dn;
 return [["STATUS",track.status],["OBSERVATIONS",`${ns.length}/3`],["START AREA",`${fmt(first.pixel_area)} px`],["LATEST AREA",`${fmt(last.pixel_area)} px`],["AREA CHANGE",areaDelta==null?"—":`${fmt(areaDelta)}%`],["MEAN DN CHANGE",Number.isFinite(dnDelta)?fmt(dnDelta):"—"],["LATEST DISPLACEMENT",last.displacement_km==null?"—":`${fmt(last.displacement_km)} km`],["LATEST APPARENT SPEED",last.apparent_speed_kmh==null?"—":`${fmt(last.apparent_speed_kmh)} km/h`]];
}
function renderTrackComparison(){
 if(!trackingResult)return;
 const idA=Number($("trackCompareA").value),idB=Number($("trackCompareB").value);
 if(!idA||!idB||idA===idB){$("trackCompareOutput").innerHTML='<div class="track-compare-empty">Select two different tracks to compare.</div>';return;}
 const a=trackingResult.tracks.find(t=>t.track_id===idA),b=trackingResult.tracks.find(t=>t.track_id===idB);if(!a||!b)return;
 const metricsA=compareTrackMetrics(a),metricsB=compareTrackMetrics(b);
 const metricCards=(track,metrics,color)=>`<section class="track-compare-card"><h4 style="color:${color}">TRACK #${track.track_id} · ${track.status}</h4><div class="track-compare-metrics">${metrics.map(([k,v])=>`<div><small>${k}</small><b>${v}</b></div>`).join('')}</div></section>`;
 const byA=new Map(a.nodes.map(n=>[n.timestamp_utc,n])),byB=new Map(b.nodes.map(n=>[n.timestamp_utc,n]));
 const history=trackingResult.observations.map(o=>{const na=byA.get(o.timestamp_utc),nb=byB.get(o.timestamp_utc);return `<tr><td>${trackTimeLabel(o.timestamp_utc)}</td><td>${na?`#${na.region_id} · ${fmt(na.pixel_area)} px · DN ${fmt(na.mean_dn)}`:'—'}</td><td>${nb?`#${nb.region_id} · ${fmt(nb.pixel_area)} px · DN ${fmt(nb.mean_dn)}`:'—'}</td><td>${na&&nb?`${fmt(na.latitude)}, ${fmt(na.longitude)}°`:'—'}</td><td>${na&&nb?`${fmt(nb.latitude)}, ${fmt(nb.longitude)}°`:'—'}</td></tr>`;}).join('');
 $("trackCompareOutput").innerHTML=`<div class="track-compare-cards">${metricCards(a,metricsA,'#ffb236')}${metricCards(b,metricsB,'#43d7ca')}</div>${trackComparePath(a,b)}<div class="track-section-title">OBSERVATION-BY-OBSERVATION COMPARISON</div><div class="cloud-table-wrap"><table class="cloud-table"><thead><tr><th>OBSERVATION</th><th>TRACK #${a.track_id} REGION</th><th>TRACK #${b.track_id} REGION</th><th>TRACK A POSITION · LAT/LON</th><th>TRACK B POSITION · LAT/LON</th></tr></thead><tbody>${history}</tbody></table></div><p class="track-explorer-note">Comparison uses the candidate associations produced by the current tracking settings. Region IDs are local to each observation. Apparent displacement and speed are centroid-based descriptors, not wind measurements.</p>`;
}
$("trackCompareRun").addEventListener("click",renderTrackComparison);

// Transparent, descriptive classification of segmented candidate image regions.
let cloudClassRows=[];
function buildCloudClassRows(){
 if(!trackingResult)return [];
 const tracks=trackingResult.tracks||[];
 const areas=tracks.map(t=>t.nodes.reduce((v,n)=>v+n.pixel_area,0)/Math.max(1,t.nodes.length)).sort((a,b)=>a-b);
 const medianArea=areas.length?areas[Math.floor(areas.length/2)]:0;
 const dns=tracks.flatMap(t=>t.nodes.map(n=>n.mean_dn)).sort((a,b)=>a-b);
 const medianDn=dns.length?dns[Math.floor(dns.length/2)]:0;
 return tracks.map(t=>{
  const ns=t.nodes,first=ns[0],last=ns[ns.length-1],meanArea=ns.reduce((v,n)=>v+n.pixel_area,0)/ns.length;
  const areaChange=first.pixel_area?((last.pixel_area-first.pixel_area)/first.pixel_area)*100:null;
  const dnMean=ns.reduce((v,n)=>v+n.mean_dn,0)/ns.length;
  const dnSpread=Math.max(...ns.map(n=>n.mean_dn))-Math.min(...ns.map(n=>n.mean_dn));
  let label,reason;
  if(ns.length===1){label='Transient / single-observation';reason='Detected in one observation only; persistence cannot be assessed.';}
  else if(areaChange!==null&&areaChange>=20){label='Expanding region';reason=`Area increased ${areaChange.toFixed(1)}% between first and latest associated observations.`;}
  else if(areaChange!==null&&areaChange<=-20){label='Contracting region';reason=`Area decreased ${Math.abs(areaChange).toFixed(1)}% between first and latest associated observations.`;}
  else if(ns.length===3&&meanArea>=medianArea){label='Persistent broad feature';reason='Associated in all three observations with mean area at or above the dataset median.';}
  else if(ns.length===3&&dnMean>=medianDn){label='Persistent high-DN feature';reason='Associated in all three observations with mean reconstructed DN at or above the dataset median.';}
  else if(ns.length===3){label='Persistent compact feature';reason='Associated in all three observations with mean area below the dataset median.';}
  else if(dnSpread>=12){label='Variable-intensity feature';reason=`Mean DN range across associated observations is ${dnSpread.toFixed(1)}.`;}
  else {label='Continued feature';reason='Associated in two observations without a large net area change.';}
  const coverage=ns.length/Math.max(1,trackingResult.observations.length);
  const evidence=ns.length===3?'3 observations':`${ns.length} observation${ns.length===1?'':'s'}`;
  return {track_id:t.track_id,status:t.status,observations:ns.length,region_ids:ns.map(n=>n.region_id).join(' → '),label,reason,mean_area:Math.round(meanArea),mean_dn:Number(dnMean.toFixed(2)),area_change_percent:areaChange===null?null:Number(areaChange.toFixed(1)),dn_range:Number(dnSpread.toFixed(1)),coverage:Number((coverage*100).toFixed(1)),evidence};
 });
}
function renderCloudClassification(){
 if(!trackingResult)return;
 cloudClassRows=buildCloudClassRows();
 const labels=[...new Set(cloudClassRows.map(r=>r.label))].sort();
 const filter=$("cloudClassFilter"),old=filter.value;
 filter.innerHTML='<option value="all">All classes</option>'+labels.map(x=>`<option value="${x}">${x}</option>`).join('');
 if(labels.includes(old))filter.value=old;
 const counts=labels.map(label=>[label,cloudClassRows.filter(r=>r.label===label).length]);
 $("cloudClassStats").innerHTML=`<div class="falsecolor-stat"><small>CLASSIFIED TRACKS</small><b>${cloudClassRows.length}</b></div><div class="falsecolor-stat"><small>CLASS CATEGORIES</small><b>${labels.length}</b></div><div class="falsecolor-stat"><small>THREE-OBSERVATION</small><b>${cloudClassRows.filter(r=>r.observations===3).length}</b></div><div class="falsecolor-stat"><small>SINGLE-OBSERVATION</small><b>${cloudClassRows.filter(r=>r.observations===1).length}</b></div>`;
 renderCloudClassTable();
 $("cloudClassExport").disabled=!cloudClassRows.length;
}
function renderCloudClassTable(){
 const filter=$("cloudClassFilter").value,query=$("cloudClassSearch").value.trim().toLowerCase();
 const rows=cloudClassRows.filter(r=>(filter==='all'||r.label===filter)&&(!query||String(r.track_id).includes(query)||r.region_ids.toLowerCase().includes(query)));
 const body=rows.map(r=>`<tr><td>#${r.track_id}</td><td><span class="cloud-class-pill">${r.label}</span></td><td>${r.observations}/3</td><td>${r.region_ids}</td><td>${fmt(r.mean_area)} px</td><td>${fmt(r.mean_dn)}</td><td>${r.area_change_percent===null?'—':`${fmt(r.area_change_percent)}%`}</td><td><span class="cloud-class-bar"><span style="width:${r.coverage}%"></span></span>${r.coverage}%</td><td title="${r.reason}">${r.reason}</td></tr>`).join('');
 $("cloudClassOutput").innerHTML=rows.length?`<div class="cloud-table-wrap"><table class="cloud-class-table"><thead><tr><th>TRACK</th><th>EXPLORATORY CLASS</th><th>OBS.</th><th>REGION SEQUENCE</th><th>MEAN AREA</th><th>MEAN DN</th><th>AREA CHANGE</th><th>OBSERVATION COVERAGE</th><th>CLASSIFICATION BASIS</th></tr></thead><tbody>${body}</tbody></table></div><p class="track-explorer-note">Showing ${rows.length} of ${cloudClassRows.length} candidate tracks. Class labels are descriptive heuristics, not probabilities or validated meteorological classifications.</p>`:'<div class="track-compare-empty">No tracks match this filter.</div>';
}
$("cloudClassRun").addEventListener('click',renderCloudClassification);
$("cloudClassFilter").addEventListener('change',renderCloudClassTable);
$("cloudClassSearch").addEventListener('input',renderCloudClassTable);
$("cloudClassExport").addEventListener('click',()=>{
 if(!cloudClassRows.length)return;
 const cols=['track_id','status','observations','region_ids','class_label','classification_basis','mean_area_pixels','mean_reconstructed_dn','area_change_percent','dn_range','observation_coverage_percent'];
 const esc=v=>{const x=v==null?'':String(v);return /[",\n]/.test(x)?'"'+x.replace(/"/g,'""')+'"':x;};
 const lines=[cols.join(','),...cloudClassRows.map(r=>[r.track_id,r.status,r.observations,r.region_ids,r.label,r.reason,r.mean_area,r.mean_dn,r.area_change_percent,r.dn_range,r.coverage].map(esc).join(','))];
 const blob=new Blob([lines.join('\n')],{type:'text/csv;charset=utf-8'}),a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=`COMS1_${trackingResult.channel}_exploratory_region_classification.csv`;a.click();URL.revokeObjectURL(a.href);
});

let selectedTrackId=null;
function trackTimeLabel(ts){return ts && ts.length>=15 ? `${ts.slice(9,15)}Z` : (ts||"—");}
function trackCell(v){return v===null||v===undefined?"—":v;}
function renderTrackExplorer(trackId){
 if(!trackingResult)return;
 const track=trackingResult.tracks.find(t=>t.track_id===Number(trackId));
 if(!track)return;
 selectedTrackId=track.track_id;
 document.querySelectorAll("#trackingInventory tr[data-track-id]").forEach(row=>row.classList.toggle("selected-track",Number(row.dataset.trackId)===selectedTrackId));
 const panel=$("trackExplorer");panel.hidden=false;
 const nodes=track.nodes;
 const byTime=new Map(nodes.map(n=>[n.timestamp_utc,n]));
 const epochs=trackingResult.observations.map(o=>o.timestamp_utc);
 const first=nodes[0],last=nodes[nodes.length-1];
 $("trackExplorerTitle").textContent=`Track #${track.track_id} · ${track.status} · ${nodes.length}/3 observations`;
 const summary=[
  ["TRACK STATUS",track.status],
  ["OBSERVATIONS",`${nodes.length} / 3`],
  ["START REGION",`#${first.region_id}`],
  ["LATEST REGION",`#${last.region_id}`],
  ["LATEST DISPLACEMENT",last.displacement_km==null?"—":`${fmt(last.displacement_km)} km`],
  ["LATEST APPARENT SPEED",last.apparent_speed_kmh==null?"—":`${fmt(last.apparent_speed_kmh)} km/h`]
 ];
 $("trackExplorerSummary").innerHTML=summary.map(([k,v])=>`<div class="track-summary-card"><small>${k}</small><b>${v}</b></div>`).join("");
 const valid=nodes.filter(n=>Number.isFinite(n.latitude)&&Number.isFinite(n.longitude));
 if(valid.length){
  const lons=valid.map(n=>n.longitude),lats=valid.map(n=>n.latitude);
  let xmin=Math.min(...lons),xmax=Math.max(...lons),ymin=Math.min(...lats),ymax=Math.max(...lats);
  if(xmax-xmin<0.05){xmin-=0.025;xmax+=0.025;} if(ymax-ymin<0.05){ymin-=0.025;ymax+=0.025;}
  const X=lon=>50+(lon-xmin)/(xmax-xmin)*540, Y=lat=>170-(lat-ymin)/(ymax-ymin)*140;
  const points=valid.map(n=>`${X(n.longitude).toFixed(1)},${Y(n.latitude).toFixed(1)}`).join(" ");
  const circles=valid.map(n=>{
   const ix=epochs.indexOf(n.timestamp_utc),col=["#2ad6c9","#ffb236","#789bff"][Math.max(0,ix)];
   return `<circle cx="${X(n.longitude).toFixed(1)}" cy="${Y(n.latitude).toFixed(1)}" r="7" fill="${col}" stroke="#fff" stroke-width="1.5"/><text x="${(X(n.longitude)+11).toFixed(1)}" y="${(Y(n.latitude)-10).toFixed(1)}" fill="#dce9f7" font-size="10">#${n.region_id}</text>`;
  }).join("");
  $("trackPath").innerHTML=`<svg viewBox="0 0 640 210" role="img" aria-label="Candidate track centroid path"><defs><pattern id="trackGrid" width="40" height="35" patternUnits="userSpaceOnUse"><path d="M 40 0 L 0 0 0 35" fill="none" stroke="#26384b" stroke-width="1"/></pattern></defs><rect width="640" height="210" fill="url(#trackGrid)"/><polyline points="${points}" fill="none" stroke="#d5e4f5" stroke-width="2.5" stroke-dasharray="7 6"/>${circles}<text x="50" y="202" fill="#829bb4" font-size="9">${xmin.toFixed(2)}° to ${xmax.toFixed(2)}° longitude</text><text x="500" y="202" fill="#829bb4" font-size="9">${ymin.toFixed(2)}° to ${ymax.toFixed(2)}° latitude</text></svg>`;
 }else $("trackPath").textContent="No valid geographic centroids are available for this track.";
 $("trackObservationGrid").innerHTML=epochs.map((ts,i)=>{
  const n=byTime.get(ts);
  if(!n)return `<article class="track-observation-card missing"><b>${trackTimeLabel(ts)}</b><div class="track-missing">No associated region in this observation</div></article>`;
  const q=new URLSearchParams({latitude:n.latitude,longitude:n.longitude,radius:40,source_id:n.image_id,region_id:n.region_id,percentile:trackingResult.percentile,polarity:trackingResult.polarity,min_area:trackingResult.minimum_area_pixels});
  const imageUrl=`/api/region-context/${n.image_id}.png?${q.toString()}`;
  return `<article class="track-observation-card"><b>${trackTimeLabel(ts)} · REGION #${n.region_id}</b><img loading="lazy" src="${imageUrl}" alt="Region ${n.region_id} at ${trackTimeLabel(ts)} with segmentation outline"><div class="track-observation-metrics"><span>Area <strong>${fmt(n.pixel_area)} px</strong></span><span>Mean DN <strong>${fmt(n.mean_dn)}</strong></span><span>Centroid <strong>${fmt(n.centroid_x)}, ${fmt(n.centroid_y)}</strong></span><span>Position <strong>${fmt(n.latitude)}°, ${fmt(n.longitude)}°</strong></span></div></article>`;
 }).join("");
 // Show the selected track's geographic context in all spectral channels and all observations.
 const channels=["IR1","WV","SWIR"];
 const channelNames={IR1:"IR1 · 10.8 μm",WV:"WV · 6.7 μm",SWIR:"SWIR · 3.7 μm"};
 const channelIds=trackingResult.observations.map((obs,i)=>({ts:obs.timestamp_utc,satellite:32+i}));
 const trackChannel=trackingResult.channel;
 $("trackMultiChannelIntro").textContent=`Track #${track.track_id} · ${channelNames[trackChannel]||trackChannel} generated the candidate association. Each cell shows geographic context at the track position for that timestamp; only ${trackChannel} has the selected segmentation boundary. Other channels are context comparisons, not independently tracked regions.`;
 $("trackMultiChannelGrid").innerHTML=channelIds.flatMap((epoch,i)=>{
  const exact=byTime.get(epoch.ts);
  const anchor=exact||nodes.reduce((best,n)=>Math.abs(epochs.indexOf(n.timestamp_utc)-i)<Math.abs(epochs.indexOf(best.timestamp_utc)-i)?n:best,nodes[0]);
  return channels.map(channel=>{
   const imageId=`IMG_ENH_${epoch.satellite}_${channel}_20190512_${epoch.ts.slice(9,15)}_COMPOSITE`;
   const hasTrackChannel=channel===trackChannel&&!!exact;
   const q=new URLSearchParams({latitude:anchor.latitude,longitude:anchor.longitude,radius:128});
   if(hasTrackChannel){q.set("source_id",exact.image_id);q.set("region_id",exact.region_id);q.set("percentile",trackingResult.percentile);q.set("polarity",trackingResult.polarity);q.set("min_area",trackingResult.minimum_area_pixels);}
   const status=exact?`Region #${exact.region_id} position`:`Nearest observed track position · ${trackTimeLabel(anchor.timestamp_utc)}`;
   const outline=hasTrackChannel?" · selected boundary":" · context only";
   return `<article class="track-multichannel-card ${hasTrackChannel?"is-track-channel":""}"><h4>${trackTimeLabel(epoch.ts)} <span>${channel}</span></h4><img loading="lazy" src="/api/region-context/${imageId}.png?${q.toString()}" alt="${channel} context at ${trackTimeLabel(epoch.ts)}" onerror="this.closest('.track-multichannel-card').classList.add('is-missing');this.alt='Context unavailable for this channel and timestamp';"><div class="track-mc-meta">${channelNames[channel]}<br>${status}${outline}</div></article>`;
  });
 }).join("");
 $("trackHistoryTable").innerHTML=nodes.map(n=>`<tr><td>${trackTimeLabel(n.timestamp_utc)}</td><td>#${n.region_id}</td><td>${fmt(n.pixel_area)}</td><td>${fmt(n.mean_dn)}</td><td>${fmt(n.centroid_x)}, ${fmt(n.centroid_y)}</td><td>${fmt(n.latitude)}</td><td>${fmt(n.longitude)}</td><td>${trackCell(n.displacement_km)==="—"?"—":fmt(n.displacement_km)}</td><td>${trackCell(n.apparent_speed_kmh)==="—"?"—":fmt(n.apparent_speed_kmh)}</td><td>${trackCell(n.area_change_percent)==="—"?"—":fmt(n.area_change_percent)+"%"}</td></tr>`).join("");
 $("trackHistoryExport").disabled=false;
 panel.scrollIntoView({behavior:"smooth",block:"start"});
}
$("trackingInventory").addEventListener("click",e=>{
 const row=e.target.closest("tr[data-track-id]");if(row)renderTrackExplorer(row.dataset.trackId);
});
$("trackingInventory").addEventListener("keydown",e=>{
 if((e.key==="Enter"||e.key===" ")&&e.target.matches("tr[data-track-id]")){e.preventDefault();renderTrackExplorer(e.target.dataset.trackId);}
});
$("trackHistoryExport").addEventListener("click",()=>{
 if(!trackingResult||selectedTrackId===null)return;
 const track=trackingResult.tracks.find(t=>t.track_id===selectedTrackId);if(!track)return;
 const cols=["track_id","timestamp_utc","region_id","pixel_area","mean_dn","centroid_x","centroid_y","latitude","longitude","displacement_km","bearing_deg","apparent_speed_kmh","area_change_percent","match_distance_km","match_score"];
 const esc=v=>{const x=v==null?"":String(v);return /[",\n]/.test(x)?'"'+x.replace(/"/g,'""')+'"':x;};
 const lines=[cols.join(","),...track.nodes.map(n=>[track.track_id,n.timestamp_utc,n.region_id,n.pixel_area,n.mean_dn,n.centroid_x,n.centroid_y,n.latitude,n.longitude,n.displacement_km,n.bearing_deg,n.apparent_speed_kmh,n.area_change_percent,n.match_distance_km,n.match_score].map(esc).join(","))];
 const blob=new Blob([lines.join("\n")],{type:"text/csv;charset=utf-8"}),a=document.createElement("a");
 a.href=URL.createObjectURL(blob);a.download=`COMS1_${trackingResult.channel}_track_${track.track_id}_history.csv`;a.click();URL.revokeObjectURL(a.href);
});

$("trackingNav").addEventListener("click",()=>activateWorkspace("tracking"));
$("trackingNav").addEventListener("keydown",e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();activateWorkspace("tracking");}});
$("trackingRun").addEventListener("click",runRegionTracking);
$("trackingCsvExport").addEventListener("click",()=>{
 if(!trackingResult)return;
 const cols=["track_id","timestamp_utc","region_id","pixel_area","mean_dn","centroid_x","centroid_y","latitude","longitude","displacement_km","bearing_deg","apparent_speed_kmh","area_change_percent","match_distance_km","match_score"];
 const esc=v=>{const x=v==null?"":String(v);return /[",\n]/.test(x)?'"'+x.replace(/"/g,'""')+'"':x;};
 const lines=[cols.join(","),...trackingResult.tracks.flatMap(t=>t.nodes.map(n=>[t.track_id,n.timestamp_utc,n.region_id,n.pixel_area,n.mean_dn,n.centroid_x,n.centroid_y,n.latitude,n.longitude,n.displacement_km,n.bearing_deg,n.apparent_speed_kmh,n.area_change_percent,n.match_distance_km,n.match_score].map(esc).join(",")))];
 const blob=new Blob([lines.join("\n")],{type:"text/csv;charset=utf-8"}),a=document.createElement("a");
 a.href=URL.createObjectURL(blob);a.download=`COMS1_${trackingResult.channel}_candidate_region_tracks.csv`;a.click();URL.revokeObjectURL(a.href);
});

// Five integrated archive-analysis workspaces.
const addonTrackingCache={};
async function fetchTracks(channel,percentile=65,polarity="bright",minArea=80){
 const key=[channel,percentile,polarity,minArea].join("|");if(addonTrackingCache[key])return addonTrackingCache[key];
 const q=new URLSearchParams({channel,percentile,polarity,min_area:minArea,max_distance_km:250});
 const r=await fetch(`/api/region-tracking?${q}`);const d=await r.json();if(!r.ok)throw new Error(d.detail||"Tracking request failed");addonTrackingCache[key]=d;return d;
}
function addonBarChart(rows,labelKey,valueKey){
 if(!rows.length)return '<div class="track-compare-empty">No values available.</div>';
 const max=Math.max(1,...rows.map(x=>Number(x[valueKey])||0));
 return `<div class="addon-bars">${rows.map(x=>`<div class="addon-bar-row"><span>${x[labelKey]}</span><div><i style="width:${Math.max(1,(Number(x[valueKey])||0)/max*100)}%"></i></div><b>${fmt(x[valueKey])}</b></div>`).join("")}</div>`;
}
async function runStatistics(){
 const btn=$("statsRun");btn.disabled=true;btn.textContent="Calculating…";
 try{
  const percentile=Number($("statsPercentile").value),polarity=$("statsPolarity").value,minArea=Number($("statsMinArea").value);
  const results=await Promise.all(["IR1","WV","SWIR"].map(ch=>fetchTracks(ch,percentile,polarity,minArea)));
  const all=results.flatMap(d=>d.tracks.map(t=>({...t,channel:d.channel}))),nodes=all.flatMap(t=>t.nodes);
  const persistent=all.filter(t=>t.nodes.length===3).length,multi=all.filter(t=>t.nodes.length>1).length;
  const meanArea=nodes.length?nodes.reduce((a,n)=>a+n.pixel_area,0)/nodes.length:0,meanDn=nodes.length?nodes.reduce((a,n)=>a+n.mean_dn,0)/nodes.length:0;
  $("statsKpis").innerHTML=[["CANDIDATE TRACKS",all.length],["PERSISTENT · 3/3",persistent],["MULTI-OBSERVATION",multi],["OBSERVED REGIONS",nodes.length],["MEAN REGION AREA",`${fmt(meanArea)} px`],["MEAN RECONSTRUCTED DN",fmt(meanDn)]].map(([k,v])=>`<div class="falsecolor-stat"><small>${k}</small><b>${v}</b></div>`).join("");
  $("statsChannelChart").innerHTML=addonBarChart(results.map(d=>({label:d.channel,value:d.summary.region_counts.reduce((a,b)=>a+b,0)})),"label","value");
  $("statsPersistenceChart").innerHTML=addonBarChart([{label:"3 of 3",value:all.filter(t=>t.nodes.length===3).length},{label:"2 of 3",value:all.filter(t=>t.nodes.length===2).length},{label:"1 of 3",value:all.filter(t=>t.nodes.length===1).length}],"label","value");
  const epochs=data.observations_utc;
  $("statsAreaChart").innerHTML=addonBarChart(epochs.map((ts,i)=>{const ns=nodes.filter(n=>n.timestamp_utc===ts);return {label:trackTimeLabel(ts),value:ns.length?ns.reduce((a,n)=>a+n.pixel_area,0)/ns.length:0};}),"label","value");
  $("statsDnChart").innerHTML=addonBarChart(results.map(d=>{const ns=d.tracks.flatMap(t=>t.nodes);return {label:d.channel,value:ns.length?ns.reduce((a,n)=>a+n.mean_dn,0)/ns.length:0};}),"label","value");
 }catch(e){$("statsKpis").innerHTML=`<div class="track-compare-empty">Statistics unavailable: ${e.message}</div>`;}finally{btn.disabled=false;btn.textContent="Calculate statistics";}
}
$("statsRun").addEventListener("click",runStatistics);

let animationIndex=0,animationTimer=null;
function renderAnimation(){if(!data)return;const ch=$("animChannel").value,ts=data.observations_utc;animationIndex=Math.max(0,Math.min(2,Number($("animRange").value)||0));const item=data.images.find(x=>x.timestamp_utc===ts[animationIndex]&&x.channel===ch);if(!item)return;$("animImage").src=`/images/${encodeURIComponent(item.image)}`;$("animTitle").textContent=`${item.timestamp_utc.replace("T"," ").replace("Z"," UTC")} · ${ch} · ${item.width} × ${item.height}`;$("animCounter").textContent=`${animationIndex+1} / ${ts.length}`;$("animRange").value=animationIndex;}
function stopAnimation(){if(animationTimer){clearInterval(animationTimer);animationTimer=null;}$("animPlay").textContent="▶ Play";}
$("animPlay").addEventListener("click",()=>{if(animationTimer){stopAnimation();return;}$("animPlay").textContent="Ⅱ Pause";renderAnimation();animationTimer=setInterval(()=>{animationIndex=(animationIndex+1)%3;$("animRange").value=animationIndex;renderAnimation();},Number($("animSpeed").value));});
$("animPrev").addEventListener("click",()=>{stopAnimation();animationIndex=(animationIndex+2)%3;$("animRange").value=animationIndex;renderAnimation();});
$("animNext").addEventListener("click",()=>{stopAnimation();animationIndex=(animationIndex+1)%3;$("animRange").value=animationIndex;renderAnimation();});
$("animRange").addEventListener("input",()=>{stopAnimation();animationIndex=Number($("animRange").value);renderAnimation();});
$("animChannel").addEventListener("change",renderAnimation);$("animSpeed").addEventListener("change",()=>{if(animationTimer){stopAnimation();$("animPlay").click();}});

let trackLeaflet=null,trackLayer=null;
async function runTrackMap(){
 const btn=$("trackMapRun");btn.disabled=true;$("trackMapStatus").textContent="Loading candidate associations…";
 try{
  const d=await fetchTracks($("trackMapChannel").value);if(!trackLeaflet){trackLeaflet=L.map("trackMapCanvas",{worldCopyJump:true}).setView([10,128],3);L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",{maxZoom:8,attribution:"&copy; OpenStreetMap"}).addTo(trackLeaflet);trackLayer=L.layerGroup().addTo(trackLeaflet);}trackLayer.clearLayers();
  const filter=$("trackMapFilter").value,limit=Number($("trackMapLimit").value);let tracks=d.tracks.filter(t=>filter==="all"||(filter==="persistent"&&t.nodes.length===3)||(filter==="multi"&&t.nodes.length>1)||(filter==="single"&&t.nodes.length===1)).slice(0,limit);const bounds=[];
  tracks.forEach(t=>{const pts=t.nodes.filter(n=>Number.isFinite(n.latitude)&&Number.isFinite(n.longitude)).map(n=>[n.latitude,n.longitude]);if(!pts.length)return;pts.forEach(p=>bounds.push(p));if(pts.length>1)L.polyline(pts,{color:t.nodes.length===3?"#37d7c9":"#ffb236",weight:2,opacity:.75,dashArray:"5 5"}).addTo(trackLayer);pts.forEach((p,i)=>L.circleMarker(p,{radius:4,color:"#f4f7fb",weight:1,fillColor:t.nodes.length===3?"#37d7c9":"#ffb236",fillOpacity:.95}).bindPopup(`<b>Track #${t.track_id}</b><br>${t.status}<br>${trackTimeLabel(t.nodes[i].timestamp_utc)}<br>Region #${t.nodes[i].region_id}<br>${p[0].toFixed(3)}°, ${p[1].toFixed(3)}°`).addTo(trackLayer));});
  if(bounds.length)trackLeaflet.fitBounds(bounds,{padding:[25,25],maxZoom:5});$("trackMapStatus").textContent=`${tracks.length} candidate tracks plotted · ${bounds.length} observed centroids · ${d.channel}. Paths indicate candidate associations, not verified cloud identities.`;
 }catch(e){$("trackMapStatus").textContent=`Map unavailable: ${e.message}`;}finally{btn.disabled=false;}
}
$("trackMapRun").addEventListener("click",runTrackMap);$("trackMapChannel").addEventListener("change",()=>{if(trackLeaflet)runTrackMap();});$("trackMapFilter").addEventListener("change",()=>{if(trackLeaflet)runTrackMap();});$("trackMapLimit").addEventListener("change",()=>{if(trackLeaflet)runTrackMap();});

let generatedReportBlob=null;
function htmlEsc(v){return String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));}
async function generateReport(){const btn=$("reportGenerate");btn.disabled=true;btn.textContent="Generating…";try{
 const ch=$("reportChannel").value,d=await fetchTracks(ch),tracks=d.tracks,nodes=tracks.flatMap(t=>t.nodes),meanArea=nodes.length?nodes.reduce((a,n)=>a+n.pixel_area,0)/nodes.length:0,meanDn=nodes.length?nodes.reduce((a,n)=>a+n.mean_dn,0)/nodes.length:0;
 const rows=$("reportTracks").value==="yes"?`<h2>Candidate track inventory</h2><table><thead><tr><th>Track</th><th>Status</th><th>Obs.</th><th>Region sequence</th><th>Mean area px</th><th>Mean DN</th></tr></thead><tbody>${tracks.map(t=>`<tr><td>${t.track_id}</td><td>${htmlEsc(t.status)}</td><td>${t.nodes.length}/3</td><td>${t.nodes.map(n=>"#"+n.region_id).join(" → ")}</td><td>${fmt(t.nodes.reduce((a,n)=>a+n.pixel_area,0)/t.nodes.length)}</td><td>${fmt(t.nodes.reduce((a,n)=>a+n.mean_dn,0)/t.nodes.length)}</td></tr>`).join("")}</tbody></table>`:"";
 const html=`<!doctype html><html><head><meta charset="utf-8"><title>COMS-1 Historical Image Analysis</title><style>body{font:14px Arial,sans-serif;max-width:1100px;margin:35px auto;padding:0 22px;color:#182536}h1,h2{color:#163b55}header{border-bottom:3px solid #2d9b9b;padding-bottom:15px}.warning{background:#fff4d8;padding:12px;border-left:4px solid #d49b2e}table{border-collapse:collapse;width:100%;font-size:12px}td,th{border:1px solid #cbd5df;padding:7px;text-align:left}th{background:#eaf0f5}.kpis{display:flex;gap:12px;flex-wrap:wrap}.kpis div{border:1px solid #ccd5df;padding:12px;min-width:130px}.muted{color:#566779;font-size:12px}</style></head><body><header><h1>COMS-1 Historical Image Analysis</h1><p>Research dataset · 12 May 2019 · Chollian-1</p></header><p class="warning"><b>Research-data limitation:</b> These are historical reconstructed images, not live observations. Pixel calibration is provisional; original DN preservation through compressed-image decoding is unverified.</p><h2>Dataset scope</h2><p>Three observation times: ${data.observations_utc.map(htmlEsc).join(", ")}. Spectral channels: IR1 (10.8 μm), WV (6.7 μm), SWIR (3.7 μm).</p><h2>${ch} candidate-region summary</h2><div class="kpis"><div><b>${d.summary.track_count}</b><br>Candidate tracks</div><div><b>${d.summary.persistent_tracks}</b><br>Persistent associations · 3/3</div><div><b>${d.summary.multi_observation_tracks}</b><br>Multi-observation tracks</div><div><b>${fmt(meanArea)} px</b><br>Mean region area</div><div><b>${fmt(meanDn)}</b><br>Mean reconstructed DN</div></div>${rows}<h2>Method and limitations</h2><p>${htmlEsc(d.method)} Track IDs are candidate image-region associations, not verified cloud identities. Apparent displacement is not wind speed. DN values are reconstructed 8-bit image values and are not calibrated radiance, reflectance or physical temperature. Geographic placement uses supplied navigation metadata; independent ground-control validation and cloud parallax correction remain outstanding.</p><p class="muted">Generated by COMS-1 Weather Analysis research prototype. Statistics depend on segmentation percentile ${htmlEsc(d.percentile)}, polarity ${htmlEsc(d.polarity)} and minimum area ${htmlEsc(d.minimum_area_pixels)} pixels.</p></body></html>`;
 generatedReportBlob=new Blob([html],{type:"text/html;charset=utf-8"});$("reportPreview").innerHTML=`<div class="report-preview-sheet"><h2>COMS-1 Historical Image Analysis</h2><p>Dataset scope · ${data.images.length} image products · ${data.observations_utc.length} timestamps · 3 channels</p><div class="addon-kpis"><div class="falsecolor-stat"><small>CANDIDATE TRACKS</small><b>${d.summary.track_count}</b></div><div class="falsecolor-stat"><small>PERSISTENT · 3/3</small><b>${d.summary.persistent_tracks}</b></div><div class="falsecolor-stat"><small>MEAN AREA</small><b>${fmt(meanArea)} px</b></div><div class="falsecolor-stat"><small>MEAN DN</small><b>${fmt(meanDn)}</b></div></div><p>${tracks.length} candidate tracks in ${ch}. ${$("reportTracks").value==="yes"?"Track inventory included in downloaded report.":"Track inventory omitted."}</p><p class="report-warning">Historical reconstructed images; provisional calibration; DN statistics are not physical measurements.</p></div>`;$("reportDownload").disabled=false;
 }catch(e){$("reportPreview").textContent=`Report generation failed: ${e.message}`;}finally{btn.disabled=false;btn.textContent="Generate report";}}
$("reportGenerate").addEventListener("click",generateReport);$("reportDownload").addEventListener("click",()=>{if(!generatedReportBlob)return;const a=document.createElement("a");a.href=URL.createObjectURL(generatedReportBlob);a.download="COMS1_historical_analysis_report.html";a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);});

function renderDataset(){if(!data)return;const epochs=data.observations_utc;const sel=$("datasetEpoch");if(sel.options.length===1)sel.innerHTML='<option value="all">All observations</option>'+epochs.map(t=>`<option value="${t}">${t.replace("T"," ").replace("Z"," UTC")}</option>`).join("");const items=data.images;$("datasetKpis").innerHTML=[["IMAGE PRODUCTS",items.length],["OBSERVATION TIMES",epochs.length],["SPECTRAL CHANNELS",new Set(items.map(x=>x.channel)).size],["MISSION","COMS-1"]].map(([k,v])=>`<div class="falsecolor-stat"><small>${k}</small><b>${v}</b></div>`).join("");const epoch=$("datasetEpoch").value||"all",ch=$("datasetChannel").value||"all",term=($("datasetSearch").value||"").toLowerCase();const rows=items.filter(x=>(epoch==="all"||x.timestamp_utc===epoch)&&(ch==="all"||x.channel===ch)&&(!term||x.id.toLowerCase().includes(term)||x.image.toLowerCase().includes(term)));$("datasetCount").textContent=`${rows.length} of ${items.length} image products`;$("datasetRows").innerHTML=rows.map(x=>`<tr><td>${htmlEsc(x.timestamp_utc)}</td><td>${htmlEsc(x.channel)}</td><td>${htmlEsc(x.id)}</td><td>${x.width} × ${x.height}</td><td>${htmlEsc(x.image)}</td><td><a href="/images/${encodeURIComponent(x.image)}" target="_blank" rel="noopener">Open image ↗</a></td></tr>`).join("")||'<tr><td colspan="6">No products match these filters.</td></tr>';}
["datasetEpoch","datasetChannel"].forEach(id=>$(id).addEventListener("change",renderDataset));$("datasetSearch").addEventListener("input",renderDataset);$("datasetExport").addEventListener("click",()=>{const rows=[...$("datasetRows").querySelectorAll("tr")].filter(r=>r.cells.length===6).map(r=>[...r.cells].slice(0,5).map(c=>'"'+c.textContent.replace(/"/g,'""')+'"').join(","));const csv=["timestamp_utc,channel,image_id,dimensions,filename",...rows].join("\n");const a=document.createElement("a"),u=URL.createObjectURL(new Blob([csv],{type:"text/csv"}));a.href=u;a.download="COMS1_dataset_catalog.csv";a.click();URL.revokeObjectURL(u);});

// Four atmospheric-intelligence terminals. All values are image-derived research indicators.
const intelState={hotspots:[],hotspotMap:null,hotspotLayer:null,populationLayer:null,anomalyOverlay:null,lastPrecip:null,compassTimer:null};
const intelEpochs=()=>data?.observations_utc||[];
const ir1At=ts=>data.images.find(v=>v.channel==="IR1"&&v.timestamp_utc===ts);
function initIntelSelectors(){
 const epochs=intelEpochs(),opts=epochs.map(t=>`<option value="${t}">${t.slice(11,19)} UTC</option>`).join("");
 ["precipEpoch","compassFrom","compassTo"].forEach(id=>{const el=$(id);if(el&&!el.options.length)el.innerHTML=opts;});
 if($("precipEpoch"))$("precipEpoch").value=epochs[0];
 if($("precipImage"))setPrecipImage();
 if($("compassFrom"))$("compassFrom").value=epochs[0];
 if($("compassTo"))$("compassTo").value=epochs[1]||epochs[0];
 const first=ir1At(epochs[0]);if(first){$("precipX").max=first.width-1;$("precipY").max=first.height-1;$("precipX").value=Math.round(first.width*.52);$("precipY").value=Math.round(first.height*.42);}
}
function intelKpi(label,value,sub=""){return `<div class="panel intel-kpi"><small>${label}</small><b>${value}</b>${sub?`<em>${sub}</em>`:""}</div>`;}
function bearingLabel(deg){if(deg==null||!Number.isFinite(Number(deg)))return "Unavailable";const dirs=["N","NE","E","SE","S","SW","W","NW"];return dirs[Math.round(Number(deg)/45)%8]+` · ${Number(deg).toFixed(1)}°`;}
function setPrecipImage(){
 const item=ir1At($("precipEpoch").value),img=$("precipImage");if(!item||!img)return;
 img.src=`/images/${encodeURIComponent(item.image)}?v=${Date.now()}`;
 img.dataset.width=item.width;img.dataset.height=item.height;
}
$("precipImage").addEventListener("click",ev=>{
 const img=ev.currentTarget,rect=img.getBoundingClientRect(),iw=Number(img.dataset.width),ih=Number(img.dataset.height);
 const scale=Math.min(rect.width/iw,rect.height/ih),rw=iw*scale,rh=ih*scale,ox=(rect.width-rw)/2,oy=(rect.height-rh)/2;
 const cx=ev.clientX-rect.left,cy=ev.clientY-rect.top;if(cx<ox||cx>ox+rw||cy<oy||cy>oy+rh)return;
 $("precipX").value=Math.round((cx-ox)/rw*iw);$("precipY").value=Math.round((cy-oy)/rh*ih);
 $("precipLocation").textContent=`Selected pixel (${ $("precipX").value }, ${ $("precipY").value })`;
});

async function runPrecipitation(){
 const ts=$("precipEpoch").value,item=ir1At(ts);if(!item)return;
 const x=Number($("precipX").value),y=Number($("precipY").value),radius=Number($("precipRadius").value);
 $("precipRun").disabled=true;$("precipStatus").textContent="Sampling the selected geographic location across the historical IR1 sequence…";
 try{
  const epochs=intelEpochs(),ei=epochs.indexOf(ts),prev=ir1At(epochs[Math.max(0,ei-1)]);
  const motionQuery=prev&&prev.id!==item.id?`&from_id=${encodeURIComponent(prev.id)}&to_id=${encodeURIComponent(item.id)}`:"";
  const url=`/api/intelligence/${encodeURIComponent(item.id)}?x=${x}&y=${y}&radius=${radius}${motionQuery}`;
  const r=await fetch(url);const d=await r.json();if(!r.ok)throw new Error(d.detail||r.statusText);intelState.lastPrecip=d;
  const a=d.precipitation_assessment,score=a?.indicator_score;
  $("precipKpis").innerHTML=[intelKpi("IMAGE INDICATOR INDEX",score==null?"Unavailable":`${score.toFixed(1)} / 100`),intelKpi("COLD-PIXEL PROXY",a?.cold_proxy_fraction_percent==null?"—":`${a.cold_proxy_fraction_percent.toFixed(1)}%`),intelKpi("MEDIAN LUT TEMPERATURE",a?.median_lut_temperature_c==null?"—":`${a.median_lut_temperature_c.toFixed(1)} °C`)].join("");
  $("precipLocation").textContent=`${Math.abs(d.selected_pixel.latitude).toFixed(4)}° ${d.selected_pixel.latitude>=0?"N":"S"} · ${Math.abs(d.selected_pixel.longitude).toFixed(4)}° ${d.selected_pixel.longitude>=0?"E":"W"}`;
  $("precipAssessment").innerHTML=a?.available?`<strong>${a.category}</strong><span>Experimental image indicator · ${score.toFixed(1)}/100</span><p>${d.trend}</p>`:"Insufficient valid image pixels at this location.";
  const mv=d.motion?.mean_apparent_bearing_deg;
  $("precipMovement").textContent=mv==null?"No accepted vectors":`${bearingLabel(mv)} · image-wide`;
  
  $("precipHistory").innerHTML=d.temporal_history.map(q=>`<div class="intel-history-row"><span>${q.timestamp_utc.slice(11,19)} UTC</span><b>${q.available?q.cold_proxy_fraction_percent.toFixed(1)+"% cold-pixel proxy":"Unavailable"}</b><i>${q.available?q.category:"—"}</i></div>`).join("");
  $("precipStatus").textContent=`Analysis complete · ${a?.valid_pixels??0} valid local pixels · ${d.scope}`;
 }catch(e){$("precipStatus").textContent=`Analysis failed: ${e.message}`;}finally{$("precipRun").disabled=false;}
}
async function runPrediction(){
 const btn=$("predictionRun");btn.disabled=true;btn.textContent="Analysing…";
 try{
  const channel=$("predictionChannel").value,pct=Number($("predictionPercentile").value),area=Number($("predictionMinArea").value);
  const q=new URLSearchParams({channel,percentile:pct,polarity:"bright",min_area:area,max_distance_km:250});
  const [trackRes,motionA,motionB]=await Promise.all([
   fetch(`/api/region-tracking?${q}`),
   fetch(`/api/cloud-motion/${encodeURIComponent(data.images.find(z=>z.channel===channel&&z.timestamp_utc===intelEpochs()[0]).id)}/${encodeURIComponent(data.images.find(z=>z.channel===channel&&z.timestamp_utc===intelEpochs()[1]).id)}`),
   fetch(`/api/cloud-motion/${encodeURIComponent(data.images.find(z=>z.channel===channel&&z.timestamp_utc===intelEpochs()[1]).id)}/${encodeURIComponent(data.images.find(z=>z.channel===channel&&z.timestamp_utc===intelEpochs()[2]).id)}`)
  ]);
  const [tr,m1,m2]=await Promise.all([trackRes.json(),motionA.json(),motionB.json()]);if(!trackRes.ok)throw new Error(tr.detail||"Region analysis failed");if(!motionA.ok||!motionB.ok)throw new Error("Motion analysis failed");
  const persistent=tr.tracks.filter(t=>t.nodes.length===3).length,multi=tr.tracks.filter(t=>t.nodes.length>1).length;
  const means=[m1.mean_apparent_bearing_deg,m2.mean_apparent_bearing_deg].filter(v=>v!=null);
  const trend=means.length?`Apparent feature movement is measurable in ${means.length} adjacent pair(s).`:`No high-confidence dominant motion bearing was available.`;
  $("predictionKpis").innerHTML=[intelKpi("OBSERVATIONS",3),intelKpi("MULTI-OBSERVATION CANDIDATES",multi),intelKpi("PERSISTENT CANDIDATES",persistent)].join("");
  $("predictionTimeline").innerHTML=tr.observations.map((o,i)=>`<div class="prediction-step"><small>${o.timestamp_utc.slice(11,19)} UTC</small><b>${o.regions.length} segmented regions</b><span>${i===0?"Initial observation":`${o.regions.length-tr.observations[i-1].regions.length>=0?"Net increase":"Net decrease"} in region count versus previous image`}</span></div>`).join("");
  $("predictionHeadline").textContent=`${channel} · ${persistent} candidate associations persist across all three observations`;
  $("predictionFindings").innerHTML=[`<p>${multi} candidate associations occur in more than one observation; ${persistent} occur in all three.</p>`,`<p>${trend}</p>`,`<p>Candidate region count sequence: ${tr.summary.region_counts.join(" → ")}.</p>`].join("");
  const pairItems=[];
  for(let i=0;i<2;i++){
   const from=data.images.find(z=>z.channel===channel&&z.timestamp_utc===intelEpochs()[i]);
   const to=data.images.find(z=>z.channel===channel&&z.timestamp_utc===intelEpochs()[i+1]);
   const rr=await fetch(`/api/temporal-difference/${encodeURIComponent(from.id)}/${encodeURIComponent(to.id)}`);
   const dd=await rr.json();if(!rr.ok)throw new Error(dd.detail||"Anomaly comparison failed");
   const im=`/api/temporal-difference-image/${encodeURIComponent(from.id)}/${encodeURIComponent(to.id)}.png`;
   pairItems.push(`<article class="anomaly-card"><div class="eyebrow">${from.timestamp_utc.slice(11,19)} → ${to.timestamp_utc.slice(11,19)} UTC</div><img src="${im}?v=${Date.now()}" alt="Registered image change field"><b>${dd.anomaly_pixel_percent}% anomaly candidates</b><span>${dd.anomaly_pixel_count.toLocaleString()} pixels · robust threshold ${dd.anomaly_threshold_dn} DN · P95 ${dd.p95_absolute_dn_change} DN</span></article>`);
  }
  $("predictionAnomalies").innerHTML=pairItems.join("");
  $("predictionHeadline").textContent=`${channel} · ${persistent} persistent candidate associations`;
 }catch(e){$("predictionHeadline").textContent="Analysis unavailable";$("predictionFindings").textContent=e.message;}finally{btn.disabled=false;btn.textContent="Analyse image sequence";}
}
async function loadAnomalyOverlay(){
 if(!intelState.hotspotMap)return;
 if(intelState.anomalyOverlay){intelState.hotspotMap.removeLayer(intelState.anomalyOverlay);intelState.anomalyOverlay=null;}
 if(!$("anomalyToggle").checked)return;
 const ch="IR1",epochs=intelEpochs(),a=data.images.find(z=>z.channel===ch&&z.timestamp_utc===epochs[1]),b=data.images.find(z=>z.channel===ch&&z.timestamp_utc===epochs[2]);
 if(!a||!b)return;
 $("populationStatus").textContent="";
 try{
  const [diff,mapMeta]=await Promise.all([
   fetch(`/api/temporal-difference/${encodeURIComponent(a.id)}/${encodeURIComponent(b.id)}`).then(r=>r.json()),
   fetch(`/api/map/${encodeURIComponent(a.id)}?product=dn`).then(r=>r.json())
  ]);
  if(!diff.valid_overlap_pixel_count)throw new Error("No valid common image overlap");
  intelState.anomalyOverlay=L.imageOverlay(`/api/temporal-difference-image/${encodeURIComponent(a.id)}/${encodeURIComponent(b.id)}.png?v=${Date.now()}`,mapMeta.bounds,{opacity:.48,interactive:false}).addTo(intelState.hotspotMap);
  $("populationStatus").textContent="";
 }catch(err){$("populationStatus").textContent="";}
}
async function loadPopulationOverlay(){
 if(!intelState.hotspotMap)return;
 if(intelState.populationLayer){intelState.hotspotMap.removeLayer(intelState.populationLayer);intelState.populationLayer=null;}
 if(!$("populationToggle").checked){$("populationStatus").textContent="";return;}
 const b=intelState.hotspotMap.getBounds(),south=b.getSouth(),west=b.getWest(),north=b.getNorth(),east=b.getEast();
 $("populationStatus").textContent="";
 const query=`[out:json][timeout:20];(node[place~"city|town|village|suburb"][population](${south},${west},${north},${east});way[place~"city|town|village|suburb"][population](${south},${west},${north},${east}););out center tags;`;
 try{
  let result=null;
  for(const endpoint of ["https://overpass-api.de/api/interpreter","https://overpass.kumi.systems/api/interpreter","https://overpass.private.coffee/api/interpreter"]){
   try{
    const response=await fetch(endpoint,{method:"POST",headers:{"Content-Type":"application/x-www-form-urlencoded;charset=UTF-8"},body:"data="+encodeURIComponent(query),signal:AbortSignal.timeout(25000)});
    if(!response.ok)continue;
    result=await response.json();break;
   }catch(_){/* Try the next public Overpass instance. */}
  }
  if(!result)throw new Error("No population source responded");
  intelState.populationLayer=L.layerGroup().addTo(intelState.hotspotMap);
  let count=0;
  (result.elements||[]).forEach(e=>{
   const lat=e.lat??e.center?.lat,lon=e.lon??e.center?.lon,pop=Number(String(e.tags?.population||"").replace(/[^0-9]/g,""));
   if(!Number.isFinite(lat)||!Number.isFinite(lon)||!pop)return;
   const distanceKm=(h)=>{const rad=v=>v*Math.PI/180,dl=rad(h.longitude-lon),dp=rad(h.latitude-lat),q=Math.sin(dp/2)**2+Math.cos(rad(lat))*Math.cos(rad(h.latitude))*Math.sin(dl/2)**2;return 6371*2*Math.atan2(Math.sqrt(q),Math.sqrt(1-q));};
   const nearest=intelState.hotspots.reduce((best,h)=>{const d=distanceKm(h);return d<best.d?{d,h}:{...best};},{d:Infinity,h:null});
   const exposed=nearest.d<=100,radius=Math.max(3,Math.min(13,3+Math.log10(pop)*1.25));
   L.circleMarker([lat,lon],{radius,color:exposed?"#bd5749":"#315d78",weight:1,fillColor:exposed?"#dc8b76":"#6d9fba",fillOpacity:.62})
    .bindPopup(`<b>${htmlEsc(e.tags?.name||"Mapped settlement")}</b><br>Mapped population: ${pop.toLocaleString()}<br>${nearest.h?`Nearest image indicator: ${nearest.d.toFixed(1)} km`:"No nearby image indicator"}<br>Source: OpenStreetMap`).addTo(intelState.populationLayer);count++;
  });
  $("populationStatus").textContent="";
 }catch(err){$("populationStatus").textContent="";$("populationToggle").checked=false;if(intelState.populationLayer){intelState.hotspotMap.removeLayer(intelState.populationLayer);intelState.populationLayer=null;}}
}
async function runHotspots(){
 const latest=ir1At(intelEpochs().at(-1));if(!latest)return;
 $("hotspotRun").disabled=true;$("hotspotRows").innerHTML='<tr><td colspan="6">Calculating geographic indicators…</td></tr>';
 try{
  const r=await fetch(`/api/intelligence/${encodeURIComponent(latest.id)}`);const d=await r.json();if(!r.ok)throw new Error(d.detail||r.statusText);
  intelState.hotspots=d.hotspots||[];$("hotspotTimestamp").textContent=d.timestamp_utc.replace("T"," ").replace("Z"," UTC");
  if(!intelState.hotspotMap){intelState.hotspotMap=L.map("hotspotMap").setView([20,128],3);L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",{maxZoom:8,attribution:"&copy; OpenStreetMap"}).addTo(intelState.hotspotMap);intelState.hotspotLayer=L.layerGroup().addTo(intelState.hotspotMap);}
  intelState.hotspotLayer.clearLayers();
  const filter=$("hotspotFilter").value,shown=intelState.hotspots.filter(h=>filter==="all"||h.score>=35);
  shown.forEach(h=>L.circleMarker([h.latitude,h.longitude],{radius:Math.max(5,Math.min(15,h.score/5)),color:h.score>=35?"#c64b3e":"#d39a36",fillColor:h.score>=35?"#d96755":"#e5b34f",fillOpacity:.45,weight:1.5}).bindPopup(`<b>${h.category}</b><br>${h.latitude}, ${h.longitude}<br>Cold-pixel proxy: ${h.cold_proxy_fraction_percent}%`).addTo(intelState.hotspotLayer));
  if(shown.length)intelState.hotspotMap.fitBounds(L.featureGroup(shown.map(h=>L.circleMarker([h.latitude,h.longitude]))).getBounds().pad(.12));
  $("hotspotRows").innerHTML=shown.map(h=>`<tr><td>${h.latitude.toFixed(4)}</td><td>${h.longitude.toFixed(4)}</td><td>${h.cold_proxy_fraction_percent.toFixed(1)}%</td><td>${h.score.toFixed(1)}</td><td>${h.category}</td><td>${h.timestamp_utc.slice(11,19)}</td></tr>`).join("")||'<tr><td colspan="6">No cells met the image-indicator threshold.</td></tr>';
  $("hotspotCount").textContent=`${shown.length} INDICATORS`;
  setTimeout(()=>{intelState.hotspotMap.invalidateSize();if($("populationToggle").checked)loadPopulationOverlay();if($("anomalyToggle").checked)loadAnomalyOverlay();},160);
 }catch(e){$("hotspotRows").innerHTML=`<tr><td colspan="6">Hotspot analysis failed: ${e.message}</td></tr>`;}finally{$("hotspotRun").disabled=false;}
}
async function runCompass(){
 const ch=$("compassChannel").value;
 const a=data.images.find(z=>z.channel===ch&&z.timestamp_utc===$("compassFrom").value),b=data.images.find(z=>z.channel===ch&&z.timestamp_utc===$("compassTo").value);
 if(!a||!b||a.id===b.id){$("compassVectorStatus").textContent="Choose two different observations.";return;}
 const btn=$("compassRun");btn.disabled=true;$("compassVectorStatus").textContent="Calculating apparent displacement vectors…";
 try{
  const r=await fetch(`/api/cloud-motion/${encodeURIComponent(a.id)}/${encodeURIComponent(b.id)}`),d=await r.json();if(!r.ok)throw new Error(d.detail||r.statusText);
  const bearing=d.mean_apparent_bearing_deg;
  $("compassNeedle").style.transform=`translate(-50%,-50%) rotate(${bearing??0}deg)`;
  $("compassBearing").textContent=bearing==null?"—°":`${bearing.toFixed(1)}°`;
  $("compassDirection").textContent=bearingLabel(bearing);
  $("compassHigh").textContent=d.summary_vector_count;
  $("compassModerate").textContent=d.confidence_counts.moderate;
  $("compassSpeed").textContent=d.median_apparent_speed_kmh==null?"—":`${d.median_apparent_speed_kmh} km/h`;
  $("compassDistance").textContent=d.median_apparent_displacement_km==null?"—":`${d.median_apparent_displacement_km} km`;
  $("compassNcc").textContent=d.mean_ncc==null?"—":d.mean_ncc;
  $("compassInterpretation").textContent=d.interpretation;
  const img=$("compassVectorImage");img.src=`/api/cloud-motion-image/${encodeURIComponent(a.id)}/${encodeURIComponent(b.id)}.png?v=${Date.now()}`;img.hidden=false;
  $("compassVectorStatus").textContent=`${d.accepted_vectors} accepted vectors · ${d.time_interval_minutes} min interval · ${d.channel} · ${a.timestamp_utc.slice(11,19)} → ${b.timestamp_utc.slice(11,19)} UTC`;
 }catch(e){$("compassVectorStatus").textContent=`Compass update failed: ${e.message}`;}finally{btn.disabled=false;}
}
function bindIntelNav(id,key,init){const el=$(id);el.addEventListener("click",()=>{activateWorkspace(key);initIntelSelectors();if(init)init();});el.addEventListener("keydown",e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();activateWorkspace(key);initIntelSelectors();if(init)init();}});}
bindIntelNav("precipNav","precip",()=>{if(!intelState.lastPrecip)runPrecipitation();});
bindIntelNav("predictionNav","prediction",()=>{});
bindIntelNav("hotspotNav","hotspot",()=>{if(!intelState.hotspotMap)runHotspots();else setTimeout(()=>{intelState.hotspotMap.invalidateSize();if($("populationToggle").checked)loadPopulationOverlay();if($("anomalyToggle").checked)loadAnomalyOverlay();},160);});
bindIntelNav("compassNav","compass",()=>{if(!$ ("compassVectorImage").src)runCompass();});
$("precipRun").addEventListener("click",runPrecipitation);
$("precipEpoch").addEventListener("change",()=>{const it=ir1At($("precipEpoch").value);if(it){$("precipX").max=it.width-1;$("precipY").max=it.height-1;setPrecipImage();}});
$("predictionRun").addEventListener("click",runPrediction);
$("hotspotRun").addEventListener("click",runHotspots);$("hotspotFilter").addEventListener("change",runHotspots);
$("populationToggle").addEventListener("change",loadPopulationOverlay);
$("anomalyToggle").addEventListener("change",loadAnomalyOverlay);
$("compassRun").addEventListener("click",runCompass);
["compassChannel","compassFrom","compassTo"].forEach(id=>$(id).addEventListener("change",runCompass));

const addonNavs=[["statsNav","stats"],["animationNav","animation"],["trackMapNav","trackmap"],["reportNav","report"],["datasetNav","dataset"]];addonNavs.forEach(([id,key])=>{$(id).addEventListener("click",()=>activateWorkspace(key));$(id).addEventListener("keydown",e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();activateWorkspace(key);}});});
