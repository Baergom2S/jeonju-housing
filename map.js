let KAKAO_JAVASCRIPT_KEY = "";
const $ = (id) => document.getElementById(id);
const EARTH_RADIUS = 6371000;
const ORIGIN = { lat: 35.8, lng: 127.1 };
const CELL_SIZE = 500;
const geocodeCache = new Map();
const facilityCache = new Map();
let map, places, geocoder;
let region = { lat: 35.8242, lng: 127.148, name: '전주시' };
let destinations = [];
let polygons = [], markers = [], labels = [], destinationMarkers = [];
let routeLayers = [];
let busy = false;
let destinationRequest = 0;
let displayedCells = [];
let showingAllCells = false;
let polygonGroups = [];
let numberedRegionLabels = [];
let selectedCellIndex = -1;
function updateRegionStyles() {
  numberedRegionLabels.forEach(({index,layer}) => layer.setMap(index === selectedCellIndex ? null : map));
  const zoomedOut = map && map.getLevel() >= 6;
  polygonGroups.forEach((layers, index) => layers.forEach(shape => {
    const selected = index === selectedCellIndex;
    const detailed = selected && preciseRegionLayers.length > 0;
    shape.setOptions({fillOpacity:detailed ? 0 : selected ? .48 : .32,strokeWeight:selected ? 2 : 1,
      fillColor:selected ? '#39966f' : '#54a980',strokeColor:selected ? '#075b40' : '#387d60',strokeOpacity:detailed ? 0 : selected ? 1 : zoomedOut ? .35 : .65});
  }));
}
let preciseRegionLayers = [];
let preciseRequest = 0;
const detailCache = new Map();

function clearPreciseRegion() {
  preciseRequest++;
  preciseRegionLayers.forEach(layer => layer.setMap(null));
  preciseRegionLayers = [];
}

function getCellDetails(cell) {
  const context = cell.detailContext || {};
  const params = new URLSearchParams(context);
  const key = `${cell.key}?${params}`;
  if (!detailCache.has(key)) {
    const pending = fetch(`/api/region/${encodeURIComponent(cell.key)}/details?${params}`)
      .then(async response => {
        const result = await response.json();
        if (!response.ok) throw new Error(result.message || '구역 상세 조회 실패');
        return result;
      }).catch(error => { detailCache.delete(key); throw error; });
    detailCache.set(key, pending);
  }
  return detailCache.get(key);
}

function showPreciseRegion(cell) {
  if (!map || !cell.deferredDetails) return;
  const request = preciseRequest;
  getCellDetails(cell).then(result => {
    if (request !== preciseRequest || !result.geometry) return;
    geometryPaths(result.geometry).forEach(path => {
      preciseRegionLayers.push(new kakao.maps.Polygon({map,path,strokeWeight:2,
        strokeColor:'#075b40',strokeOpacity:1,fillColor:'#39966f',fillOpacity:.48,zIndex:1}));
    });
    updateRegionStyles();
  }).catch(error => { if (request === preciseRequest) status(error.message, true); });
}

let buildingLayers = [];
let activeBuildingInfo;
let buildingRequest = 0;
let activeBuildingToggle;
const buildingCache = new Map();

function clearBuildingLayers() {
  if(activeBuildingInfo){activeBuildingInfo.close();activeBuildingInfo=null;}
  buildingRequest++;
  buildingLayers.forEach(layer => layer.setMap(null));
  buildingLayers = [];
  if (activeBuildingToggle) activeBuildingToggle.checked = false;
  activeBuildingToggle = null;
}

function geometryPaths(geometry) {
  const parts = geometry.type === 'Polygon' ? [geometry.coordinates] : geometry.coordinates;
  return parts.map(rings => rings.map(ring => ring.map(([lng, lat]) => position({lat, lng}))));
}

async function toggleBuildings(cell, input, message) {
  clearBuildingLayers();
  if (!input.checked) { message.textContent = ''; return; }
  activeBuildingToggle = input;
  const request = buildingRequest;
  input.disabled = true;
  message.textContent = '건물 도형을 불러오고 있습니다.';
  try {
    let geometries = buildingCache.get(cell.key);
    if (!geometries) {
      const response = await fetch(`/api/region/${encodeURIComponent(cell.key)}/buildings`);
      const result = await response.json();
      if (!response.ok) throw new Error(result.message || '건물 도형 조회 실패');
      geometries = result.geometries;
      buildingCache.set(cell.key, geometries);
    }
    if (request !== buildingRequest) return;
    geometries.forEach(geometry => geometryPaths(geometry).forEach(path => {
      buildingLayers.push(new kakao.maps.Polygon({map, path, strokeColor:'#315b4c',
        strokeWeight:1,strokeOpacity:.7,fillColor:'#4c8b70',fillOpacity:.4,zIndex:2}));
    }));
    message.textContent = `주거 건물 ${geometries.length}동 · 현재 매물·공실 여부와는 별개입니다.`;
  } catch (error) {
    if (request === buildingRequest) { input.checked = false; message.textContent = error.message; }
  } finally { input.disabled = false; }
}


function status() {}

