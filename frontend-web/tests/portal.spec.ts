import {test,expect,type Page} from '@playwright/test';
const biz=(id:number)=>({id,nombre:'Negocio '+id,status:true,zona_horaria:'America/Tijuana',plan:{codigo:'free',nombre:'Free'}});
const ctx={usuario:{id:1},puede_portal:true,es_admin_sistema:false,negocios:[biz(1),biz(2)],sucursales:[{id:11,negocio:1,nombre:'Centro',status:true},{id:12,negocio:1,nombre:'Norte',status:true}],membresias:[1,2].map(id=>({id,negocio:biz(id),rol_comercio:'dueno',status:true,sucursal:null}))};
const metrics=(id:number)=>({desde:'2026-11-01',hasta:'2026-11-17',alcance:'negocio',sucursales:[11,12],visitas_validas:id*100,visitas_por_dia:[],clientes_unicos:10,clientes_recurrentes:4,puntos_otorgados:null,puntos_consumidos:null,cupones_emitidos:null,cupones_canjeados:2,tarjetas_completadas:null,top_recompensas:[],periodo_anterior:{desde:'2026-10-01',hasta:'2026-10-31',visitas_validas:80,clientes_unicos:8,clientes_recurrentes:3,puntos_otorgados:null,puntos_consumidos:null,cupones_emitidos:null,cupones_canjeados:1,tarjetas_completadas:null}});
const clients=(name:string)=>({count:45,page:1,page_size:20,results:[{id:1,nombre:name,apellido:'',correo:'audit@example.invalid',visitas:1,puntos:5,cupones:2,ultima_visita:null}]});
async function abrirGrupo(page:Page,label:string){
 const boton=page.getByRole('button',{name:label,exact:true});
 if(await boton.getAttribute('aria-expanded')==='false')await boton.click();
}
test.beforeEach(async({page})=>{
 await page.route('**/*',async route=>{
 const u=new URL(route.request().url());
 if(u.hostname!=='127.0.0.1'){await route.abort();return;}
 if(!u.pathname.startsWith('/api/')){await route.continue();return;}
 const id=Number(u.pathname.match(/negocios\/(\d+)/)?.[1]||1);
 let body:any={count:0,results:[]};
 if(u.pathname.endsWith('/perfil/'))body={id:1,correo:'owner@example.invalid'};
 if(u.pathname.endsWith('/contexto/'))body=ctx;
 if(u.pathname.endsWith('/metricas/'))body=metrics(id);
 if(u.pathname.endsWith('/primeros-pasos/'))body={completadas:5,total:5,disponibles:5,porcentaje:100,tareas:[{clave:'informacion',completada:true,disponible:true},{clave:'sucursal',completada:true,disponible:true},{clave:'programa',completada:true,disponible:true},{clave:'recompensa',completada:true,disponible:true},{clave:'visita',completada:true,disponible:true}]};
 if(u.pathname.endsWith('/actividad/'))body={count:0,results:[]};
 if(u.pathname.endsWith('/negocio/detalle/1/'))body={id:1,nombre:'Negocio 1',descripcion:null,direccion:'Centro',telefono:null,correo:'owner@example.invalid',logo_url:null,banner_url:null,slug:'negocio-1',zona_horaria:'America/Tijuana',qr_uuid:'fixture-business-qr',status:true,categoria:1};
 if(u.pathname.endsWith('/plan/'))body={negocio:id,plan:{codigo:'free',nombre:'Free'},limites:Object.fromEntries(['sucursales','tarjetas_sellos','recompensas','supervisores','empleados','programas_puntos'].map(k=>[k,{uso:1,limite:3,disponible:2,excedido:false}])),excedentes:[],caracteristicas:{},caracteristicas_implementadas:[]};
 if(u.pathname.endsWith('/clientes/'))body=clients(u.searchParams.get('buscar')||'Initial');
 if(['/dinamicas/listar/','/recompensas/listar/','/sucursales/listar/','/usuarios-negocio/listar/'].some(p=>u.pathname.endsWith(p))||u.pathname.endsWith('/invitaciones/')||u.pathname.endsWith('/alianzas/')||u.pathname.endsWith('/alianzas/descubrir/'))body=[];
 await route.fulfill({json:body});
 });
});
test('search debounce, safe continuity and obsolete responses',async({page})=>{
 await page.goto('/portal/negocio/1/clientes');await expect(page.getByRole('cell',{name:'Initial',exact:true})).toBeVisible();
 let release:any;let started:any;const held=new Promise(r=>started=r);
 await page.route('**/clientes/**',async route=>{
 const q=new URL(route.request().url()).searchParams.get('buscar');
 if(q==='a'){started();await new Promise(r=>release=r);}
 await route.fulfill({json:clients(q||'Initial')});
 });
 const input=page.getByPlaceholder('Cliente o correo');await input.fill('a');await held;
 await expect(page.getByRole('cell',{name:'Initial',exact:true})).toBeVisible();
 await input.fill('ab');await expect(page.getByRole('cell',{name:'ab',exact:true})).toBeVisible();release();
 await expect(page.getByRole('cell',{name:'a',exact:true})).toHaveCount(0);
});
test('changing business discards pending metrics and preserves branch on navigation',async({page})=>{
 await page.goto('/portal/negocio/1');await expect(page.locator('.portal-kpi strong').first()).toHaveText('100');
 let release:any;let started:any;const held=new Promise(r=>started=r);
 await page.route('**/negocios/1/metricas/**',async route=>{started();await new Promise(r=>release=r);await route.fulfill({json:metrics(1)});});
 await page.getByRole('button',{name:'Actualizar',exact:true}).click();await held;
 await page.locator('.portal-selector select').first().selectOption('2');
 await expect(page.locator('.portal-kpi strong').first()).toHaveText('200');release();
 await expect(page.locator('h1')).toHaveText('Negocio 2');await expect(page.locator('.portal-kpi strong').first()).toHaveText('200');
 await page.unroute('**/negocios/1/metricas/**');
 await page.goto('/portal/negocio/1?sucursal=11');await abrirGrupo(page,'Actividad');await page.getByRole('link',{name:'Visitas',exact:true}).click();
 await expect(page).toHaveURL(/visitas\?sucursal=11/);await expect(page.locator('.portal-filters select').first()).toHaveValue('11');
});
test('la navegación jerárquica conserva expansión, teclado y ruta activa',async({page})=>{
 await page.goto('/portal/negocio/1');
 const nav=page.getByRole('navigation',{name:'Navegación del portal'});
 await expect(nav.getByRole('link',{name:'Inicio'})).toHaveAttribute('aria-current','page');
 const actividad=nav.getByRole('button',{name:'Actividad'});
 await expect(actividad).toHaveAttribute('aria-expanded','false');
 await actividad.focus();await page.keyboard.press('Enter');
 await expect(actividad).toHaveAttribute('aria-expanded','true');
 await expect(nav.getByRole('link',{name:'Visitas'})).toBeVisible();
 await nav.getByRole('link',{name:'Visitas'}).click();
 await expect(page).toHaveURL(/\/visitas$/);
 await expect(actividad).toHaveAttribute('aria-expanded','true');
 await expect(nav.getByRole('link',{name:'Visitas'})).toHaveAttribute('aria-current','page');
 await nav.getByRole('link',{name:'Alianzas'}).click();
 await expect(page).toHaveURL(/\/alianzas$/);
 await expect(nav.getByRole('link',{name:'Alianzas'})).toHaveAttribute('aria-current','page');
 await page.goto('/portal/negocio/1/recompensas');
 await expect(nav.getByRole('button',{name:'Fidelización'})).toHaveAttribute('aria-expanded','true');
 await expect(nav.getByRole('link',{name:'Recompensas'})).toHaveAttribute('aria-current','page');
});
test('mobile drawer, responsive header and fonts',async({page})=>{
 await page.setViewportSize({width:320,height:568});
 await page.goto('/portal/negocio/1/clientes');await expect(page.locator('table')).toBeVisible();
 await page.evaluate(()=>document.fonts.ready);
 const cdp=await page.context().newCDPSession(page);await cdp.send('DOM.enable');await cdp.send('CSS.enable');
 const doc=await cdp.send('DOM.getDocument');const node=await cdp.send('DOM.querySelector',{nodeId:doc.root.nodeId,selector:'h1'});
 const fonts=await cdp.send('CSS.getPlatformFontsForNode',{nodeId:node.nodeId});
 expect(fonts.fonts.some((f:any)=>f.familyName.includes('Jakarta'))).toBe(true);
 expect(await page.evaluate(()=>document.documentElement.lang)).toBe('es-MX');
 expect(await page.evaluate(()=>document.querySelector('.portal-topbar')!.scrollWidth<=320)).toBe(true);
 const trigger=page.getByRole('button',{name:/^Abrir/});await trigger.click();
 const drawer=page.getByRole('dialog');await expect(drawer).toBeVisible();
 await page.getByRole('button',{name:/^Cerrar men/}).focus();await page.keyboard.press('Shift+Tab');
 await expect(page.getByRole('button',{name:/^Cerrar sesi/})).toBeFocused();
 await page.keyboard.press('Escape');await expect(trigger).toBeFocused();await expect(trigger).toHaveAttribute('aria-expanded','false');
 await page.setViewportSize({width:1440,height:1000});await page.goto('/portal/negocio/1');await expect(page.locator('.portal-kpi')).not.toHaveCount(0);
});
test('la barra superior se desplaza junto con la página',async({page})=>{
 await page.goto('/portal/negocio/1');
 const header=page.locator('.portal-topbar');
 await expect(header).toBeVisible();
 await expect(page.locator('h1')).toHaveCount(1);
 await expect.poll(()=>header.evaluate(el=>getComputedStyle(el).position)).toBe('static');
 await page.evaluate(()=>window.scrollTo(0,700));
 await expect.poll(()=>header.evaluate(el=>Math.round(el.getBoundingClientRect().top))).toBeLessThan(0);
});
test('all owner sections and public routes load',async({page})=>{
 const errors:string[]=[];page.on('pageerror',e=>errors.push(e.message));
 for(const route of ['','clientes','visitas','canjes','cupones','puntos','tarjetas','recompensas','alianzas','equipo','sucursales']){
 await page.goto('/portal/negocio/1/'+route);await expect(page.locator('h1')).toBeVisible();
 }
 for(const route of ['/','/about','/precios','/login','/registro','/recuperar']){await page.goto(route);await expect(page.locator('h1').first()).toBeVisible();}
 expect(errors).toEqual([]);
});

