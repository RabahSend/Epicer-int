const pushButton = document.querySelector("#enable-push");
const pushStatus = document.querySelector("#push-status");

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

if (!("serviceWorker" in navigator) || !("PushManager" in window)) {
  pushButton.disabled = true;
  pushStatus.textContent = "Les notifications ne sont pas disponibles.";
}

pushButton.addEventListener("click", async () => {
  try {
    const permission = await Notification.requestPermission();

    if (permission !== "granted") {
      pushStatus.textContent = "Les notifications n'ont pas été autorisées.";
      return;
    }

    const registration = await navigator.serviceWorker.register(
      "/service-worker.js"
    );

    let subscription = await registration.pushManager.getSubscription();

    if (!subscription) {
      subscription = await registration.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: urlBase64ToUint8Array(
          pushButton.dataset.publicKey
        ),
      });
    }

    const csrfToken = document.querySelector(
      "[name=csrfmiddlewaretoken]"
    ).value;

    const response = await fetch(pushButton.dataset.subscribeUrl, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrfToken,
      },
      body: JSON.stringify(subscription),
    });

    if (!response.ok) {
      throw new Error("L'abonnement n'a pas été enregistré.");
    }

    pushButton.disabled = true;
    pushStatus.textContent = "Les notifications sont activées.";
  } catch (error) {
    pushStatus.textContent = "Impossible d'activer les notifications.";
    console.error(error);
  }
});