function searchError(operation) {
  return new Error(`${operation}에 실패했습니다. 현재 접속 주소는 ${location.origin}입니다. 카카오디벨로퍼스에서 이 JavaScript 키의 SDK 도메인에 해당 주소가 등록되어 있는지, 카카오맵 사용 설정이 ON인지 확인해 주세요.`);
}
function distance(a, b) {
  const rad = Math.PI / 180;
  const dlat = (b.lat - a.lat) * rad, dlng = (b.lng - a.lng) * rad;
  const value = Math.sin(dlat / 2) ** 2 + Math.cos(a.lat * rad) * Math.cos(b.lat * rad) * Math.sin(dlng / 2) ** 2;
  return 2 * EARTH_RADIUS * Math.asin(Math.sqrt(Math.min(1, value)));
}
function km(meters) { return meters < 1000 ? `${Math.round(meters)}m` : `${(meters / 1000).toFixed(1)}km`; }
function position(point) { return new kakao.maps.LatLng(point.lat, point.lng); }
function element(tag, text) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  return node;
}
function clearLayers() {
  showingAllCells = false;
  $('show-all').textContent = '구역·실거래 전체 보기';
  $('show-all').setAttribute('aria-pressed', 'false');
  clearFacilityView();
  clearRoute();
  clearBuildingLayers();
  clearPreciseRegion();
  polygonGroups = [];
  numberedRegionLabels = [];
  selectedCellIndex = -1;
  [...polygons, ...markers, ...labels].forEach((layer) => layer.setMap(null));
  polygons = []; markers = []; labels = [];
  $('results').replaceChildren();
  $('result-summary').textContent='';
}
function clearRoute() {
  routeLayers.forEach((layer) => layer.setMap(null));
  routeLayers = [];
  document.querySelectorAll('.inline-route-details').forEach(node => node.replaceChildren());
}
function minutes(seconds) { return `${Math.ceil(seconds / 60)}분`; }
function modeName(mode) { return { bus: '버스', walk: '도보', car: '자동차' }[mode]; }
function routeLimits() {
  const limits = { maxSeconds: Number($('max-travel-minutes').value) * 60 };
  if ($('travel-mode').value === 'bus') {
    limits.maxTransfers = Number($('max-transfers').value);
    limits.maxWalkSeconds = Number($('max-walk-minutes').value) * 60;
  }
  return limits;
}
function validRouteLimits() {
  return $('max-travel-minutes').checkValidity() &&
    ($('travel-mode').value !== 'bus' || $('max-walk-minutes').checkValidity());
}
function showRoute(cell, destinationIndex, details, previewRoute = null, previewDestination = null) {
  clearRoute();
  const route = previewRoute || cell.routes[destinationIndex];
  const routeMode = route.mode || cell.mode;
  const destination = previewDestination || destinations[destinationIndex];
  $('facility-card').hidden = true;
  details.replaceChildren(element('p', `${cell.anchor.dong} 구역 중심 → ${destination.name}`));
  details.append(element('p', `${modeName(routeMode)} ${minutes(route.seconds)}`));
  if (routeMode === 'bus') {
    details.append(element('p', `환승 ${route.transfers}회 · 도보 ${minutes(route.walkSeconds)} 포함 · 지도에는 버스 구간만 표시합니다.`));
  }
  const bounds = new kakao.maps.LatLngBounds();
  bounds.extend(position(cell.center));
  bounds.extend(position(destination));
  routeLayers.push(new kakao.maps.Marker({ map, position: position(cell.center), title: '주거구역 중심 출발' }));
  let drawn = 0;
  route.segments.forEach((segment) => {
    if (routeMode === 'bus') {
      details.append(element('p', `${segment.name} · ${segment.from} 승차 → ${segment.to} 하차`));
      [segment.start, segment.end].forEach((point) => {
        if (Number.isFinite(point?.lat) && Number.isFinite(point?.lng)) {
          routeLayers.push(new kakao.maps.Marker({ map, position: position(point), title: segment.name }));
        }
      });
    }
    if (segment.points.length < 2) return;
    drawn++;
    const path = segment.points.map(position);
    path.forEach((point) => bounds.extend(point));
    routeLayers.push(new kakao.maps.Polyline({ map, path, strokeWeight: 5, strokeColor: segment.color, strokeOpacity: 0.9 }));
  });
  if (!drawn) details.append(element('p', '응답에 경로 도형이 없어 지도에 경로선을 표시할 수 없습니다.'));
  map.setBounds(bounds);
  status(`${destination.name}까지 ${modeName(routeMode)} 경로를 표시했습니다. 예상 소요시간 ${minutes(route.seconds)}입니다.`);
}
function invalidate(message) { clearLayers(); status(message); }

// Presentation defaults: resolve the exact campus names with the existing search API.
async function loadPresentationDestinations() {
  const revision = destinationRequest;
  try {
    const groups = await Promise.all(['전주대학교', '전북대학교'].map(name => keywordSearch(name)));
    if (destinations.length || destinationRequest !== revision) return;
    const names = ['전주대학교', '전북대학교'];
    groups.forEach((items, index) => {
      const item = items.find(item => item.place_name === names[index] || item.place_name === names[index] + ' 전주캠퍼스');
      if (!item) return;
      const point = {id:item.id, name:item.place_name, address:item.road_address_name || item.address_name, lat:Number(item.y), lng:Number(item.x)};
      if (Number.isFinite(point.lat) && Number.isFinite(point.lng)) destinations.push(point);
    });
    refreshDestinationMarkers();
    if (destinations.length === 2 && !busy) await recommend();
  } catch (error) {
    status('기본 목적지를 불러오지 못했습니다. 전주대학교·전북대학교를 검색해 추가해 주세요.', true);
  }
}

