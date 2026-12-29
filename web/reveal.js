(function () {
  var buttons = document.querySelectorAll('button.reveal[aria-controls]');
  for (var i = 0; i < buttons.length; i++) {
    (function (btn) {
      var field = document.getElementById(btn.getAttribute('aria-controls'));
      if (!field) return;
      function paint() {
        btn.textContent = field.type === 'text' ? 'Hide password' : 'Show password';
      }
      btn.addEventListener('click', function () {
        field.type = field.type === 'password' ? 'text' : 'password';
        paint();
      });
      paint();
      btn.hidden = false;
    })(buttons[i]);
  }
})();
