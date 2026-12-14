import { test } from 'node:test'
import assert from 'node:assert/strict'
import { WifiPrinterTransport } from '../lib/wifi-printer-transport'
import { parsePositionReport } from '../lib/web-serial-printer-transport'

class Socket {
  static OPEN = 1
  static instances: Socket[] = []
  readyState = 0
  sent: { type: string; id?: number; text?: string }[] = []
  onopen: (() => void) | null = null
  onmessage: ((event: { data: string }) => void) | null = null
  onerror: (() => void) | null = null
  onclose: (() => void) | null = null
  constructor(readonly url: string) { Socket.instances.push(this) }
  send(raw: string) { this.sent.push(JSON.parse(raw)) }
  open() { this.readyState = 1; this.onopen?.() }
  rx(data: unknown) { this.onmessage?.({ data: JSON.stringify(data) }) }
  close() { this.readyState = 3; this.onclose?.() }
}

async function rig(protocol = 'http:') {
  Object.defineProperty(globalThis, 'window', { configurable: true, value: { location: { protocol, host: '192.168.0.254' } } })
  Object.defineProperty(globalThis, 'WebSocket', { configurable: true, value: Socket })
  Socket.instances = []
  const transport = new WifiPrinterTransport()
  const messages: any[] = []
  transport.subscribe((message) => messages.push(message))
  await transport.connect()
  const socket = Socket.instances[0]
  if (socket) { socket.open(); socket.rx({ type: 'status', protocol: 3, ready: true }) }
  return { transport, socket, messages }
}

test('WiFi requires a ready bridge and uses the local origin', async () => {
  const { transport, socket, messages } = await rig()
  assert.equal(socket.url, 'ws://192.168.0.254/ws')
  assert.deepEqual(socket.sent[0], { type: 'hello', protocol: 3 })
  assert.ok(messages.some((m) => m.kind === 'connection' && m.state === 'connected'))
  socket.rx({ type: 'status', protocol: 3, ready: false, reason: 'Mega reiniciado' })
  assert.equal(messages.filter((m) => m.kind === 'connection').at(-1).state, 'waiting-marlin')
  await transport.disconnect()
})

test('accepted and raw ok never complete a tracked command', async () => {
  const { transport, socket, messages } = await rig()
  let done = false
  const ack = transport.sendTracked('G1 X10', {}).then(() => { done = true })
  const id = socket.sent.at(-1)!.id
  socket.rx({ type: 'accepted', id }); socket.rx({ type: 'written', id, line: 3, text: 'N3 G1 X10*82' })
  socket.rx({ type: 'rx', text: 'ok' })
  await Promise.resolve(); assert.equal(done, false)
  socket.rx({ type: 'ack', id }); await ack
  assert.equal(done, true)
  assert.ok(messages.some((m) => m.kind === 'queue' && m.pendingMovementCount === 0 && m.ack?.wasMovement))
  await transport.disconnect()
})

test('sendCommand resolves on receipt, but stays pending until private ACK', async () => {
  const { transport, socket } = await rig()
  const accepted = transport.sendCommand('M400', { pauseMarker: 'M400' })
  const id = socket.sent.at(-1)!.id
  socket.rx({ type: 'accepted', id }); await accepted
  assert.equal(transport.isIdle(), false)
  socket.rx({ type: 'ack', id }); assert.equal(transport.isIdle(), true)
  await transport.disconnect()
})

test('drop interrupts pending work and never replays it on reconnect', async () => {
  const { transport, socket } = await rig()
  const command = transport.sendTracked('G1 X10')
  const rejected = assert.rejects(command, /WiFi perdida/)
  socket.rx({ type: 'accepted', id: socket.sent.at(-1)!.id })
  socket.close(); await rejected
  await transport.requestAndConnect()
  const next = Socket.instances.at(-1)!
  next.open(); next.rx({ type: 'status', protocol: 3, ready: true })
  assert.equal(next.sent.filter((m) => m.type === 'command').length, 0)
  await transport.disconnect()
})

