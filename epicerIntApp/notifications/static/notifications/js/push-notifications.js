const pushButton = document.querySelector("#enable-push");
const pushStatus = document.querySelector("#push-status");

let registration = null;
let subscription = null;

function urlBase64ToUint8Array(base64String) {
  const padding = "=".repeat((4 - base64String.length % 4) % 4);
  const base64 = (base64String + padding)
    .replace(/-/g, "+")
    .replace(/_/g, "/");

  const rawData = window.atob(base64);
  const output = new Uint8Array(rawData.length);

  for (let index = 0; index < rawData.length; index += 1) {
    output[index] = rawData.charCodeAt(index);
  }

  return output;
}

function updateButton() {
  pushButton.disabled = false;
  pushButton.textContent = subscription
    ? "Désactiver les notifications"
    : "Activer les notifications";
}

async function postJson(url, data) {
  const csrfToken = document.querySelector(
    "[name=csrfmiddlewaretoken]"
  ).value;

  const response = await fetch(url, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": csrfToken,
    },
    body: JSON.stringify(data),
  });

  if (!response.ok) {
    throw new Error("La demande a échoué.");
  }
}

async function initializePush() {
  if (!("serviceWorker" in navigator) || !("PushManager" in window)) {
    pushButton.disabled = true;
    pushStatus.textContent = "Les notifications ne sont pas disponibles.";
    return;
  }

  pushButton.disabled = true;

  try {
    registration = await navigator.serviceWorker.register(
      "/service-worker.js"
    );
    subscription = await registration.pushManager.getSubscription();

    if (subscription) {
      pushStatus.textContent = "Les notifications sont activées.";
    }

    updateButton();
  } catch (error) {
    pushStatus.textContent = "Impossible de charger les notifications.";
    console.error(error);
  }
}

pushButton.addEventListener("click", async () => {
  pushButton.disabled = true;

  try {
    if (subscription) {
      await postJson(pushButton.dataset.unsubscribeUrl, {
        endpoint: subscription.endpoint,
      });

      await subscription.unsubscribe();
      subscription = null;

      pushStatus.textContent = "Les notifications sont désactivées.";
      updateButton();
      return;
    }

    const permission = await Notification.requestPermission();

    if (permission !== "granted") {
      pushStatus.textContent = "Les notifications n'ont pas été autorisées.";
      updateButton();
      return;
    }

    subscription = await registration.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: urlBase64ToUint8Array(
        pushButton.dataset.publicKey
      ),
    });

    await postJson(pushButton.dataset.subscribeUrl, subscription);

    pushStatus.textContent = "Les notifications sont activées.";
    updateButton();
  } catch (error) {
    pushStatus.textContent = "Impossible de modifier les notifications.";
    updateButton();
    console.error(error);
  }
});

initializePush();