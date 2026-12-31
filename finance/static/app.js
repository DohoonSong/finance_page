'use strict';
const $ = (s, root = document) => root.querySelector(s);
const workspace = $('#workspace');
const page = document.body.dataset.page;
const dividendGroups = JSON.parse(document.body.dataset.dividendGroups);
const tossCategories = JSON.parse(document.body.dataset.tossCategories);
const filters = {budget:[null,null], account:'', category:'', holdingName:'', dividendSymbol:'', dividendGroup:''};
const actualsEnabled = document.body.dataset.actuals==='true';
const writable = document.body.dataset.writes === 'true';
const csrf = $('meta[name="csrf-token"]').content;
const monthInput = $('#month');
const dividendYear = $('#dividend-year');
const percentToggle = $('#percent-only');
const monthStorageKey='finance.queryMonth';
const currentMonth = new Intl.DateTimeFormat('sv-SE', {timeZone:'Asia/Seoul',year:'numeric',month:'2-digit'}).format(new Date());
const currentYear = currentMonth.slice(0,4);
const validQueryMonth = value => /^[1-9]\d{3}-(0[1-9]|1[0-2])$/.test(value);
let queryMonth=currentMonth;
try {
 const stored=localStorage.getItem(monthStorageKey);
 if (validQueryMonth(stored)) queryMonth=stored;
} catch (_) {
 // The browser may block persistent storage.
}
function setQueryMonth(value) {
 if (validQueryMonth(value) && value!==queryMonth) {
  queryMonth=value;
  try { localStorage.setItem(monthStorageKey,value); } catch (_) {}
 }
 monthInput.value=queryMonth;
}
monthInput.value=queryMonth;
const today = () => new Intl.DateTimeFormat('sv-SE', {timeZone:'Asia/Seoul'}).format(new Date());
const money = (n, c='KRW') => `${Number(n || 0).toLocaleString('ko-KR')} ${c === 'KRW' ? '원' : c}`;
const incomeShareFormat = new Intl.NumberFormat('ko-KR',{style:'percent',maximumFractionDigits:2});
const annualRateFormat = new Intl.NumberFormat('ko-KR',{style:'percent',maximumFractionDigits:20});
function shiftRate(value, places) {
 const [digits,exponent='0']=String(value).toLowerCase().split('e');
 return Number(digits+'e'+(Number(exponent)+places));
}
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const labels = {repayment_amount:'누적 상환금',remaining_balance:'대출 잔액',repayment_action:'상환 기록',kind:'구분',name:'이름',type:'유형',institution:'금융기관',currency:'통화',active:'사용 여부',category:'분류',category_2:'2차 분류',category_3:'3차 분류',portfolio_group:'포트폴리오 묶음',holding_name:'실제 종목명',investment_category:'투자 분류',item:'항목',month:'월',amount:'금액',income_share:'수입 대비',budget_amount:'예산',actual_amount:'실제 소비',budget_remaining:'남은 예산',budget_ratio:'소진율',transaction_count:'건수',flow_type:'흐름',note:'메모',day:'매월 일자',start_month:'시작월',end_month:'종료월',date:'기준일',subcategory:'하위 분류',payment_method:'결제 수단',account_id:'계좌',asset_id:'자산',loan_id:'대출',original_principal:'최초 원금',annual_rate:'연이율 (%)',lease_loan:'전세대출',lease_repayment:'전세 상환금',lease_total:'계산 잔액',dividend_group:'배당 구분',start_date:'시작일',maturity_date:'만기일',balance:'잔액',symbol:'종목 코드',cost_basis:'취득 원가',market_value:'평가액',payment_date:'배당 지급일',gross_amount:'총배당',toss_gross_amount:'토스증권',isa_gross_amount:'ISA',tax_amount:'세금',net_amount:'순배당',trade_date:'매도일',profit:'실현 손익',version:'버전',status:'상태',revision:'리비전',net_worth:'순자산',closed_at:'마감 시각',cost:'취득 원가',unrealized_profit:'평가 손익',dividend_total:'순배당 누계',realized_profit:'실현 손익',total_profit:'총손익',simple_return_pct:'단순 수익률 (%)',value:'값',key:'설정',description:'설명',source_ref:'원본',assets_total:'자산잔액 + 투자',closing_loans:'대출',liabilities_total:'부채',budget_balance:'예산 잔액',portfolio_profit:'투자 손익',display_name:'표시 이름'};
const words = {income:'수입',expense:'소비',investment:'투자 배분',transfer:'계좌 이체',debt_principal:'원금 상환',bank:'은행',cash:'현금',brokerage:'증권',retirement:'퇴직연금',other:'기타',deposit:'예금',property:'부동산',open:'진행 중',preparing:'마감 중',closed:'마감',true:'사용',false:'미사용'};
const numeric = new Set(['amount','day','original_principal','annual_rate','balance','cost_basis','market_value','gross_amount','tax_amount','net_amount','profit']);
const moneyKeys = new Set(['amount','budget_amount','actual_amount','budget_remaining','original_principal','balance','cost_basis','market_value','gross_amount','toss_gross_amount','isa_gross_amount','tax_amount','net_amount','profit','net_worth','assets_total','liabilities_total','closing_loans','unrealized_profit','dividend_total','realized_profit','total_profit','budget_balance','portfolio_profit']);
const schemas = {
 'accounts':['name','type','institution','currency','active'],
 'asset-items':['account_id','category','name','active'],
 'budgets':['month','category','category_2','category_3','item','amount','flow_type','note'],
 'recurring-items':['item','category','flow_type','day','amount','start_month','end_month','active'],
 'asset-snapshots':['date','asset_id','amount','note'],
 'liabilities':['name','original_principal','annual_rate','start_date','maturity_date','active'],
 'liability-snapshots':['date','loan_id','balance'],
 'holdings':['date','account_id','symbol','name','cost_basis','market_value','currency','investment_category'],
 'dividends':['payment_date','account_id','dividend_group','symbol','gross_amount','tax_amount','net_amount','currency','note'],
 'realized-gains':['trade_date','account_id','symbol','profit','currency','note','investment_category']
};
const titles = {'accounts':'계좌','asset-items':'자산 항목','budgets':'예산','recurring-items':'반복 예산','asset-snapshots':'자산 잔액','liabilities':'대출','liability-snapshots':'대출 잔액','holdings':'보유종목','dividends':'배당','realized-gains':'실현 손익'};
const idKeys = {'accounts':'account_id','asset-items':'asset_id','budgets':'budget_id','recurring-items':'recurring_id','asset-snapshots':'snapshot_id','liabilities':'loan_id','liability-snapshots':'snapshot_id','holdings':'holding_id','dividends':'dividend_id','realized-gains':'gain_id'};
let budgetView = null;
let actualView = null;
let excludeEventExpenses = false;
const pendingExpenseEvents = new Set();
let dividendVisible = [];
const dividendAccountViews = new Map();
const recordsPerPage = 10;
let holdingPage = 1;
let holdingVisible = [];
const actualFilters = {category:null, subcategory:null};
let collections = {}, editor = null, closingPreview = null, settings = null, loadSequence = 0;
const pendingRequests = new Map();
async function api(path, method='GET', data) {
 const signature = JSON.stringify([path,method,data]);
 const rid = pendingRequests.get(signature) || crypto.randomUUID();
 if (method !== 'GET') pendingRequests.set(signature,rid);
 let response;
 try { response = await fetch('/api/v1'+path,{method,headers:{'Content-Type':'application/json','X-CSRFToken':csrf,'X-Request-ID':rid},body:data === undefined ? undefined : JSON.stringify(data)}); }
 catch (_) {
  throw Object.assign(new Error('연결을 확인하고 같은 입력으로 다시 저장하세요. 요청 ID를 유지합니다.'),{code:'network_error'});
 }
 if (response.status === 401) { location.href='/login'; throw new Error('로그인이 필요합니다.'); }
 let result;
 try {
  result=await response.json();
 } catch (_) {
  throw Object.assign(new Error(`서버 응답을 읽을 수 없습니다. (HTTP ${response.status}, 요청 ${rid})`),
   {code:'unreadable_response'});
 }
 if (response.status < 500) pendingRequests.delete(signature);
 if (!response.ok) throw Object.assign(new Error(`${result.error?.message || '요청에 실패했습니다.'} (요청 ${result.request_id || rid})`),{code:result.error?.code});
 return result.data;
}
async function verifyReload(requestId) {
 let status={};
 for (let attempt=0;attempt<15;attempt++) {
  if (attempt) await new Promise(resolve=>setTimeout(resolve,2000));
  const controller=new AbortController();
  const timeout=setTimeout(()=>controller.abort(),3000);
  try {
   const query=new URLSearchParams({request_id:requestId});
   const response=await fetch('/api/v1/deployment-status?'+query,{cache:'no-store',signal:controller.signal});
   if (response.status===401) return {signedOut:true};
   if (!response.ok) {
    status.httpStatus=response.status;
    continue;
   }
   const {data}=await response.json();
   if (data && typeof data==='object') status=data;
   if (status.confirmed && status.commit) return status;
  } catch (_) {
   // The service can briefly be unavailable while PythonAnywhere reloads it.
  } finally {
   clearTimeout(timeout);
  }
 }
 return status;
}
function message(text, error=false) { const el=$('#message'); el.textContent=text; el.className=error?'error':''; el.hidden=false; }
const button = (resource, text) => `<button data-add="${resource}" ${writable?'':'disabled'}>${esc(text || '+ '+titles[resource])}</button>`;
const empty = (text='아직 기록이 없습니다. 첫 항목을 추가해 시작하세요.') => `<div class="empty"><div class="empty-icon">＋</div>${esc(text)}</div>`;
function panel(title, content, actions='', description='', headingDetail='') { return `<section class="panel"><div class="panel-head"><div>${headingDetail?`<div class="panel-title-with-detail"><h2>${esc(title)}</h2><strong>${esc(headingDetail)}</strong></div>`:`<h2>${esc(title)}</h2>`}${description?`<p class="caption">${esc(description)}</p>`:''}</div><div class="actions">${actions}</div></div>${content}</section>`; }
let activePageTab;
function pageTabs(label,tabs) {
 const active=tabs.some(([id])=>id===activePageTab)?activePageTab:tabs[0][0];
 const buttons=tabs.map(([id,title])=>`<button type="button" role="tab" id="tab-${id}"
  aria-controls="panel-${id}" aria-selected="${id===active}" tabindex="${id===active?0:-1}">${esc(title)}</button>`);
 const panels=tabs.map(([id,,content])=>`<div class="page-tab-panel" role="tabpanel" id="panel-${id}"
  aria-labelledby="tab-${id}" tabindex="0" ${id===active?'':'hidden'}>${content}</div>`);
 return `<div class="page-tabs" role="tablist" aria-label="${esc(label)}">${buttons.join('')}</div>${panels.join('')}`;
}
function selectPageTab(selected) {
 for (const tab of selected.parentElement.querySelectorAll('[role="tab"]')) {
  const active=tab===selected;
  tab.setAttribute('aria-selected',String(active));
  tab.tabIndex=active?0:-1;
  document.getElementById(tab.getAttribute('aria-controls')).hidden=!active;
 }
 activePageTab=selected.id.slice('tab-'.length);
 selected.focus();
}
workspace.addEventListener('keydown',event=>{
 const tab=event.target.closest('.page-tabs [role="tab"]');
 if (!tab) return;
 const tabs=[...tab.parentElement.querySelectorAll('[role="tab"]')];
 const index=tabs.indexOf(tab);
 const next={
  ArrowLeft:(index-1+tabs.length)%tabs.length, ArrowRight:(index+1)%tabs.length,
  Home:0, End:tabs.length-1,
 }[event.key];
 if (next===undefined) return;
 event.preventDefault();
 selectPageTab(tabs[next]);
});
function card(title, value, hint, highlight=false) { return `<article class="card ${highlight?'highlight':''}"><p class="card-label">${esc(title)}</p><div class="metric">${esc(value)}</div><span class="caption">${esc(hint)}</span></article>`; }
function display(row,key) {
 if (key==='income_share' || key==='budget_ratio') return percentage(row[key]);
 if (key==='annual_rate') return row[key] == null || row[key]==='' ? '—' : annualRateFormat.format(row[key]);
 if (['lease_loan','lease_repayment','lease_total','repayment_amount','remaining_balance'].includes(key)) return row[key]==null?'—':money(row[key]);
 if (key==='amount' && row[key]===null) return '—';
 if (moneyKeys.has(key)) return money(row[key],row.currency || 'KRW');
 if (key==='closed_at') return row[key] ? new Date(row[key]).toLocaleString('ko-KR',{timeZone:'Asia/Seoul'}) : '—';
 if (key==='account_id') return collections.accounts?.find(a=>a.account_id===row[key])?.name || row[key];
 if (key==='asset_id') return collections['asset-items']?.find(a=>a.asset_id===row[key])?.name || row[key];
 if (key==='loan_id') return collections.liabilities?.find(a=>a.loan_id===row[key])?.name || row[key];
 return words[String(row[key])] || row[key] || (row[key]===0?'0':'—');
}
function dividendSymbolCell(symbol) {
 const encoder=new TextEncoder();
 const limit=25;
 if (encoder.encode(symbol).length<=limit) return `<td>${esc(symbol)}</td>`;
 const suffix='…';
 let remaining=limit-encoder.encode(suffix).length;
 let prefix='';
 for (const character of symbol) {
  remaining-=encoder.encode(character).length;
  if (remaining<0) break;
  prefix+=character;
 }
 return `<td title="${esc(symbol)}">${esc(prefix+suffix)}</td>`;
}
function repaymentAccount(account) {
 return account?.type==='other' && ['상환금','상환금(원본자산항목)'].includes(account.name.replace(/\s+/g,''));
}
function tableCell(row, field, resource) {
 if (field==='repayment_action') return `<td><button type="button"
  ${row.repayment_asset_id?`data-edit-deposit="${esc(row.repayment_asset_id)}"`:`data-add-repayment="${esc(row.loan_id)}"`}
  ${writable?'':'disabled'}>${row.repayment_asset_id?'상환금 기록':'상환금 연결'}</button></td>`;
 if (resource==='dividends' && field==='symbol') return dividendSymbolCell(row.dividend_name || display(row,field));
 if (field==='deposit_actions') return `<td>${row.deposit_actions.map(item=>
  `<button type="button" data-edit-deposit="${esc(item.asset_id)}" aria-label="${esc(item.name)} 잔액 수정" ${writable?'':'disabled'}>잔액 수정</button>`).join('')}</td>`;
 if (field==='event_expense') return `<td><input type="checkbox" class="expense-event-checkbox"
  aria-label="이벤트 지출 지정 (${esc(row.date)}, ${esc(row.source_id)})" data-expense-event="${esc(row.source_id)}"
  ${row.event_expense?'checked':''} ${writable && !pendingExpenseEvents.has(row.source_id)?'':'disabled'}></td>`;
 return `<td>${esc(display(row,field))}</td>`;
}
const deletableRecords = new Set(['recurring-items','holdings','dividends','realized-gains','asset-snapshots','liabilities','liability-snapshots']);
function recordDeleteButton(resource,row) {
 const disabled=writable?'':'disabled';
 if (resource==='budgets') return `<button data-delete="${esc(row.budget_id)}" ${disabled}>삭제</button>`;
 if (!deletableRecords.has(resource)) return '';
 return `<button type="button" data-delete-record="${resource}" data-id="${esc(row[idKeys[resource]])}"
  ${disabled}>삭제</button>`;
}
function table(rows, fields, resource) {
 if (!rows.length) return empty();
 return `<div class="table-wrap"><table><thead><tr>${fields.map(f=>`<th scope="col">${esc(resource==='dividends' && f==='symbol'?'종목명':f==='event_expense'?'이벤트 지출':f==='deposit_actions'?'관리':labels[f] || f)}</th>`).join('')}${resource?'<th scope="col">관리</th>':''}</tr></thead><tbody>${rows.map(r=>`<tr>${fields.map(f=>tableCell(r,f,resource)).join('')}${resource?`<td><button data-edit="${resource}" data-id="${esc(r[idKeys[resource]])}" ${writable?'':'disabled'}>수정</button>${recordDeleteButton(resource,r)}</td>`:''}</tr>`).join('')}</tbody></table></div>`;
}
function chart(rows) {
 if (!rows.length) return empty('월마감을 완료하면 순자산 추이가 여기에 표시됩니다.');
 rows=[...rows].sort((a,b)=>a.month.localeCompare(b.month));
 const values=rows.map(r=>Number(r.net_worth)), min=Math.min(0,...values), max=Math.max(1,...values), span=max-min || 1;
 const points=values.map((v,i)=>`${35+i*530/Math.max(values.length-1,1)},${145-(v-min)/span*110}`).join(' ');
 return `<svg class="chart" viewBox="0 0 600 180" role="img" aria-label="마감 월별 순자산 추이"><line x1="35" x2="565" y1="145" y2="145"/><polyline points="${points}"/>${values.map((v,i)=>`<circle cx="${35+i*530/Math.max(values.length-1,1)}" cy="${145-(v-min)/span*110}" r="4" fill="#176b55"><title>${esc(rows[i].month+': '+money(v))}</title></circle>`).join('')}<text x="35" y="170">${esc(rows[0].month)}</text><text x="510" y="170">${esc(rows.at(-1).month)}</text><text x="35" y="18">${esc(money(max))}</text></svg>`;
}
function budgetBars(b) {
 const flows=['income','expense','investment','debt_principal'];
 const max=Math.max(1,...flows.map(flow=>Math.abs(b[flow])));
 return flows.map(flow=>{
  const amount=Number(b[flow]);
  const negative=amount<0?'negative':'';
  return `<div class="bar-row ${negative}"><span>${words[flow]}</span><progress value="${Math.abs(amount)}" max="${max}" aria-label="${words[flow]} ${money(amount)}"></progress><strong>${money(amount)}</strong></div>`;
 }).join('');
}
async function getCollection(name, query='') {
 const sequence=loadSequence;
 const rows=await api('/'+name+query);
 if (sequence===loadSequence) collections[name]=rows;
 return rows;
}
const investmentAccount = account => ['brokerage','retirement'].includes(account.type);
const tossAccount = account => account && [account.name,account.institution].some(value=>/토스|toss/i.test(value));
const accountById = id => collections.accounts?.find(account=>account.account_id===id);
function selectOptions(choices, selected, placeholder) {
 return `<option value="">${esc(placeholder)}</option>`+choices.map(([value,label])=>
  `<option value="${esc(value)}" ${value===selected?'selected':''}>${esc(label)}</option>`).join('');
}
function filterSelect(key, label, choices, placeholder) {
 return `<label>${label}<select data-filter="${key}" aria-label="${esc(label)}">${selectOptions(choices,filters[key],placeholder)}</select></label>`;
}
function holdingFilterButtons(key, label, options, allLabel) {
 const choices=[['',allLabel],...options];
 return `<div class="budget-filters" role="group" aria-label="${label}">
  <span class="budget-filter-label">${label}</span>
  ${choices.map(([value,name])=>`<button type="button" data-holding-filter="${key}" value="${esc(value)}"
   aria-pressed="${filters[key]===value}">${esc(name)}</button>`).join('')}
 </div>`;
}
function investmentFilters(accounts, holdings) {
 const eligible=accounts.filter(investmentAccount);
 if (!eligible.some(account=>account.account_id===filters.account)) filters.account='';
 const toss=tossAccount(eligible.find(account=>account.account_id===filters.account));
 const choices=eligible.map(a=>[a.account_id,a.name]);
 const owned=holdings.filter(row=>row.account_id===filters.account);
 const groups=toss?tossCategories:uniqueOptions(owned,'portfolio_group');
 if (!groups.includes(filters.category)) filters.category='';
 const names=uniqueOptions(owned.filter(row=>!filters.category || row.portfolio_group===filters.category),'name');
 if (!names.includes(filters.holdingName)) filters.holdingName='';
 const account=holdingFilterButtons('account','1차 계좌',choices,'전체 계좌');
 if (!filters.account) return account;
 const portfolio=holdingFilterButtons('category','2차 포트폴리오 묶음',groups.map(value=>[value,value]),'전체 묶음');
 const symbol=`<div class="record-filters">${filterSelect('holdingName','실제 종목명',names.map(value=>[value,value]),'전체 종목')}</div>`;
 return account+portfolio+symbol;
}
function uniqueOptions(rows, field) {
 return [...new Set(rows.map(row=>row[field]).filter(Boolean))].sort((a,b)=>a.localeCompare(b,'ko'));
}

