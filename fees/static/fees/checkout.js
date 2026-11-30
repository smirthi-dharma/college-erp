/* Opens Razorpay Checkout for the order on this page. Everything it needs is in data-* attributes of #rzp (no inline script). */
(function () {
  var el = document.getElementById('rzp');
  if (!el || typeof window.Razorpay === 'undefined') { return; }
  var d = el.dataset;
  var options = {
    key: d.key, order_id: d.order, amount: d.amount, currency: 'INR', name: d.college, description: d.description,
    callback_url: d.callback, redirect: true, prefill: { name: d.name }
  };
  function open() { new window.Razorpay(options).open(); }
  var button = document.getElementById('rzp-pay');
  if (button) { button.addEventListener('click', open); }
  open();
})();