test('M112 bypasses accepted but unacknowledged motion', async () => {
  const { transport, socket } = await rig()
  const movement = transport.sendTracked('G1 X10')
  const rejected = assert.rejects(movement, /Parada solicitada/)
  socket.rx({ type: 'accepted', id: socket.sent.at(-1)!.id })
  const stop = transport.sendCommand('M112')
  assert.equal(socket.sent.at(-1)!.text, 'M112')
  socket.rx({ type: 'accepted', id: socket.sent.at(-1)!.id })
  await stop; await rejected; await transport.disconnect()
})

test('invalid and overlong commands never reach WiFi', async () => {
  const { transport, socket } = await rig()
  await assert.rejects(transport.sendCommand('G1 X1\nG1 X2'))
  await assert.rejects(transport.sendCommand('M117 ' + 'a'.repeat(74)))
  await assert.rejects(transport.sendCommand('N1 G1 X1*1'))
  assert.equal(socket.sent.filter((m) => m.type === 'command').length, 0)
  await transport.disconnect()
})

test('HTTPS does not attempt a blocked plaintext WebSocket', async () => {
  const { transport, messages } = await rig('https:')
  assert.equal(Socket.instances.length, 0)
  assert.ok(messages.some((m) => m.entry?.content.includes('dirección HTTP')))
  await transport.disconnect()
})

test('position parsing ignores step counts and keeps real coordinates', () => {
  assert.equal(parsePositionReport('Count X:800 Y:900 Z:1000'), null)
  assert.deepEqual(parsePositionReport('X:12.3 Y:-4.5 Z:6 Count X:800 Y:900 Z:1000'), { x: 12.3, y: -4.5, z: 6 })
})

test('legacy file tags are refused without a network command', async () => {
  const { transport, socket } = await rig()
  await assert.rejects(transport.sendCommand('G1 X1', { jobTag: 'file' }), /no carga archivos/)
  assert.equal(socket.sent.filter(m => m.type === 'command').length, 0)
  await transport.disconnect()
})

test('a fault during initial connection is shown as an error, not endless connecting', async () => {
  const { transport, socket, messages } = await rig()
  socket.rx({ type: 'status', protocol: 3, ready: false, stage: 'fault', reason: 'UART error' })
  assert.equal(messages.filter((m) => m.kind === 'connection').at(-1).state, 'error')
  assert.ok(messages.some((m) => m.kind === 'bridge' && m.detail === 'UART error'))
  await transport.disconnect()
})

test('shared status exposes the global queue and real position to a late client', async () => {
  const { transport, socket, messages } = await rig()
  socket.rx({ type: 'status', protocol: 3, ready: true, clientId: 20, bootId: 1, generation: 0,
    clients: 3, movements: 4, position: 'X:12 Y:34 Z:56', sdPrinting: true, sdDone: 20, sdTotal: 100 })
  assert.ok(messages.some((m) => m.kind === 'queue' && m.pendingMovementCount === 4))
  assert.ok(messages.some((m) => m.kind === 'bridge' && m.clients === 3 && m.sdPrinting))
  assert.ok(messages.some((m) => m.kind === 'position' && m.position.x === 12))
  await transport.disconnect()
})

test('a stale ready packet cannot clear a locally requested emergency', async () => {
  const { transport, socket, messages } = await rig()
  const status = { type: 'status', protocol: 3, ready: true, bootId: 9, generation: 0, emergency: false }
  socket.rx(status)
  const stop = transport.sendCommand('M112'); const id = socket.sent.at(-1)!.id
  socket.rx({ type: 'accepted', id }); await stop
  socket.rx(status)
  assert.equal(messages.filter((m) => m.kind === 'bridge').at(-1).emergency, true)
  socket.rx({ ...status, ready: false, stage: 'fault', emergency: true })
  assert.equal(messages.filter((m) => m.kind === 'bridge').at(-1).emergency, true)
  socket.rx({ ...status, ready: false, stage: 'boot', generation: 1, emergency: true })
  socket.rx({ ...status, generation: 1 })
  assert.equal(messages.filter((m) => m.kind === 'bridge').at(-1).emergency, false)
  await transport.disconnect()
})

