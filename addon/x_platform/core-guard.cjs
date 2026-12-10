// Runs inside the embedded Core process before it loads any application code.
const fs = require('node:fs');
const assert = require('node:assert/strict');

assert.equal(process.getuid(), 1000, 'Workspace must run as its non-root user');
assert.equal(process.env.WORKSPACE_HOST_PLATFORM, 'home-assistant');
assert.equal(process.env.CORE_DATA_PATH, '/data');
assert.ok(!('SUPERVISOR_TOKEN' in process.env) && !('HASSIO_TOKEN' in process.env));
assert.ok(!fs.existsSync('/homeassistant'), 'Home Assistant configuration must not be in the Workspace root');
assert.ok(!fs.existsSync('/opt/x-platform/adapter.py'), 'X Platform adapter must not be in the Workspace root');
assert.ok(fs.statSync('/data').isDirectory(), 'Workspace storage missing');
