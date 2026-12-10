<script>
  let { status, state, installed, available, coreStatus, coreUrl, coreLinkDisplay, coreHintDisplay, settingsUrl, updateToken, updateDisplay, updateNotice, demo = false } = $props();
</script>

<main class="platform">
  <header class="platform-heading">
    <div><small>HOME ASSISTANT</small><h1>X Platform</h1></div>
    {#if demo}<small>Preview · sample data</small>{/if}
  </header>

  <section class="platform-card" aria-labelledby="entities">
    <div class="platform-card-body">
      <h2 id="entities">X Entities</h2>
      <p>{status}</p>
      <p role="status">{updateNotice}</p>
      {#if !demo}
        <form method="post" style:display={updateDisplay}>
          <input type="hidden" name="token" value={updateToken} />
          <input type="hidden" name="version" value={available} />
          <button type="submit">Install X Entities update</button>
        </form>
      {/if}
      <div class="flex _wrap _space _center_y gap">
        {#if demo}
          <button type="button" disabled>Manage X Entities</button>
        {:else}
          <a class="_button" href={settingsUrl} target="_blank" rel="noopener noreferrer">Manage X Entities</a>
        {/if}
        <small>Updates back up the current version first.</small>
      </div>
      {#if !demo}<a href="/config/integrations/dashboard" target="_blank" rel="noopener noreferrer">Open Home Assistant integrations</a>{/if}
    </div>
    <dl class="entities-facts">
      <div><dt>Installed</dt><dd>{installed}</dd></div>
      <div><dt>Available</dt><dd>{available}</dd></div>
      <div><dt>Status</dt><dd>{state}</dd></div>
    </dl>
  </section>

  <section class="platform-card" aria-labelledby="workspace">
    <div class="platform-card-body">
      <h2 id="workspace">Workspace Core</h2>
      <p>{coreStatus}</p>
      <dl class="workspace-image"><dt>Image</dt><dd><code>ghcr.io/osauhing-x/workspace-core:latest</code></dd></dl>
      {#if demo}
        <button type="button" disabled>Open Workspace Core</button>
      {:else}
        <a class="_button" href={coreUrl} target="_blank" rel="noopener noreferrer" style:display={coreLinkDisplay}>Open Workspace Core</a>
        <small style:display={coreHintDisplay}>Don't see the link? Open Home Assistant using its local IP address, then return to X Platform.</small>
      {/if}
    </div>

    <details class="data-bridge">
      <summary>Data bridge</summary>
      <div class="bridge-body oux-stack gap _2">
        <p>Workspace will be able to request Home Assistant data after you approve a connection.</p>
        <div class="bridge-box flex _wrap _center_y gap" aria-label="Connection path">
          <strong>Workspace</strong><span aria-hidden="true">→</span>
          <strong>X Platform</strong><span aria-hidden="true">→</span>
          <strong>Home Assistant</strong>
        </div>
        <div class="bridge-box">
          <h3>Set up from Workspace</h3>
          <p>In Workspace, install Connect. The planned flow uses local discovery to suggest the Home Assistant integration. After installing it, review and approve the connection in Workspace.</p>
          <small>This add-on version does not establish a data connection.</small>
        </div>
      </div>
    </details>
  </section>
  {#if demo}<small>This preview does not install or update anything.</small>{/if}
</main>