function refreshDestinationMarkers() {
  destinationMarkers.forEach((marker) => marker.setMap(null));
  destinationMarkers = destinations.map((point) => new kakao.maps.Marker({ map, position: position(point), title: point.name }));
  $('destinations').replaceChildren();
  destinations.forEach((point, index) => {
    const row = element('li', point.name + ' ');
    const remove = element('button', '삭제');
    remove.type = 'button';
    remove.onclick = () => {
      destinations.splice(index, 1);
      refreshDestinationMarkers();
      invalidate('목적지가 변경되었습니다. 추천을 다시 실행해 주세요.');
    };
    row.append(remove);
    $('destinations').append(row);
  });
}
function keywordSearch(query) {
  return localSearch('keyword', { query, x: region.lng, y: region.lat, size: 10 });
}
async function localSearch(type, params) {

  const url = new URL(`/local/${type}`, location.origin);
  Object.entries(params).forEach(([name, value]) => url.searchParams.set(name, value));
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 15000);
  try {
    const response = await fetch(url.toString(), {
      method: 'GET', signal: controller.signal
    });
    const data = await response.json();
    if (!response.ok || !Array.isArray(data.documents)) {
      const message = String(data.message || data.msg || data.errorType || '응답 형식 오류')
        .split(KAKAO_JAVASCRIPT_KEY).join('[키 숨김]');
      throw new Error(`카카오 검색 오류 (HTTP ${response.status}, 코드 ${data.code ?? '-'}): ${message}`);
    }
    return data.documents;
  } catch (error) {
    if (error.name === 'AbortError') throw new Error('카카오 검색 응답 시간이 초과되었습니다.');
    if (error instanceof TypeError) throw new Error('카카오 REST 검색 API에 연결하지 못했습니다. 브라우저 Network의 실패 요청을 확인해 주세요.');
    throw error;
  } finally { clearTimeout(timer); }
}
async function addressSearch(address) {
  if (geocodeCache.has(address)) return geocodeCache.get(address);
  const items = await localSearch('address', { query: address });
  const point = items.length ? { lat: Number(items[0].y), lng: Number(items[0].x) } : null;
  geocodeCache.set(address, point);
  return point;
}
function showOptions(container, items, choose) {
  container.replaceChildren();
  if (!items.length) container.append(element('p', '검색 결과가 없습니다. 검색어를 변경해 주세요.'));
  items.forEach((item) => {
    const button = element('button', `${item.name} — ${item.address || ''}`);
    button.type = 'button'; button.className = 'search-option';
    button.onclick = () => { choose(item); container.replaceChildren(); };
    container.append(button);
  });
}
async function searchDestination(event) {
  event.preventDefault();
  const request = ++destinationRequest;
  const query = $('destination-query').value.trim();
  if (!query) return;
  try {
    const items = await keywordSearch(query);
    if (request !== destinationRequest) return;
    showOptions($('destination-results'), items.map((item) => ({ id: item.id, name: item.place_name, address: item.road_address_name || item.address_name, lat: Number(item.y), lng: Number(item.x) })), (point) => {
      if (destinations.some((destination) => destination.id === point.id)) return;
      if (destinations.length >= 5) { status('주요 목적지는 최대 5곳까지 선택할 수 있습니다.'); return; }
      destinations.push(point);
      refreshDestinationMarkers();
      invalidate('목적지를 추가했습니다. 주거지역 추천을 실행해 주세요.');
      $('destination-query').value = '';
    });
  } catch (error) { status(error.message, true); }
}
function project(point) {
  return { x: (point.lng - ORIGIN.lng) * Math.PI / 180 * EARTH_RADIUS * Math.cos(ORIGIN.lat * Math.PI / 180), y: (point.lat - ORIGIN.lat) * Math.PI / 180 * EARTH_RADIUS };
}
function unproject(x, y) {
  return { lat: ORIGIN.lat + y / EARTH_RADIUS * 180 / Math.PI, lng: ORIGIN.lng + x / (EARTH_RADIUS * Math.cos(ORIGIN.lat * Math.PI / 180)) * 180 / Math.PI };
}
const areaChoices = [
  ['small', '40㎡ 이하 (원룸 정도)'],
  ['medium-small', '40㎡ 초과~60㎡ (투룸 정도)'],
  ['medium', '60㎡ 초과~85㎡ (가족용 정도)'],
  ['large', '85㎡ 초과 (넓은 가족용 정도)']
];
const housingNames = { '아파트': '아파트', '연립다세대': '연립·다세대', '오피스텔': '오피스텔', '단독다가구': '단독·다가구' };
let selectedArea = 'small';

function buildingPriceSummary(trades = []) {
  return ['매매','전세','월세'].flatMap(deal=>{
    const rows=trades.filter(t=>t.deal===deal);if(!rows.length)return [];
    return [{deal,count:rows.length,price:rows.reduce((sum,t)=>sum+Number(t.price),0)/rows.length,
      rent:deal==='월세'?rows.reduce((sum,t)=>sum+Number(t.rent),0)/rows.length:null,
      minArea:Math.min(...rows.map(t=>Number(t.area))),maxArea:Math.max(...rows.map(t=>Number(t.area)))}];
  });
}

function roundedBuildingPrice(stat) {
  const unit=stat.price>=10000?1000:100;
  const price=Math.round(stat.price/unit)*unit;
  const rent=stat.deal==='월세'?Math.round(stat.rent):null;
  const approximate=Math.abs(price-stat.price)>.001 || (rent!==null && Math.abs(rent-stat.rent)>.001);
  return (approximate?'약 ':'')+price.toLocaleString('ko-KR')+(rent!==null?' / '+rent.toLocaleString('ko-KR'):'');
}

