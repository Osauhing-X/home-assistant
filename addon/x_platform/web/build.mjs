import { readFile, writeFile, mkdtemp, mkdir, rm } from 'node:fs/promises';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { compile } from 'svelte/compiler';
import { render } from 'svelte/server';

const here = import.meta.dirname;
const temp = await mkdtemp(join(here, '.svelte-build-'));
try {
  const component = await readFile(join(here, 'Launcher.svelte'), 'utf8');
  const css = await Promise.all(['corporate_visual_identity.css', 'accessibility.css'].map(async name => {
    const source = await readFile(join(here, 'ui_resources/style', name), 'utf8');
    return `<style data-source="${name}">${source}</style>`;
  }));
  css.push(`<style>${await readFile(join(here, 'launcher.css'), 'utf8')}</style>`);
  const compiled = compile(component, { generate: 'server', filename: 'Launcher.svelte' });
  const js = join(temp, 'Launcher.mjs');
  await writeFile(js, compiled.js.code);
  const { default: Launcher } = await import(pathToFileURL(js).href);
  const page = props => {
    const { body, head } = render(Launcher, { props });
    return `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>X Platform</title>${css.join("\n")}${head}</head><body>${body}</body></html>\n`;
  };
  const dist = join(here, 'dist');
  await mkdir(dist, { recursive: true });
  await writeFile(join(dist, 'launcher.html'), page({ status: '__X_PLATFORM_STATUS__', coreStatus: '__X_PLATFORM_CORE_STATUS__', coreUrl: '__X_PLATFORM_CORE_URL__', coreLinkDisplay: '__X_PLATFORM_CORE_LINK_DISPLAY__', coreHintDisplay: '__X_PLATFORM_CORE_HINT_DISPLAY__', state: '__X_PLATFORM_STATE__', installed: '__X_PLATFORM_INSTALLED__', available: '__X_PLATFORM_AVAILABLE__', updateToken: '__X_PLATFORM_UPDATE_TOKEN__', updateDisplay: '__X_PLATFORM_UPDATE_DISPLAY__', updateNotice: '__X_PLATFORM_UPDATE_NOTICE__', coreInstalled: '__X_PLATFORM_CORE_INSTALLED__', coreAvailable: '__X_PLATFORM_CORE_AVAILABLE__', corePhase: '__X_PLATFORM_CORE_PHASE__', coreNotice: '__X_PLATFORM_CORE_NOTICE__', coreUpdateDisplay: '__X_PLATFORM_CORE_UPDATE_DISPLAY__', coreUpdateToken: '__X_PLATFORM_CORE_UPDATE_TOKEN__', coreCurrent: '__X_PLATFORM_CORE_CURRENT_REVISION__', coreTarget: '__X_PLATFORM_CORE_TARGET_REVISION__', coreDigest: '__X_PLATFORM_CORE_RELEASE_DIGEST__', coreLifecycleToken: '__X_PLATFORM_CORE_LIFECYCLE_TOKEN__', coreRemoveDisplay: '__X_PLATFORM_CORE_REMOVE_DISPLAY__', coreInstallDisplay: '__X_PLATFORM_CORE_INSTALL_DISPLAY__', coreCheckDisplay: '__X_PLATFORM_CORE_CHECK_DISPLAY__' }));
  await writeFile(join(dist, 'X-Platform-preview.html'), page({ demo: true, coreStatus: 'Workspace Core runs inside X Platform.', status: 'A newer X Entities version is ready to install.', state: 'Update ready', installed: '3.0.0', available: '3.1.0', coreInstalled: 'aaaaaaaabbbb', coreAvailable: 'ccccccccdddd', corePhase: 'Running', coreCheckDisplay: 'inline-flex', coreNotice: 'An update is available.' }));
} finally {
  await rm(temp, { recursive: true, force: true });
}