test('a jog batch is one network message with one receipt per command', async () => {
  const { transport, socket } = await rig()
  const sent = transport.sendBatch(['G91', 'G0 X1', 'G90', 'M114'])
  const batch = socket.sent.at(-1)! as any
  assert.equal(batch.type, 'batch'); assert.deepEqual(batch.texts, ['G91', 'G0 X1', 'G90', 'M114'])
  for (let i = 0; i < 4; i++) socket.rx({ type: 'accepted', id: batch.id + i })
  await sent
  assert.equal(socket.sent.filter((m) => m.type === 'command').length, 0)
  await transport.disconnect()
})

test('global transmissions are logged once; unrelated ACK IDs do not complete a command', async () => {
  const { transport, socket, messages } = await rig()
  let done = false
  const ack = transport.sendTracked('M119').then(() => { done = true })
  const id = socket.sent.at(-1)!.id
  socket.rx({ type: 'accepted', id }); socket.rx({ type: 'written', id, text: 'M119' })
  socket.rx({ type: 'tx', origin: 10, text: 'M119' }); socket.rx({ type: 'ack', id: id! + 99 })
  await Promise.resolve(); assert.equal(done, false)
  socket.rx({ type: 'ack', id }); await ack
  assert.equal(messages.filter((m) => m.entry?.direction === 'TX' && m.entry.content === 'M119').length, 1)
  await transport.disconnect()
})

test('camera association is independent of Marlin readiness', async () => {
  const { transport, socket, messages } = await rig()
  socket.rx({ type: 'status', protocol: 3, ready: false, stage: 'fault', cameraAssociated: true, cameraUrl: 'http://192.168.0.31/capture', phones: 5, phoneLimit: 5 })
  const message = messages.filter(m => m.kind === 'bridge').at(-1)
  assert.equal(message.cameraAssociated, true); assert.equal(message.phones, 5)
  assert.equal(message.phoneLimit, 5)
  assert.equal(messages.filter(m => m.kind === 'connection').at(-1).state, 'error')
  socket.rx({ type: 'job', owner: 10, job: { state: 'printing' } })
  assert.equal(messages.some(m => m.kind === 'remoteJob'), false)
  await transport.disconnect()
})

test('a joining client does not change firmware line numbering or send M110', async () => {
  const { transport, socket } = await rig()
  assert.equal(socket.sent.filter((m) => m.type === 'command').length, 0)
  assert.equal(socket.sent.some((m) => m.text?.startsWith('M110')), false)
  await transport.disconnect()
})

test('shared machine intents have private receipts and share the command ID sequence', async () => {
  const { transport, socket } = await rig()
  socket.rx({ type: 'status', protocol: 3, ready: true, machineControls: true })
  let completed = false
  const pause = transport.sendMachineControl('pause').then(() => { completed = true })
  assert.deepEqual(socket.sent.at(-1), { type: 'control', id: 1, action: 'pause' })
  socket.rx({ type: 'ack', id: 1 }); await Promise.resolve(); assert.equal(completed, false)
  socket.rx({ type: 'controlAccepted', id: 1 }); await pause
  assert.equal(transport.isIdle(), true)
  const ordinary = transport.sendCommand('M119')
  assert.equal(socket.sent.at(-1)!.id, 2)
  socket.rx({ type: 'accepted', id: 2 }); await ordinary
  await transport.disconnect()
})

test('a known pause can be resumed while the initial Marlin identity is blocked', async () => {
  const { transport, socket, messages } = await rig()
  socket.rx({ type: 'status', protocol: 3, ready: false, stage: 'probe', machineControls: true,
    pausePhase: 'paused', paused: true })
  assert.equal(messages.filter(m => m.kind === 'bridge').at(-1).pausePhase, 'paused')
  await assert.rejects(transport.sendMachineControl('pause'), /no está listo/)
  const resume = transport.sendMachineControl('resume')
  const id = socket.sent.at(-1)!.id
  socket.rx({ type: 'controlAccepted', id }); await resume
  await transport.disconnect()
})