function investmentQuery(params={}) {
 if (filters.account) params.account_id=filters.account;
 if (filters.category) params.investment_category=filters.category;
 return new URLSearchParams(params);
}
function filteredInvestments(rows) {
 return rows.filter(row=>(!filters.account || row.account_id===filters.account)
  && (!filters.category || row.investment_category===filters.category));
}
function budgetCategoryTotals(rows,income) {
 const totals=new Map();
 for (const row of rows) {
  const category=row.category || '';
  if (!totals.has(category)) totals.set(category,{amount:0, items:new Set()});
  const total=totals.get(category);
  total.amount+=Number(row.amount);
  const item=budgetSecond(row);
  if (item) total.items.add(item);
 }
 return [...totals].sort(([a],[b])=>a.localeCompare(b,'ko')).map(([category,{amount,items}])=>({
  category:(category || '미분류')+(items.size?` (${[...items].join(', ')})`:''),
  amount,income_share:incomeShare(amount,income),
 }));
}
const isBudgetOutflow = row => ['expense','investment','debt_principal'].includes(row.flow_type);
const incomeShare = (amount,income) => income>0?Number(amount)/income:null;
const percentage = ratio => ratio==null?'—':incomeShareFormat.format(ratio);
const percentOnly = () => percentToggle?.checked === true;
const budgetValue = (amount,income) => {
 const share=percentage(incomeShare(amount,income));
 return percentOnly()?share:`${money(amount)} (${share})`;
};
const budgetLevels=['category','category_2'];
const budgetSecond = row => row.category_2 || row.item;
const budgetLevel = (row,level) => level===0?(row.category || ''):budgetSecond(row);
function budgetFilterButtons(rows) {
 let candidates=rows.filter(row=>row.flow_type!=='income');
 const groups=[];
 for (const level of budgetLevels.keys()) {
  const options=[...new Set(candidates.map(row=>budgetLevel(row,level)))].sort((a,b)=>a.localeCompare(b,'ko'));
  if (!options.includes(filters.budget[level])) filters.budget[level]=null;
  if (!options.length || (level>0 && (filters.budget[level-1]===null || !options.some(Boolean)))) {
   filters.budget[level]=null;
   continue;
  }
  const choices=[[null,'전체'],...options.map(value=>[value,value || '미분류'])];
  groups.push(`<div class="budget-filters" role="group" aria-label="${level+1}차 분류"><span class="budget-filter-label">${level+1}차</span>${choices.map(([value,label])=>
   `<button type="button" data-budget-filter="${level}" data-all="${value===null}" value="${esc(value)}" aria-pressed="${filters.budget[level]===value}">${esc(label)}</button>`
  ).join('')}</div>`);
  if (filters.budget[level]!==null) candidates=candidates.filter(row=>budgetLevel(row,level)===filters.budget[level]);
 }
 return groups.join('');
}
function budgetRowActions(row) {
 return `<button data-edit="budgets" data-id="${esc(row.budget_id)}" ${writable?'':'disabled'}>수정</button>
  <button data-delete="${esc(row.budget_id)}" ${writable?'':'disabled'}>삭제</button>`;
}
function budgetDetailTable(rows, income) {
 const visible=rows.filter(row=>row.flow_type!=='income' && budgetLevels.every((_,level)=>
  filters.budget[level]===null || budgetLevel(row,level)===filters.budget[level]));
 if (!visible.length) return empty();
 if (filters.budget[0]!==null) return budgetSecondLevel(visible,income,'filtered');
 const categories=new Map();
 for (const row of visible) {
  if (!categories.has(row.category)) categories.set(row.category,[]);
  categories.get(row.category).push(row);
 }
 return Array.from(categories,([category,entries],index)=>{
  const branchId='budget-category-'+index;
  const outflows=entries.filter(isBudgetOutflow);
  const amount=outflows.reduce((sum,row)=>sum+Number(row.amount),0);
  return `<section class="budget-tree-root">
   <button type="button" class="budget-tree-toggle budget-tree-root-toggle" aria-expanded="false" aria-controls="${branchId}" data-budget-toggle>
    <span aria-hidden="true"></span><span class="budget-tree-category">${esc(category || '미분류')}
     <small>수입 대비 ${percentage(outflows.length?incomeShare(amount,income):null)}</small></span>
    ${outflows.length && !percentOnly()?`<strong>${money(amount)}</strong>`:''}
   </button>
   <div id="${branchId}" hidden>${budgetSecondLevel(entries,income,branchId)}</div>
  </section>`;
 }).join('');
}
function budgetSecondLevel(visible,income,prefix) {
 const groups=new Map();
 for (const row of visible) {
  const key=JSON.stringify([row.category,budgetSecond(row),row.flow_type]);
  if (!groups.has(key)) groups.set(key,[]);
  groups.get(key).push(row);
 }
 const sections=Array.from(groups.values(),(entries,index)=>{
  const first=entries[0], title=budgetSecond(first), branchId=prefix+'-branch-'+index;
  // Older grouped rows keep their individual names in item.
  const hasGroupedItems=entries.some(row=>!row.category_3 && row.category_2 && row.item!==title);
  const branches=hasGroupedItems?entries:entries.filter(row=>row.category_3);
  const parents=hasGroupedItems?[]:entries.filter(row=>!row.category_3);
  const amount=entries.reduce((sum,row)=>sum+Number(row.amount),0);
  const share=value=>isBudgetOutflow(first)?percentage(incomeShare(value,income)):'—';
  const amountCells=value=>`${percentOnly()?'':`<td>${money(value)}</td>`}<td>${share(value)}</td>`;
  const titleCell=branches.length
   ?`<button type="button" class="budget-tree-toggle" aria-expanded="false" aria-controls="${branchId}" data-budget-toggle><span aria-hidden="true"></span>${esc(title)}</button>`
   :`<span class="budget-tree-leaf">${esc(title)}</span>`;
  const add=`<button data-add-budget-child="${esc(first.budget_id)}" ${writable?'':'disabled'}>+ 3차</button>`;
  const parent=`<tbody><tr><td>${esc(display(first,'category'))}</td><th scope="row">${titleCell}</th>
   <td>${esc(display(first,'flow_type'))}</td>${amountCells(amount)}
   ${percentOnly()?'':`<td>${esc(parents.map(row=>row.note).filter(Boolean).join(' / ') || '—')}</td>
   <td>${parents.map(budgetRowActions).join('')}${add}</td>`}</tr></tbody>`;
  const children=branches.map(row=>`<tr class="budget-tree-child"><td></td>
   <th scope="row"><span aria-hidden="true">↳ </span>${esc(row.category_3 || row.item)}</th>
   <td>${esc(display(row,'flow_type'))}</td>${amountCells(row.amount)}
   ${percentOnly()?'':`<td>${esc(display(row,'note'))}</td><td>${budgetRowActions(row)}</td>`}</tr>`).join('');
  return parent+(branches.length?`<tbody id="${branchId}" hidden>${children}</tbody>`:'');
 }).join('');
 const headers=percentOnly()?['1차 분류','2차 항목','흐름','수입 대비']:['1차 분류','2차 항목','흐름','금액','수입 대비','메모','관리'];
 return `<div class="table-wrap"><table><thead><tr>${headers.map(label=>
  `<th scope="col">${label}</th>`).join('')}</tr></thead>${sections}</table></div>`;
}
function paginationControls(page,pages,attribute,label) {
 if (pages<=1) return '';
 return `<div class="table-pagination" role="group" aria-label="${label}">
  <button type="button" data-${attribute}="previous" ${page===1?'disabled':''}>이전</button>
  <span aria-live="polite">${page} / ${pages}</span>
  <button type="button" data-${attribute}="next" ${page===pages?'disabled':''}>다음</button>
 </div>`;
}
function holdingTable(rows) {
 const paginate=!filters.category && !filters.holdingName;
 const pages=paginate?Math.max(1,Math.ceil(rows.length/recordsPerPage)):1;
 holdingPage=Math.min(holdingPage,pages);
 const offset=(holdingPage-1)*recordsPerPage;
 const visible=(paginate?rows.slice(offset,offset+recordsPerPage):rows).map(row=>({...row,holding_name:row.name,unrealized_profit:holdingProfit(row)}));
 return table(visible,['date','account_id','portfolio_group','holding_name','symbol','cost_basis','unrealized_profit','market_value','currency'],'holdings')
  +paginationControls(holdingPage,pages,'holding-page','보유종목 페이지');
}
const hiddenDividendAccount = account => account?.name?.replace(/\s+/g,'').includes('신투연금저축');
const isaAccount = account => /(^|[^A-Z])ISA($|[^A-Z])/i.test(account?.name || '');
const editableDividendAccount = account => account && !hiddenDividendAccount(account)
 && (tossAccount(account) || isaAccount(account));
