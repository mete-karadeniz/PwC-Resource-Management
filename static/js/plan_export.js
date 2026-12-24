document.addEventListener('DOMContentLoaded',()=>{
    const trigger=byId('plan-export');if(!trigger)return;
    const visible=el=>el.getClientRects().length>0&&!el.closest('[hidden]');
    const dailyValues=cell=>{
        if(cell.dataset.avDaily)return JSON.parse(cell.dataset.avDaily);
        const view=dailyExpanded.get(cell.closest('table'))?.get(cell.dataset.week);
        return view?.data.rows?.[cell.dataset.personId+':'+cell.dataset.engagementId]?.daily || [0,0,0,0,0];
    };
    const cellText=cell=>{
        if(cell.dataset.exportText!==undefined)return cell.dataset.exportText;
        if(cell.classList.contains('grid-day-pending'))return dailyValues(cell).map(h=>h?formatHours(h):'—').join(' / ');
        const tiles=[...cell.querySelectorAll('.day-cell')];
        if(tiles.length)return tiles.map(tile=>tile.textContent.trim()||'—').join(' / ');
        const days=[...cell.querySelectorAll('.day-header-item')];
        if(days.length)return days.map(day=>[...day.children].map(x=>x.textContent.trim()).join(' ')).join(' / ');
        const clone=cell.cloneNode(true);clone.querySelectorAll('[hidden],button:not(.av-detail):not(.team-detail-edit):not(.grid-week-toggle), .hourly-detail-toggle,.team-detail-missing').forEach(x=>x.remove());
        if(cell.querySelector('.team-detail-edit')?.textContent.trim()==='+')return '';
        const parts=[...clone.childNodes].filter(x=>x.nodeType!==1||!x.hidden).map(x=>x.textContent.trim()).filter(Boolean);
        const text=parts.join(' · '), numeric=text.replace(',', '.');
        return cell.tagName==='TD'&&/^-?\d+(?:[.,]\d+)?$/.test(text)?Number(numeric):text;
    };
    function snapshot(table){
        const rows=[...table.rows].filter(visible);
        const occupied=rows.map(()=>new Set());
        return rows.map((row,i)=>{
            let col=0;
            return [...row.cells].filter(visible).flatMap(cell=>{
                while(occupied[i].has(col))col++;
                // Daily slots are a single Excel cell with five values; reserve remaining span positions in the grid.
                const width=cell.colSpan, height=Math.min(cell.rowSpan||1,rows.length-i);
                for(let y=i;y<i+height;y++)for(let x=col;x<col+width;x++)occupied[y].add(x);
                const kind=cell.classList.contains('booking-type-ghost')?'ghost': ['red','yellow','green'].find(c=>cell.classList.contains('cell-'+c))||'';
                const header=cell.tagName==='TH'||row.parentElement.tagName==='THEAD';
                const item=[col,width,height,cellText(cell),header,kind]; col+=width;
                if(trigger.dataset.plan==='availability')return [item];
                if(item[0]>0){item[0]++;return [item];}
                if(width>1){item[1]++;return [item];}
                const identity=cell.querySelector('[data-plan-engagement]');
                if(identity || Object.hasOwn(cell.dataset,'exportClient')){
                    item[3]=identity?.dataset.name||cell.querySelector('.eng-link')?.textContent.trim()||'';
                    return [item,[1,1,height,identity?.dataset.client||cell.dataset.exportClient||'',header,kind]];
                }
                return [item,[1,1,height,header&&item[3]==='Engagement'?'Müşteri Adı':'',header,kind]].map((entry,index)=>{
                    if(index===0&&header&&entry[3]==='Engagement')entry[3]='Engagement Adı';return entry;
                });
            });
        });
    }
    function selection(mode){
        if(trigger.dataset.plan==='availability'){
            const people=[...document.querySelectorAll('#av-table [data-team-person-id]')].filter(r=>!r.hidden).map(r=>Number(r.dataset.teamPersonId));
            return {people};
        }
        const rows=[...document.querySelectorAll('tr[data-plan-id]')].filter(r=>!r.hidden);
        const pairs=rows.flatMap(row=>{const cell=row.querySelector('[data-person-id][data-engagement-id]');return cell?[[Number(cell.dataset.personId),Number(cell.dataset.engagementId)]]:[];});
        return {pairs};
    }
    trigger.addEventListener('click',async()=>{
        if(trigger.disabled)return;
        if(dailyDirty.size||saving||dailySaving||assignSaving){showToast('Excel’e aktarmadan önce açık değişiklikleri kaydet veya geri al.');return;}
        const mode=byId('team-view-mode')?.value||'plan';
        const scale=document.querySelector('[data-grid-scale]')?.value||'week';
        const tables=[...document.querySelectorAll('.gantt-table,.jobly-grid,.planner-util-grid')].filter(visible);
        if(!tables.length){showToast('Aktarılacak tablo yok.');return;}
        trigger.disabled=true;
        try{
            const sections=tables.map(t=>({title:t.closest('.category-section')?.querySelector('.category-header h2')?.textContent.trim()||'',rows:snapshot(t)}));
            const response=await fetch(trigger.dataset.url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({page:trigger.dataset.plan,unit:trigger.dataset.unit,mode,scale,sections,types:window.planVisibleBookingTypes?.(),...selection(mode)})});
            if(!response.ok){const err=await response.json().catch(()=>({}));throw Error(err.error||'Excel çıktısı oluşturulamadı.');}
            const url=URL.createObjectURL(await response.blob()), link=document.createElement('a');
            link.href=url;link.download='resource-plan.xlsx';document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),5000);
        }catch(error){showToast(error.message,4500);}finally{trigger.disabled=false;}
    });
});