test('control rejection and connection loss never replay a pause intent', async () => {
  const { transport, socket } = await rig()
  await assert.rejects(transport.sendMachineControl('pause'), /firmware a 3.0/)
  socket.rx({ type: 'status', protocol: 3, ready: true, machineControls: true })
  const pause = transport.sendMachineControl('pause')
  const rejected = assert.rejects(pause, /Cola llena/)
  socket.rx({ type: 'controlRejected', id: socket.sent.at(-1)!.id, text: 'Cola llena' }); await rejected
  const resume = transport.sendMachineControl('resume')
  const lost = assert.rejects(resume, /WiFi perdida/); socket.close(); await lost
  await transport.requestAndConnect(); const next = Socket.instances.at(-1)!
  next.open(); next.rx({ type: 'status', protocol: 3, ready: true, machineControls: true })
  assert.equal(next.sent.filter(m => m.type === 'control').length, 0)
  await transport.disconnect()
})

test('console loss under saturation is visible and is not a fabricated command failure', async () => {
  const { transport, socket, messages } = await rig()
  const status = { type: 'status', protocol: 3, ready: true, clientId: 5, droppedConsoleLines: 3 }
  socket.rx(status); socket.rx(status)
  assert.equal(messages.filter(m => m.entry?.content.includes('líneas de consola omitidas')).length, 1)
  assert.equal(messages.filter(m => m.kind === 'connection').at(-1).state, 'connected')
  await transport.disconnect()
})

test('console modes retain the full WiFi trace and keep explicit queries, startup and warnings in Normal', async () => {
  const { transport, socket, messages } = await rig()
  try {
    const show = (type: string, text: string, consoleNormal: boolean) => {
      socket.rx({ type, text, consoleNormal })
      return messages.filter(m => m.kind === 'console').at(-1).entry
    }
    assert.equal(show('tx', 'M114', false).visibleInNormal, false)
    assert.equal(show('rx', 'X:-99999 Y:12 Z:-3', false).visibleInNormal, false)
    assert.deepEqual(messages.filter(m => m.kind === 'position').at(-1).position, { x: -99999, y: 12, z: -3 })
    assert.equal(show('rx', 'ok', false).visibleInNormal, false)
    assert.equal(show('tx', 'M114', true).visibleInNormal, true)
    assert.equal(show('rx', 'X:-99999 Y:12 Z:-3', true).visibleInNormal, true)
    assert.equal(show('rx', 'ok', true).visibleInNormal, true)
    assert.equal(show('rx', 'echo:busy: processing', true).visibleInNormal, false)
    assert.equal(show('historyRx', 'Warning: sensor', false).visibleInNormal, true)
    assert.equal(show('historyRx', 'start', false).visibleInNormal, true)
    const previous = show('historyRx', 'Not SD printing', false)
    assert.equal(previous.content, '[Anterior] Not SD printing')
    assert.equal(previous.visibleInNormal, false)
    const automatic = transport.sendCommand('M27 C', { consoleOrigin: 'internal' })
    const query = socket.sent.at(-1)!
    assert.equal('consoleSync' in query && query.consoleSync, true)
    socket.rx({ type: 'accepted', id: query.id }); await automatic
    const manual = transport.sendCommand('M27 C')
    const command = socket.sent.at(-1)!
    assert.equal('consoleSync' in command, false)
    socket.rx({ type: 'accepted', id: command.id }); await manual
  } finally {
    await transport.disconnect()
  }
})

test('a stalled handshake is replaced even without a close notification', async t => {
  t.mock.timers.enable({ apis: ['Date','setTimeout','setInterval'], now: 20000 })
  const { transport, socket } = await rig()
  try {
    socket.close()
    await transport.requestAndConnect()
    const stalled = Socket.instances.at(-1)!
    stalled.close = () => { stalled.readyState = 2 }
    t.mock.timers.tick(9000)
    t.mock.timers.tick(3500)
    const next = Socket.instances.at(-1)!
    assert.notEqual(next, stalled)
    stalled.open()
    assert.equal(stalled.sent.length, 0)
    next.open()
    assert.deepEqual(next.sent, [{ type: 'hello', protocol: 3 }])
  } finally { await transport.disconnect() }
})

