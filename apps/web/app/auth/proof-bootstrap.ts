// Next initializes its canonical URL and history tree from location before React effects.
// Keep the original fragment outside that router state and hand it off only once.
export const proofBootstrap = `(() => {
  const path = location.pathname;
  if (path !== '/auth/invite-accept' && path !== '/auth/reset') return;
  let fragment = location.search ? '' : location.hash.slice(1);
  history.replaceState(null, '', path);
  if (!fragment) return;
  const clear = () => {
    fragment = '';
    delete window.__carepulseTakeAuthFragment;
    window.removeEventListener('pagehide', clear);
  };
  window.addEventListener('pagehide', clear, { once: true });
  window.__carepulseTakeAuthFragment = (expectedPath) => {
    const received = expectedPath === path && location.pathname === path &&
      !location.hash && !location.search ? fragment : '';
    clear();
    return received;
  };
})();`;
