const protocol = window.location.protocol === "https:" ? "wss" : "ws";
const socket = new WebSocket(
  `${protocol}://${window.location.host}/ws/notifications/`
);

socket.addEventListener("message", (event) => {
  const notification = JSON.parse(event.data);
  const message = document.createElement("p");

  message.className = "message message--toast";
  message.setAttribute("role", "status");
  message.setAttribute("aria-live", "polite");
  message.textContent = `${notification.title} : ${notification.message}`;

  document.body.appendChild(message);

  setTimeout(() => {
    message.remove();
  }, 5000);
});