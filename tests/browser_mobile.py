"""Optional UI tests using a simulated printer and the published SPIFFS assets.

Install aiohttp and playwright in the test environment, then install its
Chromium/WebKit browsers. Nothing is installed on the camera computer.
"""
import asyncio, json, mimetypes, re, os
from pathlib import Path
from aiohttp import web
from playwright.async_api import async_playwright
ROOT = Path(__file__).resolve().parents[1]
assets = ROOT / "c3/firmware/web"
state={'stage':'ready','ready':True,'reason':'','generation':1,'emergency':False}
sent=[]; sessions=[]; errors=[]
async def view(req):
    if req.path=='/ws':
        ws=web.WebSocketResponse()
        await ws.prepare(req)
        sessions.append(ws)
        c=len(sessions)
        async def status():
            await ws.send_json(dict(type='status',protocol=3,version='4.1.5-direct',phones=1,clients=1,phoneLimit=5,bootId=5666,clientId=c,machineControls=True,position="X:12.34 Y:8.01 Z:6.40",**state))
        async def periodic():
            try:
                while not ws.closed:
                    await asyncio.sleep(.5)
                    if not ws.closed: await status()
            except ConnectionError: pass
        job=asyncio.create_task(periodic())
        try:
            async for msg in ws:
                m=msg.json();sent.append(m)
                if m['type']=='hello':await status()
                elif m['type']=='ping':await ws.send_json({'type':'pong'})
                elif m['type']=='batch':
                    for i,text in enumerate(m['texts']):await ws.send_json({'type':'accepted','id':m['id']+i})
                elif m['type']=='command' and m['text']=='M112':
                    await ws.send_json({'type':'accepted','id':m['id']})
                    state.update(ready=False,emergency=True,stage='fault',reason='M112 enviado. Reiniciar Mega para recuperar')
                    await status()
        finally: job.cancel()
        return ws
    if req.path=='/api/camera':return web.json_response(dict(available=False))
    name='index.html' if req.path=='/' else req.path.lstrip('/')
    f=assets/name
    if not f.resolve().is_relative_to(assets.resolve()):raise web.HTTPNotFound()
    headers={'Connection':'close','Content-Type':mimetypes.guess_type(name)[0] or 'application/octet-stream'}
    if not f.is_file(): f=Path(str(f)+'.gz');headers['Content-Encoding']='gzip'
    if not f.is_file():raise web.HTTPNotFound()
    return web.Response(body=f.read_bytes(),headers=headers)
async def test(p,engine,url):
    global state
    sent.clear();sessions.clear()
    state=dict(stage='ready',ready=True,reason='',generation=1,emergency=False)
    options = {'headless': True}
    if os.environ.get('BROWSER_PATH'):
        options['executable_path'] = os.environ['BROWSER_PATH']
    browser = await engine.launch(**options)
    try:
        context=await browser.new_context(viewport={'width':360,'height':740},device_scale_factor=1,is_mobile=True,has_touch=True,service_workers='block')
        page=await context.new_page()
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.set_default_timeout(6500)
        await page.goto(url)
        await page.get_by_text("Conectada",exact=True).wait_for()
        assert await page.get_by_role('radio').all_text_contents()==['1','10','100','1000']
        assert await page.get_by_role('radio',checked=True).inner_text()=='10'
        assert await page.get_by_label("Posición eje X").inner_text()=='12.34'
        await page.get_by_role('radio',name='1000',exact=True).tap()
        await page.get_by_label('Mover eje X en sentido positivo').tap()
        await asyncio.sleep(.2)
        batches=[m for m in sent if m['type']=='batch']
        assert len(batches)==1 and batches[0]['texts']==['G91','G0 X1000','G90','M114'],batches
        print(engine.name,'OK SPIFFS assets, default 10 and simulated batch +1000')
        await sessions[-1].close()
        await page.get_by_text(re.compile('Sin conexión con la C3')).wait_for()
        assert await page.get_by_label('Mover eje X en sentido positivo').is_disabled()
        await page.get_by_text('Conectada',exact=True).wait_for()
        assert len(sessions)==2 and len([m for m in sent if m['type']=='batch'])==1
        state.update(ready=False,stage='fault',reason='Error driver X1')
        await page.get_by_text("C3 conectada · error de Marlin",exact=True).wait_for()
        assert await page.get_by_label('Posición eje X').inner_text()=='--.--'
        assert await page.get_by_label('Mover eje X en sentido positivo').is_disabled()
        print(engine.name,'OK automatic reconnect without replay, fault recognition and controls locked')
        await page.get_by_role('button',name='Consola',exact=True).tap()
        await sessions[-1].send_json(dict(type='rx',text='Error driver Z2',consoleNormal=False))
        await sessions[-1].send_json(dict(type='tx',text='M154 S1',consoleNormal=False))
        await page.get_by_text('Error driver Z2',exact=True).wait_for()
        assert await page.get_by_text('M154 S1',exact=True).count()==0
        assert 'C3 v4.1.5-direct' in await page.locator('main').inner_text()
        await page.get_by_role('button',name='Diagnóstico',exact=True).tap()
        await page.get_by_text('M154 S1',exact=True).wait_for()
        state.update(ready=True,stage='ready',reason='',generation=2)
        await page.get_by_role('button',name='Movimiento',exact=True).tap()
        await page.get_by_text('Conectada',exact=True).wait_for()
        stop=page.get_by_role('button',name=re.compile('Parada de emergencia'))
        box=await stop.bounding_box()
        assert box['y']+box['height']<740
        await stop.tap();await asyncio.sleep(.22)
        assert not [m for m in sent if m.get('text')=='M112']
        await page.mouse.move(box['x']+box['width']/2,box['y']+box['height']/2)
        await page.mouse.down()
        await asyncio.sleep(.72)
        assert not [m for m in sent if m.get('text')=='M112']
        await asyncio.sleep(.65);await page.mouse.up()
        assert len([m for m in sent if m.get('text')=='M112'])==1
        assert await page.get_by_label('Mover eje X en sentido positivo').is_disabled()
        assert not errors,errors
        print(engine.name,'OK console modes, driver warnings and one deliberate emergency only')
    except Exception:
        print((await page.locator('body').inner_text())[:780],sent[-7:], errors)
        raise
    finally: await browser.close()
async def main():
    app=web.Application();app.router.add_get('/{tail:.*}',view)
    runner=web.AppRunner(app);await runner.setup()
    site=web.TCPSite(runner,'127.0.0.1',0);await site.start()
    url='http://127.0.0.1:'+str(site._server.sockets[0].getsockname()[1])
    try:
        async with async_playwright() as p:
            engines = os.environ.get('BROWSER_ENGINES', 'chromium,webkit').split(',')
            for name in engines:
                if name not in ('chromium', 'webkit'):
                    raise ValueError('BROWSER_ENGINES accepts chromium and webkit')
                await test(p, getattr(p, name), url)
    finally:await runner.cleanup()
if __name__ == '__main__':
    asyncio.run(main())
