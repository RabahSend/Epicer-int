const websocketProtocol =
  window.location.protocol === "https:" ? "wss" : "ws";

function showToast(notification) {
  const toast = document.createElement("p");

  toast.className = "message message--toast";
  toast.setAttribute("role", "status");
  toast.textContent = `${notification.title} : ${notification.message}`;

  document.body.appendChild(toast);

  setTimeout(() => {
    toast.remove();
  }, 5000);
}

function addNotificationToPage(notification) {
  const notificationList = document.querySelector("#notifications-list");

  if (!notificationList) {
    return;
  }

  document.querySelector("#empty-notifications")?.remove();

  const article = document.createElement("article");
  const title = document.createElement("h2");
  const message = document.createElement("p");
  const date = document.createElement("small");

  title.textContent = notification.title;
  message.innerText = notification.message;
  date.textContent = new Date().toLocaleString("fr-FR", {
    dateStyle: "short",
    timeStyle: "short",
  });

  article.append(title, message, date);
  notificationList.prepend(article);
}

function connectWebSocket() {
  const socket = new WebSocket(
    `${websocketProtocol}://${window.location.host}/ws/notifications/`
  );

  socket.addEventListener("message", (event) => {
    const notification = JSON.parse(event.data);

    showToast(notification);
    addNotificationToPage(notification);
  });

  socket.addEventListener("close", () => {
    setTimeout(connectWebSocket, 2000);
  });
}

connectWebSocket();