function priceDetails(cell, container) {
  if (cell.transactionBuildings) {
    const money = n => Number(n).toLocaleString('ko-KR',{maximumFractionDigits:1});
    container.append(element('p','건물별 평균 실거래가 · 금액 단위 만원'));
    if(!cell.transactionBuildings.length)container.append(element('p','예산 조건에 맞는 건물 없음'));
    for (const building of cell.transactionBuildings) {
      const section=element('details');section.dataset.address=building.address;
      section.open=cell.focusAddress===building.address || (!cell.focusAddress && building===cell.transactionBuildings[0]);
      section.append(element('summary',(building.isSynthetic?'[가상 가격] ':'')+building.names.join(' / ')+' · '+building.address));
      const trades=building.trades||[];
      if(!trades.length)section.append(element('p','데이터 없음'));
      else {
        const table=element('table');table.className='price-table';const heading=table.createTHead().insertRow();
        ['거래','평균 가격','면적 범위','자료'].forEach(v=>heading.append(element('th',v)));
        const body=table.createTBody();for(const stat of buildingPriceSummary(trades)){
          const row=body.insertRow();const price=roundedBuildingPrice(stat);
          const area=stat.minArea===stat.maxArea?money(stat.minArea):money(stat.minArea)+'~'+money(stat.maxArea);
          [stat.deal,price,building.isSynthetic?(stat.deal==='매매'?'건물 전체 참고':'소형 주택 참고'):area+'㎡',building.isSynthetic?'가상 예시':stat.count+'건'].forEach(v=>row.append(element('td',v)));
        }
        section.append(table);
      }
      container.append(section);
      if(cell.focusAddress===building.address)requestAnimationFrame(()=>section.scrollIntoView({block:'nearest',behavior:'smooth'}));
    }
    return;
  }
  const area = element('select');
  area.setAttribute('aria-label', '실거래 면적');
  areaChoices.forEach(([value, name]) => area.add(new Option(name, value)));
  area.value = selectedArea;
  const table = element('table');
  table.className = 'price-table';
  function renderTable() {
    const headings = table.createTHead().insertRow();
    ['주택 유형', '매매', '전세', '보증금 / 월세'].forEach(name => headings.append(element('th', name)));
    const body = table.createTBody();
    const selected = $('housing-type').value;
    const kinds = selected === 'all' ? Object.keys(housingNames) : [selected];
    const money = value => value.toLocaleString('ko-KR');
    for (const kind of kinds) {
      const row = body.insertRow();
      const heading = element('th', housingNames[kind]); heading.scope = 'row';
      row.append(heading);
      for (const deal of ['매매', '전세', '월세']) {
        const stat = (cell.priceTable || []).find(item => item.band === selectedArea && item.kind === kind && item.deal === deal);
        const td = row.insertCell();
        if (stat?.price == null) { td.textContent = '데이터 없음'; continue; }
        const value = deal === '월세'
          ? `${money(stat.price)} / ${money(stat.rent)}` : money(stat.price);
        td.append(element('strong', value), element('small', `${stat.count}건`));
      }
    }
  }
  area.onchange = () => { selectedArea = area.value; table.replaceChildren(); renderTable(); };
  renderTable();
  container.append(element('p', `${cell.anchor.dong} 연결 법정동 과거 실거래 평균 · 만원`), area,
    element('p', '방 크기는 참고용이에요. 주택 유형과 거래에 따라 면적 기준이 달라요.'), table,
    element('p', '가격은 연결된 법정동 전체 거래의 평균입니다. 월세 보증금과 월세는 각각의 평균입니다.'));
  const period = cell.tradePeriod?.length === 2 ? ` (${cell.tradePeriod.join('~')})` : '';
  const source = element('p', `최근 1년간 실거래 내역 기준${period}`);
  source.className = 'note';
  container.append(source);
  if ($('budget-enabled').checked) {
    const info=cell.budgetInfo;
    if (!info || !info.count) container.append(element('p','예산 평가 · 데이터 없음 (예산 점수를 제외하고 평가)'));
    else if(info.deal==='월세') container.append(element('p',`60㎡ 이하 월세 ${info.count}건 중 예산 내 ${info.affordable}건 · 예산 점수 ${info.score}점`));
    else container.append(element('p',`60㎡ 이하 ${info.deal} 평균 ${Math.round(info.reference).toLocaleString('ko-KR')}만원 · ${info.count}건 · 예산 점수 ${info.score}점 (전체 가중치 10%)`));
  }
}

