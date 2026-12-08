/* Page shell behaviour: mobile menu, collapsible sidebar, Ctrl+K search,
   closing popup menus, dismissing messages, confirmation before risky
   buttons, and "print all" pages. No libraries; every page works without it. */
(function () {
  var html = document.documentElement;

  function setDrawer(open) {
    if (open) { html.dataset.drawer = 'open'; } else { delete html.dataset.drawer; }
  }

  document.addEventListener('click', function (event) {
    var target = event.target.closest('[data-action]');
    if (target) {
      var action = target.dataset.action;
      if (action === 'drawer') setDrawer(true);
      if (action === 'drawer-close') setDrawer(false);
      if (action === 'search') {
        html.dataset.search = html.dataset.search === 'open' ? '' : 'open';
        var box = document.querySelector('[data-search-input]');
        if (box) box.focus();
      }
      if (action === 'collapse') {
        var collapsed = html.dataset.sidebar === 'collapsed';
        if (collapsed) { delete html.dataset.sidebar; } else { html.dataset.sidebar = 'collapsed'; }
        try { localStorage.setItem('apec-sidebar', collapsed ? 'open' : 'collapsed'); } catch (e) {}
      }
      if (action === 'dismiss') target.closest('.toast').remove();
      if (action === 'print') window.print();
    }
    // Close open popup menus when clicking somewhere else.
    document.querySelectorAll('details[data-menu][open]').forEach(function (menu) {
      if (!menu.contains(event.target)) menu.removeAttribute('open');
    });
  });

  document.addEventListener('keydown', function (event) {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
      var box = document.querySelector('[data-search-input]');
      if (box) { event.preventDefault(); html.dataset.search = 'open'; box.focus(); box.select(); }
    }
    if (event.key === 'Escape') {
      setDrawer(false);
      document.querySelectorAll('details[data-menu][open]').forEach(function (m) { m.removeAttribute('open'); });
    }
  });

  // <form data-confirm="Reverse this sale?"> asks before sending.
  document.addEventListener('submit', function (event) {
    var form = event.target;
    var question = form.dataset && form.dataset.confirm;
    if (question && !window.confirm(question)) event.preventDefault();
  });

  // Pages opened with ?print=1 list every row and open the print window.
  window.addEventListener('load', function () {
    if (new URLSearchParams(window.location.search).get('print') === '1') window.print();
  });
})();
