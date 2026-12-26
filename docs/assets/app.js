/* WaveLoom small enhancements: timeline filter, paper ToC state. Works without JS for core content. */
(function () {
  'use strict';

  // Timeline status filter (progressive enhancement: all cards show without JS).
  var filterRow = document.querySelector('.filter-row');
  if (filterRow) {
    var buttons = Array.prototype.slice.call(filterRow.querySelectorAll('button[data-filter]'));
    var items = Array.prototype.slice.call(document.querySelectorAll('.timeline-item'));
    buttons.forEach(function (btn) {
      btn.addEventListener('click', function () {
        var want = btn.getAttribute('data-filter');
        buttons.forEach(function (b) { b.setAttribute('aria-pressed', b === btn ? 'true' : 'false'); });
        items.forEach(function (item) {
          var grp = (item.getAttribute('data-status-group') || '').split(/\s+/);
          var show = want === 'all' || grp.indexOf(want) !== -1;
          item.classList.toggle('is-hidden', !show);
        });
        var count = items.filter(function (i) { return !i.classList.contains('is-hidden'); }).length;
        var live = document.getElementById('filter-count');
        if (live) { live.textContent = count + ' of ' + items.length + ' stages shown'; }
      });
    });
  }

  // Paper contents: collapsed on small screens, open on desktop; highlight current section.
  var toc = document.querySelector('.paper-toc');
  if (toc) {
    if (window.matchMedia('(max-width: 1023px)').matches) { toc.removeAttribute('open'); }
    if ('IntersectionObserver' in window) {
      var links = Array.prototype.slice.call(toc.querySelectorAll('a[href^="#"]'));
      var byId = {};
      links.forEach(function (a) { byId[a.getAttribute('href').slice(1)] = a; });
      var headings = Array.prototype.slice.call(document.querySelectorAll('.paper-body h2[id], .paper-body h3[id]'));
      var visible = {};
      var obs = new IntersectionObserver(function (entries) {
        entries.forEach(function (e) { visible[e.target.id] = e.isIntersecting; });
        var current = null;
        headings.some(function (h) { if (visible[h.id]) { current = h.id; return true; } return false; });
        links.forEach(function (a) { a.classList.toggle('active', current !== null && a.getAttribute('href') === '#' + current); });
      }, { rootMargin: '-80px 0px -65% 0px', threshold: 0 });
      headings.forEach(function (h) { obs.observe(h); });
    }
  }
})();