function setBusy(value) {
  document.querySelectorAll('#controls input, #controls select, #controls button, #destinations button').forEach((input) => { input.disabled = value; });
  $('recommend').textContent = value ? '추천 계산 중…' : '주거지역 추천';
}
async function recommend(evaluate = true) {
  if (busy) return;
  if (evaluate && !destinations.length) { status('주요 목적지를 한 곳 이상 추가해 주세요.'); return; }
  if (($('deal-type').value === '월세' && (!$('deposit').checkValidity() || !$('rent').checkValidity())) || ($('deal-type').value !== '월세' && !$('price-budget').checkValidity())) { status('예산에는 0 이상의 금액을 입력해 주세요.'); return; }
  if (!validRouteLimits()) { status('최대 이동시간과 도보시간 제한을 올바르게 입력해 주세요.'); return; }
  if (!$('route-candidate-limit').checkValidity()) { status('경로 비교 후보 수를 올바르게 입력해 주세요.'); return; }
  busy = true; setBusy(true); clearLayers();
  try {
    status('서버에서 추천과 실거래를 계산하고 있습니다. 후보와 목적지가 많으면 시간이 걸릴 수 있습니다.');
    const response = await fetch('/api/recommend', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ evaluate, compact:true, region, destinations, mode: $('travel-mode').value,
        housingType: $('housing-type').value, neighborhood: $('neighborhood').value,
        limit: Number($('route-candidate-limit').value),
        dealType:$('deal-type').value, priceBudget:moneyValue('price-budget'), deposit: moneyValue('deposit'), rent: moneyValue('rent'), budget:false, budgetFilter: $('budget-enabled').checked,
        maxMinutes: Number($('max-travel-minutes').value), maxTransfers: Number($('max-transfers').value),
        maxWalkMinutes: Number($('max-walk-minutes').value),
        facilityQueries: [...facilityQueries], categories: [...document.querySelectorAll('input[name="facility"]:checked')].map(input => input.value) })
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.message || '추천 서버 오류');
    const detailContext = {housingType:$('housing-type').value,
      deposit:moneyValue('deposit'),rent:moneyValue('rent'),dealType:$('deal-type').value,priceBudget:moneyValue('price-budget'),budgetFilter:$('budget-enabled').checked};
    const facilityDefaults = [...document.querySelectorAll('input[name="facility"]:checked')].map(input=>input.value);
    displayedCells = result.cells.map(cell => ({...cell,detailContext,facilityDefaults}));
    if (displayedCells.length) renderCells(displayedCells);
    showingAllCells = !evaluate && displayedCells.length > 0;
    $('show-all').textContent = showingAllCells ? '구역·실거래 전체 보기 끄기' : '구역·실거래 전체 보기';
    $('show-all').setAttribute('aria-pressed', String(showingAllCells));
    $('result-summary').textContent=result.message;
    status('');
  } catch (error) { status(error.message, true); }
  finally { busy = false; setBusy(false); }
}
function renderCells(cells) {
  const bounds = map ? new kakao.maps.LatLngBounds() : null;
  const cards = [];
  cells.forEach((cell, index) => {
    const group = [];
    if (map && (cell.groupType !== 'apartment' || cell.geometry)) {
      let paths;
      if (cell.geometry) {
        paths = geometryPaths(cell.geometry);
      } else {
        const ring = [[0,0],[1,0],[1,1],[0,1]].map(([dx,dy]) =>
          position(unproject((cell.x+dx)*CELL_SIZE,(cell.y+dy)*CELL_SIZE)));
        paths = [[ring]];
      }
      paths.forEach(path => {
        const polygon = new kakao.maps.Polygon({map, path, strokeWeight:1,strokeColor:'#387d60',
          strokeOpacity:.65,fillColor:'#54a980',fillOpacity:.32});
        group.push(polygon); polygons.push(polygon);
        path.forEach(ring => ring.forEach(point => bounds.extend(point)));
      });
    }
    if(map && cell.groupType==='apartment')bounds.extend(position(cell.center));
    polygonGroups.push(group);
    const label = element('button', cell.groupType==='circle' ? String((cell.transactionBuildings||[]).length) : cell.rank ? String(cell.rank) : '·');
    label.className = 'map-label'; label.type = 'button';
    label.setAttribute('aria-label', `${cell.anchor.dong} 실거래 보기`);
    if (map && (cell.rank || cell.groupType==='circle')) {
      const layer = new kakao.maps.CustomOverlay({ map, position: position(cell.center), content: label });
      labels.push(layer); numberedRegionLabels.push({index,layer});
    }
    const card = element('article');
    const select = element('button', `${cell.rank ? `${cell.rank}위 · ` : ''}${cell.groupType==='apartment'?cell.anchor.name:cell.anchor.dong}${cell.rank ? ` (${cell.score.toFixed(0)}점)` : ''}`);
    select.className = 'result-select';
    select.type = 'button';
    card.append(select);
    if (cell.rank) card.append(element('p', destinations.map((d, i) =>
      `${d.name} · ${modeName(cell.routes[i].mode || cell.mode)} ${minutes(cell.routes[i].seconds)}`).join(' / ')));
    const details = element('div');
    details.className = 'candidate-details';
    details.hidden = true;
    const tabs = element('div');
    tabs.className = 'detail-tabs';
    const panel = element('div');
    const routeActions = element('div');
    const routeDetails = element('div');
    routeDetails.className = 'inline-route-details';
    routeDetails.setAttribute('aria-label', '경로 안내');
    routeDetails.setAttribute('aria-live', 'polite');
    const tabButtons = new Map();
    let panelRequest = 0;
    function openTab(name) {
      const request = ++panelRequest;
      panel.replaceChildren();
      for (const [key, button] of tabButtons) button.setAttribute('aria-pressed', String(key === name));
      if (name === '실거래') {
        if (!cell.deferredDetails) {
          priceDetails(cell, panel);
        } else {
          panel.append(element('p', '실거래를 불러오고 있습니다.'));
          getCellDetails(cell).then(result => {
            if (request !== panelRequest || details.hidden || !panel.isConnected) return;
            panel.replaceChildren();
            priceDetails({...cell,...result}, panel);
          }).catch(error => {
            if (request !== panelRequest || details.hidden || !panel.isConnected) return;
            const retry = element('button', '다시 불러오기'); retry.type = 'button';
            retry.onclick = () => openTab(name);
            panel.replaceChildren(element('p', error.message), retry);
          });
        }
      }
      if (name === '주변 시설') {
        mountFacilityBrowser(cell, panel);
      }
      if (name === '경로') panel.append(routeActions);
    }
    for (const name of ['실거래', '주변 시설', '경로']) {
      const button = element('button', name);
      button.type = 'button';
      button.onclick = () => openTab(name);
      tabs.append(button); tabButtons.set(name, button);
    }
    const buildingLabel = element('label');
    const buildingToggle = element('input');
    buildingToggle.type = 'checkbox';
    buildingToggle.disabled = !map;
    buildingLabel.append(buildingToggle, ' 주거 건물 도형 표시');
    const buildingMessage = element('p'); buildingMessage.className = 'note';
    buildingToggle.onchange = () => toggleBuildings(cell, buildingToggle, buildingMessage);
    if(!cell.groupType)details.append(buildingLabel,buildingMessage);
    details.append(tabs,panel);card.append(details);
    const choose = (tab = '실거래') => {
      if (busy) return;
      cards.forEach((node, i) => {
        node.classList.toggle('selected', i === index);
        node.querySelector('.candidate-details').hidden = i !== index;
        node.querySelector('.result-select').setAttribute('aria-expanded', String(i === index));
      });
      clearBuildingLayers();
      clearPreciseRegion();
      buildingMessage.textContent = '';
      if(map && cell.groupType==='circle')for(const building of cell.transactionBuildings||[]){
        const dot=element('button');dot.type='button';dot.title=building.names.join(' / ')+' · '+building.address;
        dot.setAttribute('aria-label',dot.title);
        dot.style.cssText='width:15px;height:15px;padding:0;border:2px solid white;box-shadow:0 1px 5px #0006;cursor:pointer;background:'+(building.isSynthetic?'#df8a22':'#2168c5')+';border-radius:50%';
        dot.onmousedown=()=>kakao.maps.event.preventMap();
        dot.onclick=async event=>{
          event.stopPropagation();kakao.maps.event.preventMap();cell.focusAddress=building.address;openTab('실거래');
          try{
            const result=await getCellDetails(cell);
            if(details.hidden || cell.focusAddress!==building.address)return;
            const target=result.transactionBuildings.find(b=>b.address===building.address);
            if(!target)return;
            const content=element('div');content.style.cssText='padding:12px;max-width:300px;font-size:12px;line-height:1.6';
            content.append(element('strong',(target.isSynthetic?'[가상 가격] ':'')+target.names.join(' / ')),element('p',target.address));
            const money=n=>Number(n).toLocaleString('ko-KR',{maximumFractionDigits:1});
            for(const stat of buildingPriceSummary(target.trades))content.append(element('p',stat.deal+' '+(stat.count>1?'평균 ':'')+roundedBuildingPrice(stat)+'만원 · '+(target.isSynthetic?'가상 예시':stat.count+'건')));


            if(activeBuildingInfo)activeBuildingInfo.close();
            activeBuildingInfo=new kakao.maps.InfoWindow({content,removable:true,position:position(building.center),zIndex:20});activeBuildingInfo.open(map);
          }catch(error){status(error.message,true);}
        };
        buildingLayers.push(new kakao.maps.CustomOverlay({map,position:position(building.center),content:dot,zIndex:8}));
      }
      openTab(tab);
      selectedCellIndex = index;
      updateRegionStyles();
      showPreciseRegion(cell);
      if (activeFacilityCell !== cell) clearFacilityView();
      clearRoute();
      if (map) { if(cell.groupType==='circle')map.setLevel(4); map.panTo(position(cell.center)); }
      card.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    };
    if (!destinations.length) routeActions.append(element('p', '아래에서 장소를 검색해 이 구역에서 가는 경로를 확인하세요.'));
    destinations.forEach((destination, destinationIndex) => {
      const button = element('button', `${destination.name} 경로 보기`);
      button.type = 'button';
      button.onclick = async () => {
        if (busy) return;
        choose('경로');
        busy = true;
        setBusy(true);
        try {
          status(`${destination.name} 경로를 조회하고 있습니다.`);
          if (!validRouteLimits()) { status('이동조건을 올바르게 입력해 주세요.'); return; }
          const route = cell.routes[destinationIndex] || await HousingRoutes.getRoute(cell.center, destination, cell.mode, null, routeLimits());
          if (!route) {
            displayedCells = displayedCells.filter((item) => item.key !== cell.key);
            clearLayers();
            renderCells(displayedCells);
            status('이동조건을 만족하지 않는 구역을 지도와 목록에서 제외했습니다.');
            return;
          }
          cell.routes[destinationIndex] = route;
          showRoute(cell, destinationIndex, routeDetails);
        } catch (error) { status(error.message, true); }
        finally { busy = false; setBusy(false); }
      };
      routeActions.append(button);
    });
    const routeSearch = element('form');
    const routeQuery = element('input');
    routeQuery.type = 'text'; routeQuery.maxLength = 100;
    routeQuery.placeholder = '다른 장소까지 경로 확인';
    routeQuery.setAttribute('aria-label', '경로 확인할 장소');
    const previewMode = element('select');
    previewMode.setAttribute('aria-label', '확인용 이동수단');
    [['bus','대중교통·도보'],['walk','도보'],['car','자동차']].forEach(([v,n])=>previewMode.add(new Option(n,v)));
    previewMode.value = cell.mode || $('travel-mode').value;
    const searchButton = element('button','장소 찾기'); searchButton.type = 'submit';
    const searchResults = element('div');
    const searchNote = element('p','선택한 구역에서 출발합니다. 추천 조건·점수·순위에는 반영하지 않으며, 위 이동시간·환승·도보 제한으로 확인합니다.');
    searchNote.className = 'note';
    routeSearch.append(element('h3','다른 장소까지 가볼까요?'),routeQuery,previewMode,searchButton,searchNote);
    let lookupRequest = 0;
    routeSearch.onsubmit = async event => {
      event.preventDefault();
      if (busy) return;
      const query = routeQuery.value.trim(); if (!query) return;
      const request = ++lookupRequest;
      searchButton.disabled = true;
      searchResults.replaceChildren(element('p','장소 검색 중…'));
      try {
        const docs = await localSearch('keyword',{query,x:cell.center.lng,y:cell.center.lat,size:5});
        if (request !== lookupRequest || !searchResults.isConnected || details.hidden) return;
        showOptions(searchResults,docs.map(p=>({id:p.id,name:p.place_name,address:p.road_address_name||p.address_name,lat:Number(p.y),lng:Number(p.x)})),async destination=>{
          if (busy) return;
          const tabRequest = panelRequest;
          const mode = previewMode.value;
          const limits = {maxSeconds:Number($('max-travel-minutes').value)*60};
          if (mode === 'bus') Object.assign(limits,{maxTransfers:Number($('max-transfers').value),maxWalkSeconds:Number($('max-walk-minutes').value)*60});
          if (!Number.isFinite(limits.maxSeconds) || limits.maxSeconds<=0) { status('이동시간을 확인해 주세요.'); return; }
          busy=true;setBusy(true);searchButton.disabled=true;
          clearRoute();routeDetails.replaceChildren(element('p',destination.name+'까지 경로를 조회하고 있습니다.'));
          try {
            const route=await HousingRoutes.getRoute(cell.center,destination,mode,null,limits);
            if(tabRequest!==panelRequest || details.hidden || !routeDetails.isConnected) return;
            if(!route){routeDetails.replaceChildren(element('p','현재 이동 조건에 맞는 경로가 없습니다. 추천 후보와 순위는 그대로 유지합니다.'));return;}
            showRoute(cell,0,routeDetails,route,destination);
          } catch(error) {
            if(tabRequest===panelRequest && !details.hidden)routeDetails.replaceChildren(element('p',error.message));
          } finally {busy=false;setBusy(false);searchButton.disabled=false;}
        });
      } catch(error) { if(request===lookupRequest&&searchResults.isConnected)searchResults.replaceChildren(element('p',error.message)); }
      finally { if(request===lookupRequest) searchButton.disabled=false; }
    };
    routeActions.append(routeSearch,searchResults,routeDetails);
    select.setAttribute('aria-expanded', 'false');
    select.onclick = () => choose(); label.onclick = () => choose();
    if(map && !cell.groupType)for(const building of cell.transactionBuildings||[]){
      if(building.hasOutline || (building.hasOutline===undefined && cell.apartmentOutline))continue;
      const dot=element('button');dot.type='button';dot.setAttribute('aria-label',building.names.join(' / ')+' · '+building.address);
      dot.style.cssText='width:13px;height:13px;padding:0;border:2px solid white;box-shadow:0 1px 4px #0005;cursor:pointer;background:'+(building.kinds.includes('아파트')?'#8b4cb5':'#2168c5')+';border-radius:'+'50%';
      dot.onclick=()=>{cell.focusAddress=building.address;choose();};
      markers.push(new kakao.maps.CustomOverlay({map,position:position(building.center),content:dot,zIndex:4}));
    }
    group.forEach(polygon => kakao.maps.event.addListener(polygon, 'click', () => choose()));
    cards.push(card); $('results').append(card);
  });
  updateRegionStyles();
  if (map && cells.length) {
    destinations.forEach((point) => bounds.extend(position(point)));
    map.setBounds(bounds);
  }
}
async function startMap() {
  try {
    const response = await fetch("/config");
    if (!response.ok) throw new Error("지도 설정 조회 실패");
    KAKAO_JAVASCRIPT_KEY = (await response.json()).kakaoJavascriptKey;
  } catch { status("서버 설정을 불러오지 못했습니다. 잠시 후 새로고침해 주세요."); return; }
  if (location.protocol === 'file:') {
    status('파일 직접 열기로는 검색을 사용할 수 없습니다. VS Code의 Live Server로 실행하고, 접속 주소를 JavaScript SDK 도메인에 등록해 주세요.');
    return;
  }
  const key = KAKAO_JAVASCRIPT_KEY;
  if (!/^[a-zA-Z0-9_-]+$/.test(key)) { status('JavaScript 키 설정을 확인해 주세요.'); return; }
  status('카카오 지도를 연결하고 있습니다.');
  const script = document.createElement('script');
  script.src = `https://dapi.kakao.com/v2/maps/sdk.js?appkey=${encodeURIComponent(key)}&libraries=services&autoload=false`;
  let completed = false;
  const timer = setTimeout(() => {
    if (completed) return;
    completed = true;
    status(`지도 연결 시간이 초과되었습니다. JavaScript SDK 도메인에 ${location.origin}이 등록되어 있는지 확인하고 새로고침해 주세요.`);
  }, 15000);
  script.onerror = () => {
    clearTimeout(timer); completed = true;
    status(`지도 SDK를 불러오지 못했습니다. JavaScript 키와 SDK 도메인 ${location.origin} 등록을 확인하고 새로고침해 주세요.`);
  };
  script.onload = () => {
    if (!window.kakao?.maps?.load) { script.onerror(); return; }
    kakao.maps.load(() => {
      if (completed) return;
      clearTimeout(timer); completed = true;
      map = new kakao.maps.Map($('map'), { center: position(region), level: 8 });
      kakao.maps.event.addListener(map, 'zoom_changed', updateRegionStyles);
      places = new kakao.maps.services.Places();
      geocoder = new kakao.maps.services.Geocoder();
      $('controls').disabled = false;
      loadPresentationDestinations();
      status('지도 연결이 완료되었습니다. 주요 목적지를 추가해 주세요.');
      new ResizeObserver(() => map.relayout()).observe($('map'));
    });
  };
  document.head.append(script);
}

