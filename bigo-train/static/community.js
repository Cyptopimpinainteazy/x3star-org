/* Progressive enhancement only: profiles, discovery, and editing work without JS. */
(function () {
  "use strict";
  document.querySelectorAll("[data-share-url]").forEach(function (panel) {
    var url = panel.dataset.shareUrl;
    var status = panel.querySelector('[role="status"]');
    var address = panel.querySelector("input[readonly]");
    var nativeButton = panel.querySelector("[data-native-share]");
    var copyButton = panel.querySelector("[data-copy-share]");
    if (navigator.share && nativeButton) {
      nativeButton.hidden = false;
      nativeButton.addEventListener("click", async function () {
        try {
          await navigator.share({ title: panel.dataset.shareTitle, url: url });
          status.textContent = "Profile shared.";
        } catch (error) {
          if (error.name !== "AbortError") {
            address.focus(); address.select();
            status.textContent = "Select and copy the profile address below.";
          }
        }
      });
    }
    if (navigator.clipboard && window.isSecureContext && copyButton) {
      copyButton.hidden = false;
      copyButton.addEventListener("click", async function () {
        try {
          await navigator.clipboard.writeText(url);
          status.textContent = "Profile link copied.";
        } catch (_) {
          address.focus(); address.select();
          status.textContent = "Copy the selected profile address.";
        }
      });
    }
    if (address) address.addEventListener("click", function () { address.select(); });
  });
})();
