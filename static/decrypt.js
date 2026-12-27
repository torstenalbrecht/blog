/* Decrypts encrypted blog entries in the browser.
   Argon2id (hash-wasm) → 256-bit key → AES-256-GCM (WebCrypto).
   Format: see encrypt.py. The passphrase never leaves the browser. */
(function () {
  "use strict";
  var box = document.querySelector(".cipher-box");
  if (!box) return;
  var form = box.querySelector(".cipher-unlock");
  var input = box.querySelector("#cipher-pw");
  var status = box.querySelector(".cipher-status");
  var plain = document.querySelector(".cipher-plain");
  var h1 = document.querySelector(".post-header h1");
  var origTitle = document.title, origH1 = h1 ? h1.textContent : "";

  function unb64(s) { return Uint8Array.from(atob(s), function (c) { return c.charCodeAt(0); }); }
  function clamp(v, lo, hi, d) { v = parseInt(v, 10); return isNaN(v) ? d : Math.min(Math.max(v, lo), hi); }

  async function decrypt(pw) {
    if (!window.hashwasm || !window.crypto || !crypto.subtle) throw new Error("support");
    var salt = unb64(box.dataset.salt), iv = unb64(box.dataset.iv), ct = unb64(box.dataset.ct);
    var raw = await window.hashwasm.argon2id({
      password: pw, salt: salt, parallelism: 1,
      iterations: clamp(box.dataset.t, 1, 10, 3),
      memorySize: clamp(box.dataset.m, 8192, 262144, 65536),
      hashLength: 32, outputType: "binary"
    });
    var key = await crypto.subtle.importKey("raw", raw, "AES-GCM", false, ["decrypt"]);
    var pt = await crypto.subtle.decrypt({ name: "AES-GCM", iv: iv }, key, ct);
    return JSON.parse(new TextDecoder().decode(pt));
  }

  function lock() {
    plain.hidden = true; plain.innerHTML = "";
    box.hidden = false; input.value = ""; status.textContent = "";
    if (h1) h1.textContent = origH1;
    document.title = origTitle;
    input.focus();
  }

  form.addEventListener("submit", async function (e) {
    e.preventDefault();
    if (!input.value) { status.textContent = "Bitte Passphrase eingeben."; return; }
    status.textContent = "Leite Schlüssel ab (Argon2id, " + Math.round(clamp(box.dataset.m, 8192, 262144, 65536) / 1024) + " MiB) …";
    form.querySelector("button").disabled = true;
    try {
      var post = await decrypt(input.value);
      // The content is authenticated with AES-GCM: only someone who knows the passphrase
      // can create valid ciphertext. That's why the author's HTML is inserted as is.
      plain.innerHTML = String(post.html || "");
      var btn = document.createElement("button");
      btn.className = "cipher-lock"; btn.type = "button"; btn.textContent = "Wieder verschlüsseln";
      btn.addEventListener("click", lock);
      plain.appendChild(btn);
      if (h1 && post.title) h1.textContent = post.title;
      if (post.title) document.title = post.title + " – " + origTitle.split(" – ").slice(1).join(" – ");
      box.hidden = true; plain.hidden = false; input.value = "";
    } catch (err) {
      status.textContent = err && err.message === "support"
        ? "Dein Browser kann Argon2id/WebCrypto nicht laden – bitte einen aktuellen Browser nutzen."
        : "Falsche Passphrase oder beschädigter Eintrag.";
    } finally {
      form.querySelector("button").disabled = false;
    }
  });
})();
