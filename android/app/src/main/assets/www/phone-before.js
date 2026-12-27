'use strict';
// Phones that never update their web engine may lack this.
if (!Element.prototype.replaceChildren) Element.prototype.replaceChildren = function (...c) { while (this.firstChild) this.removeChild(this.firstChild); this.append(...c); };
// The shared screens talk to a web server. Here the phone answers instead.
{
  const get = window.fetch.bind(window), ready = new Promise(r => addEventListener('DOMContentLoaded', r));
  window.fetch = (url, o) => {
    if (!o || o.method !== 'POST') return ready.then(() => get(url, o));
    const out = window.Phone.post(url, o.body || '{}');
    return Promise.resolve(new Response(out || '{}', {status: out ? 200 : 422, headers: {'content-type': 'application/json'}}));
  };
}
