// Local emulator driver. Captures PiP before the test closes, then restores the app.
const {spawn, execFile} = require('node:child_process');
const fs = require('node:fs/promises');
const path = require('node:path');
const {promisify} = require('node:util');
const run = promisify(execFile);
const flutter = process.argv[2] || 'flutter';
const adb = process.argv[3] || 'adb';
const device = process.argv[4] || 'emulator-5554';
const python = process.argv[5] || 'python';
const directory = path.resolve(__dirname, '.fixtures');
let inspection;
async function inspect() {
  await fs.mkdir(directory, {recursive: true});
  await new Promise(resolve => setTimeout(resolve, 1500));
  const screen = await run(adb, ['-s', device, 'exec-out', 'screencap', '-p'], {encoding: 'buffer', maxBuffer: 8 * 1024 * 1024, windowsHide: true});
  await fs.writeFile(path.join(directory, 'pip-acceptance.png'), screen.stdout);
  const before = await run(adb, ['-s', device, 'shell', 'dumpsys', 'activity', 'activities'], {windowsHide: true});
  const pinned = /mode=pinned/.test(before.stdout);
  const match = before.stdout.match(/mode=pinned[\s\S]*?mBounds=Rect\((\d+),\s*(\d+)\s*-\s*(\d+),\s*(\d+)\)/);
  await run(adb, ['-s', device, 'shell', 'am', 'start', '-n', 'app.qingying.qingying/.MainActivity'], {windowsHide: true});
  await fs.writeFile(path.join(directory, 'pip-acceptance.json'), JSON.stringify({timestamp: new Date().toISOString(), pinned, bounds: match?.slice(1).map(Number), restoredByDriver: true}, null, 2));
  if (!pinned) throw Error('Android activity was not pinned at capture time');
  if (!match) throw Error('PiP window bounds were unavailable');
  const verified = await run(python, [path.join(__dirname, 'verify-pip-frame.py'), path.join(directory, 'pip-acceptance.png'), path.join(directory, 'pip-acceptance.json')], {windowsHide: true});
  process.stdout.write(verified.stdout);
}
const args = ['test', 'integration_test/pip_test.dart', '-d', device, '--dart-define=PIP_VERIFY_RETURN=true'];
const child = process.platform === 'win32'
  ? spawn('cmd.exe', ['/d', '/c', flutter, ...args], {cwd: path.resolve(__dirname, '..'), windowsHide: true})
  : spawn(flutter, args, {cwd: path.resolve(__dirname, '..')});
child.stdout.on('data', data => {
  process.stdout.write(data);
  if (!inspection && data.toString().includes('PIP_ACCEPTANCE_READY')) {
    inspection = inspect();
    inspection.catch(error => { console.error(error.message); });
  }
});
child.stderr.on('data', data => process.stderr.write(data));
child.on('error', error => { console.error(error.message); process.exitCode = 1; });
child.on('close', async code => {
  try {
    if (!inspection) throw Error('PiP ready marker was not observed');
    await inspection;
    process.exitCode = code || 0;
  } catch (error) {
    console.error(error.message);
    process.exitCode = 1;
  }
});
