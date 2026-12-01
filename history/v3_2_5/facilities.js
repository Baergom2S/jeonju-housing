const facilityQueries = [];
const facilityColors = ['#2478cb','#d06a18','#25835c','#934cb8','#ba3f68','#557522','#4660ac','#9b613a','#087f88','#97401e','#59636e','#aa267d'];
const basicFacilities = [{key:'MT1',name:'대형마트'},{key:'HP8',name:'병원'},{key:'CS2',name:'편의점'},{key:'PM9',name:'약국'}];
let activeFacilityCell = null, facilityGroups = [], facilityOverlays = [], facilityEpoch = 0;
let chosenFacility = null;
function clearFacilityView() {
  facilityEpoch++;
  facilityOverlays.forEach(o=>o.setMap(null)); facilityOverlays=[];
  activeFacilityCell=null; facilityGroups=[]; chosenFacility=null;
  $('facility-card').hidden=true;
}
function addFacilityCondition() {
  const input=$('facility-query'), q=input.value.trim();
  if (!q || busy) return;
  if (facilityQueries.includes(q)) { status('이미 추가한 시설 조건입니다.'); return; }
  if (facilityQueries.length>=4) { status('시설 검색 조건은 최대 4개입니다.'); return; }
  facilityQueries.push(q); input.value=''; renderFacilityConditions();
  invalidate('시설 조건을 추가했습니다. 추천을 다시 실행해 주세요.');
}
function renderFacilityConditions() {
  updateConditionBadges();
  $('facility-queries').replaceChildren();
  facilityQueries.forEach((q,i)=>{
    const b=element('button',q+' ×'); b.type='button'; b.setAttribute('aria-label',q+' 조건 삭제');
    b.onclick=()=>{if(busy)return;facilityQueries.splice(i,1);renderFacilityConditions();invalidate('시설 조건을 변경했습니다. 다시 추천해 주세요.');};
    $('facility-queries').append(b);
  });
}
$('add-facility').onclick=addFacilityCondition;
$('facility-query').onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();addFacilityCondition();}};
function facilityDetail(place) {
  chosenFacility=place.id;
  const card=$('facility-card');card.hidden=false; card.replaceChildren();
  const close=element('button','×');close.type='button';close.setAttribute('aria-label','시설 상세 닫기');
  close.onclick=()=>{chosenFacility=null;card.hidden=true;drawFacilities();};card.append(close,element('h3',place.place_name));
  const groups=facilityGroups.filter(g=>g.visible&&g.docs.some(p=>p.id===place.id));
  card.append(element('p',groups.map(g=>g.name).join(' · ')),element('p',place.road_address_name||place.address_name||'주소 정보 없음'),element('p',place.phone||'전화번호 정보 없음'),element('p','선택 구역 기준 직선거리 '+km(Number(place.distance))));
  const link=element('a','카카오맵에서 보기');link.href='https://place.map.kakao.com/'+encodeURIComponent(place.id);link.target='_blank';link.rel='noopener noreferrer';card.append(link);
  document.querySelectorAll('.facility-pin').forEach(b=>b.classList.toggle('active',b.dataset.placeId===chosenFacility));
}
function drawFacilities() {
  facilityOverlays.forEach(o=>o.setMap(null));facilityOverlays=[];
  const unique=new Map();
  facilityGroups.filter(g=>g.visible).forEach(g=>g.docs.forEach(p=>{if(!unique.has(p.id))unique.set(p.id,{p,g});}));
  if(chosenFacility&&!unique.has(chosenFacility)){$('facility-card').hidden=true;chosenFacility=null;}
  unique.forEach(({p,g})=>{
    const b=element('button',String(g.number));b.type='button';b.className='facility-pin'+(chosenFacility===p.id?' active':'');b.style.background=g.color;b.title=g.name+' · '+p.place_name;b.setAttribute('aria-label',b.title);b.dataset.placeId=p.id;b.onclick=e=>{e.preventDefault();e.stopPropagation();kakao.maps.event.preventMap();facilityDetail(p);};
    facilityOverlays.push(new kakao.maps.CustomOverlay({map,position:position({lat:Number(p.y),lng:Number(p.x)}),content:b,yAnchor:1.2,zIndex:chosenFacility===p.id?8:5}));
  });
}
async function loadFacilityGroup(cell,g,container,epoch) {
  container.replaceChildren(element('p','검색 중…'));
  try {
    const params={x:cell.center.lng,y:cell.center.lat,sort:'distance',size:5};
    if(g.key.startsWith('query:'))params.query=g.name;else{params.category_group_code=g.key;params.radius=1500;}
    const cacheKey=JSON.stringify([cell.key,g.key]);
    if(!facilityCache.has(cacheKey)) facilityCache.set(cacheKey,localSearch(g.key.startsWith('query:')?'keyword':'category',params).catch(e=>{facilityCache.delete(cacheKey);throw e;}));
    const docs=await facilityCache.get(cacheKey);
    if(epoch!==facilityEpoch||activeFacilityCell!==cell||!container.isConnected)return;
    g.docs=docs;g.loaded=true;container.replaceChildren();
    if(!docs.length)container.append(element('p','검색 결과 없음'));
    docs.forEach(p=>{const b=element('button',p.place_name+' · '+km(Number(p.distance)));b.type='button';b.className='facility-place';b.onclick=()=>{facilityDetail(p);map.panTo(position({lat:Number(p.y),lng:Number(p.x)}));};container.append(b);});
    drawFacilities();
  } catch(e) {
    if(epoch!==facilityEpoch||!container.isConnected)return;
    const retry=element('button','다시 검색');retry.type='button';retry.onclick=()=>loadFacilityGroup(cell,g,container,epoch);container.replaceChildren(element('p',e.message),retry);
  }
}
function mountFacilityBrowser(cell,panel) {
  clearFacilityView();activeFacilityCell=cell;const epoch=facilityEpoch;
  map.setLevel(4);map.panTo(position(cell.center));
  panel.append(element('p','기본 시설과 추천에 사용한 검색 조건입니다. 색·번호는 지도 마커와 같습니다. 종류별 가까운 5곳을 표시합니다. 기본 시설은 1.5km 이내, 검색어는 반경 제한 없이 조회합니다.'));
  const listing=element('div');panel.append(listing);
  function addGroup(key,name,visible=true) {
    if(facilityGroups.some(g=>g.name===name))return;
    const i=facilityGroups.length;
    if(i>=12){status('이 화면에서는 시설 항목을 최대 12개 표시합니다.');return;}
    const g={key,name,number:i+1,color:facilityColors[i],visible,docs:[],loaded:false};facilityGroups.push(g);
    const section=element('div');section.className='facility-group';
    const label=element('label'),check=element('input'),dot=element('span');check.type='checkbox';check.checked=g.visible;dot.className='facility-dot';dot.style.background=g.color;label.append(check,dot,`${g.number}. ${name}`);
    const results=element('div');results.hidden=!g.visible;check.onchange=()=>{g.visible=check.checked;results.hidden=!g.visible;if(g.visible&&!g.loaded)loadFacilityGroup(cell,g,results,epoch);drawFacilities();};section.append(label,results);listing.append(section);if(g.visible)loadFacilityGroup(cell,g,results,epoch);
  }
  const defaults=cell.facilityDefaults || (cell.facilities||[]).map(g=>g.code);
  basicFacilities.forEach(g=>addGroup(g.key,g.name,defaults.includes(g.key)));
  (cell.facilities||[]).filter(g=>g.code.startsWith('query:')).forEach(g=>addGroup(g.code,g.name));
  // 전체 보기의 결과에는 점수 평가 정보가 없으므로 현재 입력한 조건을 이어 표시한다.
  facilityQueries.forEach(q=>addGroup('query:'+q,q));
  const form=element('form');form.className='facility-form';const input=element('input');input.type='text';input.maxLength=60;input.placeholder='다른 시설·장소 검색';input.setAttribute('aria-label','주변 시설 추가 검색');const submit=element('button','검색');submit.type='submit';form.append(input,submit);panel.append(element('p','아래 추가 검색은 주변 확인용이며 추천 점수와 순위는 바뀌지 않습니다.'),form);
  form.onsubmit=e=>{e.preventDefault();const q=input.value.trim();if(q){addGroup('query:'+q,q);input.value='';}};
}