$('destination-form').addEventListener('submit', searchDestination);
$('recommend').addEventListener('click', () => recommend());
$('show-all').setAttribute('aria-pressed', 'false');
$('show-all').addEventListener('click', () => {
  if (busy) return;
  if (showingAllCells) {
    clearLayers();
    displayedCells = [];
    status('구역·실거래 전체 보기를 껐습니다.');
  } else recommend(false);
});
['deal-type','price-budget','housing-type', 'deposit', 'rent', 'budget-enabled', 'max-travel-minutes', 'max-transfers', 'max-walk-minutes', 'route-candidate-limit'].forEach((id) => $(id).addEventListener('change', () => invalidate('조건이 변경되었습니다. 추천을 다시 실행해 주세요.')));
$('travel-mode').addEventListener('change', () => {
  $('max-travel-minutes').value = $('travel-mode').value === 'walk' ? '45' : '60';
  $('bus-limits').hidden = $('travel-mode').value !== 'bus';
  invalidate('이동수단이 변경되었습니다. 추천을 다시 실행해 주세요.');
});
document.querySelectorAll('input[name="facility"]').forEach((input) => input.addEventListener('change', () => invalidate('시설 조건이 변경되었습니다. 추천을 다시 실행해 주세요.')));

startMap();

function updateBudgetInputs() {
  const monthly=$('deal-type').value==='월세';
  $('monthly-budget-row').hidden=!monthly;$('price-budget-row').hidden=monthly;
  $('price-budget-label').textContent=$('deal-type').value==='매매'?'최대 매매가 (만원)':'최대 전세보증금 (만원)';
  $('budget-guide').textContent=monthly?'예산 필터를 켜면 건물별 평균 보증금과 평균 월세가 모두 예산 이내인 건물만 남깁니다. 조건에 맞는 건물이 없는 구역은 제외합니다. 필터를 끄면 가격으로 제외하지 않습니다.':'예산 필터를 켜면 선택한 거래 유형의 건물별 평균가격이 예산 이내인 건물만 남깁니다. 조건에 맞는 건물이 없는 구역은 제외합니다. 필터를 끄면 가격으로 제외하지 않습니다.';
}
$('deal-type').addEventListener('change',updateBudgetInputs);updateBudgetInputs();

