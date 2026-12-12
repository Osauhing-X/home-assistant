<script>
  let { status, state, installed, available, coreStatus, coreUrl, coreLinkDisplay, coreHintDisplay, updateToken, updateDisplay, updateNotice, coreInstalled, coreAvailable, corePhase, coreNotice, coreUpdateDisplay, coreUpdateToken, coreCurrent, coreTarget, coreDigest, demo = false } = $props();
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
      <small>Updates back up the current version first.</small>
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
      <div class="workspace-heading">
        <h2 id="workspace">Workspace Core</h2>
        <form method="get">
          <button type="submit" name="workspace_check" value="1" disabled={demo}>Check for updates</button>
        </form>
      </div>
      <p>{coreStatus}</p>
      <p role="status">{coreNotice}</p>
      <div class="workspace-actions">
        <a href="https://workspace.oux.ee/" target="_blank" rel="noopener noreferrer">workspace.oux.ee</a>
        {#if !demo}
          <a class="_button" href={coreUrl} target="_blank" rel="noopener noreferrer" style:display={coreLinkDisplay}>Open Workspace Core</a>
        {/if}
      </div>
      {#if !demo}
        <small style:display={coreHintDisplay}>If Core is running but there is no Open link, open Home Assistant using its local IP address and return to X Platform.</small>
        <details class="workspace-update" style:display={coreUpdateDisplay}>
          <summary>Update</summary>
          <form method="post">
            <p>Home Assistant will rebuild X Platform to pull the official Workspace Core image. Workspace will be unavailable during the rebuild. Finish any active Workspace jobs, save your work, and back up X Platform and Workspace data first. The rebuild does not make a backup or restore the previous image if it fails.</p>
            <input type="hidden" name="workspace_action" value="update" />
            <input type="hidden" name="token" value={coreUpdateToken} />
            <input type="hidden" name="current" value={coreCurrent} />
            <input type="hidden" name="target" value={coreTarget} />
            <input type="hidden" name="digest" value={coreDigest} />
            <label><input type="checkbox" name="backup" value="yes" required /> I have backed up my data.</label>
            <button type="submit">Update Workspace Core</button>
          </form>
        </details>
      {/if}
    </div>
    <dl class="entities-facts">
      <div><dt>Installed</dt><dd>{coreInstalled}</dd></div>
      <div><dt>Available</dt><dd>{coreAvailable}</dd></div>
      <div><dt>Status</dt><dd>{corePhase}</dd></div>
    </dl>
  </section>
  {#if demo}<small>This preview does not install or update anything.</small>{/if}
</main>