function updateConditionBadges() {
  $('facility-query-count').textContent = `${facilityQueries.length}/4`;
  const setBadge=(id,text)=>{const badge=$(id);badge.textContent=text;badge.hidden=!text;};
  const transfers=Number($('max-transfers').value),walk=Number($('max-walk-minutes').value);
  setBadge('travel-condition-badge',!$('bus-limits').open&&$('travel-mode').value==='bus'&&Number.isFinite(transfers)&&Number.isFinite(walk)?`환승 ${transfers}회 이하 / 도보 ${walk}분`:'');
  const selected=[...document.querySelectorAll('input[name="facility"]:checked')].map(input=>input.dataset.name);
  setBadge('facility-condition-badge',[...new Set([...selected,...facilityQueries])].join(' / '));
  const amount=id=>$(id).checkValidity()?moneyValue(id):null;
  const deal=$('deal-type').value;
  let label='';
  if(deal==='월세') {
    const deposit=amount('deposit'),rent=amount('rent');
    if(deposit!==null&&rent!==null)label=`월세 ${deposit.toLocaleString('ko-KR')}/${rent.toLocaleString('ko-KR')}`;
  } else {
    const value=amount('price-budget');
    if(value!==null){
      const truncated=Math.floor(value/1000)*1000;
      const text=truncated?koreanMoney(truncated).replace(/만 원$/,'').replace(/ 원$/,''):value===0?'0원':'1천만 미만';
      label=deal+' '+text;
    }
  }
  setBadge('budget-condition-badge',label);
}
['travel-condition-badge','facility-condition-badge','budget-condition-badge'].forEach(id=>{
  const summary=$(id),section=summary.closest('details');
  summary.className='condition-summary';
  section.insertAdjacentElement('afterend',summary);
});
$('bus-limits').addEventListener('toggle',updateConditionBadges);
$('controls').addEventListener('change',updateConditionBadges);
$('controls').addEventListener('input',updateConditionBadges);
updateConditionBadges();
