(() => {
    const state=[];
    const width=280, height=38, headHeight=74, paddingX=2, paddingY=4;
    let pending=0, data=null;
    const make=(tag,classes,text)=>{const el=document.createElement(tag);if(classes)el.className=classes;if(text!==undefined)el.textContent=text;return el;};
    const headerDate=gridDay;
    const monthName=new Intl.DateTimeFormat('tr-TR',{month:'long',year:'numeric',timeZone:'UTC'});
    function model(source){
        const headers=[...source.querySelectorAll('.week-header-row th[data-week]')];
        const left=[...source.querySelectorAll('.month-row .sticky-col')];
        const sizes=left.map(e=>e.classList.contains('col-engagement-single')?220:e.classList.contains('col-engagement')?180:e.classList.contains('col-person-single')?150:e.classList.contains('col-person')?130: e.classList.contains('col-title-single')?132:e.classList.contains('col-status')?118:128);
        const weeks=headers.map(e=>e.dataset.week);
        const body=[...source.querySelectorAll('tbody tr.gantt-row')].map((row,index)=>({row,index,cells:[...row.querySelectorAll(':scope > .gantt-cell')]}));
        return {source,headers,left,sizes,weeks,body,totals:[...source.querySelectorAll('.week-total-cell')],box:source.closest('.gantt-table-container'),grid:null,visible:null,key:''};
    }
    function copyIdentity(original) {
        const node=original.cloneNode(true);node.rowSpan=1;node.colSpan=1;node.removeAttribute('id');return node;
    }
    function band(tr,span,label,cls='month-cell'){
        const th=make('th',cls,label);th.colSpan=span;tr.append(th);return th;
    }
    function spacer(row,span,vertical=0){
        if(!span)return;
        const cell=make('td','daily-window-spacer');cell.colSpan=span;cell.setAttribute('aria-hidden','true');
        if(vertical)cell.style.height=vertical+'px';row.append(cell);
    }
    function range(start,span,size,count,extra){return [Math.max(0,Math.floor(start/size)-extra),Math.min(count,Math.ceil((start+span)/size)+extra)];}
    function draw(s){
        const {box,source,weeks,left,sizes,totals}=s;
        if(!box.clientWidth||!weeks.length)return;
        const visible=s.visible??=s.body.filter(item=>!item.row.hidden);
        const sticky=sizes.reduce((a,b)=>a+b,0);
        const [a,b]=range(box.scrollLeft,Math.max(width,box.clientWidth-sticky),width,weeks.length,paddingX);
        const [y,z]=range(box.scrollTop,Math.max(height,box.clientHeight-headHeight),height,visible.length,paddingY);
        const key=[a,b,y,z,visible.length].join(':');
        if(key===s.key)return;
        // Keep editor anchors/focus connected while input or Standard drag is active.
        if(s.grid && (s.grid.contains(editingDay)||s.grid.contains(window.availabilityDetailAnchor?.())||s.grid.contains(dailyPainting)||s.grid.contains(document.activeElement)))return;
        s.key=key;
        const table=make('table','gantt-table daily-window-grid '+(source.id==='av-table'?'availability-gantt':''));
        if(source.hasAttribute('data-read-only'))table.setAttribute('data-read-only','');
        table.setAttribute('aria-label','Günlük plan');table.setAttribute('aria-rowcount',String(visible.length+3));table.setAttribute('aria-colcount',String(left.length+weeks.length));
        table.style.width=(sticky+weeks.length*width)+'px';
        const cols=make('colgroup');
        function col(w,span=1){if(!span)return;const c=make('col');c.style.width=w+'px';cols.append(c);}
        sizes.forEach(w=>col(w)); if(a)col(a*width);for(let i=a;i<b;i++)col(width);if(b<weeks.length)col((weeks.length-b)*width);
        const columnCount=left.length+(a?1:0)+(b-a)+(b<weeks.length?1:0);
        table.append(cols);
        const thead=make('thead'), months=make('tr','month-row'), total=make('tr','totals-row'), days=make('tr','week-header-row');
        thead.append(months,total,days);table.append(thead);
        for(const item of left){const el=copyIdentity(item);el.rowSpan=3;months.append(el);}
        if(a){band(months,1,'','daily-window-spacer');band(total,1,'','daily-window-spacer');band(days,1,'','daily-window-spacer');}
        for(let i=a;i<b;){const key=weeks[i].slice(0,7);let end=i+1;while(end<b&&weeks[end].startsWith(key))end++;band(months,end-i,monthName.format(new Date(key+'-01T00:00:00Z')));i=end;}
        for(let i=a;i<b;i++){
            const week=weeks[i], snapshot=data[week];
            const sum=band(total,1,totals[i]?.textContent.trim()||'','week-total-cell daily-window-week');
            if(totals[i]?.classList.contains('has-hours'))sum.classList.add('has-hours');
            const heading=band(days,1,'','week-cell daily-window-week '+(week===document.querySelector('[data-grid-scale]')?.dataset.currentWeek?'planner-current-week':'')); heading.dataset.dailyWeek=week;
            const strip=make('span','day-header-row');heading.append(strip);
            dayNames.forEach((name,j)=>{const group=make('span','day-header-item');group.append(make('span','day-name',name),make('span','day-date',snapshot.days[j]));group.title=formatHours(snapshot.capacities[j])+' saat kapasite'+(snapshot.off[j]?' · '+snapshot.off[j]:'');group.classList.toggle('day-holiday',Boolean(snapshot.off[j]));strip.append(group);});
        }
        if(b<weeks.length){band(months,1,'','daily-window-spacer');band(total,1,'','daily-window-spacer');band(days,1,'','daily-window-spacer');}
        const tbody=make('tbody');table.append(tbody);
        if(y){const row=make('tr');spacer(row,columnCount,y*height);tbody.append(row);}
        if(!visible.length){const row=make('tr'), td=make('td','daily-window-empty','Gösterilecek kayıt yok.');td.colSpan=columnCount;row.append(td);tbody.append(row);}
        const views=new Map();dailyExpanded.set(table,views);
        const groupNodes = new Map(), statusNodes = new Map();
        for(const entry of visible){const status=entry.row.querySelector(':scope > .col-status');if(status)statusNodes.set(entry.row.dataset.planId,{status,rows:[]});const identity=entry.row.querySelector(':scope > .engagement-cell');if(identity)groupNodes.set(entry.row.dataset.planId,identity);}
        visible.forEach((entry,i)=>statusNodes.get(entry.row.dataset.planId)?.rows.push(i));
        let previous=null;
        for(let pos=y;pos<z;pos++){
            const entry=visible[pos], original=entry.row, tr=make('tr','gantt-row daily-window-row');
            tr.dataset.dailyRow=s.id+':'+entry.index;tr.setAttribute('aria-rowindex',String(pos+4));tbody.append(tr);
            if(original.dataset.planId && previous!==original.dataset.planId)tr.classList.add('plan-block-start');
            previous=original.dataset.planId||null;
            if(original.dataset.planId){
                const label=groupNodes.get(original.dataset.planId);
                const identity=label?copyIdentity(label):make('td','sticky-col col-engagement');
                if(label && pos>y && visible[pos-1].row.dataset.planId===original.dataset.planId)identity.replaceChildren();
                tr.append(identity);
                const block=statusNodes.get(original.dataset.planId);
                if(block){const node=copyIdentity(block.status);if(pos!==block.rows[Math.floor((block.rows.length-1)/2)])node.replaceChildren();tr.append(node);}
            }
            for(const identity of original.querySelectorAll(':scope > .sticky-col:not(.engagement-cell):not(.col-status)')){
                const node=copyIdentity(identity);
                if(original.dataset.planId&&node.classList.contains('col-person')&&identity.colSpan>1){node.colSpan=1;tr.append(node,make('td','sticky-col col-title'));}else tr.append(node);
            }
            spacer(tr,a?1:0);
            for(let i=a;i<b;i++){
                const originalCell=entry.cells[i], week=weeks[i], snapshot=data[week];
                const cell=originalCell?originalCell.cloneNode(false):make('td');
                cell.className='gantt-cell grid-expanded-cell expanded-week-cell daily-window-week';cell.colSpan=1;
                cell.removeAttribute('onclick');cell.removeAttribute('tabindex');cell.removeAttribute('role');cell.dataset.week=week;tr.append(cell);
                if(!views.has(week))views.set(week,{data:snapshot,rows:new Map()});
                const view=views.get(week);
                if(cell.dataset.personId)view.rows.set(dayKey(cell.dataset.personId,cell.dataset.engagementId,week),cell);
                cell.append(viewDayCell(cell,week,snapshot));
            }
            spacer(tr,b<weeks.length?1:0);
        }
        if(z<visible.length){const row=make('tr');spacer(row,columnCount,(visible.length-z)*height);tbody.append(row);}
        const x=box.scrollLeft, top=box.scrollTop;
        if(s.grid){dailyExpanded.delete(s.grid);s.grid.replaceWith(table);}else box.append(table);
        s.grid=table;box.scrollLeft=x;box.scrollTop=top;
    }
    function schedule(){if(!pending)pending=requestAnimationFrame(()=>{pending=0;for(const s of state)draw(s);});}
    window.refreshDailyWindows=schedule;
    window.updateDailyWindowFilters=()=>{for(const s of state){s.visible=null;s.key='';}schedule();};
    window.mountDailyWindows=()=>{
        if(state.length)return true;
        try{data=JSON.parse(byId('grid-daily-data')?.textContent||'{}');}catch(_){return false;}
        const tables=[...document.querySelectorAll('.gantt-table:not(.engagement-total-grid):not(.hourly-detail-view)')].map(model).filter(s=>s.weeks.length&&s.weeks.every(w=>data[w]));
        if(!tables.length)return false;
        for(const s of tables){
            s.id=state.length; state.push(s);s.source.classList.add('daily-window-source');s.box.classList.add('daily-window-host');
            s.box.addEventListener('scroll',schedule,{passive:true});s.box.addEventListener('focusout',schedule);
            s.box.addEventListener('refresh-daily-viewport',schedule);
            if(typeof ResizeObserver!=='undefined')new ResizeObserver(schedule).observe(s.box);
            try{draw(s);}catch(err){console.error(err);s.source.classList.remove('daily-window-source');s.grid?.remove();}
        }
        window.addEventListener('mouseup',schedule);window.addEventListener('resize',schedule);
        return true;
    };
    window.syncDailyWindows=doc=>{
        if(!state.length)return;
        try{const current=JSON.parse(doc.getElementById('grid-daily-data').textContent);Object.assign(data,current);}catch(_){}
        for(const s of state){s.key='';s.visible=null;}schedule();
    };
    window.jumpDailyWeek=(source,week)=>{
        const s=state.find(x=>x.source===source);const index=s?.weeks.indexOf(week)??-1;if(index<0)return false;
        s.box.scrollLeft=index*width;schedule();return true;
    };
    window.jumpDailyEngagement=(source,id)=>{
        const s=state.find(x=>x.source===source);if(!s)return null;
        s.visible=s.body.filter(x=>!x.row.hidden);s.key='';const index=s.visible.findIndex(x=>x.row.dataset.planId===id);
        if(index<0)return null;s.box.scrollTop=index*height;draw(s);
        return [...s.grid.querySelectorAll('[data-plan-engagement]')].find(el=>el.dataset.planEngagement===id)?.closest('.engagement-cell')||null;
    };
    window.dailyWindowExportData=()=>data;
})();