test('date changes do not reload plan and focus without permission changes does not reload metrics',async({page})=>{
 await page.goto('/portal/negocio/1');await expect(page.locator('.portal-kpi strong').first()).toHaveText('100');
 const calls:string[]=[];page.on('request',r=>{if(r.url().includes('/api/'))calls.push(r.url());});
 const metricsDone=page.waitForResponse(r=>r.url().includes('/metricas/'));
 await page.getByLabel('Desde',{exact:true}).fill('2026-11-02');await metricsDone;
 expect(calls.filter(u=>u.includes('/plan/'))).toHaveLength(0);
 calls.length=0;
 const contextDone=page.waitForResponse(r=>r.url().includes('/mi/contexto/'));
 await page.evaluate(()=>window.dispatchEvent(new Event('focus')));await contextDone;
 await page.waitForTimeout(100);
 expect(calls.filter(u=>u.includes('/metricas/'))).toHaveLength(0);
});

test('an invitation failure does not hide the independently loaded team',async({page})=>{
 await page.route('**/invitaciones/',route=>route.fulfill({status:500,json:{detail:'Invitations unavailable'}}));
 await page.goto('/portal/negocio/1/equipo');
 await expect(page.getByText(/No hay membres/)).toBeVisible();
});

test('Benef AI responde en el negocio actual y limpia el contexto al cambiarlo',async({page})=>{
 let payload:any=null;
 await page.route('**/negocios/*/benef-ai/chat/',async route=>{
  payload=JSON.parse(route.request().postData()||'{}');
  await route.fulfill({json:{answer:'Tuvimos 100 visitas válidas en el periodo.',tools_used:['metricas']}});
 });
 await page.goto('/portal/negocio/1');
 const trigger=page.getByRole('button',{name:'Benef AI'});
 await trigger.click();
 const dialog=page.getByRole('dialog',{name:'Benef AI'});
 await expect(dialog).toBeVisible();
 await expect(dialog.getByText('Pregunta por tu negocio')).toBeVisible();
 const input=dialog.getByLabel('Mensaje para Benef AI');
 await input.fill('¿Cuántas visitas tuvimos?');
 await input.press('Enter');
 await expect(dialog.getByText('Tuvimos 100 visitas válidas en el periodo.')).toBeVisible();
 await expect(dialog.getByText('Consultó: métricas.')).toBeVisible();
 expect(payload?.message).toBe('¿Cuántas visitas tuvimos?');
 expect(payload?.history).toEqual([]);

 await page.locator('#portal-portallayout-1').selectOption('2');
 await expect(page.locator('h1')).toHaveText('Negocio 2');
 await expect(page.getByRole('dialog',{name:'Benef AI'}).getByText('Pregunta por tu negocio')).toBeVisible();
 await expect(page.getByText('Tuvimos 100 visitas válidas en el periodo.')).toHaveCount(0);
 await page.keyboard.press('Escape');
 await expect(trigger).toHaveAttribute('aria-expanded','false');
 await expect(trigger).toBeFocused();
});

