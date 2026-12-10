import assert from 'node:assert/strict';
import fs from 'node:fs';
import { currentHostPlatform, assertPackageHost } from '/app/runtime/host_platform.js';

let ready = false;
for (let i = 0; i < 180; i++) {
  try {
    const response = await fetch('http://127.0.0.1:3000/health', { signal: AbortSignal.timeout(2000) });
    const body = await response.json();
    if (response.ok && body.ok === true && body.service === 'workspace-core') {
      ready = true;
      break;
    }
  } catch {}
  await new Promise(resolve => setTimeout(resolve, 500));
}
assert.ok(ready, 'Embedded Core did not become healthy');
assert.doesNotThrow(() => assertPackageHost({ platforms: ['home-assistant'] }));
assert.throws(() => assertPackageHost({ platforms: ['standalone'] }));
assert.equal(currentHostPlatform(), 'home-assistant');
assert.equal((await fetch('http://127.0.0.1:3000/login')).status, 200);
assert.equal((await fetch('http://127.0.0.1:8099/')).status, 403, 'Launcher must reject direct access');

const core = fs.readdirSync('/proc').filter(p => /^\d+$/.test(p)).find(pid => {
  try {
    return fs.readFileSync('/proc/' + pid + '/cmdline', 'utf8').split('\0').includes('runtime/core-server.js');
  } catch {
    return false;
  }
});
assert.ok(core, 'Core process was not found');
const env = fs.readFileSync('/proc/' + core + '/environ', 'utf8').split('\0');
assert.ok(env.includes("WORKSPACE_HOST_PLATFORM=home-assistant"));
assert.ok(!env.some(value => /^(SUPERVISOR_TOKEN|HASSIO_TOKEN)=/.test(value)));
assert.match(fs.readFileSync('/proc/' + core + '/status', 'utf8'), /Uid:\s+1000\s/);
assert.ok(fs.existsSync('/homeassistant/custom_components/extaas_com/manifest.json'), 'X Entities was not copied');
const marker = '/data/workspace/.x-platform-acceptance';
if (process.argv[2] === 'after-restart') assert.equal(fs.readFileSync(marker, 'utf8'), 'synthetic-persistence');
else fs.writeFileSync(marker, 'synthetic-persistence', { mode: 0o600 });
console.log('Embedded Workspace, X Entities copy, isolation, restart and persistent data accepted.');
