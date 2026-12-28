// Reads ticket QR codes with the camera. Decoding happens in the browser; a code is
// sent to the server only after it has been recognised as an EventEase ticket.
(function () {
  "use strict";
  const box = document.querySelector("[data-scanner]");
  if (!box) return;
  const PREFIX = "EVENTEASE:";
  const REMEMBER = "ee-camera-on"; // start again after the next person is admitted
  const LAST = "ee-last-code";
  // The person just dealt with may still be holding their ticket up. Their code is
  // ignored until it has been out of view for this long.
  const SAME_CODE_MS = 5000;
  const video = box.querySelector("video");
  const status = box.querySelector("[data-scan-status]");
  const startButton = box.querySelector("[data-scan-start]");
  const stopButton = box.querySelector("[data-scan-stop]");
  const form = document.getElementById("lookup-form");
  const canvas = document.createElement("canvas");
  let stream = null;
  let timer = null;

  function remember(on) {
    try {
      if (on) sessionStorage.setItem(REMEMBER, "1");
      else sessionStorage.removeItem(REMEMBER);
    } catch (error) { /* storage can be blocked */ }
  }

  function remembered() {
    try { return sessionStorage.getItem(REMEMBER) === "1"; } catch (error) { return false; }
  }

  function justHandled(code) {
    try {
      const last = JSON.parse(sessionStorage.getItem(LAST) || "null");
      const same = !!last && last.code === code && Date.now() - last.at < SAME_CODE_MS;
      if (same) handled(code);
      return same;
    } catch (error) { return false; }
  }

  function handled(code) {
    try {
      sessionStorage.setItem(LAST, JSON.stringify({ code: code, at: Date.now() }));
    } catch (error) { /* storage can be blocked */ }
  }

  function say(text) {
    if (status.textContent !== text) status.textContent = text;
  }

  function release() {
    clearTimeout(timer);
    if (stream) stream.getTracks().forEach(function (track) { track.stop(); });
    stream = null;
    video.srcObject = null;
    video.hidden = true;
    stopButton.hidden = true;
    startButton.hidden = false;
    startButton.disabled = false;
  }

  function look() {
    if (!stream) return;
    if (video.readyState === video.HAVE_ENOUGH_DATA && video.videoWidth) {
      const scale = Math.min(1, 640 / video.videoWidth);
      canvas.width = Math.round(video.videoWidth * scale);
      canvas.height = Math.round(video.videoHeight * scale);
      const context = canvas.getContext("2d", { willReadFrequently: true });
      context.drawImage(video, 0, 0, canvas.width, canvas.height);
      const image = context.getImageData(0, 0, canvas.width, canvas.height);
      const found = window.jsQR(image.data, image.width, image.height);
      if (found && found.data) {
        if (!found.data.startsWith(PREFIX)) {
          say("That is not an EventEase ticket code.");
        } else if (justHandled(found.data)) {
          say("Same ticket as just now. Show the next one.");
        } else {
          handled(found.data);
          say("Ticket found. Checking…");
          release();
          form.elements.q.value = found.data;
          form.requestSubmit();
          return;
        }
      }
    }
    timer = setTimeout(look, 150);
  }

  async function start() {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || !window.jsQR) {
      say("The camera cannot be used here. Browsers allow it only over https or on this computer (localhost). Look the ticket up below instead.");
      return;
    }
    startButton.disabled = true;
    say("Starting the camera…");
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: "environment" } },
        audio: false,
      });
      video.srcObject = stream;
      video.hidden = false;
      await video.play();
    } catch (error) {
      release();
      remember(false);
      if (error.name === "NotAllowedError") {
        say("Camera permission was refused. Allow it in your browser settings, or look the ticket up below.");
      } else if (error.name === "NotFoundError") {
        say("No camera was found. Look the ticket up below instead.");
      } else {
        say("The camera could not be started. Look the ticket up below instead.");
      }
      return;
    }
    remember(true);
    startButton.hidden = true;
    stopButton.hidden = false;
    say("Point the camera at the ticket's QR code.");
    look();
  }

  startButton.addEventListener("click", function () {
    // Pressing Start means "scan whatever is there", including the last ticket.
    try { sessionStorage.removeItem(LAST); } catch (error) { /* storage can be blocked */ }
    start();
  });
  stopButton.addEventListener("click", function () {
    remember(false);
    release();
    say("Camera stopped.");
  });
  window.addEventListener("pagehide", release);
  window.addEventListener("pageshow", function (event) {
    if (event.persisted && remembered()) start();
  });
  if (remembered()) start();
})();