test('Benef AI es usable en móvil',async({page})=>{
 await page.setViewportSize({width:360,height:640});
 await page.goto('/portal/negocio/1');
 await page.getByRole('button',{name:'Benef AI'}).click();
 const dialog=page.getByRole('dialog',{name:'Benef AI'});
 await expect(dialog).toBeVisible();
 const box=await dialog.boundingBox();
 expect(box?.width).toBeLessThanOrEqual(360.5);
 expect(await page.evaluate(()=>document.body.style.overflow)).toBe('hidden');
 await page.getByRole('button',{name:'Cerrar Benef AI'}).click();
 expect(await page.evaluate(()=>document.body.style.overflow)).not.toBe('hidden');
});


for(const next of ['//attacker.example.invalid','/\\attacker.example.invalid']){
 test('login rejects unsafe return path '+JSON.stringify(next),async({page})=>{
 let external=false;page.on('request',request=>{if(new URL(request.url()).hostname==='attacker.example.invalid')external=true;});
 await page.goto('/login?next='+encodeURIComponent(next));
 await page.waitForTimeout(350);
 expect(external).toBe(false);
 expect(new URL(page.url()).hostname).toBe('127.0.0.1');
 await expect(page.locator('.portal-kpi strong').first()).toHaveText('100');
 });
}