test('error and late close events cannot break the new connection or duplicate retries', async t => {
  t.mock.timers.enable({ apis: ['Date','setTimeout','setInterval'], now: 20000 })
  const { transport, socket, messages } = await rig()
  try {
    socket.close = () => { socket.readyState = 2 }
    socket.onerror?.()
    assert.equal(messages.filter(m => m.kind === 'connection').at(-1).state, 'disconnected')
    t.mock.timers.tick(3100)
    const next = Socket.instances.at(-1)!
    assert.notEqual(next, socket)
    next.open()
    next.rx({ type: 'status', protocol: 3, ready: true })
    socket.onclose?.()
    socket.rx({ type: 'status', protocol: 3, ready: false })
    t.mock.timers.tick(3500)
    assert.equal(Socket.instances.length, 2)
    assert.equal(messages.filter(m => m.kind === 'connection').at(-1).state, 'connected')
  } finally { await transport.disconnect() }
})

test('pongs never substitute for a fresh bridge status and a lost command is not replayed', async t => {
  t.mock.timers.enable({ apis: ['Date','setTimeout','setInterval'], now: 20000 })
  const { transport, socket } = await rig()
  try {
    const sent = transport.sendCommand('M119')
    socket.rx({ type: 'accepted', id: socket.sent.at(-1)!.id })
    await sent
    for (let i=0;i<8;i++) { socket.rx({ type:'pong' }); t.mock.timers.tick(2000) }
    t.mock.timers.tick(3500)
    const next = Socket.instances.at(-1)!
    assert.notEqual(next, socket)
    next.open(); next.rx({ type:'status', protocol:3, ready:true })
    assert.equal(next.sent.filter(m => m.type === 'command').length, 0)
    assert.equal(transport.isIdle(), true)
  } finally { await transport.disconnect() }
})

test('a command receipt timeout releases pending promises even if close hangs', async t => {
  t.mock.timers.enable({ apis: ['Date','setTimeout','setInterval'], now: 20000 })
  const { transport, socket } = await rig()
  try {
    socket.close = () => { socket.readyState = 2 }
    const result = assert.rejects(transport.sendTracked('M114'), /WiFi perdida/)
    t.mock.timers.tick(7100)
    assert.equal(transport.isIdle(), true)
    await result
  } finally { await transport.disconnect() }
})

test('lost connection never restores stale coordinates and driver faults remain visible', async () => {
  const { transport, socket, messages } = await rig()
  try {
    socket.rx({type:'status',protocol:3,ready:false,stage:'fault',position:'X:50 Y:34 Z:7',reason:'Error driver X1'})
    assert.equal(messages.filter(m=>m.kind==='position').length,0)
    for (const key of ['X1','X2','Z1','Z2']) {
      socket.rx({type:'rx',text:'Error driver '+key,consoleNormal:false})
      assert.equal(messages.filter(m=>m.kind==='console').at(-1).entry.visibleInNormal,true)
    }
  } finally { await transport.disconnect() }
})

test('foreground reconnects a stale mobile session once, never after explicit disconnect', async t => {
  t.mock.timers.enable({ apis: ['Date','setTimeout','setInterval'], now: 20000 })
  const { transport, socket } = await rig()
  try {
    t.mock.timers.setTime(50000)
    transport.foreground()
    transport.foreground()
    const next = Socket.instances.at(-1)!
    assert.notEqual(next, socket)
    assert.equal(Socket.instances.length,2)
    next.open()
    assert.deepEqual(next.sent,[{type:'hello',protocol:3}])
    await transport.disconnect()
    transport.foreground(); t.mock.timers.tick(30000)
    assert.equal(Socket.instances.length,2)
  } finally { await transport.disconnect() }
})

test('manual steps match the desktop controller',async()=>{
  const { STEPS } = await import('../lib/printer-types')
  assert.deepEqual(STEPS,[1,10,100,1000])
})
