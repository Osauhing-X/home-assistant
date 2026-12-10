import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
const root = new URL('../', import.meta.url);
const read = path => readFileSync(new URL(path, root), 'utf8');

test('Supervisor receives two separately scoped apps', () => {
  const x = read('addon/x_platform/config.yaml');
  const core = read('addon/workspace_core/config.yaml');
  assert.match(x, /^slug: x_platform$/m);
  assert.match(x, /^  - homeassistant_config:rw$/m);
  assert.match(x, /^ingress: true$/m);
  assert.doesNotMatch(x, /^(ports|webui):/m);
  assert.match(core, /^slug: workspace_core$/m);
  assert.match(core, /^webui: http:\/\/\[HOST\]:\[PORT:3000\]\/login$/m);
  assert.doesNotMatch(core, /^(map|ingress):/m);
  for (const config of [x, core]) {
    assert.match(config, /^homeassistant_api: false$/m);
    assert.match(config, /^hassio_api: false$/m);
    assert.doesNotMatch(config, /^(host_network|privileged|docker_api|full_access):/m);
    assert.match(config, /^  - aarch64$/m);
    assert.match(config, /^  - amd64$/m);
  }
  assert.match(read('addon/workspace_core/Dockerfile'), /^ARG CORE_IMAGE=ghcr.io\/osauhing-x\/workspace-core:latest$/m);
  assert.match(read('addon/workspace_core/run.sh'), /unset SUPERVISOR_TOKEN HASSIO_TOKEN/);
  assert.match(read('addon/workspace_core/run.sh'), /exec \/usr\/local\/bin\/workspace-core/);
  for (const retired of ['X', 'workspace', 'applications', 'packaging/rtsp_to_onvif']) {
    assert.equal(existsSync(new URL(retired, root)), false);
  }
});

test('native HA manifest and host-limited Workspace manifest remain separate', () => {
  const m = JSON.parse(read('integrations/x_entities/manifest.json'));
  const n = JSON.parse(read('integrations/x_entities/custom_components/extaas_com/manifest.json'));
  assert.equal(m.kind, 'integration');
  assert.deepEqual(m.platforms, ['home-assistant']);
  assert.equal(n.domain, 'extaas_com');
  assert.equal(n.name, 'Workspace Entities');
  assert.equal(n.kind, undefined);
  assert.equal(m.home_assistant_component.path, 'custom_components/extaas_com');
});