test('portal fits mobile tablet and desktop with long identity text and both brand fonts',async({page})=>{
 await page.route('**/perfil/',route=>route.fulfill({json:{id:1,correo:'owner-with-a-long-business-email-address@example.invalid'}}));
 const scoped=structuredClone(ctx);scoped.negocios[0].nombre='Negocio con un nombre comercial extenso para verificar el encabezado';
 scoped.membresias[0].negocio.nombre=scoped.negocios[0].nombre;
 await page.route('**/contexto/',route=>route.fulfill({json:scoped}));
 await page.goto('/portal/negocio/1/clientes');await expect(page.locator('table')).toBeVisible();
 await page.evaluate(()=>document.fonts.ready);
 const cdp=await page.context().newCDPSession(page);await cdp.send('DOM.enable');await cdp.send('CSS.enable');
 const doc=await cdp.send('DOM.getDocument');
 for(const [selector,family] of [['h1','Jakarta'],['.portal-page-head p','Inter']]){
  const node=await cdp.send('DOM.querySelector',{nodeId:doc.root.nodeId,selector});
  const fonts=await cdp.send('CSS.getPlatformFontsForNode',{nodeId:node.nodeId});
  expect(fonts.fonts.some((font:any)=>font.familyName.includes(family))).toBe(true);
 }
 for(const width of [320,390,768,860,861,1440]){
  await page.setViewportSize({width,height:768});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  expect(await page.locator('.portal-topbar').evaluate(el=>el.scrollWidth<=el.clientWidth)).toBe(true);
 }
});
