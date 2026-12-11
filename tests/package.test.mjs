import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
const root = new URL('../', import.meta.url);
const read = path => readFileSync(new URL(path, root), 'utf8');

test('X Platform is the sole add-on, embedding Core and declaring native discovery', () => {
  const x = read('addon/x_platform/config.yaml');
  assert.match(x, /^slug: x_platform$/m);
  assert.match(x, /type: homeassistant_config\s+read_only: false/);
  assert.match(x, /type: addon_config\s+read_only: false\s+path: \/srv\/workspace\/data/);
  assert.match(x, /^ingress: true$/m);
  assert.match(x, /^panel_admin: true$/m);
  assert.match(x, /webui: http:\/\/\[HOST\]:\[PORT:3000\]\/login/);
  assert.match(x, /^  3000\/tcp: 3012$/m);
  assert.match(x, /discovery:\s+- extaas_com/);
  assert.match(x, /^homeassistant_api: false$/m);
  assert.match(x, /^hassio_api: false$/m);
  assert.doesNotMatch(x, /^(host_network|privileged|docker_api|full_access):/m);
  assert.match(x, /^  - aarch64$/m);
  assert.match(x, /^  - amd64$/m);
  assert.match(read('addon/x_platform/Dockerfile'), /^ARG CORE_IMAGE=ghcr.io\/osauhing-x\/workspace-core:latest$/m);
  assert.match(read('addon/x_platform/runtime.py'), /"chroot", str\(CORE_ROOT\), "\/sbin\/su-exec", "node:node"/);
  for (const retired of ['X', 'workspace', 'addon/workspace_core', 'applications', 'packaging/rtsp_to_onvif']) {
    assert.equal(existsSync(new URL(retired, root)), false);
  }
});

test('native HA manifest and host-limited Workspace manifest remain separate', () => {
  const m = JSON.parse(read('integrations/x_entities/manifest.json'));
  const n = JSON.parse(read('integrations/x_entities/custom_components/extaas_com/manifest.json'));
  assert.equal(m.kind, 'integration');
  assert.deepEqual(m.platforms, ['home-assistant']);
  assert.equal(n.domain, 'extaas_com');
  assert.equal(n.name, 'X Entities');
  assert.equal(n.kind, undefined);
  assert.equal(m.home_assistant_component.path, 'custom_components/extaas_com');
});