// 금액 입력은 만원 단위이며, 쉼표는 표시할 때만 사용한다.
function moneyValue(id) { return Number($(id).value.replaceAll(',', '')); }
function koreanMoney(value) {
  if (!Number.isFinite(value) || value < 0) return '';
  let won = Math.round(value * 10000);
  if (!won) return '0원';
  const small = n => {
    const thousands=Math.floor(n/1000), hundreds=Math.floor(n%1000/100), rest=n%100;
    return (thousands?thousands+'천':'')+(hundreds?hundreds+'백':'')+(rest?String(rest):'');
  };
  const parts=[];
  for (const [unit, size] of [['조',1e12],['억',1e8],['만',1e4],['',1]]) {
    const n=Math.floor(won/size);won%=size;
    if(n)parts.push(small(n)+unit);
  }
  return parts.join(' ')+' 원';
}
function formatMoneyInput(input) {
  const raw=input.value.replaceAll(',', '');
  const valid=/^\d+(?:\.\d{0,4})?$/.test(raw)&&Number(raw)<=1e10;
  input.setCustomValidity(valid?'':'0 이상의 금액을 만원 단위로 입력해 주세요. 소수점은 네 자리까지 가능합니다.');
  const hint=$(input.id+'-amount');
  if(!valid){hint.textContent=raw?'금액을 확인해 주세요.':'';return;}
  const caret=input.selectionStart;
  const before=caret==null?null:input.value.slice(0,caret).replaceAll(',','').length;
  const [whole,decimal]=raw.split('.');
  input.value=whole.replace(/^0+(?=\d)/,'').replace(/\B(?=(\d{3})+(?!\d))/g,',')+(decimal===undefined?'':'.'+decimal);
  if(document.activeElement===input&&before!==null){
    let count=0,pos=0;
    while(pos<input.value.length&&count<before){if(input.value[pos]!==',')count++;pos++;}
    input.setSelectionRange(pos,pos);
  }
  hint.textContent=koreanMoney(Number(raw));
}
['price-budget','deposit','rent'].forEach(id=>{
  const input=$(id);formatMoneyInput(input);
  input.addEventListener('input',()=>formatMoneyInput(input));
});