function dividendMonthRows(id, rows) {
 const month=dividendAccountViews.get(id)?.month;
 return month?rows.filter(row=>row.payment_date.startsWith(month)):rows;
}
function dividendAccountTable(id, rows) {
 const state=dividendAccountViews.get(id) || {month:'',page:1};
 const months=[...new Set(rows.map(row=>row.payment_date.slice(0,7)))].sort().reverse();
 if (!months.includes(state.month)) state.month='';
 dividendAccountViews.set(id,state);
 const visible=dividendMonthRows(id,rows);
 const paginate=!state.month && !filters.dividendGroup && !filters.dividendSymbol;
 const pages=paginate?Math.max(1,Math.ceil(visible.length/recordsPerPage)):1;
 state.page=Math.min(state.page,pages);
 const offset=(state.page-1)*recordsPerPage;
 const choices=[['','전체 월'],...months.map(month=>[month,Number(month.slice(5))+'월'])];
 const monthButtons=`<div class="budget-filters" role="group" aria-label="지급 월">
  ${choices.map(([month,label])=>`<button type="button" data-dividend-month value="${esc(month)}"
   aria-pressed="${month===state.month}">${label}</button>`).join('')}
 </div>`;
 const pagination=paginationControls(state.page,pages,'dividend-page','배당 페이지');
 return monthButtons+table(paginate?visible.slice(offset,offset+recordsPerPage):visible,
  ['payment_date','dividend_group','symbol','gross_amount','tax_amount','net_amount','currency'],'dividends')+pagination;
}
function dividendAccountSections(rows) {
 const groups=new Map();
 for (const row of rows) {
  if (!groups.has(row.account_id)) groups.set(row.account_id,[]);
  groups.get(row.account_id).push(row);
 }
 if (!groups.size) return empty('표시할 배당 내역이 없습니다.');
 return Array.from(groups,([id,entries])=>`<section class="dividend-account" data-dividend-account="${esc(id)}">
   <div class="dividend-account-heading"><h3>${esc(accountById(id)?.name || id)}</h3>
    ${editableDividendAccount(accountById(id))?`<button type="button" data-action="edit-dividend-amounts" ${writable?'':'disabled'}>수정</button>`:''}
   </div>
   <div class="dividend-account-table">${dividendAccountTable(id,entries)}</div>
  </section>`).join('');
}
function actualFilterButtons(key, label, rows) {
 const options=[...new Set(rows.map(row=>row[key] || ''))].sort((a,b)=>a.localeCompare(b,'ko'));
 if (!options.includes(actualFilters[key])) actualFilters[key]=null;
 if (!options.length) return '';
 const choices=[[null,'전체'],...options.map(value=>[value,value || '미분류'])];
 return `<div class="budget-filters" role="group" aria-label="${label}">
  <span class="budget-filter-label">${label}</span>
  ${choices.map(([value,name])=>`<button type="button" data-actual-filter="${key}" data-all="${value===null}"
   value="${esc(value)}" aria-pressed="${actualFilters[key]===value}">${esc(name)}</button>`).join('')}
 </div>`;
}
function actualExpenseGroups(rows, fields, income, budgetRows) {
 const categories=new Map();
 for (const row of rows) {
  const category=row.category || '';
  const subcategory=row.subcategory || '';
  if (!categories.has(category)) categories.set(category,{amount:0,comparable:0,subgroups:new Map()});
  const group=categories.get(category);
  if (!group.subgroups.has(subcategory)) group.subgroups.set(subcategory,{amount:0,rows:[]});
  const subgroup=group.subgroups.get(subcategory);
  const amount=Number(row.amount);
  group.amount+=amount;
  if (spendingSource(category,subcategory)===category.trim()) group.comparable+=amount;
  subgroup.amount+=amount;
  subgroup.rows.push(row);
 }
 const detailsFields=fields.filter(field=>field!=='category' && field!=='subcategory');
 return Array.from(categories,([category,group])=>{
  const rule=spendingRules.get(category.trim());
  const budget=rule && spendingBudget(budgetRows,rule);
  const ratio=rule?`<span class="caption">${esc(rule.label)} 대비 ${percentage(incomeShare(group.comparable,budget))}</span>`:'';
  return `<details class="actual-expense-group">
  <summary><span class="actual-expense-line"><span>${esc(category || '미분류')}</span><strong>${budgetValue(group.amount,income)}</strong>${ratio}</span></summary>
  ${Array.from(group.subgroups,([subcategory,subgroup])=>`<details class="actual-expense-detail">
   <summary><span class="actual-expense-line"><span>${esc(subcategory || '미분류')}</span>
    <strong>${budgetValue(subgroup.amount,income)}</strong></span></summary>
   ${table(subgroup.rows,[...detailsFields,'event_expense'])}
  </details>`).join('')}
 </details>`;
 }).join('');
}
function actualExpenseDetails(rows, fields, income, budgetRows) {
 const categories=actualFilterButtons('category','1차 소비 분류',rows);
 const grouped=rows.filter(row=>actualFilters.category===null || (row.category || '')===actualFilters.category);
 let subcategories='';
 if (actualFilters.category===null) actualFilters.subcategory=null;
 else subcategories=actualFilterButtons('subcategory','2차 소비 분류',grouped);
 const visible=grouped.filter(row=>actualFilters.subcategory===null || (row.subcategory || '')===actualFilters.subcategory);
 const content=visible.length?actualExpenseGroups(visible,fields,income,budgetRows):'<p class="caption">표시할 거래가 없습니다.</p>';
 return categories+subcategories+content;
}
function actualDetails(actuals, budgetRows=[]) {
 const income=actuals.totals.income;
 const rows=actuals.items.map(row=>({...row,
  date:row.date.endsWith('-50')?row.date.slice(0,7)+' (일자 미확정)':row.date,
  item:row.description,note:row.memo,
  income_share:row.flow_type==='transfer'?null:incomeShare(row.amount,income),
 }));
 const fields=percentOnly()
  ?['date','category','subcategory','income_share']
  :['date','category','subcategory','item','amount','income_share','payment_method','note'];
 return [['expense','실제 소비'],['income','실제 수입'],['transfer','계좌 이체']]
  .map(([flow,label])=>{
   const matching=rows.filter(row=>row.flow_type===flow);
   if (flow==='transfer' && !matching.length) return '';
   const content=flow==='expense'?actualExpenseDetails(matching,fields,income,budgetRows)
    :matching.length?table(matching,fields):'<p class="caption">표시할 거래가 없습니다.</p>';
   return `<section class="actual-table"><h3>${label}</h3>${content}</section>`;
  }).join('');
}
const spendingPath=(category,subcategory)=>JSON.stringify([category?.trim() || '',subcategory?.trim() || '']);
const excludedSpending=new Set(['정산','기타/고정비'].map(category=>spendingPath(category,'법카')));
const spendingRules=new Map([
 ['문화생활비',{label:'취미/쇼핑 - 취미', match:(row,second,third)=>second==='취미/쇼핑' && third==='취미'}],
 ['식비',{label:'식비', match:(row,second)=>second==='식비'}],
 ['기타/고정비',{label:'고정비 + 주거비 + 헌금', match:row=>
  ['고정비','주거비','고정비/주거비','헌금'].includes(row.category?.replace(/\s+/g,''))}],
 ['쇼핑비',{label:'취미/쇼핑 - 쇼핑(생활)', match:(row,second,third)=>second==='취미/쇼핑' && third==='쇼핑(생활)'}],
 ['헌금',{label:'헌금', match:row=>row.category?.trim()==='헌금'}],
]);
function spendingSource(category,subcategory) {
 if (excludedSpending.has(spendingPath(category,subcategory))) return null;
 return subcategory.trim()==='헌금'?'헌금':category.trim();
}
function spendingBudget(rows,rule) {
 const matching=rows.filter(row=>row.flow_type==='expense' && rule.match(
  row,budgetSecond(row)?.trim(),(row.category_3 || row.item)?.trim(),
 ));
 return matching.length?matching.reduce((sum,row)=>sum+Number(row.amount),0):null;
}
function compareSpending(budgetRows,actualRows,excludeEvents=false) {
 const budgets=new Map(), pending=new Map();
 for (const row of actualRows) {
  if (row.flow_type!=='expense') continue;
  const category=row.category?.trim() || '', subcategory=row.subcategory?.trim() || '';
  const key=spendingPath(category,subcategory);
  const source=spendingSource(category,subcategory);
  if (source===null) continue;
  const rule=spendingRules.get(source);
  if (rule && !budgets.has(source)) {
   const budget_amount=spendingBudget(budgetRows,rule);
   if (budget_amount!==null) budgets.set(source,{category:source,subcategory:rule.label,budget_amount,actual_amount:0});
  }
  if (excludeEvents && row.event_expense) continue;
  const target=budgets.get(source);
  if (target) target.actual_amount+=Number(row.amount);
  else {
   if (!pending.has(key)) pending.set(key,{category:row.category || '미분류',subcategory:row.subcategory || '미분류',transaction_count:0});
   pending.get(key).transaction_count+=row.transaction_count ?? 1;
  }
 }
 const comparisons=[...budgets.values()].map(row=>({...row,
  budget_remaining:row.budget_amount-row.actual_amount,
  budget_ratio:incomeShare(row.actual_amount,row.budget_amount),
 }));
 return {comparisons,pending:[...pending.values()]};
}
function nonSalaryIncomeSection(rows) {
 const groups=new Map();
 let income=0, total=0;
 for (const row of rows) {
  if (row.flow_type!=='income') continue;
  const amount=Number(row.amount);
  income+=amount;
  const category=row.category?.trim() || '미분류';
  const subcategory=row.subcategory?.trim() || '';
  if (category==='급여' || subcategory==='급여') continue;
  const key=spendingPath(category,subcategory);
  if (!groups.has(key)) groups.set(key,{category,subcategory,amount:0});
  groups.get(key).amount+=amount;
  total+=amount;
 }
 const entries=[...groups.values()].sort((a,b)=>a.category.localeCompare(b.category,'ko')
  || a.subcategory.localeCompare(b.subcategory,'ko'));
 const content=entries.length
  ?table([...entries,{category:'합계',amount:total}].map(row=>({...row,income_share:incomeShare(row.amount,income)})),
   percentOnly()?['category','subcategory','income_share']:['category','subcategory','amount','income_share'])
  :'<p class="caption">급여 외 수입이 없습니다.</p>';
 return `<div class="actual-table"><h3>급여 외 수입</h3>${content}</div>`;
}
function spendingComparison(budgetRows,actualRows,notice='',savedMode=null) {
 const totals=new Map();
 let income=0;
 for (const row of budgetRows) {
  const category=row.category?.trim() || '미분류';
  const amount=Number(row.amount);
  totals.set(category,(totals.get(category) ?? 0)+amount);
  if (row.flow_type==='income') income+=amount;
 }
 const categories=Array.from(totals,([category,amount])=>({category,amount,income_share:incomeShare(amount,income)}));
 const masked=percentOnly();
 const overview=categories.length?table(categories,masked?['category','income_share']:['category','amount','income_share'])
  :'<p class="caption">선택한 달에 등록된 예산 항목이 없습니다.</p>';
 const eventCount=actualRows.reduce((count,row)=>count+(row.event_expense?(row.transaction_count ?? 1):0),0);
 const {comparisons,pending}=compareSpending(budgetRows,actualRows,savedMode ?? excludeEventExpenses);
 const fields=masked?['category','subcategory','budget_ratio']
  :['category','subcategory','budget_amount','actual_amount','budget_remaining','budget_ratio'];
 const matched=comparisons.length?table(comparisons,fields):'<p class="caption">연결된 실제 소비가 없습니다.</p>';
 const review=pending.length?`<details class="spending-review"><summary>매칭 보류 · ${pending.length}개 분류</summary>
  ${table(pending,['category','subcategory','transaction_count'])}</details>`:'';
 return panel(savedMode===true?'이벤트 지출 제외':'예산 대비 지출',`<div class="actual-table"><h3>예산 항목(1차)</h3>${overview}</div>
  <div class="actual-table"><h3>연결된 실제 소비</h3>${notice || matched}${review}</div>${notice?'':nonSalaryIncomeSection(actualRows)}`,notice || savedMode!==null?'':`<label class="expense-event-toggle">
  <input type="checkbox" id="exclude-event-expenses" ${excludeEventExpenses?'checked':''}>
  이벤트 지출 제외 (${eventCount}건)</label>`,
  masked?'예산 항목의 비율은 선택한 달의 예산 수입을 기준으로 표시합니다.':'선택한 달의 예산과 연결된 실제 소비를 확인할 수 있습니다.');
}
function closingComparison(snapshot) {
 const {budget_rows:budgets,actual_rows:actuals}=snapshot;
 const excluded=actuals.some(row=>row.event_expense)
  ?`<details class="actual-table"><summary>이벤트 지출 제외 비교 보기</summary>${spendingComparison(budgets,actuals,'',true)}</details>`:'';
 return spendingComparison(budgets,actuals,'',false)+excluded;
}
function closingAccountTables(closedRows) {
 const entries=closedRows.flatMap(row=>(row.account_details || []).map(detail=>({...detail,month:row.month})));
 if (!entries.length) return '<p class="caption">저장된 계좌별 이력이 없습니다. 새 리비전으로 마감하면 계좌별 내역이 기록됩니다.</p>';
 const groups=[
  ['asset','일반 자산 · 계좌별',['name','currency','amount']],
  ['loan','대출 · 항목별',['name','currency','balance']],
  ['investment','투자 · 계좌별',['name','currency','cost_basis','market_value','unrealized_profit']],
  ['dividend','월별 배당 · 계좌별',['name','currency','gross_amount','tax_amount','net_amount']],
 ];
 return groups.map(([kind,title,fields])=>{
  const matches=entries.filter(row=>row.kind===kind)
   .sort((a,b)=>a.name.localeCompare(b.name,'ko') || b.month.localeCompare(a.month));
  return `<section class="actual-table"><h3>${title}</h3>${matches.length?table(matches,['month',...fields]):
   '<p class="caption">저장된 항목이 없습니다.</p>'}</section>`;
 }).join('');
}
function closingAccountPreview(result) {
 const account_details=result.account_details.map(row=>JSON.parse(row.source_ref));
 return closingAccountTables([{month:result.month,account_details}]);
}
function actualClosingHistory(month,details) {
 const rows=[...details.items].sort((a,b)=>Number(b.revision)-Number(a.revision));
 const current=rows[0];
 const currentSnapshot=details.snapshots[current?.closing_id];
 const latestSaved=rows.find(row=>row.status==='closed');
 const previous=rows.find(row=>details.snapshots[row.closing_id]);
 const memo=details.snapshots[previous?.closing_id]?.memo || '';
 const versions=rows.filter(row=>details.snapshots[row.closing_id]).map((row,index)=>{
  const snapshot=details.snapshots[row.closing_id];
  return `<details class="actual-table" ${index===0?'open':''}>
   <summary>리비전 ${esc(row.revision)} · ${esc(display(row,'closed_at'))}</summary>
   ${snapshot.memo?`<p class="closing-memo">${esc(snapshot.memo)}</p>`:''}
   ${closingComparison(snapshot)}${closingAccountTables([row])}</details>`;
 }).join('');
 const content=`${latestSaved?table([latestSaved],['month','assets_total','closing_loans','closed_at']):''}<label>월별 메모<textarea id="closing-memo" maxlength="1000" rows="3" ${writable?'':'readonly'}>${esc(memo)}</textarea></label>
  <div id="close-preview"></div>${versions || '<p class="caption">저장된 예산 대비 지출이 없습니다.</p>'}`;
 const actions=`<button data-action="preview-actual-closing" ${writable && actualsEnabled?'':'disabled'}>${currentSnapshot?'새 리비전 미리보기':'마감 미리보기'}</button>
  ${currentSnapshot?`<button data-action="save-closing-memo" data-version="${esc(current.revision)}" ${writable?'':'disabled'}>메모 저장</button>`:''}`;
 return panel('월마감',content,actions,`${month}의 예산 대비 지출과 메모를 리비전별로 저장합니다. 기록을 저장한 뒤에도 예산과 거래를 수정할 수 있습니다.`);
}
function actualPage({actuals, error, budgetRows=[], budgetError}) {
 let notice='';
 if (error) notice=`<p class="error">${esc(percentOnly()?'실제 수입·지출을 불러오지 못했습니다.':error)}</p>`;
 else if (!actuals?.filename) {
  const help=actualsEnabled?'설정에서 최신 ClevMoney 백업을 가져오면 거래가 표시됩니다.':'서버에서 ClevMoney 백업 연동을 설정하면 사용할 수 있습니다.';
  notice=`<p class="section-note">${help}</p><a href="/settings">설정으로 이동</a>`;
 }
 const comparison=budgetError?panel('예산 대비 지출','<p class="error">예산을 불러오지 못했습니다.</p>'+(notice || nonSalaryIncomeSection(actuals.items)))
  :spendingComparison(budgetRows,actuals?.filename?actuals.items:[],notice);
 const comparisonSection=`<div id="actual-comparison">${comparison}</div>`;
 if (notice) return comparisonSection;
 const income=actuals.totals.income;
 const totals=`실제 수입 ${budgetValue(income,income)} · 실제 소비 ${budgetValue(actuals.totals.expense,income)}`;
 return comparisonSection+panel('실제 수입·지출',`<div id="actual-details">${actualDetails(actuals,budgetRows)}</div>`,'',
  totals+(percentOnly()?'':' · 백업 '+actuals.filename));
}
function budgetSpendingComposition(rows,summary) {
 const groups=[
  {name:'고정비/주거비',color:'fixed',amount:0},
  {name:'헌금',color:'giving',amount:0},
  {name:'생활/소비',color:'living',amount:0},
  {name:'기타 소비',color:'other',amount:0},
 ];
 const categoryIndex=new Map([['고정비',0],['주거비',0],['고정비/주거비',0],['헌금',1],['생활/소비',2]]);
 let hasOther=false;
 for (const row of rows) {
  if (row.flow_type!=='expense') continue;
  const key=String(row.category || '').replace(/\s+/g,'');
  const index=categoryIndex.get(key) ?? 3;
  groups[index].amount+=Number(row.amount);
  if (index===3) hasOther=true;
 }
 const income={name:'수입',color:'income',amount:summary.income};
 const allocations=[
  {name:'투자 배분',color:'investment',amount:summary.investment},
  ...(hasOther?groups:groups.slice(0,3)),
 ];
 if (summary.debt_principal) allocations.push({name:'원금 상환',color:'debt',amount:summary.debt_principal});
 allocations.push({name:'예산 잔액',color:'balance',amount:summary.budget_balance});
 const visible=[income,...allocations];
 const allocatedSize=allocations.reduce((sum,group)=>sum+Math.abs(group.amount),0);
 const max=Math.max(Math.abs(income.amount),allocatedSize);
 const bar=(label,entries)=>{
  const size=entries.reduce((sum,group)=>sum+Math.abs(group.amount),0);
  const rectangles=entries.filter(group=>group.amount!==0).map(group=>
   `<div class="spend-color-${group.color} ${group.amount<0?'spend-segment-negative':''}"
    data-spend-share="${Math.abs(group.amount)/max}"></div>`).join('');
  const unused=max>size?`<div data-spend-share="${(max-size)/max}"></div>`:'';
  return `<div class="spend-track"><span>${label}</span><div class="spend-composition" aria-hidden="true">${rectangles}${unused}</div></div>`;
 };
 const legend=visible.map(group=>`<li><span class="spend-swatch spend-color-${group.color}" aria-hidden="true"></span>
   <span>${group.name}</span><strong>${budgetValue(group.amount,summary.income)}</strong></li>`).join('');
 const hint=visible.some(group=>group.amount<0)
  ?'두 막대는 같은 금액 척도입니다. 음수는 줄무늬와 절댓값 너비로 표시합니다.'
  :'수입과 배분·잔액을 같은 금액 척도로 비교합니다.';
 const chart=max?bar('수입 기준',[income])+bar('배분과 잔액',allocations)
  :'<p class="caption">비중을 표시할 예산이 없습니다.</p>';
 return panel('소비 구성',chart+`<ul class="spend-legend">${legend}</ul>`,'',hint);
}
function renderBudgetPage() {
 workspace.innerHTML=budgetPage(budgetView);
 for (const segment of workspace.querySelectorAll('[data-spend-share]')) {
  segment.style.flexGrow=segment.dataset.spendShare;
 }
}
function budgetPage({rows, recurring, summary}) {
 const masked=percentOnly(), income=summary.income;
 const incomeRows=rows.filter(row=>row.flow_type==='income')
  .map(row=>({...row,income_share:incomeShare(row.amount,income)}));
 const expenseTotals=budgetCategoryTotals(rows.filter(isBudgetOutflow),income);
 const composition=budgetSpendingComposition(rows,summary);
 const incomePanel=panel('수입 항목',table(incomeRows,masked?['category','item','income_share']:['category','item','amount','income_share','note'],masked?null:'budgets'),
  masked?'':`<button data-add="budgets" data-flow-type="income" ${writable?'':'disabled'}>+ 수입</button>`,
  `수입 합계 ${budgetValue(income,income)}`);
 const overview=panel('월별 예산 항목',table(expenseTotals,masked?['category','income_share']:['category','amount','income_share']),'',
  '소비·투자 배분·원금 상환의 수입 대비 비중입니다. 계좌 이체는 상세에서 확인할 수 있습니다.');
 const detail=panel('상세 예산 항목',`<div id="budget-filters">${budgetFilterButtons(rows)}</div><div id="budget-details">${budgetDetailTable(rows,income)}</div>`,
  masked?'':`<button data-action="copy" ${writable?'':'disabled'}>다른 월에서 복사</button><button data-action="load-template" ${writable && !rows.length?'':'disabled'}>반복 예산 불러오기</button>${button('budgets')}`,
  masked?'':'2차 금액은 직접 입력한 금액과 3차 항목의 합계입니다. 기존 금액을 나눌 때는 2차 금액도 함께 조정하세요.');
 const repeatRows=recurring.map(row=>({...row,income_share:row.flow_type==='transfer'?null:incomeShare(row.amount,income)}));
 const template=panel('반복 예산 템플릿',table(repeatRows,['category','category_2','category_3','item','flow_type','day',...(masked?[]:['amount']),'income_share','start_month','end_month','active'],masked?null:'recurring-items'),
  masked?'':`<button data-action="save-template" ${writable && rows.length?'':'disabled'}>현재 월 예산 복사</button>`+button('recurring-items'),masked?'선택 월의 예산 수입을 기준으로 표시합니다. 월 예산에는 자동으로 더하지 않습니다.':'반복 항목은 템플릿으로 저장됩니다. 월 예산에는 자동으로 더하지 않습니다.');
 return pageTabs('월별 예산 세부 메뉴',[
  ['composition','소비 구성',composition],['income','수입 항목',incomePanel],
  ['overview','월별 예산 항목',overview],['details','상세 예산 항목',detail],
  ['recurring','반복 예산 템플릿',template],
 ]);
}
percentToggle?.addEventListener('change',()=>{
 if (page==='budgets' && budgetView) renderBudgetPage();
 if (page==='actuals' && actualView) workspace.innerHTML=actualPage(actualView);
 $('#message').hidden=true;
});
const taxLabels = {
 payment_label:'지급 항목', base_salary:'기본급', overtime_pay:'연근수당', other_pay:'기타 지급',
 gross_pay:'총급여', tax_free_meals:'비과세 식대', national_pension:'국민연금',
 health_insurance:'건보료', long_term_care:'장기요양', health_adjustment:'건보정산',
 care_adjustment:'요양정산', employment_insurance:'고용보험', income_tax:'소득세',
 local_income_tax:'지방세', company_loan_deduction:'대출상환', total_deductions:'차감액',
 net_pay:'차감지급총액', shinhan_credit:'신한신용', samsung_credit:'삼성신용', shinhan_welfare:'신한복지',
 shinhan_debit:'신한체크', transit:'교통비', shinhan_points:'신한포인트', samsung_discount:'삼성할인',
 transit_discount:'교통비할인', k_pass:'K패스', hyundai_department:'현대백화점',
 lease_interest:'전세이자', lease_prepayment:'전세중도상환',
 cash_receipts:'현금영수증', traditional_market:'전통시장', culture_spending:'문화체육',
 credit_market:'신용카드 전통시장', credit_transit:'신용카드 대중교통', credit_culture:'신용카드 문화체육',
 debit_market:'체크카드 전통시장', debit_transit:'체크카드 대중교통', debit_culture:'체크카드 문화체육',
};
const withholdingLabels={
 withholding_base:'간이세액표 적용 급여', estimated_income_tax:'예상 소득세', estimated_local_tax:'예상 지방소득세',
};
const pendingTaxExclusions=new Set();
function taxTable(rows, fields, canEdit=false) {
 return `<div class="table-wrap"><table><thead><tr>${fields.map(key=>`<th scope="col">${key==='delete_payment'?'관리':key==='exclude_from_settlement'?'연말정산 제외':taxLabels[key] ?? withholdingLabels[key]}</th>`).join('')}</tr></thead>
  <tbody>${rows.map(row=>`<tr>${fields.map(key=>{
   if (key==='delete_payment') return `<td><button type="button" data-tax-delete="${row.edit_row}"
    aria-label="${esc(row.month+' '+row.payment_label+' 삭제')}">삭제</button></td>`;
   if (key==='exclude_from_settlement') return `<td><input type="checkbox" data-tax-exclude="${row.edit_row}"
    aria-label="${esc(row.month+' '+row.payment_label+' 연말정산 제외')}" ${row[key]===1?'checked':''}
    ${!canEdit || pendingTaxExclusions.has(row.edit_row)?'disabled':''}></td>`;
   return `<td>${key==='payment_label'?esc(row[key]):row[key]==null?'—':money(row[key])}</td>`;
  }).join('')}</tr>`).join('')}</tbody></table></div>`;
}
let taxView=null;
const taxRuleLabels={
 earned_income_deduction:'근로소득공제', income_tax:'과세표준별 세율', personal_deduction:'기본공제',
 housing_savings:'주택마련저축', lease_repayment:'임차원리금상환 및 합산 한도', local_income_tax:'지방소득세',
 card_threshold:'카드 공제 기준', credit_card:'신용카드', debit_card:'체크카드', cash_receipt:'현금 사용',
 traditional_transit:'전통시장·대중교통', culture_spending:'문화체육', card_cap:'총급여별 일반공제 한도', card_additional_cap:'총급여별 추가공제 한도', earned_credit_low:'근로소득세액공제',
 earned_credit_high:'근로소득세액공제', earned_credit_cap:'근로소득세액공제 한도',
 pension_credit:'연금계좌', education_credit:'교육비', donation_credit:'기부금',
 insurance_credit:'보험료', medical_credit:'의료비', rent_credit:'월세액',
};
const religiousDonationBasis='적격 종교단체 일반기부금(십일조·헌금)만 낸 경우, 공제 대상 기부금 한도는 근로소득금액(총급여액 − 근로소득공제)에서 특례기부금을 뺀 금액의 10%입니다. 종교단체 외 일반기부금도 있으면 별도 합산 한도를 적용합니다. (소득세법 제59조의4 제4항 제2호 가목)';
const rentEligibilityBasis='일반 요건: 과세기간 말 무주택 세대의 근로소득자(세대원은 세대주가 관련 주택자금 공제를 받지 않는 등 요건 충족). 총급여 8,000만 원 이하이고 종합소득금액 7,000만 원 이하. 국민주택규모 이하 또는 기준시가 4억 원 이하 주택(주거용 오피스텔·고시원 포함)이며, 임대차계약서와 주민등록 주소가 일치해야 합니다. 본인 또는 기본공제 대상자가 계약하고, 월세 납부를 증빙해야 합니다. 연간 적격 월세 1,000만 원 한도에서 15%를 적용하며, 총급여 5,500만 원 이하(종합소득금액 4,500만 원 이하)는 17%입니다.';
const rentEligibilitySources='<a href="https://www.law.go.kr/법령/조세특례제한법/제95조의2" target="_blank" rel="noopener noreferrer">조세특례제한법 제95조의2</a> · <a href="https://www.law.go.kr/법령/조세특례제한법시행령/제95조" target="_blank" rel="noopener noreferrer">시행령 제95조</a>';
const donationCarryBasis='유효한 과거 이월분부터 적용합니다. 한도 초과 잔액은 이월 예상액으로 표시합니다. 10년 이월 가능 기간은 기부연도별로 확인해 유효한 잔액만 입력하세요. 결정세액 부족으로 공제받지 못한 금액은 이 화면의 한도 초과액에 포함되지 않습니다.';
const taxRuleBasis={
 earned_income_deduction:'총급여 구간과 구간별 초과액', income_tax:'과세표준 구간과 구간별 초과액',
 personal_deduction:'본인과 공제 대상 가족 인원', housing_savings:'총급여로 자격 판단 · 적격 저축 납입액에 적용',
 lease_repayment:'적격 전세이자 + 전세중도상환', local_income_tax:'결정 소득세 대비',
 card_threshold:'총급여 대비 최저사용금액', credit_card:'최저사용금액 배분 후 적격 신용카드 사용액',
 debit_card:'최저사용금액 배분 후 적격 체크카드 사용액', cash_receipt:'최저사용금액 배분 후 적격 현금영수증 금액',
 traditional_transit:'적격 전통시장·대중교통 사용액', culture_spending:'총급여로 자격 판단 · 적격 문화체육 사용액', card_cap:'총급여 구간별 한도',
 card_additional_cap:'총급여 구간별 한도', earned_credit_low:'산출세액 구간', earned_credit_high:'산출세액 구간',
 earned_credit_cap:'총급여 구간별 상한', pension_credit:'총급여로 세율 구간 결정 · 적격 연금계좌 납입액에 적용',
 education_credit:'적격 교육비 지출액', donation_credit:religiousDonationBasis,
 insurance_credit:'적격 보장성 보험료', medical_credit:'총급여 기준 문턱을 넘는 적격 의료비',
 rent_credit:'적격 월세 납부액 · 계약서, 주민등록등본, 납부 증빙으로 확인',
};
function personalDeductionCases(unit,count) {
 const counts=[1,2,3,4,5,6];
 if (count>6) counts.push(count);
 return table(counts.map(n=>({item:`${n}인${n===count?' (현재 적용)':''}`,amount:n*unit})),['item','amount'])
  +'<p class="caption">본인을 포함한 공제 대상 인원입니다. 추가 인적공제와 가족별 자격은 별도로 적용합니다.</p>';
}
function taxRuleGroups(rules,summary) {
 if (!rules.length) return '<p class="caption">이 귀속연도의 기준이 등록되지 않았습니다.</p>';
 const general=['card_cap','card_threshold','credit_card','debit_card','cash_receipt'];
 const extra=['card_additional_cap','traditional_transit','culture_spending'];
 const children=new Map();
 for (const rule of rules) {
  const label=taxRuleLabels[rule.rule_key] || rule.rule_key;
  if (!children.has(label)) children.set(label,[]);
  children.get(label).push(rule);
 }
 const section=(label,entries,basisLabel)=>{
  const rule=entries[0];
  const cases=rule.rule_key==='personal_deduction'?personalDeductionCases(Number(rule.base_krw),summary?.personal_count):'';
  const basis=basisLabel ?? taxRuleBasis[rule.rule_key];
  return `<details class="actual-table tax-rule"><summary>${esc(label)}${basis?` <small>· ${esc(basis)}</small>`:''}</summary>
   ${taxRuleTable(entries)}${cases}${rule.rule_key==='rent_credit'?taxBasisMarkup(rentEligibilityBasis)+rentEligibilitySources:''}</details>`;
 };
 const groups=[];
 for (const [label,entries] of children) {
  const key=entries[0].rule_key;
  const keys=general.includes(key)?general:extra.includes(key)?extra:null;
  if (!keys) {
   groups.push(section(label,entries));
   continue;
  }
  if (key!==keys[0]) continue;
  const heading=keys===general?'카드 일반공제 한도 · 총급여 구간':'카드 추가공제 · 일반한도 초과분';
  const body=keys.map(key=>{
   const label=taxRuleLabels[key];
   const items=children.get(label);
   if (!items) return '';
   const rate=items[0].rate;
   const rateLabel=keys===extra && items.length===1 && rate!=null && rate!==''
    ?` (${percentage(Number(rate))})`:'';
   if (key==='traditional_transit') {
    return ['전통시장','대중교통'].map(name=>section(name+rateLabel,items,`적격 ${name} 사용액`)).join('');
   }
   return section(label+rateLabel,items);
  }).join('');
  groups.push(`<details class="actual-table tax-rule"><summary>${heading}</summary><div class="tax-rule-children">${body}</div></details>`);
 }
 return groups.join('');
}
function taxRuleNote(rule) {
 const cumulative=['earned_income_deduction','income_tax','earned_credit_high'].includes(rule.rule_key)
  && Number(rule.lower_krw)>0;
 const threshold=rule.rule_key==='card_threshold' && rule.rate!=null && rule.rate!==''
  ?`최저사용금액은 총급여액의 ${percentage(Number(rule.rate))}입니다. 이 금액을 초과한 적격 사용액에 공제율을 적용합니다.`:'';
 return [cumulative?'기준액은 이전 구간까지 계산한 누계입니다.':null,threshold,rule.note].filter(Boolean).join(' ');
}
function taxRuleTable(rules) {
 const won=value=>value==null || value===''?'—':money(value);
 return `<div class="table-wrap"><table>
  <thead><tr><th scope="col">하한</th><th scope="col">상한</th><th scope="col">비율</th><th scope="col">기준액</th>
  <th scope="col">한도</th><th scope="col">비고</th><th scope="col">근거</th></tr></thead><tbody>
  ${rules.map(rule=>`<tr class="${rule.applied?'tax-rule-applied':''}">
   <td>${won(rule.lower_krw)}</td><td>${won(rule.upper_krw)}</td><td>${rule.rate===''?'—':percentage(Number(rule.rate))}</td>
   <td>${won(rule.base_krw)}</td><td>${won(rule.limit_krw)}</td><td class="tax-rule-note">${esc(taxRuleNote(rule) || '—')}</td><td>${/^https:\/\//i.test(rule.source_url)
    ?`<a href="${esc(rule.source_url)}" target="_blank" rel="noopener noreferrer">근거 보기</a>`:'—'}</td></tr>`).join('')}
  </tbody></table></div>`;
}
const taxActivityFields=Object.keys(taxLabels).slice(Object.keys(taxLabels).indexOf('shinhan_credit'));
const taxCardSpecialFields=[
 ['신용카드 추가공제 사용액',['credit_market','credit_transit','credit_culture']],
 ['체크카드 추가공제 사용액',['debit_market','debit_transit','debit_culture']],
];
const taxPayrollFields=Object.keys(taxLabels).filter(key=>!taxActivityFields.includes(key));
const taxPayrollInputs=taxPayrollFields.filter(key=>!['payment_label','gross_pay','total_deductions','net_pay'].includes(key));
const primaryTaxSteps=new Set(['gross_pay','earned_income','adjusted_income','other_deductions','tax_base','calculated_tax','credits','decided_tax','refund']);
function taxRangeLabel(rules,keys,basis) {
 const bands=rules.filter(rule=>keys.includes(rule.rule_key));
 const applied=bands.find(rule=>rule.applied);
 if (!applied) return '';
 const lower=applied.lower_krw;
 const upper=applied.upper_krw;
 const hasUpper=upper!=null && upper!=='';
 const startsAbove=bands.some(rule=>rule!==applied && rule.upper_krw!=='' && rule.upper_krw!=null
  && Number(rule.upper_krw)===Number(lower) && Number(rule.lower_krw)<Number(lower));
 const parts=[];
 if (lower!=null && lower!=='' && (Number(lower)>0 || !hasUpper)) {
  parts.push(`${money(lower)} ${startsAbove?'초과':'이상'}`);
 }
 if (hasUpper) parts.push(`${money(upper)} 이하`);
 return parts.length?`${basis} ${parts.join(' · ')}`:'';
}
function taxBasisMarkup(basis) {
 return basis?`<small class="caption tax-estimate-basis">${esc(basis)}</small>`:'';
}
function taxAnnualControl(field,inputs,canEdit,label='') {
 const input=inputs[field];
 if (!input) return label;
 const value=input.value==null?'자동':field==='personal_count'?`${input.value}명`:money(input.value);
 const basis=taxBasisMarkup(`${input.basis} ${value}`);
 const button=canEdit
  ?`<button class="tax-input-edit" type="button" data-tax-annual="${field}" aria-label="${esc(input.label)} 수정">수정</button>`:'';
 return label?`<span class="tax-inline-edit">${label}${button}</span>${basis}`:basis+button;
}
function taxCardEstimate(summary,rules) {
 const thresholdRule=rules.find(rule=>rule.rule_key==='card_threshold' && rule.applied);
 const thresholdRatio=thresholdRule?.rate!=null && thresholdRule.rate!==''
  ?`의 ${percentage(Number(thresholdRule.rate))}`:'';
 const thresholdBasis=summary.card_threshold==null?'':`총급여액${thresholdRatio} 최저사용금액 ${money(summary.card_threshold)}`;
 const generalBand=taxRangeLabel(rules,['card_cap'],'총급여액');
 const specialBand=taxRangeLabel(rules,['card_additional_cap'],'총급여액');
 const card=summary.card_breakdown;
 const general=[
  ['특례 사용액 차감 후 신용카드 사용액',card.credit_usage],
  ['특례 사용액 차감 후 체크카드 사용액',card.debit_usage],
  ['현금영수증 입력 합계',card.cash_total_usage],
  ['현금영수증 중 특례 사용액',card.cash_special_usage],
  ['특례 사용액 차감 후 현금영수증 사용액',card.cash_usage],
  ['신용카드 공제액',card.credit_card],['체크카드 공제액',card.debit_card],
  ['현금영수증 공제액',card.cash_receipt],['신용·체크·현금영수증 공제액 소계',card.ordinary_subtotal],
  ['일반 한도 안에서 반영된 전통시장·대중교통·문화체육 공제액',card.special_in_general],
  ['적용 일반 한도',card.general_limit],
 ];
 const special=[['전통시장',card.traditional_market,card.market_usage],['대중교통',card.public_transit,card.transit_usage],
  ['문화체육',card.culture_spending,card.culture_usage]];
 return `<details><summary>카드 등 소득공제</summary><div class="tax-rule-children">
  <details><summary>일반공제 ${money(summary.card_general)}${taxBasisMarkup(thresholdBasis)}</summary>
   ${taxBasisMarkup(generalBand)}
   <dl class="tax-amount-details">${general.map(([name,amount])=>`<div><dt>${name}</dt><dd>${money(amount)}</dd></div>`).join('')}</dl>
   <p class="caption">결제수단별 공제액은 최저사용금액을 적용한 후, 일반 한도를 적용하기 전의 금액입니다. 원 미만 절사 때문에 표시 금액의 합이 소계와 소폭 다를 수 있습니다.</p>
  </details>
  <details><summary>추가공제 ${money(summary.card_additional)}${taxBasisMarkup(specialBand)}</summary>
   <dl class="tax-amount-details">${special.map(([name,amount,usage])=>`<div><dt>${name} 공제액${taxBasisMarkup('공제 대상 사용액 '+money(usage))}</dt><dd>${money(amount)}</dd></div>`).join('')}</dl>
   <p class="caption">항목별 공제액은 한도 적용 전입니다. 추가공제 합계에는 일반 한도 초과분과 추가 한도를 적용합니다.</p>
  </details></div></details>`;
}
function taxEstimateLabel(key,label,summary,rules,inputs,canEdit) {
 const control=field=>taxAnnualControl(field,inputs,canEdit);
 if (key==='card_deduction' && summary.card_breakdown) return taxCardEstimate(summary,rules);
 const insurance=summary.insurance_breakdown || {};
 const credits=summary.credit_breakdown || {};
 const donation=summary.donation_breakdown || {};
 const breakdowns={
  social_deduction:[['국민연금',insurance.national_pension],['건강보험 (건보정산 포함)',insurance.health_insurance],
   ['장기요양보험 (요양정산 포함)',insurance.long_term_care],['고용보험',insurance.employment_insurance]],
  lease_deduction:[['전세이자',summary.lease_interest],['전세중도상환',summary.lease_prepayment],
   ['합산 원리금',summary.lease_interest+summary.lease_prepayment]],
  card_deduction:[['일반공제',summary.card_general],['추가공제',summary.card_additional]],
  other_deductions:[['주택마련저축 공제',summary.housing_deduction],['카드 등 소득공제',summary.card_deduction],
   ['벤처기업출자 공제',inputs.venture?.value,'','venture']],
  credits:[['근로소득세액공제',credits.earned_income,[
    taxRangeLabel(rules,['earned_credit_cap'],'한도 적용 총급여액'),
    taxRangeLabel(rules,['earned_credit_low','earned_credit_high'],'공제율 적용 산출세액'),
   ].filter(Boolean).join(' / ')],['연금계좌',credits.pension_account,taxRangeLabel(rules,['pension_credit'],'총급여액'),'pension_account'],
   ['교육비',credits.education,'','education'],['기부금 세액공제',credits.donation,religiousDonationBasis,'donation'],
   ['기부금 공제 대상 한도',donation.limit],['올해 적용 가능한 최대 기부금',donation.maximum],
   ['과거 이월분 적용액',donation.carry_applied,'','donation_carry_in'],
   ['올해 납부분 적용액',donation.current_applied],
   ['올해 적용된 기부금 합계',donation.applied,'','donation_applied'],
   ['한도 초과 이월 예상액',donation.limit_excess,donationCarryBasis],
   ['총 미적용 잔액',donation.unapplied,'한도 초과분과 적용 요청액을 낮춰 남겨둔 금액의 합계입니다.'],
   ['보험료',credits.insurance,'','insurance'],['의료비',credits.medical,'','medical'],['월세액',credits.rent,rentEligibilityBasis,'rent']],
 };
 const rows=breakdowns[key];
 if (!rows) {
  const ranges={earned_deduction:['earned_income_deduction','총급여액',summary.gross_pay],
   calculated_tax:['income_tax','과세표준',summary.tax_base]};
  const range=ranges[key];
  if (range) return label+taxBasisMarkup(`${range[1]} ${money(range[2])}`)
   +taxBasisMarkup(taxRangeLabel(rules,[range[0]],range[1]));
  if (key==='personal_deduction') return taxAnnualControl('personal_count',inputs,canEdit,label);
  if (key==='personal_extra') return taxAnnualControl(key,inputs,canEdit,label);
  return label+control(key);
 }
 return `<details><summary>${label}</summary><dl class="tax-amount-details">
  ${rows.map(([name,amount,basis,field])=>`<div><dt>${name}${taxBasisMarkup(basis)}${field==='rent'?rentEligibilitySources:''}${control(field)}</dt><dd>${amount==null?'—':money(amount)}</dd></div>`).join('')}</dl>
  ${key==='credits'?'<p class="caption">합계는 원 미만 절사 전 금액으로 계산합니다.</p>':''}</details>`;
}
function taxReferenceSummary(activity,summary) {
 const totals=new Map();
 for (const row of activity) {
  for (const key of taxActivityFields) {
   if (row[key]!=null) totals.set(key,(totals.get(key) ?? 0)+row[key]);
  }
 }
 const groups=[
  ['카드합계',['shinhan_credit','samsung_credit','shinhan_welfare','hyundai_department'],summary?.card_threshold,'하한'],
  ['체크합계',['shinhan_debit']],
  ['교통합계',['transit']],
  ['임차합계',['lease_interest','lease_prepayment'],summary?.lease_limit,'공제 상한'],
 ];
 const summaryTable=(heading,rows)=>`<div class="table-wrap"><table>
  <thead><tr><th scope="col">${heading}</th><th scope="col">연간 합계</th></tr></thead>
  <tbody>${rows.map(([label,keys,limit,unit])=>`<tr><th scope="row">${label}${limit==null?'':` (${unit} : ${money(limit)})`}</th>
   <td>${keys.some(key=>totals.has(key))?money(keys.reduce((sum,key)=>sum+(totals.get(key) ?? 0),0)):'—'}</td></tr>`).join('')}</tbody>
 </table></div>`;
 return `<details class="tax-month actual-table"><summary>참고 요약 · 연간 합계</summary>
  ${summaryTable('구분',groups)}
  ${summaryTable('참고 항목',taxActivityFields.map(key=>[taxLabels[key],[key]]))}</details>`;
}
function taxSalaryEstimate(year,month,years,overtimeDivisor) {
 const title='월급 실수령액 예상';
 const selectedYear=years.includes(year)?year:years.at(-1);
 const adjustments=['health_adjustment','care_adjustment'];
 const groups=[
  ['급여',['base_salary','overtime_pay','other_pay','tax_free_meals']],
  ['4대보험 예상액',['national_pension','health_insurance','long_term_care','employment_insurance']],
  ['추가 차감',['health_adjustment','care_adjustment','company_loan_deduction']],
 ];
 const insuranceNotes=`<div class="section-note salary-insurance-notes">
  <p>입력한 기준소득월액을 건강보험 보수월액과 고용보험 산정 보수에도 공통으로 적용합니다. 채운 예상액은 실제 고지액에 맞게 수정할 수 있습니다.</p>
  <ul>
   <li>국민연금 = 기준소득월액 × 근로자 부담률. 2024·2025년 4.5%, 2026년 4.75%, 2027년 5%. 해당 월의 기준소득월액 상·하한을 적용합니다.</li>
   <li>건강보험 = 보수월액 × 근로자 부담률. 2024·2025년 3.545%, 2026년 3.595%.</li>
   <li>장기요양 = 본인 부담 건강보험료 × 장기요양 비율. 2024·2025년 12.95%, 2026년 13.14%.</li>
   <li>고용보험 = 고용보험 산정 보수 × 0.9% (실업급여 근로자 부담분). 산재보험은 사업주 부담입니다.</li>
  </ul>
  <p>기준소득월액과 보수월액은 급여 총액과 다를 수 있습니다. 2027년 건강보험·장기요양은 해당 연도의 고지 요율을 확인하고, 건보·요양 정산액은 아래 추가 차감에 입력하세요.</p>
 </div>`;
 const fields=groups.map(([label,keys])=>`<fieldset><legend>${label}</legend><div class="form-grid">
  ${keys.map(key=>key==='overtime_pay'
   ?`<label for="salary-overtime">연근수당 (${100/overtimeDivisor}% · 10원 단위 올림)<input id="salary-overtime"
     type="number" readonly></label>`
   :`<label>${taxLabels[key]} (원)<input type="number" name="${key}" step="1"
     min="${adjustments.includes(key)?-9000000000000:0}" max="9000000000000"
     required></label>`).join('')}</div>
  ${keys.includes('national_pension')?`<div class="form-grid salary-insurance-notes">
   <label>기준소득월액 (원)<input name="pension_base" type="number" min="0" max="9000000000000" step="1"></label>
   <div><button type="button" data-salary-insurance>4대보험 예상액 채우기</button></div>
  </div><p class="section-note" data-pension-rule></p>${insuranceNotes}`:''}</fieldset>`).join('');
 return panel(title,`<form id="tax-salary-estimate" data-overtime-divisor="${overtimeDivisor}">
  <label>계산 연도<select name="year">${years.map(option=>
   `<option value="${esc(option)}" ${option===selectedYear?'selected':''}>${esc(option)}년</option>`).join('')}</select></label>
  <label data-salary-half>반기<select name="half"><option value="1">상반기 (1~6월)</option>
   <option value="2" ${Number(month.slice(5))>=7?'selected':''}>하반기 (7~12월)</option></select></label>
  ${fields}
  <label>공제대상가족 수 (본인 포함)<input type="number" name="family_count" required min="1" max="11"></label>
  <div class="actions">
   <button type="submit" class="primary">예상액 계산</button>
   ${writable?`<button type="submit" data-salary-save>이 반기 저장</button>
    <button type="button" data-salary-edit hidden>저장값 수정</button>
    <button type="button" data-salary-cancel hidden>수정 취소</button>`:''}
  </div>
  <div data-salary-result aria-live="polite"></div>
 </form>`,'',`입력 시작값은 선택 기간의 가장 최근 정기급여입니다. 급여명세가 없으면 직접 입력하세요.
  2024·2025년은 연도별, 2026년부터는 반기별로 월급 예상값을 한 건씩 저장합니다. 저장한 값은 다시 편집할 수 있습니다. 보험료와 기타 차감은 직접 조정할 수 있습니다. 건보·요양 정산의 시작값은 0원입니다. 소득세와 지방소득세는 비과세 식대를 제외한 총급여에 2026년 3월 간이세액표, 원천징수 100%를 적용합니다. 2024·2025·2027년은 해당 연도 표가 등록될 때까지 이 표로 참고 계산합니다. 자녀별 추가 차감은 적용하지 않습니다.`);
}
function salaryOvertime(form) {
 return Math.ceil(form.elements.base_salary.valueAsNumber/(Number(form.dataset.overtimeDivisor)*10))*10;
}
function salaryPeriod(form) {
 const {year,half}=form.elements;
 return `${year.value}-${Number(year.value)<=2025?'all':half.value}`;
}
function salaryInsuranceRules(form) {
 const year=form.elements.year.value;
 const period=salaryPeriod(form);
 const annual=period.endsWith('-all');
 const pensionRules=taxView.pension_periods;
 const savedRule=taxView.salary_snapshots[period]?.pension_rule;
 const pension=pensionRules[annual?`${year}-2`:period];
 const limits=savedRule || pension || pensionRules['2027-1'];
 const health=Number(year)<=2025?3545:3595;
 const care=Number(year)<=2025?1295:1314;
 const reference=[
  annual?'국민연금은 해당 연도 7~12월 상·하한 사용':'',
  !pension && !savedRule?'국민연금은 2027년 상반기 상·하한을 참고 적용':'',
  year==='2027'?'건강보험·장기요양은 2026년 요율을 참고 적용':'',
 ].filter(Boolean).join(' · ');
 return {limits,health,care,reference};
}
function fillSalaryInsurance(form) {
 const input=form.elements.pension_base;
 if (input.value==='' || !input.reportValidity()) {
  input.focus();
  return;
 }
 const {limits:[minimum,maximum,pensionRate],health,care}=salaryInsuranceRules(form);
 const income=input.valueAsNumber;
 const pensionBase=Math.min(maximum,Math.max(minimum,Math.floor(income/1000)*1000));
 const floorToTen=(base,rate,scale)=>Number(BigInt(base)*BigInt(rate)/(BigInt(scale)*10n)*10n);
 const healthAmount=floorToTen(income,health,100000);
 form.elements.national_pension.value=floorToTen(pensionBase,pensionRate,10000);
 form.elements.health_insurance.value=healthAmount;
 form.elements.long_term_care.value=floorToTen(healthAmount,care,10000);
 form.elements.employment_insurance.value=floorToTen(income,90,10000);
 $('[data-salary-result]',form).textContent='';
}
function showSalaryResult(form,estimate,savedAt='') {
 const rows=[['총급여',estimate.gross_pay],['4대보험 합계 (정산 포함)',estimate.insurance_total],
  ['예상 소득세',estimate.income_tax],['예상 지방소득세',estimate.local_income_tax],
  ['총 차감액',estimate.total_deductions],['예상 차감지급총액',estimate.net_pay]];
 $('[data-salary-result]',form).innerHTML=`<p class="caption">${esc(estimate.year)}년 예상 · ${esc(estimate.withholding_reference)} 적용
  ${savedAt?` · 고정 저장 ${esc(savedAt)}`:''}</p><dl class="tax-amount-details">${rows.map(([label,amount])=>
  `<div><dt>${label}</dt><dd>${money(amount)}</dd></div>`).join('')}</dl>`;
}
function showSalaryPeriod(form,editing=false) {
 const period=salaryPeriod(form);
 const {year,half}=form.elements;
 const annual=period.endsWith('-all');
 $('[data-salary-half]',form).hidden=annual;
 const snapshot=taxView.salary_snapshots[period];
 const legacy=annual && !snapshot
  ?['2','1'].map(part=>taxView.salary_snapshots[`${year.value}-${part}`]).filter(Boolean)
   .sort((a,b)=>b.saved_at.localeCompare(a.saved_at))[0]
  :null;
 form.dataset.editing=String(editing);
 const locked=Boolean(snapshot) && !editing;
 form.dataset.locked=String(locked);
 const {limits:[minimum,maximum,rate],reference}=salaryInsuranceRules(form);
 const payroll=taxView.payroll.filter(row=>row.payment_type==='regular' && row.month.startsWith(year.value+'-')
  && (annual || (Number(row.month.slice(5))<=6)===(half.value==='1'))).sort((a,b)=>b.month.localeCompare(a.month))[0];
 for (const input of form.querySelectorAll('input[name]')) {
  const initial=input.name==='family_count'?(year.value===taxView.year?taxView.withholding?.family_count ?? 1:1)
   :input.name==='pension_base'?'' : ['health_adjustment','care_adjustment'].includes(input.name)?0:payroll?.[input.name] ?? 0;
  input.value=(snapshot || legacy)?(snapshot || legacy).inputs[input.name] ?? '':initial;
  input.disabled=locked;
 }
 $('#salary-overtime',form).value=locked?snapshot.estimate.overtime_pay
  :salaryOvertime(form);
 for(const button of form.querySelectorAll('button[type="submit"]')) button.disabled=locked;
 if (writable) {
  $('[data-salary-save]',form).textContent=editing?'수정 저장':annual?'이 연도 저장':'이 반기 저장';
  $('[data-salary-edit]',form).hidden=!locked;
  const cancel=$('[data-salary-cancel]',form);
  cancel.hidden=!editing;
  cancel.disabled=false;
 }
 $('[data-salary-insurance]',form).disabled=locked;
 $('[data-pension-rule]',form).textContent=
  `예상액 계산 기준 · 국민연금 상·하한 ${money(minimum)}~${money(maximum)} · 근로자 부담 ${rate/100}%`
  +(reference?` · ${reference}`:'');
 $('[data-salary-result]',form).textContent='';
 if(snapshot) showSalaryResult(form,snapshot.estimate,snapshot.saved_at);
 else if(legacy) $('[data-salary-result]',form).textContent='최근 저장한 반기 입력값을 불러왔습니다. 확인 후 연도 기록으로 저장하세요.';
}
async function calculateTaxSalary(form,save) {
 const period=salaryPeriod(form);
 const previous=taxView.salary_snapshots[period];
 const editing=form.dataset.editing==='true';
 if (previous && !editing) return;
 if (save && !confirm(editing?'이 기간의 저장 기록을 수정할까요?':'이 기간의 입력과 계산 결과를 저장할까요?')) return;
 const buttons=form.querySelectorAll('button[type="submit"], [data-salary-cancel]');
 for(const button of buttons) button.disabled=true;
 const result=$('[data-salary-result]',form);
 result.textContent='계산 중…';
 try {
  const fields=Object.fromEntries([...new FormData(form)].map(([key,value])=>
   [key,['year','half','pension_base'].includes(key)?value:Number(value)]));
  const {half,pension_base,...amounts}=fields;
  if(save) {
   const snapshot=await api('/tax-settlement/salary-snapshots','POST',
    {...amounts,half:period.endsWith('-all')?'all':half,pension_base:pension_base===''?null:Number(pension_base),
     expected_revision:previous?previous.revision ?? 0:null});
   taxView.salary_snapshots[period]=snapshot;
   if(salaryPeriod(form)===period) showSalaryPeriod(form);
  } else {
   const estimate=await api('/tax-settlement/salary-estimate','POST',amounts);
   if(salaryPeriod(form)===period) showSalaryResult(form,estimate);
  }
 } catch(error) {
  if(salaryPeriod(form)===period) result.textContent=error.message;
 } finally {
  if(salaryPeriod(form)===period) {
   const locked=Boolean(taxView.salary_snapshots[period]) && form.dataset.editing!=='true';
   for(const button of buttons) button.disabled=locked;
  }
 }
}
function monthlyTaxPayments(months,payroll) {
 const grouped=new Map();
 for (const row of payroll) {
  const totals=grouped.get(row.month) ?? {regular:0,extra:0};
  totals[row.payment_type==='extra'?'extra':'regular']+=Number(row.net_pay ?? 0);
  grouped.set(row.month,totals);
 }
 const rows=months.map(month=>{
  const totals=grouped.get(month);
  return `<tr><th scope="row">${esc(month)}</th><td>${totals?money(totals.regular):'—'}</td>
   <td>${totals?money(totals.extra):'—'}</td><td><strong>${totals?money(totals.regular+totals.extra):'—'}</strong></td></tr>`;
 });
 const total=[...grouped.values()].reduce((sum,row)=>sum+row.regular+row.extra,0);
 return panel('월별 지급',`<div class="table-wrap"><table>
  <thead><tr><th scope="col">월</th><th scope="col">정기급여</th><th scope="col">별도지급</th><th scope="col">차감지급액 합계</th></tr></thead>
  <tbody>${rows.join('')}</tbody><tfoot><tr><th scope="row" colspan="3">연간 합계</th><td>${money(total)}</td></tr></tfoot>
 </table></div>`,'','급여명세에 기록된 실제 차감지급액 기준입니다. 연말정산 예상에서 제외한 지급 건도 포함합니다.');
}
function taxPage(data, selectedMonth) {
 const {year,payroll,activity,rules,summary,annual_inputs_available,database_url,method_url,withholding,annual_fields={}}=data;
 const regularMonths=new Set(payroll.filter(row=>row.payment_type==='regular').map(row=>row.month));
 const steps=[
  ['gross_pay','총급여액'],['earned_deduction','근로소득공제'],['earned_income','근로소득액'],['personal_deduction','기본공제'],
  ['personal_extra','추가 인적공제'],['social_deduction','연금보험료·사회보험료 공제'],
  ['lease_deduction','임차원리금상환 공제'],['adjusted_income','차감소득금액'],
  ['housing_deduction','주택마련저축 공제'],['card_deduction','카드 등 소득공제'],
  ['other_deductions','그 밖의 소득공제 합계'],['deduction_excess','소득공제 종합한도초과액'],
  ['tax_base','과세표준'],['calculated_tax','산출세액'],['tax_reduction','세액감면'],['credits','세액공제'],
  ['decided_tax','결정세액'],['local_tax','결정지방세'],['prepaid_tax','기납부세액'],
  ['special_paid','납부특례세액'],['refund','예상 환급액'],
 ];
 const estimate=summary?`<div class="table-wrap"><table class="tax-estimate">
  <thead><tr><th scope="col">항목</th><th scope="col">금액</th></tr></thead>
  <tbody>${steps.map(([key,item])=>`<tr class="${primaryTaxSteps.has(key)?'tax-primary-step':''}">
   <th scope="row">${taxEstimateLabel(key,item,summary,rules,annual_fields,Boolean(writable && database_url))}</th><td>${money(summary[key])}</td></tr>`).join('')}</tbody></table></div>`
  :`<p class="caption">${payroll.length && payroll.every(row=>row.exclude_from_settlement===1)
   ?'연말정산 계산에 포함된 급여 기록이 없습니다.':'이 귀속연도의 급여와 세율 기준이 모두 있어야 계산할 수 있습니다.'}</p>`;
 const months=Array.from({length:12},(_,index)=>year+'-'+String(index+1).padStart(2,'0'));
 const exclusionNote='<p class="section-note">‘연말정산 제외’를 체크하면 해당 급여 기록은 연말정산 예상 계산에서 제외됩니다.</p>';
 const monthly=months.map((month,index)=>{
  const payments=payroll.filter(row=>row.month===month).sort((a,b)=>Number(b.payment_type==='regular')-Number(a.payment_type==='regular'));
  const reference=activity.filter(row=>row.month===month);
  const paymentFields=taxPayrollFields.filter(key=>key!=='other_pay' || payments.some(row=>row.payment_type==='extra'));
  paymentFields.splice(1,0,'exclude_from_settlement');
  if (writable && database_url) paymentFields.splice(2,0,'delete_payment');
  if (withholding) paymentFields.push(...Object.keys(withholdingLabels));
  return `<details class="tax-month actual-table" ${month===selectedMonth?'open':''}><summary>${index+1}월 · ${regularMonths.has(month)?'입력 완료':'정기급여 미입력'}</summary>
   ${writable && database_url?`<button type="button" data-tax-edit="${month}">${index+1}월 수정</button> <button type="button" data-tax-extra="${month}">+ 별도지급</button>`:''}
   ${writable && database_url?payments.filter(row=>row.payment_type==='extra').map(row=>
    `<button type="button" data-tax-extra="${month}" data-tax-extra-row="${row.edit_row}">${esc(row.payment_label)} 수정</button>`).join(' '):''}
   ${payments.length?taxTable(payments,paymentFields,Boolean(writable && database_url)):'<p class="caption">급여 기록이 없습니다.</p>'}
   ${reference.length?`<h3>월별 참고 항목</h3>${taxTable(reference,taxActivityFields)}`:''}</details>`;
 }).join('');
 const estimatePanel=panel(year+'년 연말정산 예상',estimate,method_url && /^https:\/\//i.test(method_url)
  ?`<a href="${esc(method_url)}" target="_blank" rel="noopener noreferrer">국세청 계산 순서</a>`:'',
  `정기급여 ${regularMonths.size}/12개월 입력 · ${annual_inputs_available?'연간 입력 반영':'연간 추가 공제 입력 없음'} · 양수는 환급, 음수는 추가 납부입니다. 지출 공제의 자격은 별도로 확인해야 합니다.`);
 const salary=taxSalaryEstimate(year,selectedMonth,data.salary_estimate_years,data.salary_overtime_divisor);
 const statements=panel('월별 급여명세',taxReferenceSummary(activity,summary)+exclusionNote+monthly,withholding
   ?`<a href="${esc(withholding.source_url)}" target="_blank" rel="noopener noreferrer">간이세액표 근거</a>`:'',withholding
   ?`2026년 3월 기준 간이세액표 · 공제대상가족 ${withholding.family_count}명(본인 포함) · 원천징수 100%. 별도지급은 당월 급여에 합산한 세액의 증가분입니다. 자녀별 추가 차감은 적용하지 않습니다.`:'');
 const standards=panel('공제·세율 기준',taxRuleGroups(rules,summary),database_url
   ?`<a href="${esc(database_url)}" target="_blank" rel="noopener noreferrer">Google Sheets에서 기준 관리</a>`:'','선택한 귀속연도의 Google Sheets 기준으로 계산합니다. 굵은 행은 이번 계산에 적용한 기준입니다. 카드 추가공제는 전통시장·대중교통과 총급여 요건을 충족한 문화체육 사용액을 반영합니다. 자녀에 따른 일반한도 가산은 반영하지 않습니다.');
 return pageTabs('연말정산 세부 메뉴',[
  ['tax-estimate',year+'년 연말정산 예상',estimatePanel],['salary','월급 실수령액 예상',salary],
  ['statements','월별 급여명세',statements],['payments','월별 지급',monthlyTaxPayments(months,payroll)],
  ['standards','공제·세율 기준',standards],
 ]);
}
function openTaxAnnual(field) {
 const input=taxView?.annual_fields?.[field];
 if (!input) return;
 editor={batch:'tax-annual',year:taxView.year,field,version:input.version};
 $('#editor').classList.remove('dividend-batch-dialog');
 $('#editor-title').textContent=input.label+' 수정';
 $('#editor-error').textContent='';
 const unit=field==='personal_count'?'명':'원';
 $('#editor-fields').innerHTML=`<label>${esc(input.basis)} (${unit})
  <input name="annual-value" type="number" step="1" min="${input.minimum}" max="9000000000000" value="${esc(input.value)}" ${field==='donation_applied'?'':'required'}></label>`;
 $('#editor').showModal();
}
async function saveTaxAnnual(form) {
 const {year,field,version}=editor;
 const input=$('[name="annual-value"]',form);
 const value=field==='donation_applied' && input.value===''?null:input.valueAsNumber;
 await api('/tax-settlement/annual/'+year,'PATCH',{field,version,value});
 $('#editor').close();
 message('공제 근거액을 저장했습니다.');
 await render();
 const button=$(`[data-tax-annual="${field}"]`,workspace);
 const section=button?.closest('details');
 if (section) section.open=true;
 button?.focus({preventScroll:true});
}
function openTaxMonth(month,extra=false,extraRow=0) {
 const payments=taxView.payroll.filter(row=>row.month===month);
 const payroll=payments.filter(row=>row.payment_type==='regular');
 const existingExtra=extraRow?payments.find(row=>row.payment_type==='extra' && row.edit_row===extraRow):null;
 if (extraRow && !existingExtra) return;
 const addingExtra=extra && !existingExtra;
 if (!payroll.some(row=>row.payment_type==='regular')) payroll.unshift({payment_label:'정기급여'});
 const activity=taxView.activity.filter(row=>row.month===month);
 if (!activity.length) activity.push({});
 const rows=extra?[{row:existingExtra || {},kind:'payroll',
  fields:taxPayrollInputs.filter(key=>![
   'base_salary','overtime_pay','national_pension','health_insurance','long_term_care',
   'health_adjustment','care_adjustment','tax_free_meals',
  ].includes(key)),
  title:existingExtra?.payment_label || '별도지급'}]:[
  ...payroll.map(row=>({row,kind:'payroll',
   fields:taxPayrollInputs.filter(key=>key!=='other_pay'),title:row.payment_label})),
  ...activity.map(row=>({row,kind:'activity',fields:taxActivityFields,title:'월별 참고 항목'})),
 ];
 editor={batch:'tax-month',month,rows,extra,addingExtra};
 $('#editor').classList.remove('dividend-batch-dialog');
 $('#editor-title').textContent=month+(extra?(addingExtra?' 별도지급 추가':' 별도지급 수정'):' 급여·참고 항목 수정');
 $('#editor-error').textContent='';
 $('#editor-fields').innerHTML=rows.map(({row,kind,fields,title},index)=>`<fieldset class="amount-batch-row tax-edit-row" data-tax-row="${index}">
  <legend>${esc(title)}</legend>
  ${kind==='activity'?'<p class="caption">카드 사용액에는 추가공제 사용분을 포함한 금액을 입력하세요. 아래 카드별 추가공제 입력액은 해당 카드의 일반 사용액에서 자동으로 빠집니다. 같은 금액을 기존 교통비·전통시장·문화체육에도 입력하지 마세요. 월별 현금영수증 총액에 전통시장·문화체육 사용분을 포함해 입력하세요. 아래 기존 전통시장 및 공제 요건을 충족한 문화체육 현금영수증은 일반 사용액에서 빠집니다. 월별 현금영수증 또는 기존 전통시장 금액이 있으면 해당 항목의 연간 입력 대신 월별 합계를 적용합니다.</p>':''}
  ${addingExtra?'<label>별도지급 항목명<input name="payment_label" type="text" maxlength="100" required></label>':''}
  ${taxMonthFields(row,fields,kind)}</fieldset>`).join('');
 $('#editor').showModal();
}
function taxMonthFields(row,fields,kind) {
 const input=(key,label=taxLabels[key])=>`<label>${label}<input name="${key}" type="number" step="1" min="-9000000000000"
  max="9000000000000" value="${esc(row[key] ?? '')}"></label>`;
 if (kind!=='activity') return fields.map(key=>input(key)).join('');
 const specialKeys=taxCardSpecialFields.flatMap(([,keys])=>keys);
 return fields.filter(key=>!specialKeys.includes(key)).map(key=>input(key)).join('')
  +taxCardSpecialFields.map(([label,keys])=>`<fieldset class="amount-batch-row tax-edit-row"><legend>${label}</legend>
   ${keys.map((key,index)=>input(key,['전통시장','대중교통','문화체육'][index])).join('')}</fieldset>`).join('');
}
async function saveTaxMonth(form) {
 const {month,rows,extra,addingExtra}=editor;
 const changes=[];
 for (const group of form.querySelectorAll('[data-tax-row]')) {
  const {row,kind,fields}=rows[Number(group.dataset.taxRow)];
  const values={};
  for (const key of fields) {
   const input=$(`[name="${key}"]`,group);
   const value=input.value===''?null:input.valueAsNumber;
   if (value!==(row[key] ?? null)) values[key]=value;
  }
  if (Object.keys(values).length) {
   const change={kind,row:row.edit_row || 0,version:row.edit_version,values};
   if (addingExtra) change.payment_label=$('[name="payment_label"]',group).value.trim();
   changes.push(change);
  }
 }
 if (!changes.length) {
  $('#editor-error').textContent='변경한 항목이 없습니다.';
  return;
 }
 await api('/tax-settlement/'+month,'PATCH',{changes});
 $('#editor').close();
 message(extra?'별도지급을 저장했습니다.':'급여와 월별 참고 항목을 저장했습니다.');
 await render();
 const section=$(`[data-tax-edit="${month}"]`)?.closest('details');
 if (section) section.open=true;
}
async function removeTaxPayment(index) {
 const row=taxView?.payroll.find(payment=>payment.edit_row===index);
 if (!row || !confirm(`${row.month} ${row.payment_label} 기록을 삭제할까요? 삭제한 기록은 복구할 수 없습니다.`)) return;
 await api('/tax-settlement/'+row.month,'DELETE',{row:index,version:row.edit_version});
 message('급여 기록을 삭제했습니다.');
 await render();
 const section=$(`[data-tax-edit="${row.month}"]`)?.closest('details');
 if (section) section.open=true;
}
function clevBackupStatus(backup, unavailable=false) {
 if (unavailable) return '마지막 백업 기록을 조회할 수 없습니다.';
 if (!backup) return '아직 가져온 백업이 없습니다.';
 const imported=new Date(backup.imported_at || '');
 const importedLabel=Number.isFinite(imported.getTime())
  ?new Intl.DateTimeFormat('ko-KR',{timeZone:'Asia/Seoul',year:'numeric',month:'2-digit',day:'2-digit',
   hour:'2-digit',minute:'2-digit'}).format(imported):'확인 불가';
 return `<strong>마지막 백업 날짜</strong> ${esc(backup.backup_date || '확인 불가')}<br>
  <strong>가져온 시각</strong> ${esc(importedLabel)} (한국 시간)<br>${esc(backup.filename)}`;
}
function deploymentCommitTime(value) {
 const date=new Date(value || '');
 return Number.isFinite(date.getTime())?new Intl.DateTimeFormat('ko-KR',{
  timeZone:'Asia/Seoul',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',
 }).format(date)+' (한국 시간)':'확인 불가';
}
let mapleView=null;
let mapleCharacter='';
let mapleSaving=false;
let maplePlanEditing=false;
const mapleDraft=new Map();
let mapleMonthlyDraft=null;
let mapleSewerDraft=null;
const mapleFlagDraft=new Map();
const mapleHuntDraft=new Map();
function mapleHuntValue(view,id) {
 const raw=mapleHuntDraft.get(id) ?? view.guild_activity.hunting_points?.[id] ?? 0;
 const value=Number(raw);
 return raw!=='' && Number.isSafeInteger(value) && value>=0?value:null;
}
function mapleHuntValid(view) {
 return [...mapleHuntDraft.keys()].every(id=>mapleHuntValue(view,id)!==null);
}
function mapleMissionTotals(view) {
 const points=new Map(view.bosses.flatMap(boss=>boss.variants.map(variant=>[variant.id,variant.boss_points])));
 const byCharacter=new Map(view.characters.map(row=>{
  const hunting=mapleHuntValue(view,row.id) ?? 0;
  const forIds=ids=>Math.min(10,Math.floor(ids.reduce((sum,id)=>sum+points.get(id),0)/80)+hunting);
  return [row.id,{cleared:forIds(row.cleared),plan:forIds(row.plan)}];
 }));
 const total=field=>[...byCharacter.values()].reduce((sum,row)=>sum+row[field],0);
 return {byCharacter,total};
}
function maplePendingCount() {
 return mapleDraft.size+mapleFlagDraft.size+mapleHuntDraft.size+Number(mapleMonthlyDraft!==null)+Number(mapleSewerDraft!==null);
}
function mapleSewerValue(view) {
 const points=mapleSewerDraft===null?view.guild_activity.sewer_points:Number(mapleSewerDraft);
 return mapleSewerDraft!=='' && Number.isSafeInteger(points) && points>=0?points:null;
}
function discardMapleDraft() {
 mapleDraft.clear();
 mapleFlagDraft.clear();
 mapleHuntDraft.clear();
 mapleMonthlyDraft=null;
 mapleSewerDraft=null;
}
function mapleMonthlyValue(view) {
 const value=mapleMonthlyDraft===null?view.monthly_count:Number(mapleMonthlyDraft);
 return mapleMonthlyDraft!=='' && Number.isInteger(value) && value>=0 && value<=view.weekly_limit?value:null;
}
function mapleTotalLabel(view) {
 const monthly=mapleMonthlyValue(view);
 const weekly=Object.values(view.server_counts).reduce((sum,count)=>sum+count,0);
 return monthly===null?`주간 + 월간 —/${view.weekly_limit}마리`
  :`주간 + 월간 ${weekly+monthly}/${view.weekly_limit}마리${weekly+monthly>view.weekly_limit?' · 한도 초과':''}`;
}
function mapleDraftView(view) {
 const characters=view.characters.map(row=>({...row,cleared:new Set(row.cleared)}));
 for (const change of mapleDraft.values()) {
  const cleared=characters.find(row=>row.id===change.character).cleared;
  if (change.cleared) cleared.add(change.id);
  else cleared.delete(change.id);
 }
 const server_counts={};
 for (const row of characters) {
  for (const id of row.cleared) server_counts[id]=(server_counts[id] ?? 0)+1;
 }
 return {...view,characters:characters.map(row=>({...row,cleared:[...row.cleared]})),server_counts};
}
function refreshMapleBossPanel(selector) {
 workspace.innerHTML=mapleBossPanel(mapleView);
 if (selector) $(selector,workspace)?.focus({preventScroll:true});
}
function mapleBossPanel(view) {
 view=mapleDraftView(view);
 const character=view.characters.find(row=>row.id===mapleCharacter) || view.characters[0];
 const completed=new Set(character.cleared);
 const planned=new Set(character.plan);
 const characterGroups=[
  ['captain','lete'],
  ['lara','fire-poison'],
  ['marksman','blaster','flame-wizard'],
 ];
 const controls=[...characterGroups.map(ids=>ids.map(id=>view.characters.find(row=>row.id===id)).filter(Boolean)),
  view.characters.filter(row=>!characterGroups.some(ids=>ids.includes(row.id)))].filter(rows=>rows.length)
  .map(rows=>`<div class="maple-character-group">${rows.map(row=>`<button type="button" data-maple-character="${esc(row.id)}"
   aria-pressed="${row.id===character.id}">${esc(row.name)} <small>${row.cleared.filter(id=>row.plan.includes(id)).length}/${row.plan.length}</small></button>`).join('')}</div>`).join('');
 const variants=new Map(view.bosses.flatMap(boss=>boss.variants.map(variant=>[variant.id,{...variant,name:boss.name}])));
 const bossPoints=ids=>[...ids].reduce((total,id)=>total+variants.get(id).boss_points,0);
 const pointsLabel=`보스 포인트 ${bossPoints(completed)} (${bossPoints(planned)})`;
 const mission=mapleMissionTotals(view);
 const characterMission=mission.byCharacter.get(character.id);
 const totalBossPoints=field=>bossPoints(view.characters.flatMap(row=>row[field]));

 const flags=new Set(view.guild_activity.flagged);
 for (const [id,participated] of mapleFlagDraft) {
  if (participated) flags.add(id);
  else flags.delete(id);
 }
 const missionSkill=Math.floor(mission.total('cleared')/20);
 const skillBase=flags.size+missionSkill;
 const sewer=mapleSewerValue(view);
 const crystal=view.crystal_prices;
 const prices=crystal?.prices || {};
 const meso=value=>`${(value/100_000_000).toFixed(2)}억`;
 const crystalTotal=ids=>[...ids].every(id=>prices[id]!=null)
  ?meso([...ids].reduce((total,id)=>total+prices[id],0)):'일부 가격 미등록';
 const completedBosses=new Set(character.cleared.map(id=>variants.get(id).name));
 const bossCard=id=>{
  const {name,difficulty,boss_points}=variants.get(id);
  const checked=completed.has(id);
  const count=view.server_counts[id] ?? 0;
  const full=count>=view.server_limit;
  const blocked=!checked && (completedBosses.has(name) || completed.size>=view.character_limit || full);
  const label=[difficulty,name].filter(Boolean).join(' ');
  return `<li><label class="maple-difficulty">
    <input type="checkbox" data-maple-boss="${esc(id)}" aria-label="${esc(character.name+' '+label+' 보상 완료')}"
     ${checked?'checked':''} ${!writable || blocked?'disabled':''}>
    <strong>${esc(label)}</strong></label>
    <small><span>${boss_points}점</span>${prices[id]!=null?`<span>${meso(prices[id])}</span>`:''}
     <span>서버 ${count}/${view.server_limit}${full?' · 한도 도달':''}</span></small></li>`;
 };
 const orderedIds=[...variants.keys()];
 const bossGrid=ids=>`<ul class="maple-checklist">${ids.map(bossCard).join('')}</ul>`;
 const plannedCards=orderedIds.filter(id=>planned.has(id));
 const additionalCards=orderedIds.filter(id=>completed.has(id) && !planned.has(id));
 const editForm=`<form id="maple-plan-form">
  <p class="section-note"><output id="maple-plan-count">${planned.size}</output>/${view.character_limit}마리 선택</p>
  <div class="maple-plan-fields">${view.bosses.map(boss=>`<label>${esc(boss.name)}<select name="boss">
   <option value="">미선택</option>
   ${boss.variants.map(variant=>`<option value="${esc(variant.id)}" ${planned.has(variant.id)?'selected':''}>
    ${esc(variant.difficulty)} · ${variant.boss_points}점</option>`).join('')}</select></label>`).join('')}</div>
  <div class="dialog-actions"><button type="button" data-maple-plan="cancel">취소</button>
   <button type="submit" class="primary">목록 저장</button></div></form>`;
 const saveControls=!maplePlanEditing?`<div class="maple-save-controls">
  <strong id="maple-weekly-total">${mapleTotalLabel(view)}</strong>
  ${writable?`<label>이번 주 월간 보스 수<input id="maple-monthly-count" type="number" min="0" max="${view.weekly_limit}"
   step="1" value="${esc(mapleMonthlyDraft ?? view.monthly_count)}"></label>
   <button type="button" class="primary" data-maple-save ${!maplePendingCount() || mapleMonthlyValue(view)===null || sewer===null || !mapleHuntValid(view)?'disabled':''}>저장</button>
   <button type="button" data-maple-discard ${maplePendingCount()?'':'hidden'}>변경 취소</button>
   <span id="maple-pending-count" class="caption" role="status">${maplePendingCount()?`저장 전 변경 ${maplePendingCount()}건`:''}</span>`:''}</div>`:'';
 const content=`<div class="maple-characters" role="group" aria-label="캐릭터 선택">${controls}</div>
  ${saveControls}
  <p class="maple-boss-points"><strong>1인 길드 합계</strong> ·
   보스 포인트 ${totalBossPoints('cleared')} (${totalBossPoints('plan')}) ·
   <strong>주간미션 포인트 <span id="maple-guild-mission">${mission.total('cleared')} (${mission.total('plan')})</span></strong>
   <span class="caption">완료 (총 예상) · 보스 포인트 80점당 1점 + 사냥 포인트, 캐릭터별 최대 10점</span></p>
  <div class="maple-save-controls" aria-label="주간 길드 스킬 포인트">
   <strong>주간 길드 스킬 포인트 <output id="maple-skill-total" data-base="${skillBase}" data-flags="${flags.size}">${sewer===null?'—':skillBase+sewer}</output>점</strong>
   <span>플래그 레이스 ${flags.size}점 (${flags.size}/${view.flag_limit}명)</span>
   <span>길드 주간미션 <span id="maple-mission-skill">${missionSkill}</span>점</span>
   ${writable && !maplePlanEditing?`<label>지하 수로 스킬 포인트<input id="maple-sewer-points" type="number" min="0" step="1"
    value="${esc(mapleSewerDraft ?? view.guild_activity.sewer_points)}"></label>`:`<span>지하 수로 ${sewer ?? '—'}점</span>`}
  </div>
  <div class="maple-plan-heading"><h3>${esc(character.name)} · ${character.plan.filter(id=>completed.has(id)).length}/${planned.size} 완료</h3>
   ${writable && !maplePlanEditing?'<button type="button" data-maple-plan="edit">주간 목록 수정</button>':''}</div>
  ${!maplePlanEditing?`<label class="maple-difficulty"><input type="checkbox" data-maple-flag
    ${flags.has(character.id)?'checked':''} ${!writable || (!flags.has(character.id) && flags.size>=view.flag_limit)?'disabled':''}>
    플래그 레이스 참여</label>`:''}
  ${writable && !maplePlanEditing?`<label class="maple-hunting">사냥 주간포인트<input id="maple-hunting-points" type="number" min="0" step="1"
   data-character="${esc(character.id)}" value="${esc(mapleHuntDraft.get(character.id) ?? mapleHuntValue(view,character.id))}"></label>`:''}
  <p class="maple-boss-points"><strong>${pointsLabel}</strong> · <strong>길드 주간 포인트 <span id="maple-character-mission">${characterMission.cleared} (${characterMission.plan})</span></strong>
   <span class="caption">완료 (총 예상)</span></p>
  ${crystal?`<p class="maple-boss-points"><strong>결정석 ${crystalTotal(completed)} (${crystalTotal(planned)})</strong>
   <span class="caption">획득 (총 예상) · 1인 클리어 · <a href="${esc(crystal.source_url)}" target="_blank" rel="noopener noreferrer">${esc(crystal.as_of)} 기준</a></span></p>`:''}
  ${maplePlanEditing?editForm:`${plannedCards.length?bossGrid(plannedCards):'<p class="section-note">저장한 주간 보스가 없습니다.</p>'}
   ${additionalCards.length?`<details class="maple-extra-clears"><summary>목록 외 이번 주 완료 · ${additionalCards.length}마리</summary>
    ${bossGrid(additionalCards)}</details>`:''}`}`;
 return panel('이번 주 보스 체크',content,
  `<a href="${esc(view.guild_points_source)}" target="_blank" rel="noopener noreferrer">길드 주간미션 기준</a>`,
  `${view.week} 시작 · 매주 목요일 0시(한국 시간) · 캐릭터당 ${view.character_limit}마리 · 동일 보스·난이도 서버 보상 ${view.server_limit}회`,
  crystal?`획득 메소 ${crystalTotal(view.characters.flatMap(row=>row.cleared))}
   (${crystalTotal(view.characters.flatMap(row=>row.plan))})`:'');
}
async function render(focusFilter=null) {
 const sequence=++loadSequence;
 $('#loading').hidden=false;
 workspace.setAttribute('aria-busy','true');
 closingPreview=null;
 try {
  const month=monthInput.value;
  if (!month) throw new Error('조회 월을 선택하세요.');
  const year=month.slice(0,4);
  let html='';
  if (page==='dashboard') {
   const d=await api('/dashboard?month='+month), k=d.assets.by_currency.KRW;
   html=`<div class="cards">${card('순자산',money(k.net_worth),'자산 − 부채 · 월말 기준',true)}${card('총자산',money(k.assets_total),'보유종목 평가액 포함')}${card('총부채',money(k.liabilities_total),'최근 대출 잔액 기준')}${card('예산 잔액',money(d.budget.budget_balance),'투자 배분 · 원금 상환 반영')}</div><div class="columns">${panel('순자산의 흐름',chart(d.history),'','마감된 월의 확정 내역')}${panel('이번 달 예산',budgetBars(d.budget),'<a href="/budgets">예산 관리 ↗</a>')}</div>`;
   const foreign=Object.entries(d.assets.by_currency).filter(([c])=>c!=='KRW');
   if(foreign.length) html+=panel('외화 자산',table(foreign.map(([currency,v])=>({currency,...v})),['currency','assets_total','net_worth']),'','KRW 총액에 합산하지 않습니다.');
   html+=panel('투자 현황',table(d.portfolio,['name','currency','market_value','total_profit']),'<a href="/investments">투자 관리 ↗</a>');
  } else if(page==='budgets') {
   const [rows, recurring, summary]=await Promise.all([
    getCollection('budgets','?month='+month),getCollection('recurring-items'),api('/budget-summary?month='+month),
   ]);
   if (sequence!==loadSequence) return;
   budgetView={rows,recurring,summary};
  } else if(page==='actuals') {
   const [result,budget]=await Promise.all([
    actualsEnabled?api('/actual-transactions?month='+month).then(actuals=>({actuals}),err=>({error:err.message})):{},
    api('/budgets?month='+month).then(budgetRows=>({budgetRows}),()=>({budgetError:true})),
   ]);
   if (sequence!==loadSequence) return;
   actualView={...result,...budget};
  } else if(page==='assets') {
   const [accounts, items, loans, snaps, loanSnaps, summary]=await Promise.all([getCollection('accounts'),getCollection('asset-items'),getCollection('liabilities'),getCollection('asset-snapshots'),getCollection('liability-snapshots'),api('/assets?date='+month+'-'+new Date(Number(year),Number(month.slice(5)),0).getDate())]);
   const k=summary.by_currency.KRW;
   html=`<div class="cards asset-cards">${card('일반 자산 + 투자',money(k.assets_total),'선택 월말 기준 · KRW',true)}${card('등록 자산',items.filter(item=>!item.repayment).length+'개','투자 계좌는 보유종목으로 관리')}</div>`;
   const repaymentIds=new Set(items.filter(item=>item.repayment).map(item=>item.asset_id));
   const assetEdit=items.length?`<label>자산 항목 수정 <select id="asset-to-edit">${selectOptions(items.map(item=>[item.asset_id,item.name]),items.length===1?items[0].asset_id:'','수정할 자산 선택')}</select></label>
    <button data-action="edit-asset-item" ${writable?'':'disabled'}>수정</button><button type="button" data-action="delete-asset-item" ${writable?'':'disabled'}>자산 항목 삭제</button>`:'';
   const balanceRows=(summary.balance_groups || []).map(row=>({...row,deposit_actions:
    row.kind==='예적금 잔액'?(summary.deposit_assets || []).filter(item=>item.active && item.group_name===row.name
     && (!row.currency || item.currency===row.currency)):[]}));
   const balances=table(balanceRows,['kind','name','currency','amount','deposit_actions']);
   const history=`<details class="asset-records"><summary>개별 자산 기록</summary>${table(snaps.filter(row=>!repaymentIds.has(row.asset_id)),['date','asset_id','amount','note'],'asset-snapshots')}</details>`;
   const addDeposit=`<button type="button" data-action="add-deposit" ${writable?'':'disabled'}>+ 예적금 추가</button>`;
   const addAccount=accounts.some(account=>!investmentAccount(account) && [true,'TRUE','true',1].includes(account.active))
    ?'':button('accounts');
   html+=panel('자산 잔액 기록',balances+history,addAccount+addDeposit+button('asset-items')+button('asset-snapshots')+assetEdit,
    '선택 월말 기준. 투자 원금은 최신 보유종목의 취득 원가 합계입니다.');
   const lease=table([summary.lease_budget],['lease_loan','lease_repayment','lease_total']);
   const loanRecords=loanSnaps.length?`<details><summary>개별 대출 잔액 기록</summary>${table(loanSnaps,['date','loan_id','balance'],'liability-snapshots')}</details>`:'';
   const loanRows=loans.map(loan=>({...loan,
    repayment_asset_id:items.find(item=>item.loan_id===loan.loan_id)?.asset_id,
    repayment_amount:summary.loan_repayments[loan.loan_id] ?? null,
    remaining_balance:summary.details.find(row=>row.item_type==='liability' && row.item_id===loan.loan_id)?.amount ?? null,
   }));
   const payments=snaps.filter(row=>repaymentIds.has(row.asset_id));
   const repaymentHistory=payments.length?`<details><summary>개별 상환금 기록</summary>${table(payments,['date','asset_id','amount','note'],'asset-snapshots')}</details>`:'';
   const loanPanel=panel('대출',table(loanRows,['name','original_principal','annual_rate','maturity_date','repayment_amount','remaining_balance','repayment_action'],'liabilities')
    +loanRecords+repaymentHistory+`<h3 class="lease-budget-heading">월별 예산의 전세 계산 잔액</h3>${lease}`,button('liabilities'),
    '상환금은 기준일까지 갚은 원금의 누계로 입력하세요. 상환금을 기록하면 대출 잔액은 최초 원금에서 누적 상환금을 뺀 값입니다. 연이율은 % 단위입니다.');
   html+=`<details class="loan-disclosure" ${$('.loan-disclosure[open]',workspace)?'open':''}><summary>대출 보기</summary>${loanPanel}</details>`;
  } else if(page==='investments') {
   const [accounts, holdings, gains]=await Promise.all([getCollection('accounts'),getCollection('holdings'),getCollection('realized-gains')]);
   if (sequence!==loadSequence) return;
   const holdingFilters=investmentFilters(accounts,holdings);
   const visible=holdings.filter(row=>(!filters.account || row.account_id===filters.account)
    && (!filters.category || row.portfolio_group===filters.category)
    && (!filters.holdingName || row.name===filters.holdingName));
   const summary=await api('/portfolio-summary?'+investmentQuery());
   if (sequence!==loadSequence) return;
   holdingVisible=visible;
   html+=panel('계좌별 수익',table(summary,['name','currency','cost_basis','market_value','unrealized_profit','dividend_total','realized_profit','total_profit','simple_return_pct']),'','계좌·종목별 최신 평가액. 순배당과 실현 손익은 누적 값이며 단순 수익률은 시간가중 수익률이 아닙니다.');
   html+=panel('보유종목 스냅샷',holdingFilters+`<div id="holding-results">${holdingTable(holdingVisible)}</div>`,button('holdings')+
    `<button type="button" data-action="edit-holdings" ${writable && visible.length?'':'disabled'}>수정</button>`,'청산 시 보유 원가와 평가액을 0으로 기록하세요. 계좌 현금은 CASH 종목으로 관리합니다.');
   html+=panel('실현 손익',table(filteredInvestments(gains),['trade_date','account_id','symbol','investment_category','profit','currency'],'realized-gains'),button('realized-gains'));
  } else if(page==='dividends') {
   const [,rows,years,summary,holdings]=await Promise.all([
    getCollection('accounts'),getCollection('dividends','?year='+year),api('/dividend-years'),api('/dividend-summary?year='+year),getCollection('holdings'),
   ]);
   if (sequence!==loadSequence) return;
   const availableYears=[...new Set([currentYear,year,...years])].sort().reverse();
   dividendYear.replaceChildren(...availableYears.map(value=>new Option(value+'년',value,false,value===year)));
   const scoped=rows.filter(row=>!hiddenDividendAccount(accountById(row.account_id))
    && (!filters.dividendGroup || row.dividend_group===filters.dividendGroup))
    .map(row=>linkDividendHolding(row,holdings));
   const names=new Map(scoped.filter(row=>row.dividend_symbol).map(row=>[row.dividend_symbol,row.dividend_name]));
   const symbols=[...names.keys()].sort((a,b)=>names.get(a).localeCompare(names.get(b),'ko'));
   if (!symbols.includes(filters.dividendSymbol)) filters.dividendSymbol='';
   const detailFilters=`<div class="record-filters">
    ${filterSelect('dividendGroup','배당 구분',dividendGroups.map(value=>[value,value]),'전체 구분')}
    ${filterSelect('dividendSymbol','종목',symbols.map(value=>[value,names.get(value)]),'전체 종목')}</div>`;
   dividendVisible=scoped.filter(row=>!filters.dividendSymbol || row.dividend_symbol===filters.dividendSymbol);
   const recentMonths=[...summary].sort((a,b)=>b.month.localeCompare(a.month));
   html=panel('월별 배당',table(recentMonths,['month','currency','gross_amount','toss_gross_amount','isa_gross_amount','tax_amount','net_amount']),'',
    '토스증권·ISA 열은 실제 연결된 계좌 기준으로 집계합니다.');
   html+=panel('배당 내역',detailFilters+dividendAccountSections(dividendVisible),button('dividends'));
  } else if(page==='history') {
   const [rows, details]=await Promise.all([api('/closings'),api('/closings/'+month)]);
   const saved=details.items.filter(row=>row.status==='closed').sort((a,b)=>Number(b.revision)-Number(a.revision))[0];
   html=actualsEnabled || Object.keys(details.snapshots).length?actualClosingHistory(month,details):panel('월마감',`<p class="section-note">${esc(month)}월의 잔액과 예산을 검토하고 확정합니다. 마감 시점의 값을 저장하며 이후 입력은 계속 수정할 수 있습니다.</p>${saved?table([saved],['month','assets_total','closing_loans','closed_at']):''}<div id="close-preview"></div>`,`<button data-action="preview" ${writable?'':'disabled'}>마감 미리보기</button>`);
   const latest=new Map();
   for (const row of rows) {
    if (row.status!=='closed') continue;
    if (!latest.has(row.month) || Number(row.revision)>Number(latest.get(row.month).revision)) latest.set(row.month,row);
   }
   const monthly=[...latest.values()].sort((a,b)=>b.month.localeCompare(a.month));
   html+=panel('월별 자산·대출',table(monthly,['month','assets_total','closing_loans']),'',
    'KRW 기준. 전세 예산을 반영해 마감한 달은 전세상환금을 대출 잔액에 반영합니다.')
    +panel('계좌별 월마감 비교',closingAccountTables(monthly),'','각 월의 최신 마감 기준입니다. 대출은 등록된 대출 항목별로 표시합니다.')
    +panel('리비전 이력',table(rows,['month','revision','status','assets_total','closing_loans','budget_balance','closed_at']));
  } else if(page==='tax') {
   const data=await api('/tax-settlement?year='+encodeURIComponent(year));
   if (sequence!==loadSequence) return;
   taxView=data;
   html=taxPage(data,month);
  } else if(page==='maple-bosses') {
   const data=await api('/maple-bosses');
   if (sequence!==loadSequence) return;
   if (mapleView && mapleView.week!==data.week && maplePendingCount()) {
    discardMapleDraft();
    message('주차가 바뀌어 이전 주의 미저장 체크를 초기화했습니다.');
   }
   mapleView=data;
   html=mapleBossPanel(data);
  } else if(page==='settings') {
   const s=await api('/settings?include_backup=1&include_deployment=1');
   settings=s;
   html=panel('데이터와 표시 설정',table(s.items,['key','value','description']),`<button data-action="display-name" ${writable?'':'disabled'}>표시 이름</button><a href="/api/v1/backup">JSON 백업 내려받기 ↗</a>`);
   html+=panel('ClevMoney 백업',
    `<p class="section-note">${actualsEnabled?'Drive에서 가장 최근에 수정된 백업의 실제 수입·지출을 가져옵니다.':'서버에 Drive 폴더를 설정하면 사용할 수 있습니다.'}</p>
    ${actualsEnabled?`<p id="clev-backup-status" class="section-note" aria-live="polite">${clevBackupStatus(s.clev_backup,s.clev_backup_unavailable)}</p>`:''}`,
    `<button data-action="import-backup" ${actualsEnabled && writable?'':'disabled'}>최신 백업 가져오기</button>`);
   const latest=s.latest_deployment || {};
   const commitRows=[
    {label:'현재 실행 중인 커밋',commit:s.running_commit,committedAt:s.running_committed_at},
    {label:latest.branch?`원격 최신 커밋 (${latest.branch})`:'원격 최신 커밋',commit:latest.commit,committedAt:latest.committed_at},
   ];
   const deployHint=s.update_branch?`${s.update_branch} 브랜치의 최신 코드로 업데이트합니다.`
    :`서버 .env에서 ${s.update_missing?.join(', ') || '업데이트 설정'}을 확인하세요.`;
   html+=panel('서버 업데이트',
    `<div class="table-wrap"><table>
     <thead><tr><th scope="col">구분</th><th scope="col">커밋</th><th scope="col">커밋 일시</th></tr></thead>
     <tbody>${commitRows.map(({label,commit,committedAt},index)=>`<tr><th scope="row">${esc(label)}</th>
      <td ${index===0?'id="running-commit"':''}>${esc(commit?.slice(0,7) || '확인 불가')}</td>
      <td ${index===0?'id="running-committed-at"':''}>${esc(deploymentCommitTime(committedAt))}</td></tr>`).join('')}</tbody>
    </table></div><p class="section-note">${esc(deployHint)}</p>`,
    `<button data-action="deploy-update" ${s.update_branch?'':'disabled'}>업데이트 및 Reload</button>`);
   html+=panel('분류 기준과 보안','<p class="section-note">예산 흐름: 수입 / 소비 / 투자 배분 / 계좌 이체 / 원금 상환<br>자산 분류: 현금 / 예금 / 부동산 / 기타<br>기준 통화: KRW · 표시 시간대: Asia/Seoul<br>비밀번호 변경: 서버에서 password-hash 명령으로 새 해시를 생성하고 환경 설정을 변경하세요.<br>재무 자료는 외부로 전송되는 차트 라이브러리 없이 이 화면에서 표시합니다.</p>');
  }
  const preferences=page==='settings'?settings:await api('/settings');
  const displayName=preferences.items.find(r=>r.key==='display_name')?.value || '나의 재무';
  if(sequence===loadSequence) {
   if (page==='budgets') renderBudgetPage();
   else workspace.innerHTML=page==='actuals'?actualPage(actualView):html;
   if (page==='tax') showSalaryPeriod($('#tax-salary-estimate',workspace));
   if(focusFilter) {
   const target=$(`[data-holding-filter="${focusFilter}"][aria-pressed="true"]`,workspace)
    || $(`[data-filter="${focusFilter}"]`,workspace);
   target?.focus({preventScroll:true});
  }$('.brand > span:last-child').firstChild.nodeValue=displayName;}
 } catch(e) {if(sequence===loadSequence)message(e.message,true);} finally {if(sequence===loadSequence){$('#loading').hidden=true;workspace.removeAttribute('aria-busy');}}
}
const holdingProfit = row => Number(row.market_value)-Number(row.cost_basis);
function holdingAmountFields(row) {
 return `<label>취득 원가<input name="cost_basis" type="number" min="0" max="9000000000000"
  step="1" placeholder="${esc(row.cost_basis)}"></label>
 <label>손익<input name="unrealized_profit" type="number" min="-9000000000000" max="9000000000000"
  step="1" placeholder="${holdingProfit(row)}"></label>
 <p class="holding-batch-value">평가액 <output>${esc(money(row.market_value,row.currency))}</output></p>`;
}
function openAmountBatch(resource,rows,title) {
 const dividends=resource==='dividends';
 const amounts=dividends?['gross_amount','tax_amount']:['cost_basis','market_value'];
 editor={batch:'amounts',resource,rows,amounts};
 $('#editor').classList.remove('dividend-batch-dialog');
 $('#editor').classList.add('amount-batch-dialog');
 $('#editor-title').textContent=title;
 $('#editor-error').textContent='';
 $('#editor-fields').innerHTML=`<div class="amount-batch-fields">
  <p class="caption">현재 필터에 해당하는 ${rows.length}건입니다. ${dividends?'순배당은 총배당에서 세금을 빼서 계산합니다.':'파란색 숫자는 기존값입니다. 빈칸으로 두면 이 값을 사용합니다. 평가액은 취득 원가와 손익의 합계입니다. Tab은 취득 원가를 모두 지난 뒤 손익으로 이동합니다.'}</p>
  ${rows.map((row,index)=>`<fieldset class="amount-batch-row" data-amount-index="${index}">
   <legend>${esc(dividends?(row.dividend_name || row.symbol || row.dividend_group || '배당'):`${row.name} (${row.symbol})`)}</legend>
   <p class="caption">${dividends?'':esc(row.date)+' · '}${esc(accountById(row.account_id)?.name || row.account_id)} · ${esc(row.currency)}</p>
   ${dividends?`<label class="amount-batch-date">지급일<input name="payment_date" type="date"
    value="${esc(row.payment_date)}" required></label>
   ${amounts.map(key=>`<label>${labels[key]}<input name="${key}" type="number" min="0" max="9000000000000"
    step="1" value="${esc(row[key])}" required></label>`).join('')}`:holdingAmountFields(row)}
  </fieldset>`).join('')}
 </div>`;
 $('#editor').showModal();
}
function holdingAmountValues(fields) {
 const valueFor=key=>{
  const input=$(`[name="${key}"]`,fields);
  return input.value==='' && !input.validity.badInput?Number(input.placeholder):input.valueAsNumber;
 };
 const cost_basis=valueFor('cost_basis');
 return {cost_basis,market_value:cost_basis+valueFor('unrealized_profit')};
}
$('#editor-fields').addEventListener('input',e=>{
 if (editor?.resource!=='holdings') return;
 const fields=e.target.closest('[data-amount-index], [data-holding-amounts]')
  || (e.target.name==='currency' && $('[data-holding-amounts]',e.currentTarget));
 if (!fields) return;
 const {market_value:value}=holdingAmountValues(fields);
 const profit=$('[name="unrealized_profit"]',fields);
 profit.setCustomValidity(Number.isFinite(value) && (value<0 || value>9_000_000_000_000)
  ?'계산된 평가액은 0 이상 9조 이하여야 합니다.':'');
 const currency=editor.batch==='amounts'?editor.rows[Number(fields.dataset.amountIndex)].currency
  :$('[name="currency"]',e.currentTarget).value;
 $('output',fields).value=Number.isFinite(value)?money(value,currency):'—';
});
$('#editor-fields').addEventListener('keydown',e=>{
 if (e.key!=='Tab' || editor?.resource!=='holdings' || editor.batch!=='amounts') return;
 const inputs=['cost_basis','unrealized_profit'].flatMap(name=>[...e.currentTarget.querySelectorAll(`[name="${name}"]`)]);
 const index=inputs.indexOf(e.target);
 const next=inputs[index+(e.shiftKey?-1:1)];
 if (index===-1 || !next) return;
 e.preventDefault();
 next.focus();
});
async function saveAmountBatch(form) {
 const {resource,rows,amounts}=editor;
 const idKey=idKeys[resource];
 const items=[];
 for (const fields of form.querySelectorAll('[data-amount-index]')) {
  const row=rows[Number(fields.dataset.amountIndex)];
  const values=resource==='holdings'
   ?holdingAmountValues(fields)
   :Object.fromEntries(amounts.map(key=>[key,$(`[name="${key}"]`,fields).valueAsNumber]));
  const date=$('[name="payment_date"]',fields);
  if (date && date.value!==row.payment_date) values.payment_date=date.value;
  if ('payment_date' in values || amounts.some(key=>values[key]!==Number(row[key]))) {
   items.push({[idKey]:row[idKey],expected_version:Number(row.version),...values});
  }
 }
 if (!items.length) {
  $('#editor-error').textContent='변경한 항목이 없습니다.';
  return;
 }
 const result=await api('/'+resource+'/batch','PATCH',{items});
 $('#editor').close();
 message(`${titles[resource]} ${result.updated}건을 수정했습니다.`);
 await render();
}
$('#editor').addEventListener('close',()=>$('#editor').classList.remove('amount-batch-dialog'));
const dividendHoldingKey = value => String(value || '').replace(/\s+/g,'').toUpperCase();
function linkDividendHolding(row,holdings) {
 const key=dividendHoldingKey(row.symbol);
 const candidates=key?holdings.filter(holding=>dividendHoldingKey(holding.symbol)===key
  || dividendHoldingKey(holding.name)===key):[];
 const local=candidates.filter(holding=>holding.account_id===row.account_id);
 const matching=local.length?local:candidates;
 const holding=matching.sort((a,b)=>Number(dividendHoldingKey(b.symbol)===key)-Number(dividendHoldingKey(a.symbol)===key)
  || Number(isaAccount(accountById(b.account_id)))-Number(isaAccount(accountById(a.account_id)))
  || b.date.localeCompare(a.date))[0];
 return {...row,dividend_name:holding?.name || row.symbol,dividend_symbol:holding?.symbol || row.symbol};
}
function dividendBatchAccounts(symbol) {
 return editor.accounts.filter(account=>!symbol || editor.holdings.some(
  holding=>holding.symbol===symbol && holding.account_id===account.account_id));
}
function syncDividendBatchAccount(row) {
 const symbol=$('[name="symbol"]',row).value;
 const account=$('[name="account_id"]',row);
 const choices=dividendBatchAccounts(symbol);
 const isa=choices.find(isaAccount);
 const preferred=symbol && isa && choices.some(candidate=>!isaAccount(candidate) && tossAccount(candidate))?isa
  :choices.find(candidate=>candidate.account_id===account.value) || (symbol && choices.length===1?choices[0]:null);
 account.innerHTML=selectOptions(choices.map(candidate=>[candidate.account_id,candidate.name]),
  preferred?.account_id || '','선택하세요');
}
function addDividendBatchRow() {
 const container=$('#dividend-batch-rows');
 const accounts=editor.accounts.map(account=>[account.account_id,account.name]);
 container.insertAdjacentHTML('beforeend',`<fieldset class="dividend-batch-row" data-dividend-batch-row>
  <label>종목명<select name="symbol">${selectOptions(editor.symbols,'','미지정')}</select></label>
  <label>계좌<select name="account_id" required>${selectOptions(accounts,'','선택하세요')}</select></label>
  <label>배당 구분<select name="dividend_group">${selectOptions(dividendGroups.map(group=>[group,group]),'','미지정')}</select></label>
  <label>총배당<input name="gross_amount" type="number" min="0" max="9000000000000" step="1" required></label>
  <button type="button" data-dividend-batch-remove aria-label="입력 줄 삭제">삭제</button>
 </fieldset>`);
 syncDividendBatchControls();
 return container.lastElementChild;
}
function syncDividendBatchControls() {
 const rows=$('#dividend-batch-rows').children;
 $('#dividend-batch-add').disabled=rows.length>=50;
 for (const row of rows) $('[data-dividend-batch-remove]',row).disabled=rows.length===1;
}
function openDividendBatch() {
 const accounts=collections.accounts.filter(account=>investmentAccount(account)
  && [true,'TRUE','true',1].includes(account.active));
 const accountIds=new Set(accounts.map(account=>account.account_id));
 const holdings=collections.holdings.filter(row=>accountIds.has(row.account_id) && row.symbol.toUpperCase()!=='CASH');
 const bySymbol=new Map();
 for (const row of [...holdings].sort((a,b)=>b.date.localeCompare(a.date))) {
  if (!bySymbol.has(row.symbol)) bySymbol.set(row.symbol,row.name);
 }
 const symbols=[...bySymbol].sort((a,b)=>a[1].localeCompare(b[1],'ko'))
  .map(([symbol,name])=>[symbol,`${name} (${symbol})`]);
 editor={batch:'dividends',holdings,accounts,symbols};
 $('#editor').classList.add('dividend-batch-dialog');
 $('#editor-title').textContent='배당 추가';
 $('#editor-error').textContent='';
 $('#editor-fields').innerHTML=`<div class="dividend-batch-fields">
  <label>공통 지급일<input name="payment_date" type="date" value="${today()}" required></label>
  <div id="dividend-batch-rows"></div>
  <button type="button" id="dividend-batch-add">열 추가</button>
 </div>`;
 addDividendBatchRow();
 $('#editor').showModal();
}
async function saveDividendBatch(form) {
 const payment_date=$('[name="payment_date"]',form).value;
 const items=Array.from(form.querySelectorAll('[data-dividend-batch-row]'),row=>({
  account_id:$('[name="account_id"]',row).value,
  dividend_group:$('[name="dividend_group"]',row).value,
  symbol:$('[name="symbol"]',row).value,
  gross_amount:Number($('[name="gross_amount"]',row).value),
 }));
 const result=await api('/dividends/batch','POST',{payment_date,items});
 const year=payment_date.slice(0,4);
 if (year!==queryMonth.slice(0,4)) setQueryMonth(payment_date.slice(0,7));
 filters.dividendGroup='';
 filters.dividendSymbol='';
 dividendAccountViews.clear();
 $('#editor').close();
 message(`배당 ${result.items.length}건을 저장했습니다.`);
 await render();
}
async function openEditor(resource, id, flowType, parent=null) {
 const record=id?collections[resource]?.find(r=>r[idKeys[resource]]===id):null;
 for(const related of ['accounts','asset-items','liabilities']) if(schemas[resource].some(k=>({accounts:'account_id','asset-items':'asset_id',liabilities:'loan_id'}[related])===k) && !collections[related]) await getCollection(related);
 if (resource==='asset-items' && !collections.liabilities) await getCollection('liabilities');
 editor={resource,record};
 $('#editor').classList.remove('dividend-batch-dialog');
 $('#editor-title').textContent=titles[resource]+(record?' 수정':' 추가');
 $('#editor-error').textContent='';
 const holdingEdit=resource==='holdings' && record;
 const detailBudget=resource==='budgets' && (record?.flow_type ?? flowType)!=='income';
 const hasInvestmentCategory=schemas[resource].includes('investment_category');
 const investment=hasInvestmentCategory || resource==='dividends';
 $('#editor-fields').innerHTML=schemas[resource].map(key=>{
  if (holdingEdit && key==='cost_basis') return `<fieldset class="amount-batch-row holding-editor-amounts" data-holding-amounts>
   <legend>보유 금액</legend><p class="caption">파란색 숫자는 기존값입니다. 빈칸으로 두면 이 값을 사용합니다.</p>
   ${holdingAmountFields(record)}</fieldset>`;
  if (holdingEdit && key==='market_value') return '';
  if(key==='dividend_group') return `<label>배당 구분<select name="dividend_group">
   ${selectOptions(dividendGroups.map(group=>[group,group]),record?.dividend_group ?? '','미지정')}
   </select></label>`;
  if(key==='investment_category') {
   const holding=resource==='holdings';
   const field=holding?'portfolio_group':'investment_category';
   const label=holding?'포트폴리오 묶음':'투자 분류';
   const saved=record?.[field] ?? '';
   return `<label hidden>${label}<select name="${field}" data-toss-group disabled>${selectOptions(tossCategories.map(c=>[c,c]),saved,'미분류')}</select></label>`
    +(holding?`<label hidden>${label}<input name="${field}" data-custom-group maxlength="200" value="${esc(saved)}" disabled></label>`:'');
  }
  if(detailBudget && key==='item') return '';
  if((flowType==='income' || record?.flow_type==='income') && ['category_2','category_3'].includes(key)) return '';
  let value=record?.[key] ?? ({active:true,currency:investment?(accountById(filters.account)?.currency || 'KRW'):'KRW',account_id:investment?filters.account:'',flow_type:flowType ?? (resource==='budgets'?'expense':undefined),category:resource==='budgets' && flowType!=='income'?(filters.budget[0] ?? ''):'',category_2:filters.budget[1] ?? '',category_3:filters.budget[2] ?? '',month:monthInput.value,start_month:monthInput.value,date:today(),payment_date:today(),trade_date:today(),start_date:today(),tax_amount:0}[key] ?? '');
  if (!record && ['accounts','asset-items','asset-snapshots'].includes(resource) && parent && key in parent) value=parent[key];
  if (detailBudget) {
   if (key==='category') value=parent?.category ?? value;
   if (key==='category_2') value=parent?budgetSecond(parent):record?budgetSecond(record):value;
   if (key==='category_3' && record===null) value='';
  }
  if (key==='annual_rate' && value!=='') value=shiftRate(value,2);
  let choices=key==='type'?['bank','cash','brokerage','retirement','other']:key==='currency'?['KRW','USD']:key==='active'?['true','false']:key==='flow_type'?['income','expense','investment','transfer','debt_principal']:key==='category'&&resource==='asset-items'?['cash','deposit','property','other']:null;
  let options=choices?.map(c=>[c,words[c] || c]);
  const fk={account_id:'accounts',asset_id:'asset-items',loan_id:'liabilities'}[key];
  if(fk) options=(collections[fk] || []).filter(r=>{
   if (key==='asset_id') {
    const current=collections['asset-items'].find(item=>item.asset_id===(record?.asset_id ?? parent?.asset_id));
    return Boolean(r.repayment)===Boolean(current?.repayment);
   }
   if (key!=='account_id') return true;
   if (resource==='asset-items') return !investmentAccount(r);
   return !investment || investmentAccount(r);
  }).map(r=>[r[idKeys[fk]],key==='account_id' && repaymentAccount(r)?'상환금':r.name]);
  const optional=['note','institution','end_month'].includes(key) || (key==='category_3' && !parent) || (resource==='dividends' && key==='symbol');
  const required=optional?'':'required';
  let field;
  const range=['budgets','recurring-items'].includes(resource) && key==='amount'?'min="-9000000000000" max="9000000000000"'
   :key==='annual_rate'?'min="0" max="100"':key==='profit'?'':'min="0"';
  if(options)field=`<select name="${key}" ${required}>${fk?'<option value="">선택하세요</option>':''}${options.map(([v,label])=>`<option value="${esc(v)}" ${String(value)===String(v)?'selected':''}>${esc(label)}</option>`).join('')}</select>`;
  else {const type=numeric.has(key)?'number':key.includes('month')?'month':(key==='date'||key.endsWith('_date'))?'date':'text';field=`<input name="${key}" type="${type}" value="${esc(value)}" ${required} ${type==='number'?`step="${key==='annual_rate'?'any':'1'}" ${range}`:''} ${type==='text'?`maxlength="${key==='note'?1000:200}"`:''}>`;}
  const label=detailBudget && key==='category'?'1차 분류':detailBudget && key==='category_2'?'2차 항목':labels[key] || key;
  return `<label>${esc(label)}${field}</label>`;
 }).join('');
 if (resource==='asset-items') {
  const root=$('#editor-fields');
  const account=$('[name="account_id"]',root);
  const name=$('[name="name"]',root);
  const category=$('[name="category"]',root);
  const loans=(collections.liabilities || []).filter(row=>[true,'TRUE','true',1].includes(row.active));
  name.closest('label').insertAdjacentHTML('afterend',`<label hidden>대출
   <select name="loan_id" required>${selectOptions(loans.map(row=>[row.loan_id,row.name]),record?.loan_id ?? parent?.loan_id ?? '','대출 선택')}</select></label>`);
  const loan=$('[name="loan_id"]',root);
  const syncLoan=()=>{
   const linked=repaymentAccount(accountById(account.value));
   loan.disabled=!linked;
   loan.closest('label').hidden=!linked;
   for (const field of [name,category]) {
    field.disabled=linked;
    field.closest('label').hidden=linked;
   }
  };
  account.addEventListener('change',syncLoan);
  syncLoan();
 }
 if(hasInvestmentCategory) {
  const account=$('[name="account_id"]',$('#editor-fields'));
  const category=$('[data-toss-group]',$('#editor-fields'));
  const custom=$('[data-custom-group]',$('#editor-fields'));
  const syncCategory=()=>{
   const isToss=tossAccount(accountById(account.value));
   category.disabled=!isToss;
   category.closest('label').hidden=category.disabled;
   if (custom) {
    custom.disabled=!account.value || isToss;
    custom.closest('label').hidden=custom.disabled;
   }
  };
  account.addEventListener('change',()=>{
   category.value='';
   if (custom) custom.value='';
   syncCategory();
  });
  syncCategory();
 }
 $('#editor').showModal();
}
$('#editor-close').onclick=$('#editor-cancel').onclick=()=>$('#editor').close();
$('#editor-fields').addEventListener('change',e=>{
 const row=e.target.closest('[data-dividend-batch-row]');
 if (row && e.target.name==='symbol') syncDividendBatchAccount(row);
});
$('#editor-fields').addEventListener('click',e=>{
 const button=e.target.closest('button');
 if (!button || button.disabled || $('#editor-save').disabled) return;
 if (button.id==='dividend-batch-add') {
  $('[name="symbol"]',addDividendBatchRow()).focus();
 } else if ('dividendBatchRemove' in button.dataset) {
  button.closest('[data-dividend-batch-row]').remove();
  syncDividendBatchControls();
  $('#dividend-batch-add').focus();
 }
});
$('#editor-form').addEventListener('submit',async e=>{
 e.preventDefault();const save=$('#editor-save');save.disabled=true;$('#editor-error').textContent='';
 try {
  if (editor.batch==='tax-annual') {
   await saveTaxAnnual(e.target);
   return;
  }
  if (editor.batch==='tax-month') {
   await saveTaxMonth(e.target);
   return;
  }
  if (editor.batch==='amounts') {
   await saveAmountBatch(e.target);
   return;
  }
  if (editor.batch==='dividends') {
   await saveDividendBatch(e.target);
   return;
  }
  const data=Object.fromEntries(new FormData(e.target));for(const k in data){if(numeric.has(k))data[k]=Number(data[k]);if(k==='active')data[k]=data[k]==='true';}data.expected_version=editor.record?Number(editor.record.version):0;
  const holdingAmounts=$('[data-holding-amounts]',e.target);
  if (holdingAmounts) {
   Object.assign(data,holdingAmountValues(holdingAmounts));
   delete data.unrealized_profit;
  }
  if (editor.resource==='budgets' && 'category_2' in data) {
   data.item=editor.record?.item || data.category_2;
  }
  if ('annual_rate' in data) {
   const original=editor.record?.annual_rate;
   data.annual_rate=original != null && original!=='' && data.annual_rate===shiftRate(original,2)
    ? Number(original) : shiftRate(data.annual_rate,-2);
  }
  await api('/'+editor.resource+(editor.record?'/'+editor.record[idKeys[editor.resource]]:''),editor.record?'PATCH':'POST',data);
  $('#editor').close();message('저장했습니다.');await render();
 }catch(err){$('#editor-error').textContent=err.message;}finally{save.disabled=false;}
});
function changeFilter(key,value) {
 filters[key]=value;
 if (key==='account') filters.category='';
 if (key==='account' || key==='category' || key==='dividendGroup') {
  filters.holdingName='';
  filters.dividendSymbol='';
 }
 if (key==='dividendGroup' || key==='dividendSymbol') dividendAccountViews.clear();
 if (page==='investments') holdingPage=1;
 render(key);
}
workspace.addEventListener('click',async e=>{
 const el=e.target.closest('button');if(!el || el.disabled)return;
 if (el.hasAttribute('data-salary-edit') || el.hasAttribute('data-salary-cancel')) {
  showSalaryPeriod(el.form,el.hasAttribute('data-salary-edit'));
  return;
 }
 if (el.hasAttribute('data-salary-insurance')) {
  fillSalaryInsurance(el.form);
  return;
 }
 if (el.matches('.page-tabs [role="tab"]')) {
  selectPageTab(el);
  return;
 }
 if (el.dataset.mapleCharacter) {
  if (mapleSaving || workspace.hasAttribute('aria-busy')) return;
  mapleCharacter=el.dataset.mapleCharacter;
  maplePlanEditing=false;
  refreshMapleBossPanel('[data-maple-character][aria-pressed="true"]');
  return;
 }
 if (el.dataset.maplePlan) {
  if (!mapleSaving && !workspace.hasAttribute('aria-busy')) {
   maplePlanEditing=el.dataset.maplePlan==='edit';
   refreshMapleBossPanel(maplePlanEditing?'#maple-plan-form select':'[data-maple-plan="edit"]');
  }
  return;
 }
 if ('mapleSave' in el.dataset) {
  await saveMapleChecks(el);
  return;
 }
 if ('mapleDiscard' in el.dataset) {
  if (!mapleSaving) {
   discardMapleDraft();
   refreshMapleBossPanel('[data-maple-character][aria-pressed="true"]');
  }
  return;
 }
 if (el.dataset.holdingPage) {
  if (workspace.hasAttribute('aria-busy')) return;
  holdingPage+=el.dataset.holdingPage==='next'?1:-1;
  const container=$('#holding-results');
  container.innerHTML=holdingTable(holdingVisible);
  const direction=el.dataset.holdingPage;
  ($(`[data-holding-page="${direction}"]:enabled`,container) || $('[data-holding-page]:enabled',container))?.focus({preventScroll:true});
  return;
 }
 if ('dividendMonth' in el.dataset || el.dataset.dividendPage) {
  if (workspace.hasAttribute('aria-busy')) return;
  const section=el.closest('[data-dividend-account]');
  const id=section.dataset.dividendAccount;
  const state=dividendAccountViews.get(id);
  const monthChanged='dividendMonth' in el.dataset;
  if (monthChanged) {
   state.month=el.value;
   state.page=1;
  } else {
   state.page+=el.dataset.dividendPage==='next'?1:-1;
  }
  const container=$('.dividend-account-table',section);
  container.innerHTML=dividendAccountTable(id,dividendVisible.filter(row=>row.account_id===id));
  const focus=monthChanged?'[data-dividend-month][aria-pressed="true"]':`[data-dividend-page="${el.dataset.dividendPage}"]:enabled`;
  ($(focus,container) || $('[data-dividend-page]:enabled',container))?.focus({preventScroll:true});
  return;
 }
 if (el.dataset.actualFilter) {
  if (workspace.hasAttribute('aria-busy')) return;
  const key=el.dataset.actualFilter;
  actualFilters[key]=el.dataset.all==='true'?null:el.value;
  if (key==='category') actualFilters.subcategory=null;
  const details=$('#actual-details');
  details.innerHTML=actualDetails(actualView.actuals,actualView.budgetRows);
  $(`[data-actual-filter="${key}"][aria-pressed="true"]`,details)?.focus({preventScroll:true});
  return;
 }
 if (el.dataset.holdingFilter) {
  if (!workspace.hasAttribute('aria-busy')) changeFilter(el.dataset.holdingFilter,el.value);
  return;
 }
 if ('budgetToggle' in el.dataset) {
  const expanded=el.getAttribute('aria-expanded')==='true';
  el.setAttribute('aria-expanded',String(!expanded));
  document.getElementById(el.getAttribute('aria-controls')).hidden=expanded;
  return;
 }
 if (el.dataset.budgetFilter) {
  if (workspace.hasAttribute('aria-busy')) return;
  const level=Number(el.dataset.budgetFilter);
  filters.budget[level]=el.dataset.all==='true'?null:el.value;
  filters.budget.fill(null,level+1);
  const controls=$('#budget-filters');
  controls.innerHTML=budgetFilterButtons(budgetView.rows);
  controls.querySelector(`[data-budget-filter="${level}"][aria-pressed="true"]`)?.focus();
  const details=$('#budget-details');
  details.innerHTML=budgetDetailTable(budgetView.rows,budgetView.summary.income);
  return;
 }
 el.disabled=true;
 try {
  if(el.dataset.taxAnnual){
   if (!workspace.hasAttribute('aria-busy')) openTaxAnnual(el.dataset.taxAnnual);
  }
  else if(el.dataset.taxDelete){
   if (!workspace.hasAttribute('aria-busy')) await removeTaxPayment(Number(el.dataset.taxDelete));
  }
  else if(el.dataset.taxEdit || el.dataset.taxExtra){
   if (!workspace.hasAttribute('aria-busy')) openTaxMonth(el.dataset.taxEdit || el.dataset.taxExtra, Boolean(el.dataset.taxExtra), Number(el.dataset.taxExtraRow || 0));
  }
  else if(el.dataset.add==='dividends') openDividendBatch();
  else if(el.dataset.add) await openEditor(el.dataset.add,null,el.dataset.flowType);
  else if(el.dataset.addBudgetChild){
   const parent=collections.budgets.find(row=>row.budget_id===el.dataset.addBudgetChild);
   if(parent) await openEditor('budgets',null,parent.flow_type,parent);
  }
  else if(el.dataset.action==='edit-holdings'){
   if (!workspace.hasAttribute('aria-busy')) openAmountBatch('holdings',holdingVisible,'보유종목 금액 일괄 수정');
  }
  else if(el.dataset.action==='edit-dividend-amounts'){
   if (workspace.hasAttribute('aria-busy')) return;
   const id=el.closest('[data-dividend-account]').dataset.dividendAccount;
   const rows=dividendMonthRows(id,dividendVisible.filter(row=>row.account_id===id));
   openAmountBatch('dividends',rows,accountById(id).name+' 배당 일괄 수정');
  }
  else if(el.dataset.editDeposit){
   if (workspace.hasAttribute('aria-busy')) return;
   const month=monthInput.value;
   const [year,monthNumber]=month.split('-').map(Number);
   const cutoff=month+'-'+new Date(year,monthNumber,0).getDate();
   const assetId=el.dataset.editDeposit;
   const latest=collections['asset-snapshots'].filter(row=>row.asset_id===assetId && row.date<=cutoff)
    .sort((a,b)=>b.date.localeCompare(a.date))[0];
   const snapshotId=latest?.date.startsWith(month)?latest.snapshot_id:null;
   await openEditor('asset-snapshots',snapshotId,null,{asset_id:assetId,date:cutoff,amount:latest?.amount ?? ''});
  }
  else if(el.dataset.addRepayment){
   if (workspace.hasAttribute('aria-busy')) return;
   const account=collections.accounts.find(row=>repaymentAccount(row) && [true,'TRUE','true',1].includes(row.active));
   if (account) {
    await openEditor('asset-items',null,null,{account_id:account.account_id,loan_id:el.dataset.addRepayment});
   } else {
    message('상환금 계좌를 먼저 저장한 뒤 대출에 연결하세요.');
    await openEditor('accounts',null,null,{name:'상환금',type:'other'});
   }
  }
  else if(el.dataset.action==='add-deposit'){
   if (workspace.hasAttribute('aria-busy')) return;
   const eligible=collections.accounts.filter(account=>!investmentAccount(account) && !repaymentAccount(account) && [true,'TRUE','true',1].includes(account.active));
   if (!eligible.length) {
    message('예적금을 등록하려면 먼저 일반 계좌를 추가하세요.',true);
    return;
   }
   await openEditor('asset-items',null,null,{category:'deposit',account_id:eligible.length===1?eligible[0].account_id:''});
  }
  else if(el.dataset.action==='edit-asset-item'){
   const picker=$('#asset-to-edit');
   if (!picker.value) {
    picker.focus();
    message('수정할 자산 항목을 먼저 선택하세요.',true);
    return;
   }
   await openEditor('asset-items',picker.value);
  }
  else if(el.dataset.edit) await openEditor(el.dataset.edit,el.dataset.id);
  else if(el.dataset.deleteRecord || el.dataset.action==='delete-asset-item'){
   if (workspace.hasAttribute('aria-busy')) return;
   const resource=el.dataset.deleteRecord || 'asset-items';
   const picker=resource==='asset-items'?$('#asset-to-edit'):null;
   const id=picker?picker.value:el.dataset.id;
   if (picker && !id) {
    picker.focus();
    message('삭제할 자산 항목을 먼저 선택하세요.',true);
    return;
   }
   const row=collections[resource].find(entry=>entry[idKeys[resource]]===id);
   if (!row) return;
   const name=row.name || row.item || row.symbol || (row.asset_id && display(row,'asset_id'))
    || (row.loan_id && display(row,'loan_id')) || accountById(row.account_id)?.name;
   const date=row.date || row.payment_date || row.trade_date;
   const target=[date,name,titles[resource]].filter(Boolean).join(' ');
   if (!confirm(`${target} 기록을 삭제할까요?`)) return;
   await api('/'+resource+'/'+id,'DELETE',{expected_version:Number(row.version)});
   message('삭제했습니다.');
   await render();
  }
  else if(el.dataset.delete){const row=collections.budgets.find(r=>r.budget_id===el.dataset.delete);if(confirm(`“${row.item}” 예산을 삭제할까요?`)){await api('/budgets/'+row.budget_id,'DELETE',{expected_version:Number(row.version)});message('삭제했습니다.');await render();}}
  else if(['save-template','load-template'].includes(el.dataset.action)){
   const month=monthInput.value;
   const saving=el.dataset.action==='save-template';
   const question=saving?`${month} 예산을 반복 예산 템플릿에 복사할까요?`
    :`${month}에 적용되는 반복 예산 템플릿으로 월별 예산을 만들까요?`;
   if (!confirm(question)) return;
   const {created}=await api('/budgets/'+month+'/'+el.dataset.action,'POST',{});
   message(created?`${created}개 항목을 ${saving?'템플릿에 복사':'월별 예산에 추가'}했습니다.`:'이미 복사된 예산입니다.');
   await render();
  }
  else if(el.dataset.action==='copy'){const source=prompt('복사할 원본 월 (YYYY-MM)');if(source){await api('/budgets/'+monthInput.value+'/copy','POST',{source_month:source,expected_version:0});message('예산을 복사했습니다.');await render();}}
  else if(el.dataset.action==='import-backup'){
   if (!confirm('최신 ClevMoney 백업으로 실제 수입·지출을 갱신할까요?')) return;
   message('Drive에서 백업을 가져오는 중입니다…');
   const result=await api('/actual-transactions','POST',{confirm:true});
   const status=$('#clev-backup-status');
   if (status) status.innerHTML=clevBackupStatus(result);
   message(result.changed?`${result.filename}에서 ${result.count.toLocaleString('ko-KR')}건을 가져왔습니다.`:`${result.filename}은 이미 반영되어 있습니다.`);
  }
  else if(el.dataset.action==='deploy-update'){
   if (!confirm(`${settings.update_branch}의 최신 코드로 업데이트하고 웹앱을 다시 시작할까요? 잠시 접속이 중단될 수 있습니다.`)) return;
   const path='/deployment-update', payload={confirm:true};
   const signature=JSON.stringify([path,'POST',payload]);
   let requestId;
   message('Git 업데이트와 Reload 요청을 진행 중입니다…');
   try {
    const result=await api(path,'POST',payload);
    requestId=result.request_id;
   } catch (err) {
    if (!['network_error','unreadable_response','deploy_reload_unknown'].includes(err.code)) throw err;
    requestId=pendingRequests.get(signature);
   } finally {
    pendingRequests.delete(signature);
   }
   message('새 Flask 프로세스가 응답하는지 확인 중입니다…');
   const status=requestId?await verifyReload(requestId):{};
   if (status.confirmed) {
    const short=status.commit.slice(0,7);
    if ($('#running-commit')) $('#running-commit').textContent=short;
    if ($('#running-committed-at')) $('#running-committed-at').textContent=deploymentCommitTime(status.committed_at);
    message(`Reload 완료 · 실행 중인 커밋 ${short}. 새 화면은 브라우저를 새로고침하면 반영됩니다.`);
   } else {
    let reason='서버에서 업데이트 상태를 확인할 수 없습니다.';
    if (status.signedOut) reason='로그인 세션이 끝났습니다. 다시 로그인해 실행 중인 커밋을 확인하세요.';
    else if (status.target) reason=`목표 커밋 ${status.target.slice(0,7)}의 새 프로세스가 확인되지 않았습니다. 현재 ${status.commit?.slice(0,7) || '확인 불가'}.`;
    else if ('target' in status) reason='서버에서 이 요청의 업데이트 기록을 찾지 못했습니다.';
    if (status.httpStatus) reason+=` (상태 조회 HTTP ${status.httpStatus})`;
    message(`${reason}${requestId?' (요청 '+requestId+')':''}`,true);
   }
  }
  else if(el.dataset.action==='display-name'){const name=prompt('표시 이름',settings.items.find(r=>r.key==='display_name')?.value || '나의 재무');if(name){await api('/settings','PATCH',{display_name:name,expected_version:settings.version});message('표시 이름을 저장했습니다.');await render();}}
  else if(el.dataset.action==='preview-actual-closing'){
   const month=monthInput.value;
   const result=await api('/closings/'+month+'/actual-preview','POST',{});
   if (month!==monthInput.value) return;
   closingPreview=result;
   $('#close-preview').innerHTML=table([result],['assets_total','closing_loans'])+closingComparison(result.snapshot)+closingAccountPreview(result)
    +'<button class="primary" data-action="finalize-actual-closing">검토한 내용으로 마감 확정</button>';
  }
  else if(el.dataset.action==='finalize-actual-closing' && closingPreview?.month===monthInput.value){
   const {month,revision,data_hash}=closingPreview;
   await api('/closings/'+month+'/actual-finalize','POST',{expected_version:revision,data_hash,memo:$('#closing-memo').value});
   message('예산 대비 지출과 메모를 저장했습니다.');
   await render();
  }
  else if(el.dataset.action==='save-closing-memo'){
   await api('/closings/'+monthInput.value+'/memo','PATCH',{expected_version:Number(el.dataset.version),memo:$('#closing-memo').value});
   message('메모를 새 리비전으로 저장했습니다.');
   await render();
  }
  else if(el.dataset.action==='preview'){closingPreview=await api('/closings/'+monthInput.value+'/preview','POST',{expected_version:0});$('#close-preview').innerHTML=table([{...closingPreview.summary,closing_loans:closingPreview.closing_loans}],['assets_total','closing_loans','budget_balance','portfolio_profit'])+closingAccountPreview(closingPreview)+closingPreview.blockers.map(s=>`<p class="error">${esc(s)}</p>`).join('')+`<p class="caption">상세 내역 ${closingPreview.details.length}개 · 리비전 ${closingPreview.revision}</p><button class="primary" data-action="finalize" ${closingPreview.can_finalize?'':'disabled'}>검토한 내용으로 마감 확정</button>`;}
  else if(el.dataset.action==='finalize'&&closingPreview){await api('/closings/'+closingPreview.month+'/finalize','POST',{expected_version:closingPreview.revision,data_hash:closingPreview.data_hash});message('월마감을 완료했습니다.');await render();}
 } catch(err){message(err.message,true);} finally{el.disabled=false;}
});
function refreshSpendingComparison() {
 const {actuals,budgetRows=[],budgetError}=actualView;
 const section=$('#actual-comparison');
 if (section && !budgetError) section.innerHTML=spendingComparison(budgetRows,actuals.items);
}
async function changeExpenseEvent(input) {
 const view=actualView;
 const sourceId=input.dataset.expenseEvent;
 const row=view.actuals.items.find(item=>item.source_id===sourceId);
 const selected=input.checked;
 if (!row || pendingExpenseEvents.has(sourceId)) return;
 pendingExpenseEvents.add(sourceId);
 input.disabled=true;
 try {
  const result=await api('/actual-transactions?month='+encodeURIComponent(view.actuals.month),'PATCH',
   {source_id:sourceId,selected});
  row.event_expense=result.event_expense;
 } catch (err) {
  message(err.message,true);
 } finally {
  pendingExpenseEvents.delete(sourceId);
  const current=actualView.actuals?.items.find(item=>item.source_id===sourceId);
  if (current && current!==row && actualView.actuals.month===view.actuals.month) current.event_expense=row.event_expense;
  for (const checkbox of workspace.querySelectorAll('[data-expense-event]')) {
   if (checkbox.dataset.expenseEvent===sourceId && current) {
    checkbox.checked=current.event_expense;
    checkbox.disabled=!writable;
   }
  }
  if (current) refreshSpendingComparison();
 }
}
async function changeTaxExclusion(input) {
 const index=Number(input.dataset.taxExclude);
 const row=taxView?.payroll.find(payment=>payment.edit_row===index);
 if (!row || pendingTaxExclusions.has(index)) return;
 const excluded=input.checked;
 pendingTaxExclusions.add(index);
 input.disabled=true;
 try {
  await api('/tax-settlement/'+row.month,'PATCH',{changes:[
   {kind:'payroll',row:index,version:row.edit_version,values:{exclude_from_settlement:Number(excluded)}},
  ]});
 } catch (error) {
  pendingTaxExclusions.delete(index);
  const current=$(`[data-tax-exclude="${index}"]`,workspace);
  if (current) {
   current.checked=row.exclude_from_settlement===1;
   current.disabled=false;
  }
  message(error.message,true);
  return;
 }
 pendingTaxExclusions.delete(index);
 await render();
 const current=$(`[data-tax-exclude="${index}"]`,workspace);
 if (current) {
  current.closest('details').open=true;
  current.focus({preventScroll:true});
 }
}
workspace.addEventListener('submit',async e=>{
 const form=e.target;
 if (form.id==='tax-salary-estimate') {
  e.preventDefault();
  await calculateTaxSalary(form,Boolean(e.submitter?.hasAttribute('data-salary-save')));
  return;
 }
 if (form.id!=='maple-plan-form') return;
 e.preventDefault();
 if (mapleSaving || workspace.hasAttribute('aria-busy')) return;
 const character=mapleView.characters.find(row=>row.id===mapleCharacter) || mapleView.characters[0];
 const selected=[...form.querySelectorAll('select')].map(input=>input.value).filter(Boolean);
 if (selected.length>mapleView.character_limit) {
  message(`주간 목록은 최대 ${mapleView.character_limit}마리까지 저장할 수 있습니다.`,true);
  return;
 }
 const plan=[...character.plan.filter(id=>selected.includes(id)),...selected.filter(id=>!character.plan.includes(id))];
 const save=$('[type="submit"]',form);
 mapleSaving=true;
 save.disabled=true;
 try {
  const saved=await api('/maple-bosses/plan/'+character.id,'PATCH',{plan});
  $('#message').hidden=true;
  maplePlanEditing=false;
  if (mapleView.week===saved.week) {
   const updated=mapleView.characters.find(row=>row.id===saved.character);
   updated.plan=saved.plan;
   refreshMapleBossPanel('[data-maple-plan="edit"]');
  } else {
   await render();
  }
 } catch (error) {
  message(error.message,true);
 } finally {
  save.disabled=false;
  mapleSaving=false;
 }
});
function stageMapleBoss(input) {
 const checked=input.checked;
 if (mapleSaving || workspace.hasAttribute('aria-busy')) {
  input.checked=!checked;
  return;
 }
 const id=input.dataset.mapleBoss;
 const character=mapleView.characters.find(row=>row.id===mapleCharacter) || mapleView.characters[0];
 const key=character.id+'/'+id;
 if (character.cleared.includes(id)===checked) mapleDraft.delete(key);
 else mapleDraft.set(key,{character:character.id,id,cleared:checked});
 refreshMapleBossPanel(`[data-maple-boss="${id}"]`);
}
async function saveMapleChecks(button) {
 if (mapleSaving || !maplePendingCount() || workspace.hasAttribute('aria-busy')) return;
 const monthly=mapleMonthlyValue(mapleView);
 const sewer=mapleSewerValue(mapleView);
 if (monthly===null || sewer===null || !mapleHuntValid(mapleView)) return;
 const payload={week:mapleView.week,changes:[...mapleDraft.values()]};
 if (mapleMonthlyDraft!==null) payload.monthly_count=monthly;
 if (mapleFlagDraft.size || mapleSewerDraft!==null || mapleHuntDraft.size) {
  payload.guild={flags:Object.fromEntries(mapleFlagDraft)};
  if (mapleSewerDraft!==null) payload.guild.sewer_points=sewer;
  if (mapleHuntDraft.size) payload.guild.hunting_points=Object.fromEntries(
   [...mapleHuntDraft.keys()].map(id=>[id,mapleHuntValue(mapleView,id)]));
 }
 mapleSaving=true;
 button.disabled=true;
 try {
  await api('/maple-bosses','PATCH',payload);
  discardMapleDraft();
  await render();
  message('이번 주 보스와 길드 활동을 저장했습니다.');
 } catch (error) {
  message(error.message,true);
 } finally {
  mapleSaving=false;
  button.disabled=false;
 }
}
workspace.addEventListener('input',e=>{
 const {id,value,form,name}=e.target;
 if (form?.id==='tax-salary-estimate' && name==='base_salary') {
  $('#salary-overtime',form).value=e.target.validity.valid
   ?salaryOvertime(form):'';
  return;
 }
 if (id==='maple-monthly-count') {
  mapleMonthlyDraft=value!=='' && Number(value)===mapleView.monthly_count?null:value;
 } else if (id==='maple-sewer-points') {
  mapleSewerDraft=value!=='' && Number(value)===mapleView.guild_activity.sewer_points?null:value;
  const total=$('#maple-skill-total',workspace);
  const sewer=mapleSewerValue(mapleView);
  total.textContent=sewer===null?'—':Number(total.dataset.base)+sewer;
 } else if (id==='maple-hunting-points') {
  const character=e.target.dataset.character;
  const stored=mapleView.guild_activity.hunting_points?.[character] ?? 0;
  if (value!=='' && Number(value)===stored) mapleHuntDraft.delete(character);
  else mapleHuntDraft.set(character,value);
  const mission=mapleMissionTotals(mapleDraftView(mapleView));
  const points=mission.byCharacter.get(character);
  $('#maple-character-mission',workspace).textContent=`${points.cleared} (${points.plan})`;
  $('#maple-guild-mission',workspace).textContent=`${mission.total('cleared')} (${mission.total('plan')})`;
  const skill=Math.floor(mission.total('cleared')/20);
  $('#maple-mission-skill',workspace).textContent=skill;
  const total=$('#maple-skill-total',workspace);
  total.dataset.base=Number(total.dataset.flags)+skill;
  const sewer=mapleSewerValue(mapleView);
  total.textContent=sewer===null?'—':Number(total.dataset.base)+sewer;
 } else return;
 const pending=maplePendingCount();
 $('[data-maple-save]',workspace).disabled=mapleSaving || !pending ||
  mapleMonthlyValue(mapleView)===null || mapleSewerValue(mapleView)===null || !mapleHuntValid(mapleView);
 $('[data-maple-discard]',workspace).hidden=!pending;
 $('#maple-weekly-total',workspace).textContent=mapleTotalLabel(mapleDraftView(mapleView));
 $('#maple-pending-count',workspace).textContent=pending?`저장 전 변경 ${pending}건`:'';
});
workspace.addEventListener('change',e=>{
 if (e.target.form?.id==='tax-salary-estimate' && ['year','half'].includes(e.target.name)) {
  showSalaryPeriod(e.target.form);
  return;
 }
 const mapleForm=e.target.closest('#maple-plan-form');
 if (mapleForm) {
  $('#maple-plan-count',mapleForm).textContent=[...mapleForm.querySelectorAll('select')].filter(input=>input.value).length;
  return;
 }
 if ('mapleFlag' in e.target.dataset) {
  const checked=e.target.checked;
  if (mapleSaving || workspace.hasAttribute('aria-busy')) {
   e.target.checked=!checked;
   return;
  }
  const character=mapleCharacter || mapleView.characters[0].id;
  if (mapleView.guild_activity.flagged.includes(character)===checked) mapleFlagDraft.delete(character);
  else mapleFlagDraft.set(character,checked);
  refreshMapleBossPanel('[data-maple-flag]');
  return;
 }
 if ('mapleBoss' in e.target.dataset) {
  stageMapleBoss(e.target);
  return;
 }
 if ('taxExclude' in e.target.dataset) {
  changeTaxExclusion(e.target);
  return;
 }
 if (e.target.id==='exclude-event-expenses') {
  excludeEventExpenses=e.target.checked;
  refreshSpendingComparison();
  $('#exclude-event-expenses')?.focus({preventScroll:true});
  return;
 }
 if ('expenseEvent' in e.target.dataset) {
  changeExpenseEvent(e.target);
  return;
 }
 const key=e.target.dataset.filter;
 if (key) changeFilter(key,e.target.value);
});
monthInput.addEventListener('change',()=>{
 const previous=queryMonth;
 setQueryMonth(monthInput.value);
 if (queryMonth!==previous) {
  dividendAccountViews.clear();
  render();
 }
});
dividendYear?.addEventListener('change',()=>{
 setQueryMonth(dividendYear.value+queryMonth.slice(4));
 dividendAccountViews.clear();
 render();
});
render();
