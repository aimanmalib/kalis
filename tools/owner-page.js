(function () {
  var steps = document.querySelectorAll('.step');
  var fill = document.getElementById('fill');
  var count = document.getElementById('count');
  function update() {
    var n = 0;
    steps.forEach(function (s) {
      var box = s.querySelector('input[type=checkbox]');
      s.classList.toggle('done', box.checked);
      if (box.checked) { n += 1; }
    });
    fill.style.width = (100 * n / steps.length) + '%';
    count.textContent = n + ' daripada ' + steps.length + ' langkah siap';
  }
  document.addEventListener('change', function (e) {
    if (e.target.matches('.step input[type=checkbox]')) { update(); }
  });
  document.addEventListener('click', function (e) {
    var btn = e.target.closest('button.copy');
    if (!btn) { return; }
    var text = btn.parentNode.querySelector('code').textContent;
    var area = document.createElement('textarea');
    area.value = text;
    area.setAttribute('readonly', '');
    area.style.position = 'fixed';
    area.style.top = '0';
    area.style.opacity = '0';
    document.body.appendChild(area);
    area.select();
    area.setSelectionRange(0, text.length);
    var ok = false;
    try { ok = document.execCommand('copy'); } catch (err) { ok = false; }
    document.body.removeChild(area);
    btn.textContent = ok ? 'Disalin' : 'Pilih dan salin';
    btn.classList.toggle('ok', ok);
    setTimeout(function () { btn.textContent = 'Salin'; btn.classList.remove('ok'); }, 1600);
  });
  update();
})();
