<script>
  let { status, state, installed, available, coreStatus, coreUrl, coreLinkDisplay, coreHintDisplay, updateToken, updateDisplay, updateNotice, coreInstalled, coreAvailable, corePhase, coreNotice, coreUpdateDisplay, coreUpdateToken, coreCurrent, coreTarget, coreDigest, coreLifecycleToken, coreRemoveDisplay, coreInstallDisplay, coreCheckDisplay, demo = false } = $props();
</script>

<main class="platform">
  <header class="platform-heading">
    <div><small>HOME ASSISTANT</small><h1>X Platform</h1></div>
    {#if demo}<small>Preview · sample data</small>{/if}
  </header>

  <section class="platform-card" aria-labelledby="entities">
    <div class="platform-card-body">
      <h2 id="entities">X Entities</h2>
      <p>Connect supported devices to Home Assistant and manage the X Entities integration.</p>
    </div>
    <dl class="entities-facts">
      <div><dt>Installed</dt><dd>{installed}</dd></div>
      <div><dt>Available</dt><dd>{available}</dd></div>
      <div><dt>Status</dt><dd>{state}</dd></div>
    </dl>
    <div class="platform-card-body platform-controls">
      <p>{status}</p>
      <p role="status">{updateNotice}</p>
      <div class="platform-actions">
        {#if !demo}
          <a href="/config/integrations/dashboard" target="_blank" rel="noopener noreferrer">Open Home Assistant integrations</a>
          <form method="post" style:display={updateDisplay}>
            <input type="hidden" name="token" value={updateToken} />
            <input type="hidden" name="version" value={available} />
            <button type="submit">Install X Entities update</button>
          </form>
        {/if}
      </div>
      <small>Updates back up the current version first.</small>
    </div>
  </section>

  <section class="platform-card" aria-labelledby="workspace">
    <div class="platform-card-body workspace-intro">
      <div class="workspace-copy">
        <h2 id="workspace">Workspace Core</h2>
        <p>Bring tools and workflows together in one self-hosted workspace. Core runs inside X Platform on your Home Assistant device, so there’s no separate add-on to install.</p>
        <a href="https://workspace.oux.ee/" target="_blank" rel="noopener noreferrer">Learn more at workspace.oux.ee ↗</a>
      </div>
      <!--
        The illustration echoes the Workspace site’s editorial panels. It is
        decorative and inline so the launcher does not need a network request.
      -->
      <svg class="workspace-art" viewBox="0 0 240 136" fill="none" aria-hidden="true" focusable="false">
        <rect class="art-surface" x="1" y="1" width="238" height="134" rx="8" />
        <path class="art-line" d="M56 42h19c12 0 18 10 18 24v4c0 12 7 22 17 22h7M56 92h15c11 0 22-10 22-22v-4c0-14 8-24 18-24h6M175 67h20" />
        <rect class="art-node" x="25" y="29" width="34" height="26" rx="4" />
        <rect class="art-node" x="25" y="79" width="34" height="26" rx="4" />
        <rect class="art-node" x="113" y="27" width="63" height="80" rx="6" />
        <path class="art-line" d="M114 43h61M34 42h16m-16 50h16m94-24h16m-16 15h16" />
        <circle class="art-accent" cx="133" cy="68" r="4" />
        <circle class="art-accent" cx="133" cy="83" r="4" />
        <rect class="art-accent" x="194" y="55" width="22" height="24" rx="4" />
      </svg>
    </div>
    <dl class="entities-facts">
      <div><dt>Installed</dt><dd>{coreInstalled}</dd></div>
      <div><dt>Available</dt><dd>{coreAvailable}</dd></div>
      <div><dt>Status</dt><dd>{corePhase}</dd></div>
    </dl>
    <div class="platform-card-body platform-controls">
      <p>{coreStatus}</p>
      <p role="status">{coreNotice}</p>
      <div class="platform-actions workspace-actions">
        {#if !demo}
          <a class="_button" href={coreUrl} target="_blank" rel="noopener noreferrer" style:display={coreLinkDisplay}>Open Workspace Core</a>
        {/if}
        <form method="get" style:display={coreCheckDisplay}>
          <button type="submit" name="workspace_check" value="1" disabled={demo}>Check for updates</button>
        </form>
        {#if !demo}
          <form method="post" style:display={coreInstallDisplay}>
            <input type="hidden" name="workspace_action" value="install" />
            <input type="hidden" name="token" value={coreLifecycleToken} />
            <input type="hidden" name="confirmation" value="yes" />
            <button type="submit">Install Workspace Core</button>
          </form>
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
        <details class="workspace-update workspace-remove" style:display={coreRemoveDisplay}>
          <summary>Remove</summary>
          <form method="post">
            <p>Remove the Workspace Core instance from X Platform and stop it. X Entities and Home Assistant stay available. Your Workspace data is retained, and you can install Core again from the bundled image. Save your work and finish active jobs first.</p>
            <input type="hidden" name="workspace_action" value="remove" />
            <input type="hidden" name="token" value={coreLifecycleToken} />
            <label><input type="checkbox" name="confirmation" value="yes" required /> I want to remove Workspace Core and keep its data.</label>
            <button type="submit">Remove Workspace Core</button>
          </form>
        </details>
      {/if}
    </div>
  </section>
  {#if demo}<small>This preview does not install or update anything.</small>{/if}
</main>