let neighborhoodOptions=[];
function closeNeighborhoodMenu(focus=false) {
  $('neighborhood-menu').hidden=true;
  $('neighborhood-toggle').setAttribute('aria-expanded','false');
  if(focus)$('neighborhood-toggle').focus();
}
function filterNeighborhoods() {
  const query=$('neighborhood-query').value.trim().replace(/\s/g,'');
  const matches=neighborhoodOptions.filter(row=>row.name.replace(/\s/g,'').includes(query));
  const list=$('neighborhood-options');list.replaceChildren();
  [{code:'',label:'전체'},...matches].forEach(row=>{
    const option=element('button',row.label);option.type='button';
    option.setAttribute('role','option');option.setAttribute('aria-selected',String($('neighborhood').value===row.code));
    option.onclick=()=>{
      const changed=$('neighborhood').value!==row.code;
      $('neighborhood').value=row.code;$('neighborhood-toggle').textContent=row.label+' ▾';
      closeNeighborhoodMenu(true);
      if(changed)invalidate('거주 희망 지역이 변경되었습니다.');
    };
    list.append(option);
  });
  $('neighborhood-search-note').textContent=query&&!matches.length?'일치하는 법정동이 없습니다.':'';
}
$('neighborhood-toggle').onclick=()=>{
  if(!$('neighborhood-menu').hidden){closeNeighborhoodMenu();return;}
  $('neighborhood-query').value='';filterNeighborhoods();
  $('neighborhood-menu').hidden=false;$('neighborhood-toggle').setAttribute('aria-expanded','true');
  $('neighborhood-query').focus();
};
$('neighborhood-query').addEventListener('input',filterNeighborhoods);
$('neighborhood-picker').addEventListener('keydown',event=>{
  if(event.key==='Escape'){event.preventDefault();closeNeighborhoodMenu(true);}
  if(event.key==='ArrowDown'||event.key==='ArrowUp'){
    event.preventDefault();
    const buttons=[...$('neighborhood-options').querySelectorAll('button')];
    const index=buttons.indexOf(document.activeElement);
    const next=index<0?(event.key==='ArrowDown'?0:buttons.length-1):(index+(event.key==='ArrowDown'?1:-1)+buttons.length)%buttons.length;
    buttons[next]?.focus();
  }
  if(event.key==='Enter'&&event.target===$('neighborhood-query')){event.preventDefault();$('neighborhood-options').querySelector('button')?.focus();}
});
document.addEventListener('click',event=>{if(!$('neighborhood-picker').contains(event.target))closeNeighborhoodMenu();});
$('neighborhood-picker').addEventListener('focusout',event=>{if(!$('neighborhood-picker').contains(event.relatedTarget))closeNeighborhoodMenu();});
(async()=>{
  try{
    const response=await fetch('/api/neighborhoods');if(!response.ok)throw new Error();
    const data=await response.json();
    neighborhoodOptions=data.neighborhoods.map(row=>({...row,label:row.name.replace('전북특별자치도 전주시 ','')}));
    filterNeighborhoods();
  }catch{$('neighborhood-search-note').textContent='목록을 불러오지 못했습니다. 새로고침해 주세요.';}
})();
